#!/usr/bin/env python3
"""Build the sealed TraceGraph store, data/kvu_2026.rl, from seed 42.

The build is deterministic: the same seed gives the same employees, students,
applications, action trails, documents, decisions and cases, and the same
graph fingerprint.

    python scripts/generate.py              # rebuild data/kvu_2026.rl + web seed + queries.json
    python scripts/generate.py --out X.rl   # build somewhere else
    python scripts/generate.py --out X.rl --no-seed-export   # store only (verify's rebuild check)

Planted stories (docs/design.md §4), with everything else realistic background:
  A. SCH-1024: Rahul's scholarship waits at Department review with Anil Kumar (EMP-017),
     who went on uncovered medical leave the next day.
  B. EMP-017 holds exactly 12 overdue scholarship files.
  C. REF-2207 / REF-2213 / REF-2231: refunds above Rs 50,000 approved and disbursed by
     one person (EMP-023), with no second approval.
  D. DOC-4481: one income certificate uploaded by three students on four applications.
  E. HST-4388 / 4402 / 4410 / 4431: allotment decided before the documents were verified;
     HST-4410 then rejected with no reopening while its status still says APPROVED.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tracegraph import domain as D  # noqa: E402
from tracegraph.domain import AS_OF_DT, iso  # noqa: E402
from tracegraph.store import canonical, export_seed, file_sha256, fingerprint, write_store  # noqa: E402

SEED = 42
DEFAULT_OUT = ROOT / "data" / "kvu_2026.rl"
WEB_DATA = ROOT / "web" / "public" / "data"

MALE = ["Aarav", "Abhishek", "Aditya", "Ajay", "Akash", "Amit", "Arjun", "Ashwin", "Bharath", "Chetan", "Darshan",
        "Gautam", "Girish", "Harsha", "Hemant", "Jayant", "Karthik", "Kiran", "Kunal", "Manoj", "Mithun", "Naresh",
        "Nitin", "Omkar", "Pavan", "Pranav", "Rakesh", "Rohan", "Sachin", "Sandeep", "Santosh", "Shashank",
        "Siddharth", "Srinath", "Tejas", "Tushar", "Varun", "Vijay", "Vishal", "Yash"]
FEMALE = ["Aditi", "Aishwarya", "Akshata", "Anjali", "Bhavana", "Chaitra", "Deepika", "Divya", "Gayathri", "Harini",
          "Ishita", "Jahnavi", "Kavya", "Keerthana", "Lavanya", "Madhuri", "Meghana", "Nandita", "Neha", "Pallavi",
          "Pooja", "Prerana", "Rachana", "Rashmi", "Roshni", "Sahana", "Shreya", "Shruti", "Sindhu", "Smitha",
          "Spoorthi", "Swathi", "Tanvi", "Trisha", "Vaishnavi", "Varsha", "Vidya", "Yamini", "Zoya", "Ritika"]
LAST = ["Acharya", "Agarwal", "Bhandarkar", "Chandran", "Chatterjee", "D'Souza", "Desai", "Dixit", "Ganapathy",
        "Gupta", "Hosmane", "Jain", "Jadhav", "Kamble", "Kapoor", "Karanth", "Khanna", "Kini", "Kumaraswamy",
        "Lobo", "Malhotra", "Mehta", "Mishra", "Mukherjee", "Naidu", "Nayak", "Pandey", "Patel", "Prasad",
        "Raghavan", "Rajan", "Saxena", "Sen", "Sequeira", "Sharma", "Singh", "Sinha", "Sridhar", "Thakur",
        "Tiwari", "Upadhyay", "Venkatesh", "Wagle", "Yadav"]
TALUKS = ["Kaveri", "Hemavathi", "Kabini", "Shimsha", "Arkavathi", "Lakshmanatirtha"]

# Who does each step (weighted pools). Absent people are skipped; if nobody is free the cover steps in.
POOLS: dict[tuple[str, str], list[tuple[str, int]]] = {
    ("WF-SCH", "VERIFY_DOCS"): [("EMP-009", 4), ("EMP-011", 3), ("EMP-012", 2), ("EMP-014", 1), ("EMP-015", 1)],
    ("WF-SCH", "DEPT_REVIEW"): [("EMP-018", 5), ("EMP-013", 4), ("EMP-016", 2)],
    ("WF-SCH", "FINANCE_CHECK"): [("EMP-026", 3), ("EMP-030", 2), ("EMP-023", 1)],
    ("WF-SCH", "FINAL_APPROVAL"): [("EMP-002", 3), ("EMP-001", 1)],
    ("WF-SCH", "DISBURSE"): [("EMP-025", 3), ("EMP-030", 1)],
    ("WF-REF", "VERIFY_DOCS"): [("EMP-027", 2), ("EMP-028", 2), ("EMP-029", 1)],
    ("WF-REF", "FINANCE_APPROVAL"): [("EMP-023", 2), ("EMP-024", 2), ("EMP-026", 1)],
    ("WF-REF", "SECOND_APPROVAL"): [("EMP-001", 1), ("EMP-002", 1)],
    ("WF-REF", "DISBURSE"): [("EMP-025", 3), ("EMP-030", 2)],
    ("WF-HST", "VERIFY_DOCS"): [("EMP-032", 3), ("EMP-034", 2), ("EMP-036", 1)],
    ("WF-HST", "ALLOT_DECISION"): [("EMP-031", 3), ("EMP-035", 2), ("EMP-033", 1)],
    ("WF-TRN", "VERIFY_FEE"): [("EMP-027", 1), ("EMP-028", 1), ("EMP-029", 2)],
    ("WF-TRN", "PREPARE"): [("EMP-021", 1), ("EMP-022", 1)],
    ("WF-TRN", "SIGN"): [("EMP-002", 1)],
    ("WF-TRN", "DISPATCH"): [("EMP-006", 2), ("EMP-004", 1), ("EMP-008", 1)],
    ("WF-BON", "VERIFY"): [("EMP-039", 1), ("EMP-040", 1)],
    ("WF-BON", "ISSUE"): [("EMP-038", 3), ("EMP-037", 1)],
    ("WF-REV", "VERIFY_FEE"): [("EMP-029", 1), ("EMP-028", 1)],
    ("WF-REV", "EVALUATE"): [("EMP-020", 1)],
    ("WF-REV", "PUBLISH"): [("EMP-019", 1)],
}

# Step durations in days: list of (probability, low, high) bands.
DURATIONS: dict[tuple[str, str], list[tuple[float, float, float]]] = {
    ("WF-SCH", "VERIFY_DOCS"): [(1.0, 0.2, 2.2)],
    ("WF-SCH", "DEPT_REVIEW"): [(0.92, 2.0, 5.5), (0.08, 7.6, 9.0)],
    ("WF-SCH", "FINANCE_CHECK"): [(0.88, 1.0, 4.2), (0.12, 5.6, 7.2)],
    ("WF-SCH", "FINAL_APPROVAL"): [(1.0, 0.3, 2.2)],
    ("WF-SCH", "DISBURSE"): [(0.9, 0.5, 2.2), (0.1, 3.6, 5.0)],
    ("WF-REF", "VERIFY_DOCS"): [(1.0, 0.3, 2.2)],
    ("WF-REF", "FINANCE_APPROVAL"): [(0.75, 3.0, 4.4), (0.25, 8.0, 12.0)],  # Finance runs slow on refunds
    ("WF-REF", "SECOND_APPROVAL"): [(1.0, 0.5, 2.2)],
    ("WF-REF", "DISBURSE"): [(1.0, 0.3, 2.2)],
    ("WF-HST", "VERIFY_DOCS"): [(1.0, 0.2, 2.2)],
    ("WF-HST", "ALLOT_DECISION"): [(0.93, 0.8, 4.2), (0.07, 5.6, 6.8)],
    ("WF-TRN", "VERIFY_FEE"): [(1.0, 0.1, 1.3)],
    ("WF-TRN", "PREPARE"): [(0.88, 1.0, 4.2), (0.12, 5.6, 7.0)],
    ("WF-TRN", "SIGN"): [(1.0, 0.1, 1.3)],
    ("WF-TRN", "DISPATCH"): [(0.93, 0.1, 1.3), (0.07, 2.6, 3.4)],
    ("WF-BON", "VERIFY"): [(1.0, 0.1, 1.2)],
    ("WF-BON", "ISSUE"): [(1.0, 0.1, 1.2)],
    ("WF-REV", "VERIFY_FEE"): [(1.0, 0.1, 1.3)],
    ("WF-REV", "EVALUATE"): [(0.9, 3.0, 8.5), (0.1, 10.6, 12.4)],
    ("WF-REV", "PUBLISH"): [(1.0, 0.3, 2.2)],
}

RETURN_REASONS: dict[str, list[tuple[str, str]]] = {
    "WF-SCH": [("Income certificate is unreadable; please upload a clear copy.", "INCOME_CERT"),
               ("Bank proof does not show the account holder's name.", "BANK_PROOF"),
               ("Marksheet of the previous semester is missing.", "MARKSHEET")],
    "WF-REF": [("Original fee receipt is missing.", "FEE_RECEIPT"),
               ("Bank proof is not in the student's name.", "BANK_PROOF")],
    "WF-HST": [("University ID card has expired; upload the renewed card.", "ID_PROOF")],
    "WF-TRN": [("Transcript fee receipt is missing.", "FEE_RECEIPT")],
    "WF-BON": [("University ID scan is unreadable.", "ID_PROOF")],
    "WF-REV": [("Re-evaluation fee receipt is missing.", "FEE_RECEIPT")],
}

SUBMIT_DOCS: dict[str, list[str]] = {
    "WF-SCH": ["INCOME_CERT", "MARKSHEET", "BANK_PROOF"],
    "WF-REF": ["FEE_RECEIPT", "BANK_PROOF"],
    "WF-HST": ["ID_PROOF", "INCOME_CERT"],
    "WF-TRN": ["FEE_RECEIPT"],
    "WF-BON": ["ID_PROOF"],
    "WF-REV": ["FEE_RECEIPT", "MARKSHEET"],
}
PER_APP_DOCS = {"FEE_RECEIPT", "MEDICAL_CERT", "ALLOTMENT_LETTER"}  # a new file every time

DECISION_POLICY = {"WF-SCH": "POL-SCH-04", "WF-REF": "POL-FIN-03", "WF-HST": "POL-HST-02",
                   "WF-TRN": "POL-TRN-01", "WF-REV": "POL-EXM-02", "WF-BON": "POL-ACD-01"}


def T(stamp: str) -> datetime:
    """'07-03 06:10' -> 2026-07-03 06:10 UTC."""
    return datetime.strptime(f"2026-{stamp}", "%Y-%m-%d %H:%M")


def inr(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return "₹" + s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])


# --------------------------------------------------------------------------
# Graph builder
# --------------------------------------------------------------------------
class GraphBuilder:
    def __init__(self) -> None:
        self.nodes: dict[str, list[dict]] = {label: [] for label in D.LABELS}
        self.label_of: dict[str, str] = {}
        self.by_id: dict[str, dict] = {}
        self.rels: list[tuple[str, str, str, dict]] = []

    def node(self, label: str, props: dict) -> str:
        key = props["id"]
        if key in self.label_of:
            raise ValueError(f"duplicate id {key}")
        self.label_of[key] = label
        stored = {k: v for k, v in props.items() if v is not None}
        self.nodes[label].append(stored)
        self.by_id[key] = stored
        return key

    def rel(self, rtype: str, start: str, end: str, **props) -> None:
        if start not in self.label_of or end not in self.label_of:
            raise KeyError(f"{rtype}: {start} -> {end}")
        self.rels.append((rtype, start, end, {k: v for k, v in props.items() if v is not None}))


@dataclass
class Act:
    kind: str
    at: datetime
    actor: str
    step: str | None = None              # step code (AT_STEP), None for off-workflow kinds
    from_status: str | None = None
    to_status: str | None = None
    reason: str | None = None
    note: str | None = None
    amount: int | None = None
    handed_to: str | None = None
    docs: list[str] = field(default_factory=list)      # SUPPORTED_BY doc ids
    new_doc: str | None = None                          # RESUBMIT: kind of the replacement file
    decision: dict | None = None                        # {outcome, basis, policy}
    hand: bool = True                                   # False: no HANDED_TO (file goes back / closes)


@dataclass
class App:
    id: str
    wf: str
    student: str
    submitted: datetime
    amount: int | None = None
    acts: list[Act] = field(default_factory=list)
    status: str = "SUBMITTED"
    closed: datetime | None = None
    docs: list[str] = field(default_factory=list)       # HAS_DOCUMENT, in upload order
    uploads: list[tuple[str, str, datetime]] = field(default_factory=list)  # (student, doc, at)
    pending: str | None = None                          # holder of an open file
    tag: str = "noise"

    @property
    def type(self) -> str:
        return D.WORKFLOWS[self.wf]["app_type"]


def steps_of(wf: str) -> list[dict]:
    out = []
    for seq, (code, name, role, dept, sla, min_amount, req_by) in enumerate(D.WORKFLOWS[wf]["steps"], start=1):
        out.append({"id": f"{wf}-{seq}", "code": code, "name": name, "role": role, "dept": dept, "sla": sla,
                    "min_amount": min_amount, "required_by": req_by, "seq": seq})
    return out


def required(step: dict, amount: int | None) -> bool:
    return step["min_amount"] is None or (amount or 0) > step["min_amount"]


class SimFail(Exception):
    pass


# --------------------------------------------------------------------------
# The organisation
# --------------------------------------------------------------------------
class Org:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.g = GraphBuilder()
        self.emp = {e[0]: {"id": e[0], "name": e[1], "role": e[2], "title": e[3], "dept": e[4], "joined": e[5]}
                    for e in D.EMPLOYEES}
        self.absences: list[dict] = []
        self.abs_by_emp: dict[str, list[dict]] = defaultdict(list)
        self.students: dict[str, dict] = {}
        self.docs: dict[str, dict] = {}
        self.doc_cache: dict[tuple[str, str], str] = {}
        self.doc_seq = 4001
        self.ref_seq: dict[str, int] = defaultdict(int)
        self.apps: dict[str, App] = {}
        self.cases: list[dict] = []
        self.used: set[tuple[str, str]] = set()
        self.income: dict[str, int] = {}
        self.steps = {wf: steps_of(wf) for wf in D.WORKFLOWS}

    # ------------------------------------------------------------ helpers
    def U(self, a: float, b: float) -> float:
        return self.rng.uniform(a, b)

    def band(self, bands: list[tuple[float, float, float]]) -> float:
        r = self.rng.random()
        acc = 0.0
        for p, lo, hi in bands:
            acc += p
            if r <= acc:
                return self.U(lo, hi)
        return self.U(bands[-1][1], bands[-1][2])

    def snap(self, dt: datetime, prev: datetime) -> datetime:
        """Move a staff action into office hours (09:00-18:00 IST = 03:30-12:30 UTC), keep it after `prev`."""
        h = dt.hour + dt.minute / 60
        if h < 3.5:
            dt = dt.replace(hour=3, minute=30) + timedelta(minutes=self.rng.randint(0, 150))
        elif h >= 12.5:
            same_day = dt.replace(hour=9, minute=0) + timedelta(minutes=self.rng.randint(0, 200))
            dt = same_day if same_day > prev + timedelta(hours=2) else \
                (dt + timedelta(days=1)).replace(hour=3, minute=30) + timedelta(minutes=self.rng.randint(0, 150))
        dt = dt.replace(second=0, microsecond=0)
        if dt <= prev + timedelta(minutes=20):
            dt = prev + timedelta(minutes=self.rng.randint(25, 90))
        return dt

    def student_time(self, day: datetime) -> datetime:
        return day.replace(hour=self.rng.randint(1, 16), minute=self.rng.randint(0, 59), second=0, microsecond=0)

    def free(self, emp: str, start: datetime, end: datetime) -> bool:
        return all(not (ab["start"] < end and ab["end"] > start) for ab in self.abs_by_emp.get(emp, []))

    def pick(self, wf: str, code: str, start: datetime, end: datetime, exclude=()) -> str | None:
        pool = [(e, w) for e, w in POOLS[(wf, code)] if e not in exclude]
        ok = [(e, w) for e, w in pool if self.free(e, start, end)]
        if not ok:  # the cover of an absent pool member steps in
            covers = []
            for e, _ in pool:
                for ab in self.abs_by_emp.get(e, []):
                    if ab["start"] < end and ab["end"] > start and ab["cover"] and ab["cover"] not in exclude:
                        covers.append((ab["cover"], 1))
            ok = [(e, w) for e, w in covers if self.free(e, start, end)]
        if not ok:
            return None
        total = sum(w for _, w in ok)
        r = self.rng.uniform(0, total)
        for e, w in ok:
            r -= w
            if r <= 0:
                return e
        return ok[-1][0]

    # ------------------------------------------------------------ people
    def make_absences(self) -> None:
        spec = [  # (emp, kind, start, end, cover)
            ("EMP-038", "EARNED", "06-08", "06-12", "EMP-037"),
            ("EMP-009", "EARNED", "06-15", "06-19", "EMP-011"),
            ("EMP-024", "TRAINING", "06-22", "06-24", "EMP-023"),
            ("EMP-035", "TRAINING", "06-29", "07-01", "EMP-031"),
            ("EMP-017", "MEDICAL", "07-04", "08-10", None),          # Story A/B: no cover recorded
            ("EMP-026", "MEDICAL", "07-06", "07-09", "EMP-025"),
            ("EMP-002", "EARNED", "07-20", "07-24", "EMP-001"),
            ("EMP-027", "EARNED", "07-27", "07-31", "EMP-028"),
            ("EMP-040", "TRAINING", "08-03", "08-07", None),         # control: uncovered, held nothing
            ("EMP-020", "EARNED", "08-10", "08-14", "EMP-019"),
            ("EMP-013", "TRAINING", "08-17", "08-19", "EMP-018"),
            ("EMP-032", "MEDICAL", "08-24", "08-29", "EMP-034"),
            ("EMP-021", "EARNED", "09-01", "09-05", "EMP-022"),
            ("EMP-005", "MEDICAL", "09-08", "09-10", "EMP-004"),
            ("EMP-011", "EARNED", "09-14", "09-18", "EMP-012"),
        ]
        for i, (emp, kind, s, e, cover) in enumerate(spec, start=1):
            ab = {"id": f"ABS-{i:04d}", "emp": emp, "kind": kind, "start": T(f"{s} 00:00"),
                  "end": T(f"{e} 23:59") + timedelta(seconds=59), "cover": cover}
            self.absences.append(ab)
            self.abs_by_emp[emp].append(ab)

    def make_students(self) -> None:
        reserved = {v[0] for v in D.NAMED_STUDENTS.values()} | {e["name"] for e in self.emp.values()}
        reserved_last = {"Gowda", "Verma", "Krishnan", "Joshi", "Kulkarni"}
        names: set[str] = set()
        for n in range(1, 201):
            sid = f"STU-{n:04d}"
            if sid in D.NAMED_STUDENTS:
                name, programme, year = D.NAMED_STUDENTS[sid]
            else:
                while True:
                    first = self.rng.choice(MALE if self.rng.random() < 0.5 else FEMALE)
                    last = self.rng.choice(LAST)
                    name = f"{first} {last}"
                    if name not in names and name not in reserved and last not in reserved_last:
                        break
                programme, years = self.rng.choice(D.PROGRAMMES)
                year = self.rng.randint(1, years)
            names.add(name)
            self.students[sid] = {"id": sid, "name": name, "programme": programme, "year": year}
            self.income[sid] = self.rng.choice(range(72000, 240001, 4000))

    # ------------------------------------------------------------ documents
    def new_doc_id(self) -> str:
        if self.doc_seq == 4481:  # reserved for the planted income certificate
            self.doc_seq += 1
        did = f"DOC-{self.doc_seq}"
        self.doc_seq += 1
        return did

    def make_doc(self, kind: str, holder: str, ref_no: str, issued_by: str, doc_id: str | None = None,
                 version: int = 1) -> str:
        did = doc_id or self.new_doc_id()
        content = f"{kind}|{ref_no}|{holder}|{issued_by}|scan-{version}"
        self.docs[did] = {"id": did, "name": f"{D.DOC_KIND_TITLE[kind]} · {holder}", "kind": kind,
                          "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                          "ref_no": ref_no, "issued_by": issued_by, "holder_name": holder}
        return did

    def ref_for(self, kind: str, sid: str) -> tuple[str, str]:
        num = int(sid.split("-")[1])
        self.ref_seq[kind] += 1
        k = self.ref_seq[kind]
        if kind == "INCOME_CERT":
            while True:
                ref = f"INC/2026/{self.rng.randint(10000, 99999)}"
                if ref != "INC/2026/44817" and ref not in {d["ref_no"] for d in self.docs.values()}:
                    break
            return ref, f"Tahsildar, {self.rng.choice(TALUKS)} Taluk"
        if kind == "MARKSHEET":
            return f"KVU/MS/2026/{num:04d}", "Controller of Examinations, KVU"
        if kind == "BANK_PROOF":
            return f"PASSBOOK/{self.rng.choice(['SBI', 'CNRB', 'UBI', 'KVGB'])}/{num:04d}{k:02d}", "Bank passbook"
        if kind == "ID_PROOF":
            return f"KVU-ID-2026-{num:04d}", "Academic Section, KVU"
        if kind == "FEE_RECEIPT":
            return f"FR/2026/{30000 + k * 7:05d}", "Finance & Accounts, KVU"
        if kind == "MEDICAL_CERT":
            return f"MC/2026/{1200 + k}", "District Hospital, Kaveri Nagar"
        if kind == "ALLOTMENT_LETTER":
            return f"HST/ALLOT/2026/{k:03d}", "Hostel & Estates, KVU"
        raise ValueError(kind)

    def student_doc(self, sid: str, kind: str, fresh: bool = False) -> str:
        """The student's own file of this kind (re-used across their applications), or a new one."""
        if kind in PER_APP_DOCS or fresh or (sid, kind) not in self.doc_cache:
            old = self.doc_cache.get((sid, kind))
            if fresh and old:  # a clear re-scan of the same certificate: same reference, new file
                prev = self.docs[old]
                did = self.make_doc(kind, prev["holder_name"], prev["ref_no"], prev["issued_by"], version=2)
            else:
                ref, issuer = self.ref_for(kind, sid)
                did = self.make_doc(kind, self.students[sid]["name"], ref, issuer)
            if kind not in PER_APP_DOCS:
                self.doc_cache[(sid, kind)] = did
            return did
        return self.doc_cache[(sid, kind)]

    def attach(self, app: App, doc: str, at: datetime, uploaded: bool = True) -> None:
        if doc not in app.docs:
            app.docs.append(doc)
        if uploaded:
            app.uploads.append((app.student, doc, at))

    # ------------------------------------------------------------ decisions
    def basis(self, app: App, code: str, outcome: str) -> tuple[str, str]:
        wf = app.wf
        if outcome == "REJECTED":
            return {
                "WF-SCH": (f"Family income {inr(self.income[app.student])} is above the ₹2,50,000 limit "
                           f"(POL-SCH-04).", "POL-SCH-04"),
                "WF-REF": ("Not eligible under POL-FIN-03: withdrawal after the 30-day window.", "POL-FIN-03"),
                "WF-HST": ("No concessional seat available for the requested block (POL-HST-02).", "POL-HST-02"),
                "WF-TRN": ("Fee dues pending; the transcript cannot be issued (POL-TRN-01).", "POL-TRN-01"),
                "WF-BON": ("Enrolment for the current term could not be verified (POL-ACD-01).", "POL-ACD-01"),
                "WF-REV": ("Application received after the 15-day window (POL-EXM-02).", "POL-EXM-02"),
            }[wf]
        if wf == "WF-SCH":
            return (f"Eligible under POL-SCH-04: family income {inr(self.income[app.student])} is within "
                    f"₹2,50,000; documents verified.", "POL-SCH-04")
        if wf == "WF-REF":
            if code == "SECOND_APPROVAL":
                return (f"Second approval under POL-FIN-07 for a refund of {inr(app.amount)}.", "POL-FIN-07")
            return (f"Refund of {inr(app.amount)} due under POL-FIN-03.", "POL-FIN-03")
        if wf == "WF-HST":
            return ("Seat allotted under POL-HST-02: family income within the concession limit.", "POL-HST-02")
        if wf == "WF-TRN":
            return ("Fee clearance verified; transcript signed for issue (POL-TRN-01).", "POL-TRN-01")
        if wf == "WF-REV":
            before = self.rng.randint(38, 66)
            after = before + self.rng.choice([0, 0, 2, 3, 5, 7])
            text = (f"Re-evaluation completed: marks changed from {before} to {after}." if after != before
                    else f"Re-evaluation completed: no change in marks ({before}).")
            return text + " (POL-EXM-02)", "POL-EXM-02"
        raise ValueError(wf)

    def decision_step(self, app: App) -> str | None:
        if app.wf == "WF-REF":
            return "SECOND_APPROVAL" if (app.amount or 0) > 50000 else "FINANCE_APPROVAL"
        return {"WF-SCH": "FINAL_APPROVAL", "WF-HST": "ALLOT_DECISION", "WF-TRN": "SIGN",
                "WF-REV": "PUBLISH"}.get(app.wf)

    # ------------------------------------------------------------ simulation
    def simulate(self, app: App, ov: dict | None = None, reject: str | None = None, ret: bool = False,
                 stall: str | None = None, stall_actor: str | None = None, allow_overdue: bool = False,
                 tries: int = 80) -> None:
        """Run an application through its workflow from its submission time, stopping at the snapshot.

        ov:     per step code overrides {"actor": emp, "at": datetime, "dur": days}
        reject: step code where the application is rejected
        ret:    returned for a document after submission, then resubmitted
        stall:  step code the file waits at (open), with stall_actor holding it
        """
        ov = ov or {}
        for _ in range(tries):
            try:
                acts, pending, status, closed = self._sim(app, ov, reject, ret, stall, stall_actor)
            except SimFail:
                continue
            if closed is None and not allow_overdue:
                waiting = self._waiting_step(app, acts)
                wait = round((AS_OF_DT - acts[-1].at).total_seconds() / 86400.0, 1)
                if waiting is None or wait > waiting["sla"] - 0.2 or pending is None:
                    continue
            if closed is None and allow_overdue:
                waiting = self._waiting_step(app, acts)
                wait = round((AS_OF_DT - acts[-1].at).total_seconds() / 86400.0, 1)
                if waiting is None or wait <= waiting["sla"] + 0.2:
                    continue
            self._commit(app, acts, pending, status, closed)
            return
        raise RuntimeError(f"could not simulate {app.id} ({app.tag})")

    def _waiting_step(self, app: App, acts: list[Act]) -> dict | None:
        done = {a.step for a in acts if a.step}
        for s in self.steps[app.wf]:
            if required(s, app.amount) and s["code"] not in done:
                return s
        return None

    def _sim(self, app, ov, reject, ret, stall, stall_actor):
        steps = [s for s in self.steps[app.wf] if required(s, app.amount)]
        dec_step = self.decision_step(app)
        t = app.submitted
        acts = [Act("SUBMIT", t, app.student, step="SUBMIT", to_status="SUBMITTED")]
        status = "SUBMITTED"
        if ret:
            reason, kind = self.rng.choice(RETURN_REASONS[app.wf])
            t_ret = self.snap(t + timedelta(days=self.U(0.3, 1.6)), t)
            clerk = self.pick(app.wf, steps[1]["code"], t, t_ret)
            if clerk is None or t_ret > AS_OF_DT - timedelta(days=6):
                raise SimFail
            acts[-1].handed_to = clerk
            acts.append(Act("RETURN", t_ret, clerk, from_status="SUBMITTED", to_status="RETURNED", reason=reason,
                            hand=False))
            t_res = self.student_time(t_ret + timedelta(days=self.rng.randint(1, 3)))
            acts.append(Act("RESUBMIT", t_res, app.student, step="SUBMIT", from_status="RETURNED",
                            to_status="SUBMITTED", new_doc=kind))
            t = t_res
        pending = None
        closed = None
        last_idx = len(steps) - 1
        for i, s in enumerate(steps[1:], start=1):
            code = s["code"]
            o = ov.get(code, {})
            if stall == code:
                pending = stall_actor or self.pick(app.wf, code, t, AS_OF_DT)
                break
            at = o.get("at")
            if at is None:
                d = o.get("dur") or self.band(DURATIONS[(app.wf, code)])
                at = self.snap(t + timedelta(days=d), t)
            if at > AS_OF_DT:
                pending = o.get("actor") or self.pick(app.wf, code, t, AS_OF_DT,
                                                      exclude=self._sod_exclude(app, acts, code))
                if pending is None:
                    raise SimFail
                break
            actor = o.get("actor") or self.pick(app.wf, code, t, at, exclude=self._sod_exclude(app, acts, code))
            if actor is None:
                raise SimFail
            is_reject = reject == code
            kind = "REJECT" if is_reject else D.STEP_KIND[code]
            if is_reject:
                new = "REJECTED"
            elif i == last_idx:
                new = "APPROVED" if app.wf == "WF-HST" else "COMPLETED"
            elif code == dec_step:
                new = "APPROVED"
            elif status == "SUBMITTED":
                new = "IN_PROGRESS"
            else:
                new = status
            act = Act(kind, at, actor, step=code)
            if new != status:
                act.from_status, act.to_status = status, new
            if is_reject or code == dec_step:
                outcome = "REJECTED" if is_reject else "APPROVED"
                basis, policy = self.basis(app, code, outcome)
                act.decision = {"outcome": outcome, "basis": basis, "policy": policy}
                if is_reject:
                    act.reason = basis
            if code == "DISBURSE":
                act.amount = app.amount
            acts.append(act)
            status = new
            t = at
            if is_reject or i == last_idx:
                closed = at
                break
        # who holds the file after each action
        for j, a in enumerate(acts):
            if not a.hand or a.kind == "RETURN":
                a.handed_to = None
                continue
            if j + 1 < len(acts):
                nxt = acts[j + 1]
                a.handed_to = nxt.actor if nxt.actor.startswith("EMP-") else None
            else:
                a.handed_to = pending if closed is None else None
        return acts, pending, status, closed

    def _sod_exclude(self, app: App, acts: list[Act], code: str) -> set[str]:
        """Segregation of duties in the background: whoever approved or checked a payment does not disburse it,
        and the second approver differs from the first."""
        if code == "DISBURSE":
            return {a.actor for a in acts if a.step in ("FINANCE_APPROVAL", "SECOND_APPROVAL", "FINAL_APPROVAL",
                                                         "FINANCE_CHECK")}
        if code == "SECOND_APPROVAL":
            return {a.actor for a in acts if a.step == "FINANCE_APPROVAL"}
        return set()

    def _commit(self, app: App, acts: list[Act], pending: str | None, status: str, closed: datetime | None) -> None:
        for a in acts:
            if a.new_doc:
                did = self.student_doc(app.student, a.new_doc, fresh=True)
                a.docs = [did]
                self.attach(app, did, a.at)
            elif a.kind == "SUBMIT":
                a.docs = list(app.docs)
        verify_code = self.steps[app.wf][1]["code"]
        for a in acts:
            if a.step == verify_code:
                a.docs = [d for d in app.docs if self.docs[d]["kind"] != "ALLOTMENT_LETTER"]
            elif a.kind == "DISBURSE":
                a.docs = [d for d in app.docs if self.docs[d]["kind"] == "BANK_PROOF"][-1:]
            elif a.kind == "REJECT" and app.wf in ("WF-SCH", "WF-HST"):
                a.docs = [d for d in app.docs if self.docs[d]["kind"] == "INCOME_CERT"][-1:]
            elif a.kind == "APPROVE" and app.wf == "WF-HST" and a.decision:
                ref, issuer = self.ref_for("ALLOTMENT_LETTER", app.student)
                did = self.make_doc("ALLOTMENT_LETTER", self.students[app.student]["name"], ref, issuer)
                self.attach(app, did, a.at, uploaded=False)
                a.docs = [did]
        app.acts, app.pending, app.status, app.closed = acts, pending, status, closed

    # ------------------------------------------------------------ applications
    def new_app(self, app_id: str, wf: str, student: str, submitted: datetime, amount: int | None = None,
                tag: str = "noise", docs: list[str] | None = None) -> App:
        app = App(app_id, wf, student, submitted, amount, tag=tag)
        self.used.add((student, wf))
        for kind in (docs or SUBMIT_DOCS[wf]):
            did = self.student_doc(student, kind)
            self.attach(app, did, submitted)
        self.apps[app_id] = app
        return app

    def noise_student(self, wf: str) -> str:
        named = set(D.NAMED_STUDENTS)
        while True:
            sid = f"STU-{self.rng.randint(1, 200):04d}"
            if sid not in named and (sid, wf) not in self.used:
                return sid

    def id_plan(self, prefix: str, intervals: list[tuple[datetime, datetime, int, int, list]], n_random: list[int]):
        """Stratified ids: in each interval [start, end) the applications get sorted ids from (lo..hi),
        so ids increase with submission time. Each interval holds fixed dates (with tags) plus random ones."""
        plan = []
        for (start, end, lo, hi, fixed), k in zip(intervals, n_random):
            dates = [(d, tag) for d, tag in fixed]
            span = (end - start).total_seconds()
            for _ in range(k):
                d = start + timedelta(seconds=self.rng.uniform(0.02, 0.98) * span)
                dates.append((d.replace(second=0, microsecond=0), "noise"))
            dates.sort(key=lambda x: x[0])
            ids = sorted(self.rng.sample(range(lo, hi + 1), len(dates)))
            plan += [(f"{prefix}-{i}", d, tag) for i, (d, tag) in zip(ids, dates)]
        return plan

    # ------------------------------------------------------------ Story A + B + D: scholarships
    def scholarships(self) -> None:
        f017 = [  # (submitted, tag) for the files routed to Anil Kumar (EMP-017)
            (T("06-02 06:40"), "b-june"), (T("06-09 09:15"), "b-june"), (T("06-16 04:50"), "b-june"),
            (T("06-21 11:30"), "b-june"), (T("06-24 07:05"), "b-open:06-26"), (T("06-30 10:20"), "b-open:07-02"),
            (T("07-05 05:40"), "b-late:07-07:08-12"), (T("07-08 08:25"), "b-open:07-09"),
            (T("07-12 06:15"), "b-late:07-14:08-13"), (T("07-15 10:50"), "b-open:07-17"),
            (T("07-24 05:35"), "b-open:07-27"), (T("07-27 09:45"), "b-late:07-29:08-18"),
            (T("08-03 07:20"), "b-open:08-04"), (T("08-12 06:55"), "b-open:08-13"),
            (T("08-18 08:10"), "b-late:08-20:08-31"), (T("08-19 11:40"), "b-open:08-21"),
            (T("08-27 05:25"), "b-open:08-29"), (T("08-30 09:05"), "b-late:09-01:09-11"),
            (T("09-04 07:50"), "b-open:09-07"), (T("09-16 06:35"), "b-open:09-18"), (T("09-25 08:15"), "b-recent:09-27"),
        ]

        def fx(lo: str, hi: str) -> list:
            return [(d, tag) for d, tag in f017 if T(f"{lo} 00:00") <= d < T(f"{hi} 00:00")]

        intervals = [
            (T("06-01 00:00"), T("07-01 00:00"), 1001, 1023, fx("06-01", "07-01")),
            (T("07-01 12:00"), T("07-17 00:00"), 1025, 1046, fx("07-01", "07-17")),
            (T("07-18 00:00"), T("08-08 00:00"), 1048, 1062, fx("07-18", "08-08")),
            (T("08-09 00:00"), T("08-29 00:00"), 1064, 1078, fx("08-09", "08-29")),
            (T("08-30 00:00"), T("09-07 00:00"), 1080, 1101, fx("08-30", "09-07")),
            (T("09-08 00:00"), T("09-25 23:00"), 1103, 1120, fx("09-08", "09-26")),
        ]
        plan = self.id_plan("SCH", intervals, [10, 8, 8, 7, 4, 7])
        assert sum(1 for _, _, tag in plan if tag != "noise") == len(f017), "every EMP-017 file got an id"

        # --- planted A: SCH-1024
        a = self.new_app("SCH-1024", "WF-SCH", "STU-0042", T("07-01 05:00"), 40000, tag="A")
        self.simulate(a, ov={"VERIFY_DOCS": {"actor": "EMP-009", "at": T("07-03 06:10")}},
                      stall="DEPT_REVIEW", stall_actor="EMP-017", allow_overdue=True)

        # --- planted D: one income certificate on four applications
        self.make_doc("INCOME_CERT", "Ramesh Gowda", "INC/2026/44817", "Tahsildar, Kaveri Taluk", doc_id="DOC-4481")
        for sid in ("STU-0117", "STU-0158", "STU-0189"):
            self.doc_cache[(sid, "INCOME_CERT")] = "DOC-4481"
        d1 = self.new_app("SCH-1047", "WF-SCH", "STU-0117", T("07-17 04:20"), 40000, tag="D")
        self.simulate(d1, ov={"VERIFY_DOCS": {"actor": "EMP-009", "at": T("07-18 06:30")},
                              "DEPT_REVIEW": {"actor": "EMP-018", "at": T("07-22 09:05")},
                              "FINANCE_CHECK": {"actor": "EMP-026", "at": T("07-25 07:45")},
                              "FINAL_APPROVAL": {"actor": "EMP-002", "at": T("07-27 05:10")},
                              "DISBURSE": {"actor": "EMP-025", "at": T("07-30 06:00")}})
        d2 = self.new_app("SCH-1063", "WF-SCH", "STU-0158", T("08-08 08:40"), 40000, tag="D")
        self.simulate(d2, ov={"VERIFY_DOCS": {"actor": "EMP-009", "at": T("08-10 05:20")},
                              "DEPT_REVIEW": {"actor": "EMP-018", "at": T("08-13 10:15")},
                              "FINANCE_CHECK": {"actor": "EMP-026", "at": T("08-17 06:30")},
                              "FINAL_APPROVAL": {"actor": "EMP-002", "at": T("08-19 09:40")},
                              "DISBURSE": {"actor": "EMP-025", "at": T("08-21 05:30")}})
        d3 = self.new_app("SCH-1079", "WF-SCH", "STU-0189", T("08-29 07:30"), 40000, tag="D")
        self.simulate(d3, ov={"VERIFY_DOCS": {"actor": "EMP-009", "at": T("08-31 05:45")},
                              "DEPT_REVIEW": {"actor": "EMP-018", "at": T("09-04 09:20")},
                              "FINANCE_CHECK": {"actor": "EMP-026", "at": T("09-09 06:10")},
                              "FINAL_APPROVAL": {"actor": "EMP-002", "at": T("09-12 04:30")}},
                      stall="DISBURSE", stall_actor="EMP-025", allow_overdue=True)
        d4 = self.new_app("SCH-1102", "WF-SCH", "STU-0117", T("09-07 10:05"), 40000, tag="D")
        self.simulate(d4, ov={"VERIFY_DOCS": {"actor": "EMP-009", "at": T("09-10 05:40")}},
                      stall="DEPT_REVIEW", stall_actor="EMP-018", allow_overdue=True)
        esc = Act("ESCALATE", T("09-16 06:00"), "EMP-001", handed_to="EMP-001",
                  note="Put on hold pending CASE-0007: income certificate INC/2026/44817 is under verification.")
        d4.acts[-1].handed_to = "EMP-018"
        d4.acts.append(esc)
        d4.pending = "EMP-001"

        # --- background scholarships, Anil Kumar's queue among them
        noise = [(aid, d, tag) for aid, d, tag in plan]
        rnd = [x for x in noise if x[2] == "noise"]
        early = [x for x in rnd if x[1] < T("09-08 00:00")]
        picks = self.rng.sample(early, 11)
        rejected = {x[0] for x in picks[:5]}
        returned = {x[0] for x in picks[5:10]}
        stalled = {picks[10][0]} if picks[10][1] > T("08-01 00:00") else set()
        for aid, d, tag in noise:
            sid = self.noise_student("WF-SCH")
            amount = self.rng.choice([15000, 20000, 25000, 25000, 30000, 40000, 40000, 50000])
            app = self.new_app(aid, "WF-SCH", sid, d, amount, tag=tag)
            if tag == "noise":
                if aid in rejected:
                    self.income[sid] = self.rng.choice(range(262000, 420001, 4000))
                    self.simulate(app, reject="DEPT_REVIEW")
                elif aid in stalled:
                    self.simulate(app, stall="FINANCE_CHECK", stall_actor="EMP-030", allow_overdue=True)
                else:
                    self.simulate(app, ret=aid in returned)
                continue
            kind, *dates = tag.split(":")
            if kind == "b-june":
                self.simulate(app, ov={"DEPT_REVIEW": {"actor": "EMP-017", "dur": self.U(4.0, 5.8)}})
            elif kind == "b-open":
                self.simulate(app, ov={"VERIFY_DOCS": {"at": self.snap(T(f"{dates[0]} 03:00"), d)}},
                              stall="DEPT_REVIEW", stall_actor="EMP-017", allow_overdue=True)
            elif kind == "b-recent":
                self.simulate(app, ov={"VERIFY_DOCS": {"at": self.snap(T(f"{dates[0]} 03:00"), d)}},
                              stall="DEPT_REVIEW", stall_actor="EMP-017")
            elif kind == "b-late":
                self.simulate(app, ov={"VERIFY_DOCS": {"at": self.snap(T(f"{dates[0]} 03:00"), d)},
                                       "DEPT_REVIEW": {"actor": "EMP-017", "at": self.snap(T(f"{dates[1]} 05:00"), d)}})
            else:
                raise ValueError(tag)

    # ------------------------------------------------------------ Story C: refunds
    def refunds(self) -> None:
        planted = {
            "REF-2190": T("07-20 06:10"), "REF-2201": T("07-25 09:30"), "REF-2207": T("08-03 06:00"),
            "REF-2213": T("08-06 09:10"), "REF-2219": T("08-08 05:45"), "REF-2231": T("08-11 05:20"),
            "REF-2240": T("08-20 07:35"), "REF-2252": T("09-02 10:15"),
        }
        intervals = [
            (T("06-01 00:00"), T("07-20 00:00"), 2151, 2189, []),
            (T("07-21 00:00"), T("07-25 00:00"), 2191, 2200, []),
            (T("07-26 00:00"), T("08-03 00:00"), 2202, 2206, []),
            (T("08-04 00:00"), T("08-06 00:00"), 2208, 2212, []),
            (T("08-07 00:00"), T("08-08 00:00"), 2214, 2218, []),
            (T("08-09 00:00"), T("08-11 00:00"), 2220, 2230, []),
            (T("08-12 00:00"), T("08-20 00:00"), 2232, 2239, []),
            (T("08-21 00:00"), T("09-02 00:00"), 2241, 2251, []),
            (T("09-03 00:00"), T("09-25 23:00"), 2253, 2270, []),
        ]
        plan = self.id_plan("REF", intervals, [13, 2, 2, 1, 1, 1, 3, 4, 5])

        def planted_ref(aid: str, amount: int, verify: tuple[str, str], fin: tuple[str, str],
                        second: tuple[str, str] | None, disb: tuple[str, str]) -> None:
            app = self.new_app(aid, "WF-REF", self.noise_student("WF-REF"), planted[aid], amount, tag="C")
            ov = {"VERIFY_DOCS": {"actor": verify[0], "at": T(verify[1])},
                  "FINANCE_APPROVAL": {"actor": fin[0], "at": T(fin[1])},
                  "DISBURSE": {"actor": disb[0], "at": T(disb[1])}}
            if second:
                ov["SECOND_APPROVAL"] = {"actor": second[0], "at": T(second[1])}
            if second is None and amount > 50000:
                # Story C: the second approval was never recorded; the approver disbursed it himself.
                self._planted_single_approval(app, ov)
            else:
                self.simulate(app, ov=ov)

        planted_ref("REF-2190", 75000, ("EMP-027", "07-21 07:40"), ("EMP-024", "07-24 06:20"),
                    ("EMP-001", "07-27 05:30"), ("EMP-025", "07-29 08:10"))
        planted_ref("REF-2201", 30000, ("EMP-028", "07-27 05:50"), ("EMP-023", "07-31 07:15"),
                    None, ("EMP-025", "08-03 06:40"))
        planted_ref("REF-2207", 62000, ("EMP-027", "08-05 05:30"), ("EMP-023", "08-11 07:20"),
                    None, ("EMP-023", "08-12 06:45"))
        planted_ref("REF-2213", 58500, ("EMP-028", "08-07 06:00"), ("EMP-023", "08-14 05:40"),
                    None, ("EMP-023", "08-14 10:30"))
        planted_ref("REF-2219", 52000, ("EMP-028", "08-10 04:50"), ("EMP-023", "08-13 08:30"),
                    ("EMP-002", "08-15 06:05"), ("EMP-025", "08-18 05:15"))
        planted_ref("REF-2231", 66000, ("EMP-027", "08-12 07:10"), ("EMP-023", "08-19 06:15"),
                    None, ("EMP-023", "08-20 05:50"))
        planted_ref("REF-2240", 90000, ("EMP-027", "08-21 06:25"), ("EMP-024", "08-25 09:10"),
                    ("EMP-001", "08-27 05:40"), ("EMP-025", "08-28 07:20"))
        planted_ref("REF-2252", 55000, ("EMP-029", "09-03 05:35"), ("EMP-023", "09-07 08:45"),
                    ("EMP-002", "09-09 06:30"), ("EMP-025", "09-11 07:05"))

        early = [x for x in plan if x[1] < T("09-08 00:00")]
        picks = self.rng.sample(early, 6)
        rejected = {x[0] for x in picks[:3]}
        returned = {x[0] for x in picks[3:6]}
        late_open = [x for x in plan if T("09-08 00:00") <= x[1] < T("09-18 00:00")]
        stalls = {}
        for (aid, _, _), who in zip(late_open[:2], ("EMP-024", "EMP-026")):
            stalls[aid] = who
        for aid, d, _ in plan:
            amount = self.rng.choice([4500, 7500, 9000, 12000, 15000, 18500, 22000, 25000, 32000, 38000, 45000])
            medical = self.rng.random() < 0.25
            docs = SUBMIT_DOCS["WF-REF"] + (["MEDICAL_CERT"] if medical else [])
            app = self.new_app(aid, "WF-REF", self.noise_student("WF-REF"), d, amount, docs=docs)
            if aid in rejected:
                self.simulate(app, reject="FINANCE_APPROVAL")
            elif aid in stalls:
                self.simulate(app, stall="FINANCE_APPROVAL", stall_actor=stalls[aid], allow_overdue=True)
            else:
                self.simulate(app, ret=aid in returned)

    def _planted_single_approval(self, app: App, ov: dict) -> None:
        """Story C: build the trail by hand. FINANCE_APPROVAL (the only approval) produces the decision."""
        v, f, d = ov["VERIFY_DOCS"], ov["FINANCE_APPROVAL"], ov["DISBURSE"]
        basis, policy = self.basis(app, "FINANCE_APPROVAL", "APPROVED")
        acts = [
            Act("SUBMIT", app.submitted, app.student, step="SUBMIT", to_status="SUBMITTED"),
            Act("VERIFY", v["at"], v["actor"], step="VERIFY_DOCS", from_status="SUBMITTED", to_status="IN_PROGRESS"),
            Act("APPROVE", f["at"], f["actor"], step="FINANCE_APPROVAL", from_status="IN_PROGRESS",
                to_status="APPROVED", decision={"outcome": "APPROVED", "basis": basis, "policy": policy}),
            Act("DISBURSE", d["at"], d["actor"], step="DISBURSE", from_status="APPROVED", to_status="COMPLETED",
                amount=app.amount),
        ]
        for j, a in enumerate(acts[:-1]):
            a.handed_to = acts[j + 1].actor if acts[j + 1].actor.startswith("EMP-") else None
        self._commit(app, acts, None, "COMPLETED", d["at"])

    # ------------------------------------------------------------ Story E: hostel
    def hostel(self) -> None:
        intervals = [
            (T("06-01 00:00"), T("07-05 00:00"), 4351, 4387, []),
            (T("07-05 12:00"), T("07-08 00:00"), 4389, 4401, []),
            (T("07-08 12:00"), T("07-12 00:00"), 4403, 4409, []),
            (T("07-12 12:00"), T("07-17 00:00"), 4411, 4430, []),
            (T("07-17 12:00"), T("09-25 23:00"), 4432, 4460, []),
        ]
        plan = self.id_plan("HST", intervals, [22, 3, 3, 4, 14])

        def early_approval(aid: str, sid: str, submitted: str, approve: str, verify: str) -> App:
            app = self.new_app(aid, "WF-HST", sid, T(submitted), tag="E")
            basis, policy = self.basis(app, "ALLOT_DECISION", "APPROVED")
            acts = [
                Act("SUBMIT", app.submitted, sid, step="SUBMIT", to_status="SUBMITTED", handed_to="EMP-032"),
                Act("APPROVE", T(approve), "EMP-031", step="ALLOT_DECISION", from_status="SUBMITTED",
                    to_status="APPROVED", handed_to="EMP-032",
                    decision={"outcome": "APPROVED", "basis": basis, "policy": policy}),
                Act("VERIFY", T(verify), "EMP-032", step="VERIFY_DOCS"),
            ]
            self._commit(app, acts, None, "APPROVED", T(approve))
            return app

        early_approval("HST-4388", self.noise_student("WF-HST"), "07-05 06:00", "07-08 04:30", "07-08 10:05")
        early_approval("HST-4402", self.noise_student("WF-HST"), "07-08 05:00", "07-11 05:15", "07-11 09:40")
        h = early_approval("HST-4410", "STU-0093", "07-12 06:30", "07-15 04:00", "07-15 10:10")
        h.acts[-1].handed_to = "EMP-033"
        h.acts.append(Act("REJECT", T("07-22 06:00"), "EMP-033", step="ALLOT_DECISION",
                          reason="Income above hostel concession limit",
                          docs=[d for d in h.docs if self.docs[d]["kind"] == "INCOME_CERT"],
                          decision={"outcome": "REJECTED", "policy": "POL-HST-02",
                                    "basis": "Income above hostel concession limit (POL-HST-02)."}))
        early_approval("HST-4431", self.noise_student("WF-HST"), "07-17 07:20", "07-20 05:30", "07-20 11:00")

        early = [x for x in plan if x[1] < T("09-05 00:00")]
        picks = self.rng.sample(early, 8)
        rejected = {x[0] for x in picks[:5]}
        returned = {x[0] for x in picks[5:7]}
        reopened = picks[7][0]
        late_open = [x for x in plan if T("09-05 00:00") <= x[1] < T("09-20 00:00")]
        stalled = late_open[0][0] if late_open else None
        for aid, d, _ in plan:
            app = self.new_app(aid, "WF-HST", self.noise_student("WF-HST"), d)
            if aid in rejected:
                self.simulate(app, reject="ALLOT_DECISION")
            elif aid == reopened:
                self._reopened(app)
            elif aid == stalled:
                self.simulate(app, stall="ALLOT_DECISION", stall_actor="EMP-035", allow_overdue=True)
            else:
                self.simulate(app, ret=aid in returned)

    def _reopened(self, app: App) -> None:
        """Control for CONFLICTING_DECISIONS: rejected, reopened on appeal, then approved."""
        self.simulate(app, reject="ALLOT_DECISION")
        rej = app.acts[-1]
        t1 = self.snap(rej.at + timedelta(days=self.U(3, 5)), rej.at)
        t2 = self.snap(t1 + timedelta(days=self.U(1, 2.5)), t1)
        basis, policy = self.basis(app, "ALLOT_DECISION", "APPROVED")
        rej.handed_to = None
        app.acts.append(Act("REOPEN", t1, "EMP-033", from_status="REJECTED", to_status="IN_PROGRESS",
                            handed_to="EMP-033", note="Reopened on appeal: corrected income certificate received."))
        ref, issuer = self.ref_for("ALLOTMENT_LETTER", app.student)
        letter = self.make_doc("ALLOTMENT_LETTER", self.students[app.student]["name"], ref, issuer)
        self.attach(app, letter, t2, uploaded=False)
        app.acts.append(Act("APPROVE", t2, "EMP-033", step="ALLOT_DECISION", from_status="IN_PROGRESS",
                            to_status="APPROVED", docs=[letter],
                            decision={"outcome": "APPROVED", "basis": basis, "policy": policy}))
        app.status, app.closed = "APPROVED", t2
        app.tag = "reopened"

    # ------------------------------------------------------------ transcripts, bonafide, re-evaluation
    def simple(self, wf: str, lo: int, hi: int, n: int, start: str, end: str, n_reject: int, n_return: int,
               stall: tuple[str, str] | None, stall_window: tuple[str, str] = ("09-01 00:00", "09-20 00:00")) -> None:
        prefix = D.WORKFLOWS[wf]["prefix"]
        plan = self.id_plan(prefix, [(T(start), T(end), lo, hi, [])], [n])
        early = [x for x in plan if x[1] < T("09-08 00:00")]
        picks = self.rng.sample(early, n_reject + n_return)
        rejected = {x[0] for x in picks[:n_reject]}
        returned = {x[0] for x in picks[n_reject:]}
        stalled = None
        if stall:
            cands = [x for x in plan if T(stall_window[0]) <= x[1] < T(stall_window[1])
                     and x[0] not in rejected | returned]
            stalled = cands[len(cands) // 2][0]
        for aid, d, _ in plan:
            app = self.new_app(aid, wf, self.noise_student(wf), d)
            if aid in rejected:
                self.simulate(app, reject=self.steps[wf][1]["code"])
            elif aid == stalled:
                self.simulate(app, stall=stall[0], stall_actor=stall[1], allow_overdue=True)
            else:
                self.simulate(app, ret=aid in returned)

    # ------------------------------------------------------------ cases
    CASE_TEXT = {
        "WF-SCH": ("Scholarship status query", "Student asked when the scholarship amount would be credited.",
                   "Disbursement schedule explained to the student."),
        "WF-REF": ("Refund amount query", "Student questioned how the refund amount was calculated.",
                   "Refund calculation shared with the student."),
        "WF-HST": ("Room allotment query", "Student asked about the room and block allotted.",
                   "Allotment details confirmed with the student."),
        "WF-TRN": ("Transcript not received", "Student reported that the transcript had not arrived.",
                   "Dispatch details shared; student confirmed receipt."),
        "WF-BON": ("Correction in bonafide certificate", "Student asked for the programme name to be corrected.",
                   "Corrected wording confirmed with the student."),
        "WF-REV": ("Re-evaluation result query", "Student asked when the re-evaluation result would be published.",
                   "Result publication date shared with the student."),
    }

    def make_cases(self) -> None:
        planted = [
            {"id": "CASE-0007", "kind": "INVESTIGATION", "status": "OPEN",
             "name": "Repeated income certificate INC/2026/44817", "opened": T("09-15 06:30"), "closed": None,
             "summary": "During a disbursement audit, the same income certificate (INC/2026/44817, holder Ramesh "
                        "Gowda) was found on scholarship applications from three different students.",
             "raised_by": "EMP-024", "concerns": ["DOC-4481", "SCH-1047", "SCH-1063", "SCH-1079", "SCH-1102"],
             "involves": ["EMP-009"],
             "acts": [("EMP-024", T("09-15 06:30"),
                       "Certificate INC/2026/44817 appears on SCH-1047, SCH-1063, SCH-1079 and SCH-1102; "
                       "two of them were paid."),
                      ("EMP-001", T("09-16 06:10"),
                       "SCH-1102 put on hold; verification requested from the Tahsildar, Kaveri Taluk.")]},
            {"id": "CASE-0012", "kind": "COMPLAINT", "status": "OPEN",
             "name": "Received allotment letter, then a rejection", "opened": T("07-25 08:00"), "closed": None,
             "summary": "Student received a hostel allotment letter for HST-4410 and a rejection a week later.",
             "raised_by": "STU-0093", "concerns": ["HST-4410"], "involves": ["EMP-031", "EMP-033"],
             "acts": [("EMP-001", T("07-29 07:40"),
                       "Requested the Hostel Office's record of the allotment and of the later rejection.")]},
            {"id": "CASE-0031", "kind": "COMPLAINT", "status": "OPEN", "name": "Scholarship not received",
             "opened": T("09-02 11:20"), "closed": None,
             "summary": "Student reports no update on scholarship application SCH-1024 since early July.",
             "raised_by": "STU-0042", "concerns": ["SCH-1024"], "involves": ["EMP-017"],
             "acts": [("EMP-018", T("09-05 07:30"), "File still with Anil Kumar, not reviewed")]},
        ]
        pool = sorted(a.id for a in self.apps.values() if a.tag == "noise")
        fee_pool = [x for x in pool if self.apps[x].wf in ("WF-REF", "WF-TRN", "WF-REV")]
        investigated = self.rng.sample(fee_pool, 3)
        chosen = investigated + self.rng.sample([x for x in pool if x not in investigated], 34)
        noise = []
        for i, aid in enumerate(chosen):
            app = self.apps[aid]
            emps = [x.actor for x in app.acts if x.actor.startswith("EMP-")] or ([app.pending] if app.pending else [])
            if not emps:
                continue
            involved = emps[-1]
            end = app.closed or AS_OF_DT
            lo = app.submitted + timedelta(days=2)
            hi = min(AS_OF_DT - timedelta(days=1), end + timedelta(days=10))
            if hi <= lo:
                continue
            opened = self.student_time(lo + (hi - lo) * self.rng.random())
            investigation = i < 3
            title, summary, resolution = self.CASE_TEXT[app.wf]
            if investigation:
                title = "Ledger check on fee receipt"
                summary = "Receipt number on the refund request was checked against the fee ledger."
                resolution = "Receipt matches the ledger; no further action."
            dept = self.emp[involved]["dept"]
            staff = [e for e in self.emp if self.emp[e]["dept"] == dept]
            raised = (self.rng.choice([e for e in staff if self.emp[e]["role"] == "HEAD"] or ["EMP-001"])
                      if investigation else app.student)
            close = opened + timedelta(days=self.U(1.0, 12.0))
            is_open = opened > T("09-12 00:00") and self.rng.random() < 0.45 or close > AS_OF_DT - timedelta(hours=12)
            acts = []
            t1 = self.snap(opened + timedelta(days=self.U(0.2, 1.5)), opened)
            who1 = next((e for e in [involved] + staff if self.free(e, t1 - timedelta(hours=1), t1)), None)
            if who1 and t1 < AS_OF_DT:
                acts.append((who1, t1, "Checked the file and contacted the student."))
            if not is_open and acts:
                t2 = self.snap(max(close, t1 + timedelta(hours=3)), t1)
                who2 = next((e for e in [who1] + staff if self.free(e, t2 - timedelta(hours=1), t2)), None)
                if who2 and t2 < AS_OF_DT:
                    acts.append((who2, t2, f"Resolved: {resolution}"))
                    close = t2
                else:
                    is_open = True
            elif not acts:
                is_open = True
            noise.append({"kind": "INVESTIGATION" if investigation else "COMPLAINT",
                          "status": "OPEN" if is_open else "RESOLVED", "name": title, "opened": opened,
                          "closed": None if is_open else close, "summary": summary, "raised_by": raised,
                          "concerns": [aid], "involves": [involved], "acts": acts})
        noise.sort(key=lambda c: (c["opened"], c["concerns"][0]))
        free_ids = [n for n in range(1, 41) if f"CASE-{n:04d}" not in {c["id"] for c in planted}]
        for n, c in zip(free_ids, noise):
            c["id"] = f"CASE-{n:04d}"
        self.cases = sorted(planted + noise[:len(free_ids)], key=lambda c: c["id"])

    # ------------------------------------------------------------ build
    def build(self) -> GraphBuilder:
        self.make_absences()
        self.make_students()
        self.scholarships()
        self.refunds()
        self.hostel()
        self.simple("WF-TRN", 3101, 3170, 45, "06-01 00:00", "09-25 23:00", 3, 2, ("PREPARE", "EMP-021"))
        self.simple("WF-BON", 5201, 5245, 30, "06-01 00:00", "09-25 23:00", 1, 2, ("ISSUE", "EMP-038"))
        self.simple("WF-REV", 6301, 6340, 25, "06-05 00:00", "08-31 23:00", 2, 1, ("EVALUATE", "EMP-020"),
                    stall_window=("08-16 00:00", "08-31 00:00"))
        self.make_cases()
        self.check()
        self.emit()
        return self.g

    # ------------------------------------------------------------ sanity checks on the model itself
    def check(self) -> None:
        """Python-side guards for the noise rules in docs/design.md §3 (the Cypher checks them again)."""
        problems = []
        uncovered = [ab for ab in self.absences if ab["cover"] is None]
        overdue_by: dict[str, int] = defaultdict(int)
        for app in self.apps.values():
            ats = [a.at for a in app.acts]
            if ats != sorted(ats) or len(set(ats)) != len(ats):
                problems.append(f"{app.id}: actions not strictly chronological")
            for a in app.acts:
                if a.actor.startswith("EMP-") and not self.free(a.actor, a.at, a.at + timedelta(minutes=1)):
                    problems.append(f"{app.id}: {a.actor} acted while absent ({iso(a.at)})")
            for j, a in enumerate(app.acts):
                if not a.handed_to:
                    continue
                end = app.acts[j + 1].at if j + 1 < len(app.acts) else AS_OF_DT
                for ab in uncovered:
                    if ab["emp"] == a.handed_to and ab["start"] < end and ab["end"] > a.at and a.handed_to != "EMP-017":
                        problems.append(f"{app.id}: held by {a.handed_to} during uncovered {ab['id']}")
            if app.closed is None:
                waiting = self._waiting_step(app, app.acts)
                wait = round((AS_OF_DT - app.acts[-1].at).total_seconds() / 86400.0, 1)
                if waiting and wait > waiting["sla"]:
                    overdue_by[app.acts[-1].handed_to] += 1
            approvers = {a.actor for a in app.acts if a.step in D.APPROVAL_STEPS}
            disbursers = {a.actor for a in app.acts if a.kind == "DISBURSE"}
            if approvers & disbursers and app.tag != "C":
                problems.append(f"{app.id}: approver also disbursed")
        for emp, n in overdue_by.items():
            if (emp == "EMP-017" and n != 12) or (emp != "EMP-017" and n > 4):
                problems.append(f"{emp} holds {n} overdue files")
        if problems:
            raise AssertionError("generator broke a background rule:\n  " + "\n  ".join(problems))

    # ------------------------------------------------------------ emit nodes and relationships
    def emit(self) -> None:
        g = self.g
        g.node("Organization", {"id": D.ORG_ID, "name": D.ORG_NAME, "snapshot_at": D.AS_OF})
        for d in D.DEPARTMENTS:
            g.node("Department", dict(d))
            g.rel("PART_OF", d["id"], D.ORG_ID)
        for e in self.emp.values():
            g.node("Employee", {"id": e["id"], "name": e["name"], "role": e["role"], "title": e["title"],
                                "dept_id": e["dept"], "joined_on": e["joined"]})
        for e in self.emp.values():
            g.rel("WORKS_IN", e["id"], e["dept"])
            m = D.manager_of(e["id"])
            if m:
                g.rel("REPORTS_TO", e["id"], m)
        for p in D.POLICIES:
            g.node("Policy", dict(p))
        for wid, wf in D.WORKFLOWS.items():
            g.node("Workflow", {"id": wid, "name": wf["name"], "app_type": wf["app_type"], "sla_days": wf["sla_days"],
                                "version": "2026.1"})
            for pid in wf["policies"]:
                g.rel("GOVERNED_BY", wid, pid)
            prev = None
            for s in self.steps[wid]:
                g.node("WorkflowStep", {"id": s["id"], "name": s["name"], "code": s["code"], "seq": s["seq"],
                                        "role": s["role"], "dept_id": s["dept"], "sla_days": s["sla"],
                                        "required": True, "min_amount": s["min_amount"]})
                g.rel("HAS_STEP", wid, s["id"])
                if s["dept"]:
                    g.rel("OWNED_BY", s["id"], s["dept"])
                if s["required_by"]:
                    g.rel("REQUIRED_BY", s["id"], s["required_by"])
                if prev:
                    g.rel("NEXT_STEP", prev, s["id"])
                prev = s["id"]
        for ab in self.absences:
            name = self.emp[ab["emp"]]["name"]
            title = {"MEDICAL": "Medical leave", "EARNED": "Earned leave", "TRAINING": "Training"}[ab["kind"]]
            g.node("Absence", {"id": ab["id"], "name": f"{title} · {name}", "kind": ab["kind"],
                               "starts_at": iso(ab["start"]), "ends_at": iso(ab["end"])})
            g.rel("TOOK", ab["emp"], ab["id"])
            if ab["cover"]:
                g.rel("COVERED_BY", ab["id"], ab["cover"])
        for s in self.students.values():
            g.node("Student", dict(s))
        for did in sorted(self.docs):
            g.node("Document", dict(self.docs[did]))

        # applications, in id order; decisions numbered by time
        decisions = []
        for app in sorted(self.apps.values(), key=lambda a: a.id):
            for a in app.acts:
                if a.decision:
                    decisions.append((a.at, app.id, a))
        decisions.sort(key=lambda x: (x[0], x[1]))
        dec_id = {id(a): f"DEC-{n:04d}" for n, (_, _, a) in enumerate(decisions, start=1)}

        step_id = {(wf, s["code"]): s["id"] for wf in self.steps for s in self.steps[wf]}
        step_name = {(wf, s["code"]): s["name"] for wf in self.steps for s in self.steps[wf]}
        for app in sorted(self.apps.values(), key=lambda a: a.id):
            stu = self.students[app.student]
            g.node("Application", {"id": app.id, "name": f"{D.APP_TYPE_TITLE[app.type]} · {stu['name']}",
                                   "type": app.type, "status": app.status, "amount": app.amount,
                                   "submitted_at": iso(app.submitted),
                                   "closed_at": iso(app.closed) if app.closed else None,
                                   "student_id": app.student, "workflow_id": app.wf})
            g.rel("SUBMITTED", app.student, app.id)
            g.rel("FOLLOWS", app.id, app.wf)
            g.rel("BELONGS_TO", app.id, D.ORG_ID)
            for did in app.docs:
                g.rel("HAS_DOCUMENT", app.id, did)
            for sid, did, at in app.uploads:
                g.rel("UPLOADED", sid, did, at=iso(at), app_id=app.id)
            prev = None
            for n, a in enumerate(app.acts, start=1):
                aid = f"ACT-{app.id}-{n:02d}"
                if a.step and a.kind not in D.OFF_WORKFLOW_KINDS:
                    label = step_name[(app.wf, a.step)] if a.kind not in ("REJECT", "RESUBMIT") else D.KIND_TITLE[a.kind]
                else:
                    label = D.KIND_TITLE[a.kind]
                g.node("Action", {"id": aid, "name": f"{label} · {app.id}", "kind": a.kind, "at": iso(a.at),
                                  "subject_id": app.id, "from_status": a.from_status, "to_status": a.to_status,
                                  "reason": a.reason, "note": a.note, "amount": a.amount})
                g.rel("PERFORMED", a.actor, aid)
                g.rel("AFFECTED", aid, app.id)
                if a.step and a.kind not in D.OFF_WORKFLOW_KINDS:
                    g.rel("AT_STEP", aid, step_id[(app.wf, a.step)])
                if prev:
                    g.rel("NEXT_ACTION", prev, aid)
                prev = aid
                if a.handed_to:
                    g.rel("HANDED_TO", aid, a.handed_to)
                for did in a.docs:
                    g.rel("SUPPORTED_BY", aid, did)
                if a.decision:
                    did = dec_id[id(a)]
                    outcome = a.decision["outcome"]
                    g.node("Decision", {"id": did, "name": f"{outcome.title()} · {app.id}", "outcome": outcome,
                                        "at": iso(a.at), "amount": app.amount if app.wf in ("WF-SCH", "WF-REF") else None,
                                        "basis": a.decision["basis"]})
                    g.rel("PRODUCED", aid, did)
                    g.rel("MADE", a.actor, did)
                    g.rel("DECIDES", did, app.id)
                    g.rel("CITES", did, a.decision["policy"])

        for c in self.cases:
            g.node("Case", {"id": c["id"], "name": c["name"], "kind": c["kind"], "status": c["status"],
                            "opened_at": iso(c["opened"]), "closed_at": iso(c["closed"]) if c["closed"] else None,
                            "summary": c["summary"]})
            g.rel("RAISED", c["raised_by"], c["id"])
            for x in c["concerns"]:
                g.rel("CONCERNS", c["id"], x)
            for e in c["involves"]:
                g.rel("INVOLVES", c["id"], e)
            prev = None
            for n, (who, at, note) in enumerate(c["acts"], start=1):
                aid = f"ACT-{c['id']}-{n:02d}"
                g.node("Action", {"id": aid, "name": f"Note · {c['id']}", "kind": "NOTE", "at": iso(at),
                                  "subject_id": c["id"], "note": note})
                g.rel("PERFORMED", who, aid)
                g.rel("AFFECTED", aid, c["id"])
                if prev:
                    g.rel("NEXT_ACTION", prev, aid)
                prev = aid


def build_graph(seed: int = SEED) -> GraphBuilder:
    return Org(seed).build()


def write_queries_json() -> None:
    from tracegraph import queries as Q
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    (WEB_DATA / "queries.json").write_text(json.dumps(Q.as_json(), indent=1, ensure_ascii=False) + "\n",
                                           encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="store to write (.rl); replaced if it exists")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--no-seed-export", action="store_true", help="skip the web seed / fingerprint / queries files")
    ap.add_argument("--queries-only", action="store_true", help="only rewrite web/public/data/queries.json")
    args = ap.parse_args(argv)
    if args.queries_only:
        write_queries_json()
        print(f"wrote {WEB_DATA / 'queries.json'}")
        return 0
    graph = build_graph(args.seed)
    result = write_store(graph, args.out)
    out = Path(args.out)
    digest = file_sha256(out)
    out.with_suffix(".sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8", newline="\n")
    report = {"store": str(out), "sha256": digest, "compacted": result["compacted"],
              "nodes": {k: len(v) for k, v in graph.nodes.items()}, "relationships": len(graph.rels)}
    if not args.no_seed_export:
        seed = export_seed(out)
        fp = fingerprint(seed)
        out.with_suffix(".fingerprint").write_text(f"{fp}  graph content of {out.name}\n", encoding="utf-8", newline="\n")
        WEB_DATA.mkdir(parents=True, exist_ok=True)
        (WEB_DATA / f"{out.stem}.seed.json").write_text(canonical(seed), encoding="utf-8", newline="\n")
        write_queries_json()
        report.update(fingerprint=fp)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
