"""The five Errata workflows as pure functions over a read-only connection.

Every function takes an open (read-only) relate connection, runs only named
queries from `errata.queries`, and returns a JSON-serialisable dict that
carries node ids, the paths it followed and a `queries` list (name, params,
rows, elapsed ms). Nothing is invented: an id the graph does not hold comes
back as `{"found": false, "message": "<id> not found in cycle graph"}`.

The CLI and the MCP server are thin shells around these functions.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import time
from typing import Any

import relate

from . import queries as Q
from .queries import NamedQuery
from .store import canonical

VERDICTS = ("VALID", "STALE", "INVALID")


# ---------------------------------------------------------------------------
# plumbing
# ---------------------------------------------------------------------------
def _plain(value: Any) -> Any:
    """Convert a relate result value into plain JSON types."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, relate.Node):
        return {"element_id": value.element_id, "labels": list(value.labels),
                "properties": _plain(dict(value.properties))}
    if isinstance(value, relate.Relationship):
        return {"type": value.type, "start": value.start_node_element_id, "end": getattr(value, "end_node_element_id", None),
                "properties": _plain(dict(value.properties))}
    if isinstance(value, relate.Path):
        return {"nodes": [_plain(n) for n in value.nodes], "relationships": [_plain(r) for r in value.relationships]}
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    return str(value)


class QueryLog:
    """Runs named queries on one connection and records what ran and how long it took."""

    def __init__(self, conn: relate.Connection) -> None:
        self.conn = conn
        self.entries: list[dict] = []

    def run(self, query: NamedQuery | str, **params: Any) -> list[dict]:
        q = Q.BY_NAME[query] if isinstance(query, str) else query
        unknown = set(params) - set(q.params)
        if unknown:
            raise ValueError(f"query {q.name} has no parameter(s) {sorted(unknown)}; expects {sorted(q.params)}")
        effective = {**q.params, **params}
        t0 = time.perf_counter()
        rows = [_plain(dict(r)) for r in self.conn.execute(q.cypher, effective).fetchall()]
        ms = (time.perf_counter() - t0) * 1000
        self.entries.append({"name": q.name, "params": _plain(effective), "rows": len(rows), "ms": round(ms, 2)})
        return rows


def _clean(ident: Any) -> str:
    return str(ident if ident is not None else "").strip()


def _not_found(ident: str, log: QueryLog, **extra: Any) -> dict:
    return {"found": False, "message": f"{ident} not found in cycle graph", **extra, "queries": log.entries}


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def document_hash(doc: dict) -> str:
    """SHA-256 of the canonical JSON form a certificate's content_hash is computed over."""
    return sha256_hex(canonical(doc))


def run_query(conn: relate.Connection, name: str, params: dict | None = None) -> dict:
    """Run one named query by name (the CLI's `errata query`)."""
    if name not in Q.BY_NAME:
        raise KeyError(f"unknown query {name!r}; known: {', '.join(Q.BY_NAME)}")
    log = QueryLog(conn)
    rows = log.run(name, **(params or {}))
    q = Q.BY_NAME[name]
    columns = list(rows[0]) if rows else []
    return {"query": name, "title": q.title, "params": log.entries[0]["params"], "columns": columns,
            "rows": rows, "queries": log.entries}


def list_queries() -> list[dict]:
    return [{"name": q.name, "title": q.title, "description": q.description, "params": dict(q.params)}
            for q in Q.ALL]


# ---------------------------------------------------------------------------
# 1. explain one student's result
# ---------------------------------------------------------------------------
def explain_student_result(conn: relate.Connection, student_id: str) -> dict:
    sid = _clean(student_id)
    log = QueryLog(conn)
    profile = log.run(Q.STUDENT_PROFILE, student_id=sid)
    if not profile:
        return _not_found(sid, log, student_id=sid)
    records = log.run(Q.STUDENT_RECORDS, student_id=sid)
    chains = log.run(Q.STUDENT_CHAINS, student_id=sid)
    standings = log.run(Q.STUDENT_STANDINGS, student_id=sid)
    entitlements = log.run(Q.STUDENT_ENTITLEMENTS, student_id=sid)
    disputes = log.run(Q.STUDENT_DISPUTES, student_id=sid)
    cert_rows = log.run(Q.STUDENT_CERTIFICATES, student_id=sid)

    for ch in chains:
        oldest_first = list(reversed(ch["chain"]))
        ch["marks_path"] = " -> ".join(str(n["marks"]) for n in oldest_first)
        ch["path"] = " -[:SUPERSEDES]-> ".join(f"{n['record_id']} ({n['marks']})" for n in ch["chain"])

    flips = []
    for e in entitlements:
        e["flipped"] = e["previous_status"] is not None and e["previous_status"] != e["status"]
        if e["flipped"]:
            flips.append({"key": e["key"], "type": e["type"], "title": e["title"], "from": e["previous_status"],
                          "to": e["status"], "version": e["version"], "decided_at": e["decided_at"],
                          "current": e["current"]})

    certificates = []
    for c in cert_rows:
        v = _verify(log, c["cert_id"], None, flat=False)
        certificates.append({
            "cert_id": c["cert_id"], "issued_at": c["issued_at"], "purpose": c["purpose"],
            "verdict": v["verdict"], "reasons": v["reasons"],
            "certified_standing": v["provenance"]["certified_standing"],
            "current_standing": v["provenance"]["current_standing"],
            "changed_grades": v["provenance"]["changed_grades"],
            "correction_paths": v["provenance"]["correction_paths"],
            "corrections_without_grade_change": v["provenance"]["corrections_without_grade_change"],
            "current_certificates": v["provenance"]["current_certificates"],
        })

    paid = sum(d["payout"] or 0 for d in disputes)
    summary = {
        "score_versions": len(records),
        "corrected_courses": [{"course": ch["course"], "marks_path": ch["marks_path"],
                               "corrections": ch["corrections"]} for ch in chains],
        "current_standing": next(({"standing_id": s["standing_id"], "sgpa": s["sgpa"], "cgpa": s["cgpa"]}
                                  for s in standings if s["current"]), None),
        "flipped_entitlements": [f"{f['key']}: {f['from']} -> {f['to']}" for f in flips],
        "disputes": len(disputes),
        "escrow_paid": paid,
        "certificates": {c["cert_id"]: c["verdict"] for c in certificates},
    }
    return {
        "found": True,
        "student_id": sid,
        "profile": profile[0],
        "summary": summary,
        "records": records,
        "chains": chains,
        "standings": standings,
        "entitlements": entitlements,
        "flipped_entitlements": flips,
        "disputes": disputes,
        "certificates": certificates,
        "queries": log.entries,
    }


# ---------------------------------------------------------------------------
# 2. one dispute: fault, redress, and the recompute check
# ---------------------------------------------------------------------------
def _payout_checks(recomputed: dict | None, stored: dict | None) -> list[dict]:
    """Compare a LIABILITY row with the payout recorded in the graph.

    `stored` is normalised to: payout_id, harms (text), refund, compensation,
    total, rule_ids (sorted list), drawn_from.
    """
    if recomputed is None or stored is None or stored.get("payout_id") is None:
        return [{"field": "payout", "recomputed": recomputed is not None,
                 "stored": bool(stored and stored.get("payout_id")), "match": False}]
    harms_text = ",".join(recomputed["harms"]) or "NONE"
    pairs = [
        ("refund", recomputed["refund"], stored["refund"]),
        ("compensation", recomputed["compensation"], stored["compensation"]),
        ("total", recomputed["total"], stored["total"]),
        ("harms", harms_text, stored["harms"]),
        ("rule_ids", sorted(recomputed["rule_ids"]), sorted(stored["rule_ids"])),
        ("drawn_from_pool", recomputed["total"] > 0, stored["drawn_from"] is not None),
    ]
    return [{"field": f, "recomputed": r, "stored": s, "match": r == s} for f, r, s in pairs]


def trace_fault_and_redress(conn: relate.Connection, dispute_id: str) -> dict:
    did = _clean(dispute_id)
    log = QueryLog(conn)
    trace = log.run(Q.DISPUTE_TRACE, dispute_id=did)
    if not trace:
        return _not_found(did, log, dispute_id=did)
    t = trace[0]
    liab = log.run(Q.LIABILITY, dispute_id=did)
    recomputed = liab[0] if liab else None
    p = t["payout"]
    stored = None if p is None else {
        "payout_id": p.get("payout_id"), "harms": p.get("harms"), "refund": p.get("refund_amount"),
        "compensation": p.get("compensation_amount"), "total": p.get("total"),
        "rule_ids": [r["rule_id"] for r in t["rules"]], "drawn_from": t["drawn_from"],
    }
    checks = _payout_checks(recomputed, stored)
    matches = all(c["match"] for c in checks)

    old, new = t["challenged"], t["resolved_by"]
    paths = [
        f"{t['student_id']} -[:FILED]-> {did} -[:CHALLENGES]-> {old['record_id']} ({old['marks']})",
        f"{did} -[:RESOLVED_BY]-> {new['record_id']} ({new['marks']})",
    ]
    paths += [f"{did} -[:ATTRIBUTED_TO {{basis: {a['basis']}}}]-> {a['id']}" for a in t["attributed_to"]]
    if t["rollup_of_batch"]:
        paths.append(f"{did} -[:ROLLUP_OF]-> {t['rollup_of_batch']}")
    paths += [f"{did} -[:TRIGGERED_BY_RULE]-> {r['rule_id']}" for r in t["rules"]]
    if p is not None:
        paths.append(f"{did} -[:GENERATED]-> {p['payout_id']}"
                     + (f" -[:DRAWN_FROM]-> {t['drawn_from']}" if t["drawn_from"] else ""))

    if recomputed is not None:
        harms = ", ".join(recomputed["harms"]) or "none proven"
        summary = (f"{t['fault_party']} fault; marks {old['marks']} -> {new['marks']}; harms: {harms}; "
                   f"refund {recomputed['refund']} + compensation {recomputed['compensation']} = "
                   f"{recomputed['total']} {(p or {}).get('currency') or 'INR'}"
                   + (f" drawn from {t['drawn_from']}" if t["drawn_from"] else " (nothing drawn from escrow)"))
    else:
        summary = f"{t['fault_party']} fault; liability could not be recomputed"
    return {
        "found": True,
        "dispute_id": did,
        "summary": summary,
        "dispute_trace": t,
        "liability": recomputed,
        "stored_payout": stored,
        "checks": checks,
        "recomputed_matches_stored": matches,
        "paths": paths,
        "queries": log.entries,
    }


# ---------------------------------------------------------------------------
# 3. blast radius of an entry batch
# ---------------------------------------------------------------------------
BLAST_TRAVERSAL = ("EntryBatch <-IN_BATCH- ScoreRecord <-SUPERSEDES- ScoreRecord; ScoreRecord -COMPUTES-> CourseGrade "
                   "<-SUPERSEDES- CourseGrade -AGGREGATES_INTO-> SemesterStanding -DETERMINES-> Entitlement | "
                   "-CERTIFIED_BY-> Certificate; CourseGrade -UNLOCKS*1..4-> Entitlement; "
                   "Dispute -CHALLENGES-> ScoreRecord, Dispute -GENERATED-> EscrowPayout")


def batch_blast_radius(conn: relate.Connection, batch_id: str) -> dict:
    bid = _clean(batch_id)
    log = QueryLog(conn)
    root = log.run(Q.BATCH_ROOT_CAUSE, batch_id=bid)
    if not root:
        return _not_found(bid, log, batch_id=bid)
    summary = log.run(Q.BATCH_BLAST_SUMMARY, batch_id=bid)
    students = log.run(Q.BATCH_BLAST_RADIUS, batch_id=bid)
    harmed = [s["student_id"] for s in students
              if s["standing_flips"] or s["prereq_flips"] or s["grade_before"] != s["grade_after"]]
    return {
        "found": True,
        "batch_id": bid,
        "root_cause": root[0],
        "summary": summary[0] if summary else None,
        "students": students,
        "harmed_students": harmed,
        "stale_certificates": sorted(c for s in students for c in s["stale_certificates"]),
        "traversal": BLAST_TRAVERSAL,
        "queries": log.entries,
    }


# ---------------------------------------------------------------------------
# 4. certificate verification
# ---------------------------------------------------------------------------
_MISSING = "<absent>"


def _flatten(doc: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(doc, dict):
        out: dict[str, Any] = {}
        for k, v in doc.items():
            out.update(_flatten(v, f"{prefix}{k}."))
        if not doc and prefix:
            out[prefix[:-1]] = {}
        return out
    return {prefix[:-1]: doc}


def _diff_documents(stored: dict, presented: dict) -> list[dict]:
    a, b = _flatten(stored), _flatten(presented)
    out = []
    for key in sorted(set(a) | set(b)):
        va, vb = a.get(key, _MISSING), b.get(key, _MISSING)
        if json.dumps(va, sort_keys=True) != json.dumps(vb, sort_keys=True):
            change = "added" if va is _MISSING else "removed" if vb is _MISSING else "modified"
            out.append({"field": key, "stored": va, "presented": vb, "change": change})
    return out


def _parse_document(document: Any) -> tuple[dict | None, str | None]:
    if isinstance(document, (bytes, bytearray)):
        document = document.decode("utf-8")
    if isinstance(document, str):
        try:
            document = json.loads(document)
        except json.JSONDecodeError as e:
            return None, f"presented document is not valid JSON ({e.msg} at line {e.lineno} column {e.colno})"
    if not isinstance(document, dict):
        return None, f"presented document must be a JSON object, got {type(document).__name__}"
    return document, None


def _verify(log: QueryLog, ref: str, document: Any, flat: bool = True) -> dict:
    rows = log.run(Q.CERTIFICATE_PROVENANCE, ref=ref)
    if not rows:
        out = _not_found(ref, log, ref=ref, verdict="INVALID",
                         reasons=[f"no Certificate has cert_id, content_hash or verify_slug {ref!r}"])
        return out
    p = rows[0]
    reasons: list[str] = []
    verdict = "INVALID"

    stored_doc, stored_err = _parse_document(p["document"])
    stored_sha = document_hash(stored_doc) if stored_doc is not None else None
    stored_ok = stored_sha is not None and stored_sha == p["content_hash"]

    presented_sha = presented_ok = None
    differing: list[dict] = []
    presented_err = None
    if document is not None:
        presented, presented_err = _parse_document(document)
        if presented is not None:
            presented_sha = document_hash(presented)
            presented_ok = presented_sha == p["content_hash"]
            if not presented_ok and stored_doc is not None:
                differing = _diff_documents(stored_doc, presented)
        else:
            presented_ok = False

    if not stored_ok:
        verdict = "INVALID"
        reasons.append(stored_err or f"the stored document hashes to {stored_sha}, not the recorded content_hash "
                                     f"{p['content_hash']}: the certificate record has been altered")
    if document is not None and not presented_ok:
        verdict = "INVALID"
        if presented_err:
            reasons.append(presented_err)
        else:
            fields = ", ".join(d["field"] for d in differing) or "formatting only"
            reasons.append(f"presented document hashes to {presented_sha}, not the issued content_hash "
                           f"{p['content_hash']}; fields that differ from the issued document: {fields}")
    if stored_ok and (document is None or presented_ok):
        verdict = p["verdict"]
        reasons.append("presented document matches the issued content_hash" if document is not None
                       else "stored document matches its content_hash")
    if p["verdict"] == "STALE":
        reasons.append(f"certified standing {p['certified_standing']} (SGPA {p['printed_sgpa']}, CGPA "
                       f"{p['printed_cgpa']}) has been superseded by {p['current_standing']} "
                       f"(SGPA {p['current_sgpa']}, CGPA {p['current_cgpa']})")
        for g in p["changed_grades"]:
            reasons.append(f"{g['course']}: printed {g['printed']}, now {g['current']}")
        if p["current_certificates"]:
            reasons.append(f"replacement issued for the current standing: {', '.join(p['current_certificates'])}")
        else:
            reasons.append("no certificate has been issued for the current standing yet")
    else:
        reasons.append(f"certified standing {p['certified_standing']} is current (nothing supersedes it)")
        n = p["corrections_without_grade_change"]
        if n:
            reasons.append(f"{n} upstream score correction(s) did not change any printed grade")

    out = {
        "found": True,
        "ref": ref,
        "cert_id": p["cert_id"],
        "student_id": p["student_id"],
        "kind": p["kind"],
        "issued_at": p["issued_at"],
        "verdict": verdict,
        "graph_verdict": p["verdict"],
        "reasons": reasons,
        "hash_check": {
            "content_hash": p["content_hash"],
            "verify_slug": p["verify_slug"],
            "canonical_form": "json.dumps(doc, sort_keys=True, separators=(',', ':'), ensure_ascii=False), sha256 hex",
            "stored_document_sha256": stored_sha,
            "stored_document_matches": stored_ok,
            "document_presented": document is not None,
            "presented_document_sha256": presented_sha,
            "presented_document_matches": presented_ok,
            "differing_fields": differing,
        },
        "provenance": {k: p[k] for k in (
            "certified_standing", "printed_sgpa", "printed_cgpa", "current_standing", "current_sgpa",
            "current_cgpa", "changed_grades", "correction_paths", "corrections_without_grade_change",
            "current_certificates")},
        "stored_document": stored_doc,
    }
    if flat:
        row = log.run(Q.FLAT_CERTIFICATE_ROW, ref=ref)
        out["flat_lookup"] = {**row[0], "note": "what a registry-table lookup sees: its own status and hash, "
                                                "no upstream traversal"} if row else None
    out["queries"] = log.entries
    return out


def verify_certificate(conn: relate.Connection, ref: str, document: dict | str | None = None) -> dict:
    """Verdict VALID / STALE / INVALID for a certificate (by cert_id, content_hash or verify_slug)."""
    log = QueryLog(conn)
    return _verify(log, _clean(ref), document, flat=True)


# ---------------------------------------------------------------------------
# 5. escrow and staff audit
# ---------------------------------------------------------------------------
def audit_escrow_and_staff(conn: relate.Connection, threshold_s: float = 15) -> dict:
    log = QueryLog(conn)
    summary = log.run(Q.ESCROW_SUMMARY)
    breakdown = log.run(Q.ESCROW_BREAKDOWN)
    by_root = log.run(Q.ESCROW_BY_ROOT_CAUSE)
    pairs = log.run(Q.STAFF_PAIRS, threshold_s=threshold_s)
    liability = log.run(Q.LIABILITY, dispute_id=None)
    stored = {r["dispute_id"]: r for r in log.run(Q.STORED_PAYOUTS)}

    per_dispute = []
    for row in liability:
        checks = _payout_checks(row, stored.get(row["dispute_id"]))
        per_dispute.append({"dispute_id": row["dispute_id"], "match": all(c["match"] for c in checks),
                            "recomputed_total": row["total"],
                            "stored_total": (stored.get(row["dispute_id"]) or {}).get("total"),
                            "mismatched_fields": [c["field"] for c in checks if not c["match"]]})
    missing = sorted(set(stored) - {r["dispute_id"] for r in liability})
    pool = summary[0] if summary else None
    drawn_stored = sum(r["total"] or 0 for r in stored.values() if r["drawn_from"])
    recompute = {
        "disputes": len(stored),
        "recomputed": len(liability),
        "matches": sum(1 for d in per_dispute if d["match"]),
        "mismatches": [d for d in per_dispute if not d["match"]],
        "not_recomputed": missing,
        "recomputed_total": sum(r["total"] for r in liability),
        "stored_total": sum(r["total"] or 0 for r in stored.values()),
        "pool_drawn": pool["drawn"] if pool else None,
        "pool_drawn_matches_payouts": pool is not None and pool["drawn"] == drawn_stored,
    }
    recompute["all_match"] = (not recompute["mismatches"] and not missing
                              and recompute["recomputed_total"] == recompute["stored_total"]
                              and recompute["pool_drawn_matches_payouts"])

    flagged = [p for p in pairs if p["batches_under_threshold"] > 0]
    findings = []
    if pool:
        findings.append(f"{pool['pool_id']}: {pool['drawn']:,} of {pool['allocated']:,} {pool['currency']} drawn "
                        f"by {pool['payouts']} payouts ({pool['utilisation_pct']}%), {pool['remaining']:,} remaining; "
                        f"{len(stored)} disputes decided")
    for p in flagged:
        findings.append(f"{p['clerk']} ({p['clerk_id']}) -> {p['verifier']} ({p['verifier_id']}): "
                        f"{p['batches_under_threshold']}/{p['batches']} batches reviewed in under {threshold_s} s "
                        f"(avg {p['avg_batch_review_s']} s); {p['institute_fault_disputes']} of "
                        f"{p['cycle_institute_disputes']} institute-fault disputes ({p['share_pct']}%)")
    if by_root:
        top = by_root[0]
        findings.append(f"largest escrow draw: {top['batch_id']} ({top['clerk']} / {top['verifier']}), "
                        f"{top['disputes']} paid disputes, {top['total']:,}")
    findings.append(f"liability recomputed for {recompute['recomputed']} disputes: "
                    f"{recompute['matches']} match the stored payouts" +
                    ("" if recompute["all_match"] else f", {len(recompute['mismatches'])} do not"))
    return {
        "found": True,
        "threshold_s": threshold_s,
        "findings": findings,
        "escrow_summary": pool,
        "escrow_breakdown": breakdown,
        "escrow_by_root_cause": by_root,
        "staff_pairs": pairs,
        "flagged_pairs": flagged,
        "recompute": recompute,
        "per_dispute": per_dispute,
        "queries": log.entries,
    }
