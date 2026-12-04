"""Domain constants for the synthetic exam cycle.

Everything here is fictional: the institution ("Kaveri Valley University"),
its ordinances, staff and students are generated. The rules are modelled on
the shape of published re-evaluation ordinances (fee refund on institute
fault, tiered compensation for material harm, nothing on student fault).
"""
from __future__ import annotations

INSTITUTION = "Kaveri Valley University (synthetic)"
CYCLE_ID = "KVU-2026-SPRING"
EXAM_SESSION = "MAY-2026"
SEMESTER = 4
CURRENCY = "INR"
REEVAL_FEE = 1000  # per paper, paid by the student on a self-filed dispute

# code -> (title, credits)
COURSES: dict[str, tuple[str, int]] = {
    "CS201": ("Data Structures & Algorithms", 4),
    "CS202": ("Discrete Mathematics", 3),
    "CS203": ("Computer Organization", 4),
    "CS204": ("Probability & Statistics for Computing", 4),
    "CS205": ("Operating Systems", 4),
    "HS201": ("Technical Communication", 2),
}
SEM_CREDITS = sum(c for _, c in COURSES.values())  # 21

# KVU Ordinance 9 grade scale: (min marks, letter, grade point)
GRADE_SCALE: list[tuple[int, str, int]] = [
    (90, "O", 10),
    (80, "A+", 9),
    (70, "A", 8),
    (60, "B+", 7),
    (50, "B", 6),
    (45, "C", 5),
    (40, "P", 4),
    (0, "F", 0),
]


def grade_for(marks: int) -> tuple[str, int]:
    for floor, letter, gp in GRADE_SCALE:
        if marks >= floor:
            return letter, gp
    raise ValueError(marks)


# Entitlements a semester standing (or a course grade) decides.
SCHOLARSHIP = {
    "key": "MERIT-2026-27",
    "title": "KVU Merit Scholarship 2026-27",
    "basis": "SGPA",
    "cutoff": 8.50,
    "value": 40000,
    "positive": "AWARDED",
    "negative": "NOT_AWARDED",
}
ADMISSION = {
    "key": "HONS-AI-2026",
    "title": "B.Tech Honours (AI) track admission",
    "basis": "CGPA",
    "cutoff": 8.00,
    "positive": "OFFERED",
    "negative": "NOT_OFFERED",
}
# Prerequisite chain: CS204 grade -> CS351 clearance -> CS451 clearance
PREREQS = [
    {
        "key": "CS351",
        "title": "Clearance for CS351 Machine Learning",
        "requires": "CS204 grade point >= 7 (B+)",
        "from_course": "CS204",
        "cutoff": 7,
        "positive": "CLEARED",
        "negative": "BLOCKED",
    },
    {
        "key": "CS451",
        "title": "Clearance for CS451 Advanced Machine Learning",
        "requires": "CS351 clearance",
        "from_prereq": "CS351",
        "cutoff": None,
        "positive": "CLEARED",
        "negative": "BLOCKED",
    },
]

# KVU Ordinance 14 (Re-evaluation & Redress). Compensation is tiered: a
# dispute gets the fee refund when its rules allow it, plus the single highest
# compensation tier among the harms the graph proves.
POLICY_RULES: list[dict] = [
    {
        "rule_id": "ORD14-2-REFUND",
        "ordinance_ref": "KVU Ord. 14 s.2",
        "title": "Re-evaluation fee refunded when the error is the institute's",
        "fault_type": "INSTITUTE",
        "harm_type": "ANY",
        "refund_fee": True,
        "compensation_amount": 0,
        "tier": 0,
        "effective_from": "2025-07-01",
    },
    {
        "rule_id": "ORD14-3-GRADE",
        "ordinance_ref": "KVU Ord. 14 s.3",
        "title": "Tier 1: published letter grade was wrong",
        "fault_type": "INSTITUTE",
        "harm_type": "GRADE_BAND",
        "refund_fee": True,
        "compensation_amount": 1000,
        "tier": 1,
        "effective_from": "2025-07-01",
    },
    {
        "rule_id": "ORD14-4-PREREQ",
        "ordinance_ref": "KVU Ord. 14 s.4",
        "title": "Tier 2: student wrongly blocked from a prerequisite-gated course",
        "fault_type": "INSTITUTE",
        "harm_type": "PREREQ",
        "refund_fee": True,
        "compensation_amount": 5000,
        "tier": 2,
        "effective_from": "2025-07-01",
    },
    {
        "rule_id": "ORD14-5-ADMISSION",
        "ordinance_ref": "KVU Ord. 14 s.5",
        "title": "Tier 3: student wrongly denied a track admission offer",
        "fault_type": "INSTITUTE",
        "harm_type": "ADMISSION",
        "refund_fee": True,
        "compensation_amount": 10000,
        "tier": 3,
        "effective_from": "2025-07-01",
    },
    {
        "rule_id": "ORD14-6-SCHOLARSHIP",
        "ordinance_ref": "KVU Ord. 14 s.6",
        "title": "Tier 4: student wrongly lost a merit scholarship",
        "fault_type": "INSTITUTE",
        "harm_type": "SCHOLARSHIP",
        "refund_fee": True,
        "compensation_amount": 20000,
        "tier": 4,
        "effective_from": "2025-07-01",
    },
    {
        "rule_id": "ORD14-7-STUDENT",
        "ordinance_ref": "KVU Ord. 14 s.7",
        "title": "Error traced to the student's own input: no refund, no compensation",
        "fault_type": "STUDENT",
        "harm_type": "ANY",
        "refund_fee": False,
        "compensation_amount": 0,
        "tier": 0,
        "effective_from": "2025-07-01",
    },
    {
        "rule_id": "ORD14-8-NOFAULT",
        "ordinance_ref": "KVU Ord. 14 s.8",
        "title": "Re-evaluation confirmed the original marks: fee retained",
        "fault_type": "NONE",
        "harm_type": "ANY",
        "refund_fee": False,
        "compensation_amount": 0,
        "tier": 0,
        "effective_from": "2025-07-01",
    },
    {
        "rule_id": "ORD14-9-BATCH",
        "ordinance_ref": "KVU Ord. 14 s.9",
        "title": "Systemic batch fault: every record in the batch is re-opened, fees waived",
        "fault_type": "INSTITUTE",
        "harm_type": "BATCH_ROLLUP",
        "refund_fee": True,
        "compensation_amount": 0,
        "tier": 0,
        "effective_from": "2025-07-01",
    },
]

ESCROW_POOL = {
    "pool_id": "ESCROW-FY2026-27",
    "fiscal_year": "2026-27",
    "allocated_amount": 250000,
    "currency": CURRENCY,
}

# Staff: 4 clerks, 4 evaluators, 3 verifiers, 1 controller (all fictional)
STAFF: list[dict] = [
    {"staff_id": "STF-C01", "name": "Meera Nair", "role": "CLERK", "dept": "Examinations Cell"},
    {"staff_id": "STF-C02", "name": "Arjun Rao", "role": "CLERK", "dept": "Examinations Cell"},
    {"staff_id": "STF-C03", "name": "Rohit Desai", "role": "CLERK", "dept": "Examinations Cell"},
    {"staff_id": "STF-C04", "name": "Kavya Menon", "role": "CLERK", "dept": "Examinations Cell"},
    {"staff_id": "STF-E01", "name": "Dr. Sunita Kulkarni", "role": "EVALUATOR", "dept": "Computer Science"},
    {"staff_id": "STF-E02", "name": "Dr. Vikram Sethi", "role": "EVALUATOR", "dept": "Computer Science"},
    {"staff_id": "STF-E03", "name": "Dr. Ananya Bose", "role": "EVALUATOR", "dept": "Mathematics"},
    {"staff_id": "STF-E04", "name": "Dr. Farhan Qureshi", "role": "EVALUATOR", "dept": "Humanities"},
    {"staff_id": "STF-V01", "name": "Prakash Joshi", "role": "VERIFIER", "dept": "Examinations Cell"},
    {"staff_id": "STF-V02", "name": "Nikhil Verma", "role": "VERIFIER", "dept": "Examinations Cell"},
    {"staff_id": "STF-V03", "name": "Lata Pillai", "role": "VERIFIER", "dept": "Examinations Cell"},
    {"staff_id": "STF-X01", "name": "Dr. Rajesh Iyengar", "role": "CONTROLLER", "dept": "Office of the Controller of Examinations"},
]

# The planted stories
HERO_BATCH = "BATCH-CS204-B3"
HERO_CLERK = "STF-C03"
HERO_VERIFIER = "STF-V02"
HERO_MODERATION = 6  # Board of Examiners moderation the raw upload missed
STORY_MULTI_REVISION = "STU-0142"
STORY_STALE_CERT = "CERT-2026-0142"
STORY_STUDENT_FAULT = "STU-0088"
STORY_MINOR_FAULT = "STU-0119"
