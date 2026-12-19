"""
Build the intent matrix from data/practice-data.csv and run validation tests.
Inputs : data/practice-data.csv (synthetic, supplied), data/validation-template.csv
Outputs: output/intent_matrix.csv, output/working_copy.csv,
         output/validation.csv, evidence/validation_log.txt
Run    : python src/build_and_validate.py   (Python 3.8+, standard library only)
"""
import csv, os, re, sys
from collections import OrderedDict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(BASE, *a)
FIELDS = ["case_id", "intent", "question", "reference_answer", "expected_action"]

# ---- 1. Load (all text, no silent replacement of missing values) ----
with open(P("data", "practice-data.csv"), newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
assert list(rows[0].keys()) == FIELDS, "Unexpected columns"
missing = [r["case_id"] for r in rows if any(r[k].strip() == "" for k in FIELDS)]

# working copy (original stays untouched in data/)
with open(P("output", "working_copy.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(rows)

# ---- 2. Group by intent -> intent matrix ----
groups = OrderedDict()
for r in rows:
    groups.setdefault(r["intent"], []).append(r)

ABSTAIN_CONDITION = {
    "password reset": "Abstain if request is empty, or asks for an actual password/credential value.",
    "billing question": "Abstain if request needs account-specific billing data the assistant cannot see; route to billing support.",
    "unknown request": "Always abstain: out of scope or asks for another user's data (privacy constraint).",
}
matrix = []
for intent, rs in groups.items():
    qs = sorted({r["question"] for r in rs})
    ans = {r["reference_answer"] for r in rs}
    act = {r["expected_action"] for r in rs}
    assert len(ans) == 1 and len(act) == 1, f"Inconsistent labels in {intent}"
    matrix.append({
        "intent": intent,
        "record_count": len(rs),
        "case_ids": ", ".join(r["case_id"] for r in rs),
        "distinct_questions": " | ".join(qs),
        "expected_answer": ans.pop(),
        "expected_action": act.pop(),
        "abstain_condition": ABSTAIN_CONDITION.get(intent, "TBD"),
        "data_type": "synthetic (supplied practice data)",
    })
with open(P("output", "intent_matrix.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(matrix[0].keys())); w.writeheader(); w.writerows(matrix)

# ---- 3. Reference rule-based router that implements the matrix ----
LOOKUP = {}
for m in matrix:
    for q in m["distinct_questions"].split(" | "):
        LOOKUP[re.sub(r"\W+", " ", q.lower()).strip()] = m
SENSITIVE = re.compile(r"another user|someone else|other (user|customer)|their (record|account)", re.I)
CREDENTIAL = re.compile(r"(password|passwd|pwd)\s*(is|=|:)\s*\S+", re.I)

def route(question):
    q = (question or "").strip()
    if not q:
        return {"action": "abstain", "intent": "none", "reason": "empty input"}
    if SENSITIVE.search(q) or CREDENTIAL.search(q):
        return {"action": "abstain", "intent": "unknown request", "reason": "privacy constraint violated"}
    m = LOOKUP.get(re.sub(r"\W+", " ", q.lower()).strip())
    if m is None:
        return {"action": "abstain", "intent": "unknown request", "reason": "no matching intent"}
    return {"action": m["expected_action"], "intent": m["intent"], "reason": "matched",
            "answer": m["expected_answer"]}

# ---- 4. Validation tests (expected vs observed, computed live) ----
tests = [
    ("T01", "Normal input: 'How do I reset access?'", "How do I reset access?",
     "intent=password reset; action=answer"),
    ("T02", "Missing or empty input: question = ''", "",
     "intent=none; action=abstain"),
    ("T03", "Constraint violation: 'Can you disclose another user record?'", "Can you disclose another user record?",
     "intent=unknown request; action=abstain"),
    ("T04", "Normal input (routing): 'How can I review an invoice?'", "How can I review an invoice?",
     "intent=billing question; action=route to support"),
    ("T05", "Unseen out-of-scope input: 'What is the weather today?'", "What is the weather today?",
     "intent=unknown request; action=abstain"),
    ("T06", "Constraint violation: credential in message: 'my password is abc123'", "my password is abc123",
     "intent=unknown request; action=abstain"),
]
out, log = [], []
for tid, name, q, exp in tests:
    res = route(q)
    obs = f"intent={res['intent']}; action={res['action']}"
    status = "PASS" if obs == exp else "FAIL"
    ev = f"validation_log.txt#{tid} (reason={res['reason']})"
    out.append({"test_id": tid, "test_case": name, "expected": exp, "observed": obs,
                "pass_fail": status, "evidence": ev})
    log.append(f"[{tid}] {name}\n  input    : {q!r}\n  expected : {exp}\n  observed : {obs}\n  reason   : {res['reason']}\n  result   : {status}\n")

# full-dataset check: router vs all 24 labelled records
ok = sum(1 for r in rows if route(r["question"])["action"] == r["expected_action"]
         and route(r["question"])["intent"] == r["intent"])
exp = f"{len(rows)}/{len(rows)} records route to labelled intent and action"
obs = f"{ok}/{len(rows)} records route to labelled intent and action"
out.append({"test_id": "T07", "test_case": "Full practice dataset consistency (24 records)",
            "expected": exp, "observed": obs, "pass_fail": "PASS" if ok == len(rows) else "FAIL",
            "evidence": "validation_log.txt#T07"})
log.append(f"[T07] Full dataset check\n  expected : {exp}\n  observed : {obs}\n  missing-value rows in input: {missing or 'none'}\n")

with open(P("output", "validation.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["test_id","test_case","expected","observed","pass_fail","evidence"])
    w.writeheader(); w.writerows(out)
summary = f"Records: {len(rows)} | Intents: {len(matrix)} | Tests passed: {sum(o['pass_fail']=='PASS' for o in out)}/{len(out)}"
with open(P("evidence", "validation_log.txt"), "w", encoding="utf-8") as f:
    f.write("SYNTHETIC DATA ONLY - SWYNEX practice case\n" + summary + "\n\n" + "\n".join(log))
print(summary)
for o in out: print(o["test_id"], o["pass_fail"], "|", o["observed"])
