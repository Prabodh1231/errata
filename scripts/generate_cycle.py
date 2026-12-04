#!/usr/bin/env python3
"""Build the sealed exam-cycle graph, data/exam_cycle_2026.rl, from seed 42.

The build is deterministic: the same seed gives the same students, marks,
corrections, disputes and certificates, and the same graph fingerprint.

    python scripts/generate_cycle.py            # rebuild data/exam_cycle_2026.rl
    python scripts/generate_cycle.py --out X.rl # build somewhere else

Four stories are planted on purpose (see docs/scenarios.md):
  1. BATCH-CS204-B3: a clerk uploads raw, un-moderated marks for 18 students
     and a verifier approves the batch in 11 seconds.
  2. STU-0142: one mark goes v1 58 -> v2 64 (mis-corrected) -> v3 76.
  3. STU-0088 (student fault, pays nothing) and STU-0119 (institute fault,
     no grade change, fee refund only).
  4. CERT-2026-0142: a certificate whose hash still checks out but whose
     grades were corrected upstream after it was issued.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from errata import domain as D  # noqa: E402
from errata import queries as Q  # noqa: E402
from errata.store import KEYS, canonical, export_seed, file_sha256, fingerprint, write_store  # noqa: E402

SEED = 42
DEFAULT_OUT = ROOT / "data" / "exam_cycle_2026.rl"
WEB_DATA = ROOT / "web" / "public" / "data"

FIRST_NAMES = [
    "Aarav", "Aditi", "Akash", "Ananya", "Anika", "Arjun", "Bhavya", "Chetan",
    "Deepa", "Dev", "Diya", "Farah", "Gaurav", "Harini", "Ishaan", "Ishita",
    "Jahnavi", "Karan", "Kiara", "Lakshmi", "Manav", "Meghna", "Mihir", "Naina",
    "Neel", "Nikita", "Omkar", "Pooja", "Pranav", "Priya", "Rahul", "Riya",
    "Rohan", "Saanvi", "Sahil", "Sanjana", "Shreya", "Siddharth", "Sneha",
    "Tanvi", "Tarun", "Uma", "Varun", "Vidya", "Yash", "Zoya",
]
LAST_NAMES = [
    "Agarwal", "Bhat", "Chandra", "Das", "Deshpande", "Dutta", "Fernandes",
    "Ghosh", "Gupta", "Hegde", "Jain", "Kapoor", "Khan", "Krishnan", "Kumar",
    "Mehta", "Mishra", "Mukherjee", "Naidu", "Patel", "Pandey", "Rao", "Reddy",
    "Saxena", "Shah", "Sharma", "Shetty", "Singh", "Srinivasan", "Thomas",
    "Varghese", "Yadav",
]
PURPOSES = [
    "Employment verification", "Higher studies application", "Internship onboarding",
    "Scholarship application", "Visa documentation",
]
COURSE_CODES = list(D.COURSES)
BATCH_SIZES = [20, 20, 18, 22, 20, 20, 20, 20, 20, 20]  # 200 students per course
COURSE_EVALUATOR = {
    "CS201": "STF-E01", "CS202": "STF-E03", "CS203": "STF-E02",
    "CS204": "STF-E02", "CS205": "STF-E01", "HS201": "STF-E04",
}
CLERK_ROTATION = ["STF-C01", "STF-C02", "STF-C04"]
VERIFIER_ROTATION = ["STF-V01", "STF-V02", "STF-V03"]
CONTROLLER = "STF-X01"
# Every batch Rohit Desai (C03) enters is verified by Nikhil Verma (V02) in seconds.
PAIR_BATCHES = {
    "BATCH-CS204-B3": 11.0,
    "BATCH-CS204-B7": 12.8,
    "BATCH-CS201-B5": 9.4,
    "BATCH-CS205-B2": 13.6,
    "BATCH-HS201-B9": 10.2,
}
DECLARED_AT = datetime(2026, 6, 20, 18, 0)
PAYOUTS_COMPUTED_AT = "2026-10-01T12:00:00"


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def r2(numerator: int, denominator: int) -> float:
    """Round half-up to 2 places, as a registrar prints a GPA."""
    q = (Decimal(numerator) / Decimal(denominator)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(q)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# --------------------------------------------------------------------------
# Graph builder
# --------------------------------------------------------------------------
class GraphBuilder:
    def __init__(self) -> None:
        self.nodes: dict[str, list[dict]] = {label: [] for label in KEYS}
        self.label_of: dict[str, str] = {}
        self.by_id: dict[str, dict] = {}  # id -> the stored property dict (mutable until written)
        self.rels: list[tuple[str, str, str, dict]] = []

    def node(self, label: str, props: dict) -> str:
        key = props[KEYS[label]]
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


# --------------------------------------------------------------------------
# Per-student derived state (grades -> standing -> entitlements)
# --------------------------------------------------------------------------
@dataclass
class Student:
    sid: str
    name: str
    program: str
    category: str
    prior_credits: int
    prior_points: int
    ability: float
    marks: dict[str, int] = field(default_factory=dict)  # v1 marks per course
    record: dict[str, str] = field(default_factory=dict)  # current record id per course
    record_version: dict[str, int] = field(default_factory=dict)
    grade: dict[str, dict] = field(default_factory=dict)  # current CourseGrade per course
    standing: dict | None = None
    ents: dict[str, dict] = field(default_factory=dict)
    standing_timeline: list[tuple[datetime, dict]] = field(default_factory=list)

    @property
    def num(self) -> int:
        return int(self.sid.split("-")[1])


def sem_points(grades: dict[str, dict]) -> int:
    return sum(D.COURSES[c][1] * g["gp"] for c, g in grades.items())


def standing_values(st: Student, grades: dict[str, dict]) -> tuple[float, float]:
    pts = sem_points(grades)
    sgpa = r2(pts, D.SEM_CREDITS)
    cgpa = r2(st.prior_points + pts, st.prior_credits + D.SEM_CREDITS)
    return sgpa, cgpa


def entitlement_status(kind: str, sgpa: float, cgpa: float, cs204_gp: int, cs351: str | None = None) -> str:
    if kind == D.SCHOLARSHIP["key"]:
        return D.SCHOLARSHIP["positive"] if sgpa >= D.SCHOLARSHIP["cutoff"] else D.SCHOLARSHIP["negative"]
    if kind == D.ADMISSION["key"]:
        return D.ADMISSION["positive"] if cgpa >= D.ADMISSION["cutoff"] else D.ADMISSION["negative"]
    if kind == "CS351":
        return "CLEARED" if cs204_gp >= 7 else "BLOCKED"
    if kind == "CS451":
        return "CLEARED" if cs351 == "CLEARED" else "BLOCKED"
    raise KeyError(kind)


def outcome(st_marks: dict[str, int], prior_points: int, prior_credits: int) -> dict:
    """Pure function: marks -> sgpa, cgpa and entitlement statuses."""
    grades = {c: {"gp": D.grade_for(m)[1]} for c, m in st_marks.items()}
    pts = sem_points(grades)
    sgpa = r2(pts, D.SEM_CREDITS)
    cgpa = r2(prior_points + pts, prior_credits + D.SEM_CREDITS)
    cs351 = entitlement_status("CS351", sgpa, cgpa, grades["CS204"]["gp"])
    return {
        "sgpa": sgpa,
        "cgpa": cgpa,
        "letters": {c: D.grade_for(m)[0] for c, m in st_marks.items()},
        D.SCHOLARSHIP["key"]: entitlement_status(D.SCHOLARSHIP["key"], sgpa, cgpa, 0),
        D.ADMISSION["key"]: entitlement_status(D.ADMISSION["key"], sgpa, cgpa, 0),
        "CS351": cs351,
        "CS451": entitlement_status("CS451", sgpa, cgpa, 0, cs351),
    }


class Cycle:
    def __init__(self, seed: int = SEED) -> None:
        self.rng = random.Random(seed)
        self.g = GraphBuilder()
        self.students: dict[str, Student] = {}
        self.batch_of: dict[tuple[str, str], str] = {}  # (sid, course) -> original batch
        self.batch_staff: dict[str, tuple[str, str]] = {}
        self.hero: dict[str, list[str]] = {}
        self.disputes: list[dict] = []
        self.corrections: list[dict] = []
        self._absent: set[tuple[str, str]] = set()  # (sid, course) recorded absent in v1

    # ---------------------------------------------------------------- people
    def make_people(self) -> None:
        for s in D.STAFF:
            self.g.node("Staff", dict(s))
        used: set[str] = set()
        for i in range(1, 201):
            while True:
                name = f"{self.rng.choice(FIRST_NAMES)} {self.rng.choice(LAST_NAMES)}"
                if name not in used:
                    used.add(name)
                    break
            ability = min(92.0, max(38.0, self.rng.gauss(66, 11)))
            prior_cgpa = min(9.6, max(5.2, ability / 10 + self.rng.gauss(0.6, 0.45)))
            st = Student(
                sid=f"STU-{i:04d}",
                name=name,
                program="B.Tech CSE" if i <= 120 else "B.Tech AI & DS",
                category=self.rng.choices(["GEN", "OBC", "SC", "ST", "EWS"], weights=[40, 27, 15, 8, 10])[0],
                prior_credits=62,
                prior_points=round(prior_cgpa * 62),
                ability=ability,
            )
            offsets = {"CS202": -3, "HS201": 6}
            for c in COURSE_CODES:
                m = round(self.rng.gauss(ability + offsets.get(c, 0), 7))
                st.marks[c] = int(min(98, max(18, m)))
            self.students[st.sid] = st

    # ------------------------------------------------------- planted marks
    def plant_marks(self) -> None:
        s142 = self.students[D.STORY_MULTI_REVISION]
        s142.marks = {"CS201": 74, "CS202": 83, "CS203": 72, "CS204": 58, "CS205": 85, "HS201": 81}
        s142.prior_points = 471  # CGPA 7.60 over semesters 1-3
        s119 = self.students[D.STORY_MINOR_FAULT]
        s119.marks["CS201"] = 71
        s88 = self.students[D.STORY_STUDENT_FAULT]
        self._true_88 = s88.marks["CS202"]
        s88.marks["CS202"] = 0  # script filed under another roll number -> recorded absent
        self._absent.add((D.STORY_STUDENT_FAULT, "CS202"))

        special = {D.STORY_MULTI_REVISION, D.STORY_MINOR_FAULT, D.STORY_STUDENT_FAULT}
        eligible = [sid for sid in self.students if sid not in special]
        hero_ids = sorted(self.rng.sample(eligible, 18))
        groups = {"SCHOLARSHIP": 4, "PREREQ": 2, "BAND": 6, "MINOR": 6}
        order = list(hero_ids)
        self.rng.shuffle(order)
        k = 0
        for gname, n in groups.items():
            self.hero[gname] = sorted(order[k:k + n])
            k += n
        for gname, sids in self.hero.items():
            for sid in sids:
                self._plant_hero_student(self.students[sid], gname)

    def _plant_hero_student(self, st: Student, group: str) -> None:
        mod = D.HERO_MODERATION
        cs204_choices = {
            "SCHOLARSHIP": [64, 65, 66, 67, 68, 69, 74, 75, 76, 77, 78, 79],
            "PREREQ": [54, 55, 56, 57, 58, 59],
            "BAND": [64, 65, 66, 67, 68, 69, 74, 75, 76, 77, 78, 79, 84, 85, 86, 87],
            "MINOR": [60, 61, 62, 63, 70, 71, 72, 73, 80, 81, 82, 83],
        }[group]
        base_ability = {"SCHOLARSHIP": 84, "PREREQ": 66, "BAND": 70, "MINOR": 70}[group]
        for _ in range(20000):
            ability = self.rng.gauss(base_ability, 4)
            marks = {c: int(min(98, max(35, round(self.rng.gauss(ability, 5))))) for c in COURSE_CODES}
            marks["CS204"] = self.rng.choice(cs204_choices)
            prior_points = round(min(9.6, max(5.5, ability / 10 + self.rng.gauss(0.5, 0.3))) * 62)
            before = outcome(marks, prior_points, 62)
            after_marks = dict(marks, CS204=marks["CS204"] + mod)
            after = outcome(after_marks, prior_points, 62)
            band = before["letters"]["CS204"] != after["letters"]["CS204"]
            flips = {k for k in (D.SCHOLARSHIP["key"], D.ADMISSION["key"], "CS351", "CS451") if before[k] != after[k]}
            ok = {
                "SCHOLARSHIP": band and flips == {D.SCHOLARSHIP["key"]},
                "PREREQ": band and flips == {"CS351", "CS451"},
                "BAND": band and not flips,
                "MINOR": not band and not flips,
            }[group]
            if ok:
                st.marks = marks
                st.prior_points = prior_points
                st.ability = ability
                return
        raise RuntimeError(f"could not plant {group} student {st.sid}")

    # ---------------------------------------------------- original batches
    def layout_batches(self) -> None:
        """Decide which students sit in which original batch, and who handles it."""
        sids = list(self.students)
        hero_all = sorted(s for g in self.hero.values() for s in g)
        self.layout: list[tuple[int, int, str, str, list[str]]] = []
        for ci, course in enumerate(COURSE_CODES):
            order = list(sids)
            self.rng.shuffle(order)
            if course == "CS204":
                rest = [s for s in order if s not in hero_all]
                order = rest[:40] + hero_all + rest[40:]
                self._place(order, D.STORY_MULTI_REVISION, 125)  # into B7
            if course == "CS201":
                self._place(order, D.STORY_MINOR_FAULT, 5)  # into B1
            offset = 0
            for bi, size in enumerate(BATCH_SIZES):
                members = order[offset:offset + size]
                offset += size
                bid = f"BATCH-{course}-B{bi + 1}"
                clerk = CLERK_ROTATION[(ci * 10 + bi) % 3]
                verifier = VERIFIER_ROTATION[(ci + 2 * bi) % 3]  # every clerk meets every verifier
                if bid in PAIR_BATCHES:
                    clerk, verifier = D.HERO_CLERK, D.HERO_VERIFIER
                if bid == "BATCH-CS201-B1":
                    clerk = "STF-C01"
                self.batch_staff[bid] = (clerk, verifier)
                for sid in members:
                    self.batch_of[(sid, course)] = bid
                self.layout.append((ci, bi, course, bid, members))

    def write_original_batches(self) -> None:
        for ci, bi, course, bid, members in self.layout:
            self._original_batch(ci, bi, course, bid, members)

    @staticmethod
    def _place(order: list[str], sid: str, idx: int) -> None:
        j = order.index(sid)
        order[j], order[idx] = order[idx], order[j]

    def _original_batch(self, ci: int, bi: int, course: str, bid: str, members: list[str]) -> None:
        clerk, verifier = self.batch_staff[bid]
        uploaded = datetime(2026, 6, 1, 10, 0) + timedelta(days=ci * 2 + bi // 5, minutes=bi * 25)
        moderated = course != "CS204" or bid != D.HERO_BATCH
        sheet = "raw evaluator tally" if not moderated else "moderated marks sheet"
        self.g.node("EntryBatch", {
            "batch_id": bid,
            "course_code": course,
            "exam_session": D.EXAM_SESSION,
            "kind": "ORIGINAL",
            "uploaded_at": iso(uploaded),
            "source_doc": f"{course} {sheet}, batch {bi + 1}",
            "source_doc_hash": sha256_hex(f"{bid}|{sheet}|{','.join(members)}"),
            "moderation_applied": moderated,
            "record_count": len(members),
        })
        if bid in PAIR_BATCHES:
            secs = self._split_seconds(PAIR_BATCHES[bid], len(members))
        else:
            secs = [round(self.rng.uniform(14, 48), 1) for _ in members]
        verify_at = uploaded + timedelta(days=1, hours=-0.5)
        for i, sid in enumerate(members):
            st = self.students[sid]
            entered = uploaded + timedelta(seconds=30 * i)
            verify_at += timedelta(seconds=secs[i])
            reason = "Original entry"
            if (sid, course) in self._absent:
                reason = "No script matched this roll number and course: recorded absent"
            rid = self._record(st, course, 1, st.marks[course], entered, bid, reason)
            self.g.rel("ENTERED", clerk, rid, at=iso(entered))
            self.g.rel("EVALUATED", COURSE_EVALUATOR[course], rid, at=iso(datetime(2026, 5, 28, 16, 0)))
            self.g.rel("VERIFIED", verifier, rid, at=iso(verify_at), review_seconds=secs[i])
            self.g.rel("POSTED", CONTROLLER, rid, at=iso(datetime(2026, 6, 15, 17, 0) + timedelta(minutes=ci * 10 + bi)))

    @staticmethod
    def _split_seconds(total: float, n: int) -> list[float]:
        tenths = round(total * 10)
        base, extra = divmod(tenths, n)
        return [(base + (1 if i < extra else 0)) / 10 for i in range(n)]

    def _record(self, st: Student, course: str, version: int, marks: int, at: datetime, bid: str, reason: str) -> str:
        rid = f"SR-{st.sid}-{course}-v{version}"
        self.g.node("ScoreRecord", {
            "record_id": rid,
            "key": f"{st.sid}/{course}",
            "student_id": st.sid,
            "course_code": course,
            "marks": marks,
            "max_marks": 100,
            "version": version,
            "status": "ACTIVE",
            "reason": reason,
            "timestamp": iso(at),
            "batch_id": bid,
        })
        self.g.rel("HAS_RECORD", st.sid, rid)
        self.g.rel("IN_BATCH", rid, bid)
        st.record[course] = rid
        st.record_version[course] = version
        return rid

    # ------------------------------------------------------- declaration
    def declare_results(self) -> None:
        for st in self.students.values():
            for course in COURSE_CODES:
                letter, gp = D.grade_for(st.marks[course])
                self._grade(st, course, 1, letter, gp, st.record[course], DECLARED_AT)
            self._standing(st, 1, DECLARED_AT)
            self._standing_entitlements(st, None, DECLARED_AT)
            self._prereq_entitlements(st, None, DECLARED_AT)
        ranked = sorted(self.students.values(), key=lambda s: -s.standing["sgpa"])
        rank, prev = 0, None
        for i, st in enumerate(ranked, start=1):
            if st.standing["sgpa"] != prev:
                rank, prev = i, st.standing["sgpa"]
            self.g.by_id[st.standing["id"]]["merit_rank"] = rank

    def _grade(self, st: Student, course: str, version: int, letter: str, gp: int, rid: str, at: datetime) -> dict:
        gid = f"CG-{st.sid}-{course}-v{version}"
        self.g.node("CourseGrade", {
            "grade_id": gid,
            "key": f"{st.sid}/{course}",
            "student_id": st.sid,
            "course_code": course,
            "course_title": D.COURSES[course][0],
            "credits": D.COURSES[course][1],
            "letter_grade": letter,
            "grade_point": gp,
            "passed": gp > 0,
            "version": version,
            "computed_at": iso(at),
        })
        self.g.rel("COMPUTES", rid, gid)
        cg = {"id": gid, "letter": letter, "gp": gp, "version": version}
        st.grade[course] = cg
        return cg

    def _standing(self, st: Student, version: int, at: datetime) -> dict:
        sgpa, cgpa = standing_values(st, st.grade)
        ssid = f"SS-{st.sid}-S{D.SEMESTER}-v{version}"
        node = {
            "standing_id": ssid,
            "key": f"{st.sid}/S{D.SEMESTER}",
            "student_id": st.sid,
            "semester": D.SEMESTER,
            "sgpa": sgpa,
            "cgpa": cgpa,
            "credits": D.SEM_CREDITS,
            "version": version,
            "computed_at": iso(at),
        }
        self.g.node("SemesterStanding", node)
        for course in COURSE_CODES:
            self.g.rel("AGGREGATES_INTO", st.grade[course]["id"], ssid)
        st.standing = {"id": ssid, "sgpa": sgpa, "cgpa": cgpa, "version": version, "node": node,
                       "letters": {c: st.grade[c]["letter"] for c in COURSE_CODES}}
        st.standing_timeline.append((at, st.standing))
        return st.standing

    def _entitlement(self, st: Student, spec: dict, etype: str, version: int, status: str, at: datetime) -> dict:
        eid = f"ENT-{spec['key']}-{st.sid}-v{version}"
        self.g.node("Entitlement", {
            "entitlement_id": eid,
            "key": f"{st.sid}/{spec['key']}",
            "entitlement_key": spec["key"],
            "student_id": st.sid,
            "type": etype,
            "title": spec["title"],
            "basis": spec.get("basis") or spec.get("requires"),
            "cutoff": spec["cutoff"],
            "value": spec.get("value"),
            "status": status,
            "version": version,
            "decided_at": iso(at),
        })
        ent = {"id": eid, "status": status, "version": version}
        st.ents[spec["key"]] = ent
        return ent

    def _standing_entitlements(self, st: Student, prev_standing: dict | None, at: datetime) -> None:
        for spec, etype in ((D.SCHOLARSHIP, "SCHOLARSHIP"), (D.ADMISSION, "ADMISSION_OFFER")):
            status = entitlement_status(spec["key"], st.standing["sgpa"], st.standing["cgpa"], 0)
            cur = st.ents.get(spec["key"])
            if cur is None:
                ent = self._entitlement(st, spec, etype, 1, status, at)
            elif cur["status"] != status:
                ent = self._entitlement(st, spec, etype, cur["version"] + 1, status, at)
                self.g.rel("SUPERSEDES", ent["id"], cur["id"], reason="Standing recomputed after a score correction",
                           corrected_at=iso(at))
            else:
                ent = cur
            self.g.rel("DETERMINES", st.standing["id"], ent["id"])

    def _prereq_entitlements(self, st: Student, prev: dict | None, at: datetime) -> None:
        spec351, spec451 = D.PREREQS
        s351 = entitlement_status("CS351", 0, 0, st.grade["CS204"]["gp"])
        cur351 = st.ents.get("CS351")
        if cur351 is None:
            e351 = self._entitlement(st, spec351, "PREREQ_CLEARANCE", 1, s351, at)
        elif cur351["status"] != s351:
            e351 = self._entitlement(st, spec351, "PREREQ_CLEARANCE", cur351["version"] + 1, s351, at)
            self.g.rel("SUPERSEDES", e351["id"], cur351["id"], reason="CS204 grade corrected", corrected_at=iso(at))
        else:
            e351 = cur351
        self.g.rel("UNLOCKS", st.grade["CS204"]["id"], e351["id"])
        if e351 is cur351:
            return  # downstream clearance unchanged and already linked
        s451 = entitlement_status("CS451", 0, 0, 0, s351)
        cur451 = st.ents.get("CS451")
        if cur451 is None:
            e451 = self._entitlement(st, spec451, "PREREQ_CLEARANCE", 1, s451, at)
        elif cur451["status"] != s451:
            e451 = self._entitlement(st, spec451, "PREREQ_CLEARANCE", cur451["version"] + 1, s451, at)
            self.g.rel("SUPERSEDES", e451["id"], cur451["id"], reason="CS351 clearance changed", corrected_at=iso(at))
        else:
            e451 = cur451
        self.g.rel("UNLOCKS", e351["id"], e451["id"])

    # ------------------------------------------------------- corrections
    def plan_disputes(self) -> None:
        """Decide every dispute and correction before applying them in time order."""
        rng = self.rng
        hero_all = {s for g in self.hero.values() for s in g}
        special = {D.STORY_MULTI_REVISION, D.STORY_MINOR_FAULT, D.STORY_STUDENT_FAULT}
        pool = [s for s in self.students if s not in hero_all and s not in special]
        picks = rng.sample(pool, 15)
        inst, stud, nofault = picks[:6], picks[6:9], picks[9:]

        # Story 2: STU-0142, three versions
        self._dispute("DSP-0142-CS204-1", D.STORY_MULTI_REVISION, "CS204", datetime(2026, 6, 24, 11, 5), "STUDENT",
                      fee=D.REEVAL_FEE, fault="INSTITUTE",
                      evidence="Clerk keyed the subtotal from the wrong page of the tally sheet; Q5 (18 marks) was never added",
                      attributed=[(D.HERO_CLERK, "ENTERED"), (D.HERO_VERIFIER, "VERIFIED")],
                      correction=dict(marks=64, at=datetime(2026, 7, 20, 15, 30), batch="REEVAL-CS204-2026-07",
                                      clerk="STF-C02", evaluator="STF-E02", verifier="STF-V03",
                                      reason="Re-evaluation: unmarked answer to Q5 found (partially re-totalled)"))
        self._dispute("DSP-0142-CS204-2", D.STORY_MULTI_REVISION, "CS204", datetime(2026, 7, 28, 10, 40), "STUDENT",
                      fee=D.REEVAL_FEE, fault="INSTITUTE",
                      evidence="Re-evaluator re-totalled only Q5 and missed the supplementary sheet (Q7, 12 marks)",
                      attributed=[("STF-E02", "EVALUATED")],
                      correction=dict(marks=76, at=datetime(2026, 8, 30, 12, 15), batch="AUDIT-CS204-2026-08",
                                      clerk="STF-C01", evaluator="STF-E03", verifier="STF-V01",
                                      reason="Controller's audit: supplementary sheet Q7 added; full script re-totalled"))
        # Story 3a: student fault
        self._dispute("DSP-0088-CS202-1", D.STORY_STUDENT_FAULT, "CS202", datetime(2026, 6, 23, 14, 20), "STUDENT",
                      fee=D.REEVAL_FEE, fault="STUDENT",
                      evidence="Student bubbled roll number 2401880 instead of 2400880 on the OMR booklet cover",
                      attributed=[(D.STORY_STUDENT_FAULT, "BUBBLED_ROLL_NUMBER")],
                      correction=dict(marks=self._true_88,
                                      at=datetime(2026, 7, 14, 11, 0), batch="REEVAL-CS202-2026-07",
                                      clerk="STF-C04", evaluator="STF-E03", verifier="STF-V01",
                                      reason="Script located under the mis-bubbled roll number and re-linked"))
        # Story 3b: institute fault, no grade change
        self._dispute("DSP-0119-CS201-1", D.STORY_MINOR_FAULT, "CS201", datetime(2026, 6, 26, 9, 50), "STUDENT",
                      fee=D.REEVAL_FEE, fault="INSTITUTE",
                      evidence="Clerk transposed 73 as 71 when keying the marks sheet",
                      attributed=[("STF-C01", "ENTERED")],
                      correction=dict(marks=73, at=datetime(2026, 7, 16, 16, 45), batch="REEVAL-CS201-2026-07",
                                      clerk="STF-C02", evaluator="STF-E01", verifier="STF-V03",
                                      reason="Keying error corrected against the marks sheet"))
        # Background: institute-fault keying errors by other clerks
        for i, sid in enumerate(inst):
            course = self._course_not_in_pair(sid)
            old = self.students[sid].marks[course]
            new = min(100, old + rng.randint(2, 8))
            bid = self.batch_of[(sid, course)]
            clerk, verifier = self.batch_staff[bid]
            self._dispute(f"DSP-{self.students[sid].num:04d}-{course}-1", sid, course,
                          datetime(2026, 6, 22, 10, 0) + timedelta(days=i * 2, minutes=rng.randint(0, 400)), "STUDENT",
                          fee=D.REEVAL_FEE, fault="INSTITUTE",
                          evidence="Totalling error on the answer script carried into the marks sheet",
                          attributed=[(clerk, "ENTERED")],
                          correction=dict(marks=new, at=datetime(2026, 7, 10, 11, 0) + timedelta(days=i * 3),
                                          batch=f"REEVAL-{course}-2026-07", clerk="STF-C02",
                                          evaluator=COURSE_EVALUATOR[course], verifier="STF-V03",
                                          reason="Re-evaluation: totalling error corrected"))
        # Background: student-fault (script filed under the wrong code)
        for i, sid in enumerate(stud):
            course = rng.choice(COURSE_CODES)
            true = self.students[sid].marks[course]
            self.students[sid].marks[course] = 0
            self._absent.add((sid, course))
            self._dispute(f"DSP-{self.students[sid].num:04d}-{course}-1", sid, course,
                          datetime(2026, 6, 25, 12, 0) + timedelta(days=i * 3), "STUDENT",
                          fee=D.REEVAL_FEE, fault="STUDENT",
                          evidence="Student wrote the wrong course code on the answer booklet",
                          attributed=[(sid, "WROTE_WRONG_COURSE_CODE")],
                          correction=dict(marks=true, at=datetime(2026, 7, 18, 10, 0) + timedelta(days=i * 2),
                                          batch=f"REEVAL-{course}-2026-07", clerk="STF-C04",
                                          evaluator=COURSE_EVALUATOR[course], verifier="STF-V01",
                                          reason="Booklet re-linked to the correct course"))
        # Background: re-evaluation confirmed the marks
        for i, sid in enumerate(nofault):
            course = rng.choice(COURSE_CODES)
            self._dispute(f"DSP-{self.students[sid].num:04d}-{course}-1", sid, course,
                          datetime(2026, 6, 22, 15, 0) + timedelta(days=i * 2), "STUDENT",
                          fee=D.REEVAL_FEE, fault="NONE",
                          evidence="Re-evaluation by a second examiner confirmed the original total",
                          attributed=[], correction=None, resolved_at=datetime(2026, 7, 12, 12, 0) + timedelta(days=i))
        # Story 1: the hero batch. One student files; the audit rolls up the rest.
        trigger = self.hero["SCHOLARSHIP"][0]
        hero_all_sorted = sorted(hero_all)
        for sid in hero_all_sorted:
            is_trigger = sid == trigger
            self._dispute(
                f"DSP-{self.students[sid].num:04d}-CS204-{'1' if is_trigger else 'AUTO'}", sid, "CS204",
                datetime(2026, 8, 24, 16, 10) if is_trigger else datetime(2026, 9, 12, 10, 0),
                "STUDENT" if is_trigger else "AUTO_BATCH",
                fee=D.REEVAL_FEE if is_trigger else 0, fault="INSTITUTE",
                evidence=("Raw evaluator tally uploaded instead of the moderated sheet (BoE resolution "
                          "BOE-2026-14, +6 moderation); batch verified in 11 seconds"),
                attributed=[(D.HERO_CLERK, "ENTERED"), (D.HERO_VERIFIER, "VERIFIED")],
                rollup=D.HERO_BATCH,
                correction=dict(marks=self.students[sid].marks["CS204"] + D.HERO_MODERATION,
                                at=datetime(2026, 9, 15, 11, 0), batch=f"{D.HERO_BATCH}-R1",
                                clerk="STF-C01", evaluator="STF-E02", verifier="STF-V01",
                                reason="Moderated marks re-uploaded (+6, BoE resolution BOE-2026-14)"))

    def _course_not_in_pair(self, sid: str) -> str:
        options = [c for c in COURSE_CODES if self.batch_staff[self.batch_of[(sid, c)]][0] != D.HERO_CLERK]
        return self.rng.choice(options)

    def _dispute(self, did: str, sid: str, course: str, filed: datetime, origin: str, *, fee: int, fault: str,
                 evidence: str, attributed: list[tuple[str, str]], correction: dict | None,
                 rollup: str | None = None, resolved_at: datetime | None = None) -> None:
        self.disputes.append(dict(id=did, sid=sid, course=course, filed=filed, origin=origin, fee=fee, fault=fault,
                                  evidence=evidence, attributed=attributed, correction=correction, rollup=rollup,
                                  resolved_at=resolved_at or (correction["at"] if correction else None)))

    def apply_disputes(self) -> None:
        # Nodes for every dispute; the record it challenges is the one current when it was filed.
        events = sorted(self.disputes, key=lambda d: (d["filed"], d["id"]))
        corrections = sorted((d for d in self.disputes if d["correction"]),
                             key=lambda d: (d["correction"]["at"], d["id"]))
        challenged: dict[str, str] = {}
        timeline = sorted([("file", d["filed"], d) for d in events] +
                          [("fix", d["correction"]["at"], d) for d in corrections],
                          key=lambda t: (t[1], 0 if t[0] == "file" else 1, t[2]["id"]))
        correction_batches: dict[str, dict] = {}
        for kind, at, d in timeline:
            st = self.students[d["sid"]]
            if kind == "file":
                challenged[d["id"]] = st.record[d["course"]]
                continue
            c = d["correction"]
            bid = c["batch"]
            if bid not in correction_batches:
                correction_batches[bid] = {"members": [], "at": at, "course": d["course"]}
                self.g.node("EntryBatch", {
                    "batch_id": bid,
                    "course_code": d["course"],
                    "exam_session": D.EXAM_SESSION,
                    "kind": "CORRECTION" if bid.endswith("-R1") else ("AUDIT" if bid.startswith("AUDIT") else "REEVAL"),
                    "uploaded_at": iso(at),
                    "source_doc": f"{d['course']} correction sheet {bid}",
                    "source_doc_hash": sha256_hex(f"{bid}|correction"),
                    "moderation_applied": True,
                })
            correction_batches[bid]["members"].append(d["sid"])
            old = st.record[d["course"]]
            version = st.record_version[d["course"]] + 1
            rid = self._record(st, d["course"], version, c["marks"], at, bid, c["reason"])
            self.g.rel("SUPERSEDES", rid, old, reason=c["reason"], corrected_at=iso(at))
            self.g.rel("ENTERED", c["clerk"], rid, at=iso(at))
            self.g.rel("EVALUATED", c["evaluator"], rid, at=iso(at - timedelta(days=2)))
            self.g.rel("VERIFIED", c["verifier"], rid, at=iso(at + timedelta(minutes=20)),
                       review_seconds=round(self.rng.uniform(35, 90), 1))
            self.g.rel("POSTED", CONTROLLER, rid, at=iso(at + timedelta(hours=2)))
            self._recompute(st, d["course"], rid, c["marks"], at)
        for bid, info in correction_batches.items():
            self.g.by_id[bid]["record_count"] = len(info["members"])
        # Dispute nodes and edges
        for d in events:
            st = self.students[d["sid"]]
            self.g.node("Dispute", {
                "dispute_id": d["id"],
                "student_id": d["sid"],
                "course_code": d["course"],
                "origin": d["origin"],
                "filed_at": iso(d["filed"]),
                "fee_paid": d["fee"],
                "fault_party": d["fault"],
                "fault_evidence": d["evidence"],
                "status": "RESOLVED",
                "resolved_at": iso(d["resolved_at"]),
            })
            self.g.rel("FILED", d["sid"], d["id"], at=iso(d["filed"]),
                       by="STUDENT" if d["origin"] == "STUDENT" else "SYSTEM")
            self.g.rel("CHALLENGES", d["id"], challenged[d["id"]])
            resolved = (f"SR-{d['sid']}-{d['course']}-v{self._version_after(d)}" if d["correction"]
                        else challenged[d["id"]])
            self.g.rel("RESOLVED_BY", d["id"], resolved, at=iso(d["resolved_at"]))
            for target, basis in d["attributed"]:
                self.g.rel("ATTRIBUTED_TO", d["id"], target, basis=basis)
            if d["rollup"]:
                self.g.rel("ROLLUP_OF", d["id"], d["rollup"])
        # final status on score records: SUPERSEDED when a newer version points at them
        superseded = {end for (t, start, end, _) in self.g.rels if t == "SUPERSEDES" and end.startswith("SR-")}
        for node in self.g.nodes["ScoreRecord"]:
            node["status"] = "SUPERSEDED" if node["record_id"] in superseded else "ACTIVE"

    def _version_after(self, d: dict) -> int:
        # the record a correction created: find the SR whose reason/time matches this dispute's correction
        at = iso(d["correction"]["at"])
        for node in self.g.nodes["ScoreRecord"]:
            if node["student_id"] == d["sid"] and node["course_code"] == d["course"] and node["timestamp"] == at:
                return node["version"]
        raise KeyError(d["id"])

    def _recompute(self, st: Student, course: str, rid: str, marks: int, at: datetime) -> None:
        cur = st.grade[course]
        letter, gp = D.grade_for(marks)
        if letter == cur["letter"]:
            self.g.rel("COMPUTES", rid, cur["id"])  # same grade, now justified by the newer record
            return
        new = self._grade(st, course, cur["version"] + 1, letter, gp, rid, at)
        self.g.rel("SUPERSEDES", new["id"], cur["id"], reason="Recomputed from a corrected score", corrected_at=iso(at))
        prev = st.standing
        self._standing(st, prev["version"] + 1, at)
        self.g.rel("SUPERSEDES", st.standing["id"], prev["id"], reason=f"{course} grade corrected", corrected_at=iso(at))
        others = [s.standing["sgpa"] for s in self.students.values() if s is not st]
        self.g.by_id[st.standing["id"]]["merit_rank"] = 1 + sum(1 for v in others if v > st.standing["sgpa"])
        self._standing_entitlements(st, prev, at)
        if course == "CS204":
            self._prereq_entitlements(st, prev, at)

    # ------------------------------------------------------- certificates
    def issue_certificates(self) -> None:
        rng = self.rng
        hero = self.hero
        fixed: dict[str, list[datetime]] = {
            D.STORY_MULTI_REVISION: [datetime(2026, 7, 2, 11, 20), datetime(2026, 9, 5, 12, 0)],
            hero["SCHOLARSHIP"][0]: [datetime(2026, 7, 5, 10, 30)],
            hero["PREREQ"][0]: [datetime(2026, 7, 22, 15, 0)],
            hero["BAND"][0]: [datetime(2026, 8, 11, 11, 45)],
            hero["MINOR"][0]: [datetime(2026, 7, 30, 14, 10)],
            hero["SCHOLARSHIP"][1]: [datetime(2026, 10, 3, 10, 0)],
            hero["BAND"][1]: [datetime(2026, 9, 28, 16, 30)],
        }
        hero_all = {s for g in hero.values() for s in g}
        for st in self.students.values():
            if st.sid in fixed:
                dates = fixed[st.sid]
            elif st.sid in hero_all:
                dates = []
            else:
                dates = []
                if rng.random() < 0.7:
                    dates.append(datetime(2026, 6, 25, 11, 0) + timedelta(days=rng.randint(0, 150), minutes=rng.randint(0, 300)))
                    if rng.random() < 0.3:
                        dates.append(dates[0] + timedelta(days=rng.randint(10, 60)))
            for n, at in enumerate(sorted(dates)):
                self._certificate(st, n, at, rng.choice(PURPOSES))

    def _certificate(self, st: Student, n: int, at: datetime, purpose: str) -> None:
        standing = [s for (t, s) in st.standing_timeline if t <= at][-1]
        cert_id = f"CERT-2026-{st.num:04d}" + ("" if n == 0 else f"-{chr(ord('A') + n)}")
        document = {
            "cert_id": cert_id,
            "kind": "PROVISIONAL_TRANSCRIPT",
            "institution": D.INSTITUTION,
            "student_id": st.sid,
            "student_name": st.name,
            "program": st.program,
            "semester": D.SEMESTER,
            "exam_session": D.EXAM_SESSION,
            "grades": dict(standing["letters"]),
            "sgpa": f"{standing['sgpa']:.2f}",
            "cgpa": f"{standing['cgpa']:.2f}",
            "issued_at": iso(at),
        }
        doc_text = canonical_json(document)
        digest = sha256_hex(doc_text)
        self.g.node("Certificate", {
            "cert_id": cert_id,
            "student_id": st.sid,
            "kind": "PROVISIONAL_TRANSCRIPT",
            "purpose": purpose,
            "issued_at": iso(at),
            "content_hash": digest,
            "verify_slug": digest[:12],
            "status": "ISSUED",
            "document": doc_text,
        })
        self.g.rel("CERTIFIED_BY", standing["id"], cert_id, at=iso(at))

    # ------------------------------------------------------------ build
    def build(self) -> GraphBuilder:
        self.make_people()
        self.plant_marks()
        self.layout_batches()
        self.plan_disputes()  # may zero out marks for student-fault absences
        for st in self.students.values():
            self.g.node("Student", {
                "student_id": st.sid, "name": st.name, "program": st.program,
                "admission_batch": "2024", "category": st.category,
                "prior_credits": st.prior_credits, "prior_grade_points": st.prior_points,
            })
        self.write_original_batches()
        self.declare_results()
        self.apply_disputes()
        self.issue_certificates()
        for r in D.POLICY_RULES:
            self.g.node("PolicyRule", dict(r))
        self.g.node("EscrowPool", dict(D.ESCROW_POOL))
        return self.g


def build_cycle(seed: int = SEED) -> tuple[GraphBuilder, Cycle]:
    cycle = Cycle(seed)
    return cycle.build(), cycle


def write_payouts(conn) -> dict:
    """Compute every dispute's redress with the liability Cypher and record it in the graph."""
    rows = conn.execute(Q.LIABILITY.cypher, {"dispute_id": None}).fetchall()
    payload = [{
        "dispute_id": r["dispute_id"], "refund": r["refund"], "compensation": r["compensation"],
        "total": r["total"], "rule_ids": r["rule_ids"],
        "harms_text": ",".join(r["harms"]) or "NONE", "rules_text": ",".join(r["rule_ids"]),
    } for r in rows]
    conn.execute(Q.WRITE_PAYOUTS, {"rows": payload, "pool_id": D.ESCROW_POOL["pool_id"], "at": PAYOUTS_COMPUTED_AT})
    return {"payouts": len(payload), "total": sum(p["total"] for p in payload)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="store to write (.rl); replaced if it exists")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--no-seed-export", action="store_true", help="skip the web seed / fingerprint files")
    args = ap.parse_args(argv)
    graph, _ = build_cycle(args.seed)
    result = write_store(graph, args.out, finalize=write_payouts)
    out = Path(args.out)
    digest = file_sha256(out)
    out.with_suffix(".sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    report = {"store": str(out), "sha256": digest, "compacted": result["compacted"], **result["finalize"]}
    if not args.no_seed_export:
        seed = export_seed(out)
        fp = fingerprint(seed)
        out.with_suffix(".fingerprint").write_text(f"{fp}  graph content of {out.name}\n", encoding="utf-8")
        WEB_DATA.mkdir(parents=True, exist_ok=True)
        (WEB_DATA / f"{out.stem}.seed.json").write_text(canonical(seed), encoding="utf-8")
        (WEB_DATA / "queries.json").write_text(json.dumps(Q.as_json(), indent=1), encoding="utf-8")
        report.update(fingerprint=fp, nodes=len(seed["nodes"]), relationships=len(seed["relationships"]))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
