"""Every finding code: exactly where it fires (planted) or pinned from the build (background),
and the noise never creates a planted pattern anywhere else."""
from __future__ import annotations

from collections import Counter, defaultdict

import pytest

from tracegraph import service

PLANTED = {
    "SKIPPED_REQUIRED_STEP": ["REF-2207", "REF-2213", "REF-2231"],
    "TWO_PERSON_RULE": ["REF-2207", "REF-2213", "REF-2231"],
    "APPROVER_DISBURSED": ["REF-2207", "REF-2213", "REF-2231"],
    "OUT_OF_ORDER": ["HST-4388", "HST-4402", "HST-4410", "HST-4431"],
    "CONFLICTING_DECISIONS": ["HST-4410"],
    "STATUS_CONFLICT": ["HST-4410"],
    "SHARED_DOCUMENT": ["SCH-1047", "SCH-1063", "SCH-1079", "SCH-1102"],
}
# background, pinned from the seed-42 build
PINNED = {"HOLDER_ABSENT_UNCOVERED": 10, "OVERDUE_AT_STEP": 20, "OPEN_CASE": 10, "RETURNED": 15}
SEVERITY = {"SKIPPED_REQUIRED_STEP": "high", "TWO_PERSON_RULE": "high", "APPROVER_DISBURSED": "high",
            "CONFLICTING_DECISIONS": "high", "SHARED_DOCUMENT": "high", "HOLDER_ABSENT_UNCOVERED": "high",
            "OUT_OF_ORDER": "medium", "STATUS_CONFLICT": "medium", "OVERDUE_AT_STEP": "medium",
            "OPEN_CASE": "info", "RETURNED": "info"}
POLICY = {"SKIPPED_REQUIRED_STEP": "POL-FIN-07", "TWO_PERSON_RULE": "POL-FIN-07", "APPROVER_DISBURSED": "POL-FIN-08",
          "OUT_OF_ORDER": "POL-HST-01", "CONFLICTING_DECISIONS": "POL-HST-02", "SHARED_DOCUMENT": "POL-SCH-02",
          "HOLDER_ABSENT_UNCOVERED": "POL-GEN-02", "OVERDUE_AT_STEP": "POL-GEN-01", "STATUS_CONFLICT": None,
          "OPEN_CASE": None, "RETURNED": None}


@pytest.fixture(scope="module")
def by_code(all_findings) -> dict[str, list[dict]]:
    out = defaultdict(list)
    for f in all_findings:
        out[f["code"]].append(f)
    return out


def test_every_code_present(by_code):
    assert set(by_code) == set(SEVERITY)


@pytest.mark.parametrize("code", sorted(PLANTED))
def test_planted_codes_fire_exactly_on_planted_apps(by_code, code):
    assert sorted(f["app_id"] for f in by_code[code]) == PLANTED[code]


@pytest.mark.parametrize("code", sorted(PINNED))
def test_background_counts_pinned(by_code, code):
    assert len(by_code[code]) == PINNED[code]


def test_totals(all_findings):
    assert len(all_findings) == 74
    assert Counter(f["severity"] for f in all_findings) == {"high": 24, "medium": 25, "info": 25}


@pytest.mark.parametrize("code", sorted(SEVERITY))
def test_severity_policy_and_evidence(by_code, code):
    for f in by_code[code]:
        assert f["severity"] == SEVERITY[code]
        assert f["policy_id"] == POLICY[code]
        assert f["evidence_ids"], f
        assert f["detail"].endswith(".") and f["title"]
        assert f["at"] is None or (len(f["at"]) == 20 and f["at"].endswith("Z"))


def test_ordering(all_findings):
    rank = {"high": 0, "medium": 1, "info": 2}
    keys = [(rank[f["severity"]], f["app_id"], f["code"]) for f in all_findings]
    assert keys == sorted(keys)


def test_holder_absent_only_emp017(by_code):
    rows = by_code["HOLDER_ABSENT_UNCOVERED"]
    assert all(f["employee_ids"] == ["EMP-017"] and "ABS-0005" in f["evidence_ids"] for f in rows)
    assert all(f["app_id"].startswith("SCH-") for f in rows)


def test_overdue_holders(by_code):
    holders = Counter(f["employee_ids"][0] for f in by_code["OVERDUE_AT_STEP"])
    assert holders["EMP-017"] == 12
    assert max(n for e, n in holders.items() if e != "EMP-017") <= 4


def test_returned_are_info_with_reason(by_code, conn):
    for f in by_code["RETURNED"][:5]:
        t = service.timeline(conn, f["app_id"])["timeline"]
        ret = [x for x in t if x["kind"] == "RETURN"]
        assert ret and all(x["reason"] for x in ret)
        assert any(x["kind"] == "RESUBMIT" for x in t)


def test_open_case_matches_open_cases(by_code, q):
    expected = q("MATCH (c:Case {status: 'OPEN'})-[:CONCERNS]->(a:Application) RETURN a.id AS id ORDER BY id")
    assert sorted(f["app_id"] for f in by_code["OPEN_CASE"]) == [r["id"] for r in expected]


def test_app_filter_matches_global(conn, all_findings):
    for app in ("HST-4410", "REF-2207", "SCH-1024", "SCH-1002"):
        scoped = service.findings(conn, app)["findings"]
        assert scoped == [f for f in all_findings if f["app_id"] == app]
    assert service.findings(conn, "SCH-1002")["findings"] == []


def test_finding_patterns(q, by_code):
    rows = {r["code"]: r for r in q("finding_patterns")}
    assert set(rows) == set(by_code)
    for code, r in rows.items():
        assert r["findings"] == len(by_code[code])
        assert r["app_ids"] == sorted({f["app_id"] for f in by_code[code]})
    top = {c: (r["top_employee_id"], r["top_employee_findings"]) for c, r in rows.items()}
    assert top["OUT_OF_ORDER"] == ("EMP-031", 4)
    assert top["TWO_PERSON_RULE"] == ("EMP-023", 3) and top["APPROVER_DISBURSED"] == ("EMP-023", 3)
    assert top["SKIPPED_REQUIRED_STEP"] == ("EMP-023", 3)
    assert top["SHARED_DOCUMENT"] == ("EMP-009", 4)
    assert top["HOLDER_ABSENT_UNCOVERED"] == ("EMP-017", 10)
    assert top["OVERDUE_AT_STEP"] == ("EMP-017", 12)
    assert top["CONFLICTING_DECISIONS"][0] in ("EMP-031", "EMP-033")


def test_no_finding_on_clean_completed_scholarships(q, all_findings):
    flagged = {f["app_id"] for f in all_findings}
    done = [r["id"] for r in q("MATCH (a:Application {type: 'SCHOLARSHIP', status: 'COMPLETED'}) RETURN a.id AS id")]
    assert len([a for a in done if a not in flagged]) >= 30
