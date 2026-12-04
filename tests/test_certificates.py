"""Certificate verdicts: VALID / STALE / INVALID, including forged documents."""
from __future__ import annotations

import copy
import json

import pytest

from errata import service as S


@pytest.fixture(scope="module")
def stale(conn):
    return S.verify_certificate(conn, "CERT-2026-0142")


def test_lookup_by_cert_id_hash_or_slug_agree(conn, stale):
    h = stale["hash_check"]
    for ref in (h["content_hash"], h["verify_slug"], f"  {h['verify_slug']}  "):
        r = S.verify_certificate(conn, ref)
        assert (r["cert_id"], r["verdict"]) == ("CERT-2026-0142", "STALE")


def test_stale_certificate_explains_itself(stale):
    p = stale["provenance"]
    assert stale["verdict"] == stale["graph_verdict"] == "STALE"
    assert p["certified_standing"] == "SS-STU-0142-S4-v1"
    assert p["current_standing"] == "SS-STU-0142-S4-v3"
    assert p["changed_grades"] == [{"course": "CS204", "printed": "B", "current": "A"}]
    assert p["correction_paths"] == [["CERT-2026-0142", "SS-STU-0142-S4-v1", "CG-STU-0142-CS204-v1",
                                      "SR-STU-0142-CS204-v1 (58)", "SR-STU-0142-CS204-v2 (64)",
                                      "SR-STU-0142-CS204-v3 (76)"]]
    assert p["current_certificates"] == ["CERT-2026-0142-B"]


def test_genuine_document_keeps_graph_verdict(conn, stale):
    doc = stale["stored_document"]
    shuffled = dict(reversed(list(doc.items())))  # key order and whitespace do not matter
    for presented in (doc, shuffled, json.dumps(shuffled, indent=4)):
        r = S.verify_certificate(conn, "CERT-2026-0142", presented)
        assert r["hash_check"]["presented_document_matches"] is True
        assert r["verdict"] == "STALE"
    b = S.verify_certificate(conn, "CERT-2026-0142-B")
    r = S.verify_certificate(conn, "CERT-2026-0142-B", json.dumps(b["stored_document"]))
    assert r["verdict"] == "VALID"


def test_forged_cgpa_is_invalid_and_named(conn):
    b = S.verify_certificate(conn, "CERT-2026-0142-B")
    forged = copy.deepcopy(b["stored_document"])
    forged["cgpa"] = "9.81"
    r = S.verify_certificate(conn, "CERT-2026-0142-B", forged)
    assert r["verdict"] == "INVALID"
    assert r["graph_verdict"] == "VALID"  # the record is fine; the paper is not
    assert r["hash_check"]["presented_document_matches"] is False
    assert r["hash_check"]["differing_fields"] == [
        {"field": "cgpa", "stored": "7.81", "presented": "9.81", "change": "modified"}]
    assert any("cgpa" in x for x in r["reasons"])


def test_forged_grade_added_and_removed_fields(conn, stale):
    forged = copy.deepcopy(stale["stored_document"])
    forged["grades"]["CS204"] = "A"
    forged["honours"] = True
    del forged["semester"]
    r = S.verify_certificate(conn, "CERT-2026-0142", forged)
    assert r["verdict"] == "INVALID"
    diffs = {d["field"]: d["change"] for d in r["hash_check"]["differing_fields"]}
    assert diffs == {"grades.CS204": "modified", "honours": "added", "semester": "removed"}


def test_type_change_is_caught(conn, stale):
    forged = copy.deepcopy(stale["stored_document"])
    forged["semester"] = "4"
    r = S.verify_certificate(conn, "CERT-2026-0142", forged)
    assert r["verdict"] == "INVALID"
    assert [d["field"] for d in r["hash_check"]["differing_fields"]] == ["semester"]


@pytest.mark.parametrize("document", ["{not json", "[1, 2]", 42])
def test_unreadable_document_is_invalid(conn, document):
    r = S.verify_certificate(conn, "CERT-2026-0142", document)
    assert r["verdict"] == "INVALID"
    assert r["hash_check"]["presented_document_matches"] is False


def test_unknown_certificate_is_invalid(conn):
    for ref in ("CERT-2026-9999", "0" * 64, "deadbeef0000"):
        r = S.verify_certificate(conn, ref)
        assert r["found"] is False
        assert r["verdict"] == "INVALID"
        assert r["message"] == f"{ref} not found in cycle graph"


def test_every_stored_document_hashes_to_its_content_hash(conn, q):
    certs = q("MATCH (c:Certificate) RETURN c.cert_id AS id, c.document AS doc, c.content_hash AS h, "
              "c.verify_slug AS slug ORDER BY id")
    assert len(certs) == 171
    for c in certs:
        assert S.document_hash(json.loads(c["doc"])) == c["h"], c["id"]
        assert c["slug"] == c["h"][:12]
    verdicts = {c["id"]: S.verify_certificate(conn, c["id"])["verdict"] for c in certs}
    assert "INVALID" not in verdicts.values()
    assert {k for k, v in verdicts.items() if v == "STALE"} >= {
        "CERT-2026-0142", "CERT-2026-0005", "CERT-2026-0037", "CERT-2026-0077"}
