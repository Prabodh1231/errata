"""errata: terminal reports over a sealed exam-cycle graph (read-only).

    errata explain STU-0142
    errata blast-radius BATCH-CS204-B3
    errata verify-cert CERT-2026-0142 [--document cert.json]
    errata trace DSP-0142-CS204-1
    errata audit [--threshold 15]
    errata query <named_query> [--param k=v ...]
    errata queries

Every command takes --store (default: data/exam_cycle_2026.rl, or $ERRATA_STORE)
and --json (print the raw service result instead of the report).

Exit codes: 0 ok, 1 id not found, 2 usage or store error;
verify-cert: 0 VALID, 3 STALE, 4 INVALID.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable

from . import service
from .store import DEFAULT_STORE, open_store

EXIT_OK, EXIT_NOT_FOUND, EXIT_USAGE = 0, 1, 2
VERDICT_EXIT = {"VALID": 0, "STALE": 3, "INVALID": 4}


# ---------------------------------------------------------------------------
# formatting helpers (plain text, no dependencies)
# ---------------------------------------------------------------------------
def inr(n: Any) -> str:
    return "-" if n is None else f"INR {n:,}"


def gpa(v: Any) -> str:
    return "-" if v is None else f"{v:.2f}"


def cell(v: Any, width: int = 48) -> str:
    if v is None:
        s = "-"
    elif isinstance(v, bool):
        s = "yes" if v else "no"
    elif isinstance(v, list):
        s = ", ".join(cell(x, 10_000) for x in v) if v else "-"
    elif isinstance(v, dict):
        s = " ".join(f"{k}={cell(x, 10_000)}" for k, x in v.items())
    else:
        s = str(v)
    s = s.replace("\n", " ")
    return s if len(s) <= width else s[: width - 3] + "..."


def table(rows: list[dict], cols: list[tuple[str, str]] | None = None, width: int = 48, indent: str = "  ") -> str:
    if not rows:
        return indent + "(none)"
    cols = cols or [(k, k) for k in rows[0]]
    body = [[cell(r.get(k), width) for k, _ in cols] for r in rows]
    widths = [max(len(h), *(len(b[i]) for b in body)) for i, (_, h) in enumerate(cols)]
    numeric = [all(isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool)
                   for r in rows if r.get(k) is not None) for k, _ in cols]

    def line(values: list[str]) -> str:
        return indent + "  ".join(v.rjust(w) if num else v.ljust(w)
                                  for v, w, num in zip(values, widths, numeric)).rstrip()

    out = [line([h for _, h in cols]), indent + "  ".join("-" * w for w in widths)]
    out += [line(b) for b in body]
    return "\n".join(out)


def records_view(rows: list[dict], indent: str = "  ") -> str:
    """One block per row, for wide results."""
    if not rows:
        return indent + "(no rows)"
    keyw = max(len(k) for r in rows for k in r)
    blocks = []
    for i, r in enumerate(rows, 1):
        lines = [f"{indent}[{i}]"]
        for k, v in r.items():
            text = json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else cell(v, 10_000)
            lines.append(f"{indent}  {k.ljust(keyw)}  {text}")
        blocks.append("\n".join(lines))
    return "\n".join(blocks)


def heading(text: str) -> str:
    return f"\n{text.upper()}"


def queries_footer(result: dict) -> str:
    qs = result.get("queries") or []
    total = sum(q["ms"] for q in qs)
    parts = [f"{q['name']} {q['ms']:.1f} ms" for q in qs]
    return f"\nqueries ({len(qs)}, {total:.1f} ms): " + ", ".join(parts)


def _course_in(title: str) -> str:
    m = re.search(r"\b[A-Z]{2}\d{3}\b", title or "")
    return m.group(0) if m else title


def short_date(s: str | None) -> str:
    return (s or "-")[:10]


# ---------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------
def report_explain(r: dict) -> str:
    p, s = r["profile"], r["summary"]
    out = [f"{p['student_id']}  {p['name']}",
           f"  {p['program']}, admission batch {p['admission_batch']}, category {p['category']}"]
    out.append(heading("summary"))
    for c in s["corrected_courses"]:
        out.append(f"  {c['course']}: {c['marks_path']} ({c['corrections']} correction(s))")
    if not s["corrected_courses"]:
        out.append("  no score has been corrected")
    cur = s["current_standing"]
    if cur:
        out.append(f"  current standing {cur['standing_id']}: SGPA {gpa(cur['sgpa'])}, CGPA {gpa(cur['cgpa'])}")
    out.append(f"  flipped entitlements: {', '.join(s['flipped_entitlements']) or 'none'}")
    out.append(f"  disputes: {s['disputes']}, paid from escrow: {inr(s['escrow_paid'])}")
    out.append("  certificates: " + (", ".join(f"{k} {v}" for k, v in s["certificates"].items()) or "none"))

    out.append(heading("score records (append-only versions)"))
    rows = [dict(x, verified=f"{x['verified_by']} ({x['review_seconds']} s)" if x["verified_by"] else None)
            for x in r["records"]]
    out.append(table(rows, [("course", "course"), ("version", "v"), ("record_id", "record_id"), ("marks", "marks"),
                            ("status", "status"), ("grade", "grade"), ("batch_id", "batch"),
                            ("entered_by", "entered"), ("evaluated_by", "evaluated"), ("verified", "verified"),
                            ("posted_by", "posted")], width=28))
    out.append(heading("correction chains (SUPERSEDES)"))
    if not r["chains"]:
        out.append("  (none)")
    for ch in r["chains"]:
        out.append(f"  {ch['course']}: {ch['marks_path']}")
        out.append(f"    {ch['path']}")
        newest_first = ch["chain"]
        for (newer, older), why in zip(zip(newest_first, newest_first[1:]), ch["reasons"]):
            out.append(f"    v{newer['version']} replaced v{older['version']}: {why}")
    out.append(heading("semester standings"))
    standings = [dict(x, sgpa=gpa(x["sgpa"]), cgpa=gpa(x["cgpa"])) for x in r["standings"]]
    out.append(table(standings, [("standing_id", "standing_id"), ("version", "v"), ("sgpa", "sgpa"),
                                      ("cgpa", "cgpa"), ("merit_rank", "rank"), ("supersedes", "supersedes"),
                                      ("current", "current"), ("certificates", "certificates")]))
    out.append(heading("entitlements"))
    rows = [dict(e, flag="FLIPPED" if e["flipped"] else "") for e in r["entitlements"]]
    out.append(table(rows, [("key", "key"), ("type", "type"), ("version", "v"), ("status", "status"),
                            ("previous_status", "previous"), ("current", "current"),
                            ("decided_at", "decided_at"), ("flag", "")]))
    out.append(heading("disputes"))
    if not r["disputes"]:
        out.append("  (none)")
    for d in r["disputes"]:
        out.append(f"  {d['dispute_id']}  {d['course']}  filed {short_date(d['filed_at'])} by {d['filed_by']}, "
                   f"fee {inr(d['fee_paid'])}")
        out.append(f"    fault {d['fault_party']}: {d['evidence']}")
        out.append(f"    attributed to: {', '.join(d['attributed_to']) or '-'}")
        out.append(f"    {d['challenged']} ({d['marks_before']}) -> {d['resolved_by']} ({d['marks_after']})")
        out.append(f"    harms {d['harms']}; rules {', '.join(d['rules']) or '-'}")
        out.append(f"    payout {inr(d['payout'])} (refund {inr(d['refund'])} + compensation {inr(d['compensation'])})")
    out.append(heading("certificates"))
    if not r["certificates"]:
        out.append("  (none)")
    for c in r["certificates"]:
        out.append(f"  {c['cert_id']}  {c['verdict']}  issued {short_date(c['issued_at'])} for {c['purpose']}")
        for why in c["reasons"]:
            out.append(f"    - {why}")
    return "\n".join(out)


def report_trace(r: dict) -> str:
    t, liab = r["dispute_trace"], r["liability"]
    out = [f"{t['dispute_id']}  {t['course']}  {t['student_id']} {t['student_name']}",
           f"  origin {t['origin']} (filed by {t['filed_by']}) {t['filed_at']}, resolved {t['resolved_at']}, "
           f"fee paid {inr(t['fee_paid'])}"]
    if t["rollup_of_batch"]:
        out.append(f"  batch roll-up of {t['rollup_of_batch']}")
    out.append(f"  {r['summary']}")
    out.append(heading("fault attribution"))
    out.append(f"  fault party: {t['fault_party']}")
    out.append(f"  evidence: {t['evidence']}")
    out.append(table(t["attributed_to"], [("party", "party"), ("id", "id"), ("basis", "basis")]))
    out.append(heading("score versions"))
    for label, rec, staff in (("challenged", t["challenged"], t["challenged_staff"]),
                              ("resolved by", t["resolved_by"], t["resolved_staff"])):
        out.append(f"  {label:<11} {rec['record_id']} v{rec['version']} marks {rec['marks']} in {rec['batch_id']}")
        out.append(f"              {rec['reason']}")
        out.append(f"              staff: {', '.join(staff)}")
    out.append(heading("policy rules applied"))
    out.append(table(t["rules"], [("rule_id", "rule_id"), ("ref", "ref"), ("refund_fee", "refund_fee"),
                                  ("compensation", "compensation"), ("title", "title")], width=70))
    out.append(heading("redress"))
    p = r["stored_payout"]
    if p:
        out.append(f"  stored payout {p['payout_id']}: refund {inr(p['refund'])} + compensation "
                   f"{inr(p['compensation'])} = {inr(p['total'])}; harms {p['harms']}; "
                   f"drawn from {p['drawn_from'] or '- (nothing drawn)'}")
    if liab:
        out.append(f"  recomputed:            refund {inr(liab['refund'])} + compensation "
                   f"{inr(liab['compensation'])} = {inr(liab['total'])}; harms "
                   f"{','.join(liab['harms']) or 'NONE'}; rules {', '.join(liab['rule_ids'])}")
    out.append(table(r["checks"], [("field", "check"), ("recomputed", "recomputed"), ("stored", "stored"),
                                   ("match", "match")]))
    out.append(f"  recomputed matches stored: {'YES' if r['recomputed_matches_stored'] else 'NO'}")
    out.append(heading("paths"))
    out += [f"  {x}" for x in r["paths"]]
    return "\n".join(out)


def report_blast(r: dict) -> str:
    rc, s = r["root_cause"], r["summary"] or {}
    out = [f"{rc['batch_id']}  {rc['course_code']}  {rc['kind']} batch uploaded {rc['uploaded_at']}"]
    out.append(heading("root cause"))
    out.append(f"  source: {rc['source_doc']} (sha256 {rc['source_doc_hash'][:16]}...)")
    out.append(f"  moderation applied: {cell(rc['moderation_applied'])}")
    out.append(f"  entered by {cell(rc['entered_by'])}; verified by {cell(rc['verified_by'])} "
               f"in {rc['total_review_seconds']} s total for {rc['records']} records")
    out.append(f"  evaluated by {cell(rc['evaluated_by'])}; posted by {cell(rc['posted_by'])}")
    out.append(f"  corrected by: {cell(rc['corrected_by_batches'])}")
    out.append(heading("blast radius"))
    out.append(f"  {s.get('records')} records, {s.get('scores_corrected')} scores corrected, "
               f"{s.get('grade_changes')} grade changes")
    out.append(f"  {s.get('scholarship_students')} scholarship flips, {s.get('admission_students')} admission flips, "
               f"{s.get('prereq_blocked_students')} students prereq-blocked ({s.get('prereq_clearances_flipped')} "
               f"clearances)")
    out.append(f"  {s.get('stale_certificates')} stale certificates: {', '.join(r['stale_certificates']) or '-'}")
    out.append(f"  escrow: {inr(s.get('escrow_total'))}")
    out.append(heading("per student"))
    rows = []
    for x in r["students"]:
        flips = [f"{f['type']} {f['before']}->{f['after']}" for f in x["standing_flips"]]
        flips += [f"{_course_in(f['title'])} {f['before']}->{f['after']}" for f in x["prereq_flips"]]
        rows.append({**x, "marks": f"{x['marks_before']}->{x['marks_after']}",
                     "grade": f"{x['grade_before']}->{x['grade_after']}",
                     "sgpa": f"{gpa(x['sgpa_before'])}->{gpa(x['sgpa_after'])}" if x["sgpa_before"] is not None else "-",
                     "flips": flips, "certs": x["stale_certificates"]})
    out.append(table(rows, [("student_id", "student"), ("name", "name"), ("marks", "marks"), ("grade", "grade"),
                            ("sgpa", "sgpa"), ("flips", "entitlement flips"), ("certs", "stale certs"),
                            ("escrow_total", "escrow")], width=64))
    return "\n".join(out)


def report_verify(r: dict) -> str:
    if not r.get("found"):
        return f"{r['verdict']}: {r['message']}"
    h, pv = r["hash_check"], r["provenance"]
    out = [f"{r['cert_id']}  {r['verdict']}",
           f"  {r['kind']} for {r['student_id']}, issued {r['issued_at']}"]
    out.append(heading("why"))
    out += [f"  - {x}" for x in r["reasons"]]
    out.append(heading("hash check"))
    out.append(f"  content_hash        {h['content_hash']}  (slug {h['verify_slug']})")
    out.append(f"  stored document     {h['stored_document_sha256']}  "
               f"{'matches' if h['stored_document_matches'] else 'DOES NOT MATCH'}")
    if h["document_presented"]:
        out.append(f"  presented document  {h['presented_document_sha256'] or '-'}  "
                   f"{'matches' if h['presented_document_matches'] else 'DOES NOT MATCH'}")
        if h["differing_fields"]:
            out.append(table(h["differing_fields"], [("field", "field"), ("stored", "issued"),
                                                     ("presented", "presented"), ("change", "change")]))
    out.append(heading("provenance"))
    out.append(f"  certified standing {pv['certified_standing']}: SGPA {gpa(pv['printed_sgpa'])}, CGPA {gpa(pv['printed_cgpa'])}")
    if pv["current_standing"]:
        out.append(f"  current standing   {pv['current_standing']}: SGPA {gpa(pv['current_sgpa'])}, CGPA {gpa(pv['current_cgpa'])}")
    for g in pv["changed_grades"]:
        out.append(f"  {g['course']}: printed {g['printed']}, now {g['current']}")
    for path in pv["correction_paths"]:
        out.append("  " + " <- ".join(path))
    if pv["current_certificates"]:
        out.append(f"  current certificate(s): {', '.join(pv['current_certificates'])}")
    if r.get("flat_lookup"):
        f = r["flat_lookup"]
        out.append(heading("flat registry lookup (no traversal)"))
        out.append(f"  {f['cert_id']}: status {f['status']}, hash {f['content_hash'][:16]}... "
                   f"-> a table lookup would call this certificate fine")
    return "\n".join(out)


def report_audit(r: dict) -> str:
    out = ["ESCROW AND STAFF AUDIT"]
    out += [f"  - {x}" for x in r["findings"]]
    e = r["escrow_summary"]
    if e:
        out.append(heading("escrow pool"))
        out.append(f"  {e['pool_id']} ({e['fiscal_year']}): allocated {inr(e['allocated'])}, drawn {inr(e['drawn'])} "
                   f"({e['utilisation_pct']}%), remaining {inr(e['remaining'])}")
        out.append(f"  {e['payouts']} payouts: refunds {inr(e['refunds'])}, compensation {inr(e['compensation'])}")
    out.append(heading("decisions by fault party and origin"))
    out.append(table(r["escrow_breakdown"]))
    out.append(heading("escrow by originating batch"))
    out.append(table(r["escrow_by_root_cause"]))
    out.append(heading(f"clerk -> verifier pairs (threshold {r['threshold_s']} s per batch)"))
    out.append(table(r["staff_pairs"], [("clerk", "clerk"), ("clerk_id", "id"), ("verifier", "verifier"),
                                        ("verifier_id", "id"), ("batches", "batches"), ("records", "records"),
                                        ("avg_batch_review_s", "avg s"), ("fastest_batch_s", "min s"),
                                        ("batches_under_threshold", "fast"),
                                        ("institute_fault_disputes", "faults"), ("share_pct", "share %")]))
    rc = r["recompute"]
    out.append(heading("liability recompute"))
    out.append(f"  {rc['recomputed']} of {rc['disputes']} disputes recomputed, {rc['matches']} match stored payouts; "
               f"recomputed total {inr(rc['recomputed_total'])} vs stored {inr(rc['stored_total'])}; "
               f"pool drawn {inr(rc['pool_drawn'])} {'matches' if rc['pool_drawn_matches_payouts'] else 'DOES NOT match'}")
    if rc["mismatches"]:
        out.append(table(rc["mismatches"]))
    out.append(f"  all match: {'YES' if rc['all_match'] else 'NO'}")
    return "\n".join(out)


def report_query(r: dict) -> str:
    out = [f"{r['query']}: {r['title']}", f"  params: {json.dumps(r['params'])}", f"  {len(r['rows'])} row(s)", ""]
    rows = r["rows"]
    nested = any(isinstance(v, (list, dict)) for row in rows for v in row.values())
    if rows and len(r["columns"]) <= 8 and not nested:
        out.append(table(rows))
    else:
        out.append(records_view(rows))
    return "\n".join(out)


def report_queries(items: list[dict]) -> str:
    rows = [{"name": q["name"], "params": ", ".join(f"{k}={v}" for k, v in q["params"].items()) or "-",
             "title": q["title"]} for q in items]
    return table(rows, [("name", "name"), ("params", "params (defaults)"), ("title", "title")], width=80, indent="")


# ---------------------------------------------------------------------------
# argument parsing
# ---------------------------------------------------------------------------
def parse_param(text: str) -> tuple[str, Any]:
    if "=" not in text:
        raise argparse.ArgumentTypeError(f"--param expects k=v, got {text!r}")
    k, v = text.split("=", 1)
    try:
        value = json.loads(v)  # 15 -> int, null -> None, true -> bool, "x" -> str
    except json.JSONDecodeError:
        value = v
    if isinstance(value, str) and value.lower() == "none":
        value = None
    return k.strip(), value


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--store", default=argparse.SUPPRESS,
                        help=f"sealed cycle store, opened read-only (default: $ERRATA_STORE or {DEFAULT_STORE})")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="print the raw JSON result instead of the report")
    ap = argparse.ArgumentParser(prog="errata", parents=[common], description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True, metavar="command")

    p = sub.add_parser("explain", parents=[common], help="explain one student's result end to end")
    p.add_argument("student_id", help="e.g. STU-0142")
    p = sub.add_parser("blast-radius", parents=[common], help="everything a faulty entry batch touched")
    p.add_argument("batch_id", help="e.g. BATCH-CS204-B3")
    p = sub.add_parser("verify-cert", parents=[common], help="VALID / STALE / INVALID for a certificate")
    p.add_argument("ref", help="cert_id, content_hash or verify_slug, e.g. CERT-2026-0142")
    p.add_argument("--document", type=Path, help="JSON file of the presented certificate document to hash-check")
    p = sub.add_parser("trace", parents=[common], help="fault attribution and redress for one dispute")
    p.add_argument("dispute_id", help="e.g. DSP-0142-CS204-1")
    p = sub.add_parser("audit", parents=[common], help="escrow utilisation, staff pairs, liability recompute")
    p.add_argument("--threshold", type=float, default=15, help="seconds per batch review counted as too fast (15)")
    p = sub.add_parser("query", parents=[common], help="run one named query")
    p.add_argument("name", help="named query (see `errata queries`)")
    p.add_argument("--param", action="append", type=parse_param, default=[], metavar="K=V",
                   help="query parameter; value parsed as JSON when possible (repeatable)")
    sub.add_parser("queries", parents=[common], help="list the named queries")
    return ap


def _store_path(args: argparse.Namespace) -> Path:
    return Path(getattr(args, "store", None) or os.environ.get("ERRATA_STORE") or DEFAULT_STORE)


def _emit(result: Any, as_json: bool, render: Callable[[Any], str], footer: bool = True) -> None:
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    text = render(result)
    if footer and isinstance(result, dict) and result.get("queries"):
        text += "\n" + queries_footer(result)
    print(text)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass
    args = build_parser().parse_args(argv)
    as_json = bool(getattr(args, "json", False))

    if args.command == "queries":
        _emit(service.list_queries(), as_json, report_queries, footer=False)
        return EXIT_OK

    document = None
    if args.command == "verify-cert" and args.document is not None:
        try:
            document = args.document.read_text(encoding="utf-8-sig")
        except OSError as e:
            print(f"errata: cannot read --document: {e}", file=sys.stderr)
            return EXIT_USAGE

    try:
        conn = open_store(_store_path(args))
    except FileNotFoundError as e:
        print(f"errata: {e}", file=sys.stderr)
        return EXIT_USAGE
    try:
        if args.command == "query":
            try:
                result = service.run_query(conn, args.name, dict(args.param))
            except (KeyError, ValueError) as e:
                print(f"errata: {e.args[0] if e.args else e}", file=sys.stderr)
                return EXIT_USAGE
            _emit(result, as_json, report_query)
            return EXIT_OK
        if args.command == "explain":
            result, render = service.explain_student_result(conn, args.student_id), report_explain
        elif args.command == "blast-radius":
            result, render = service.batch_blast_radius(conn, args.batch_id), report_blast
        elif args.command == "verify-cert":
            result = service.verify_certificate(conn, args.ref, document)
            _emit(result, as_json, report_verify)
            return VERDICT_EXIT[result["verdict"]]
        elif args.command == "trace":
            result, render = service.trace_fault_and_redress(conn, args.dispute_id), report_trace
        elif args.command == "audit":
            result, render = service.audit_escrow_and_staff(conn, args.threshold), report_audit
        else:  # pragma: no cover - argparse rejects unknown commands
            raise AssertionError(args.command)
    finally:
        conn.close()

    if not result.get("found", True):
        if as_json:
            _emit(result, True, render)
        else:
            print(f"errata: {result['message']}", file=sys.stderr)
        return EXIT_NOT_FOUND
    _emit(result, as_json, render)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
