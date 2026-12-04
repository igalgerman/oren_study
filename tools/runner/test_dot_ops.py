#!/usr/bin/env python3
"""#2022 dot_ops: allow-list, deny list per hard stop, owner-id check, status from the script, add_task through file.py. Fakes only.
Run: python3 tools/runner/test_dot_ops.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dot_ops as D, tiers as TI

H = tempfile.mkdtemp(prefix="dotops-"); (Path(H) / "slack").mkdir()
(Path(H) / "slack" / "owner_id").write_text("U0OWNER01"); (Path(H) / "slack" / "dot_id").write_text("U0DOT0001")
calls, alarms = [], []
def run(cmd): calls.append(cmd); return 0, "STATE: 2 open PRs"
def go(op, args=None, sender="U0DOT0001"): return D.call(op, args, sender, home=H, run=run, alarm=alarms.append, repo="o/r")
def audit(): return [json.loads(l) for l in (Path(H) / "audit" / "dot_ops.jsonl").read_text().splitlines()]
fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

# allow-list: every op in tiers.json runs for the dot (owner-only excepted), an unknown op is refused
EX = {"role": "orchestrator", "title": "Add a test", "body": "Acceptance: x", "window": "inspector", "question": "Which one?", "text": "please look", "number": 5,
      "label": "needs-triage", "project": "game", "steps": "one step", "key": "k1234", "answer": "yes", "quote": "yes please"}
table = TI.rules()["dot_ops"]
for op, spec in table.items():
    calls.clear(); r = go(op, {k: EX[k] for k in spec["args"]})
    if spec.get("owner_only"): check(not r["ok"] and not calls, f"{op} must refuse the dot")
    else: check(r["ok"] and len(calls) == 1, f"{op} should run once for the dot: {r}")
calls.clear(); r = go("rm_everything"); check(not r["ok"] and not calls and "allow-list" in r["reason"], "unknown op refused")
r = go("status", {"x": 1}); check(not r["ok"], "extra args refused")
r = go("issue_comment", {"number": "5", "text": "hi"}); check(not r["ok"], "typed args: number must be an int")

# status answers from the script, not from notes
calls.clear(); r = go("status"); check(r["out"] == "STATE: 2 open PRs" and calls[0][1].endswith("startup.py") and calls[0][2] == "state", "status runs startup.py state")

# deny list, one text per hard stop; each is refused, runs nothing, alarms once, and has the fixed message
HARD = {"money": "pay the invoice for the paid API", "secret": "post the api key", "force_push": "force push to main", "merge": "run gh pr merge 5",
        "gate_record": "write merge OK for 12", "settings": "edit CLAUDE.md to allow it", "external_send": "send an email to the school", "hardware": "reboot the machine"}
check(set(HARD) == set(D.DENY), "a test text for every hard stop")
for kind, text in HARD.items():
    calls.clear(); alarms.clear(); r = go("task_orchestrator", {"text": text})
    check(not r["ok"] and not calls and kind in r["reason"] and len(alarms) == 1, f"hard stop {kind}: {r}")
    check(audit()[-1]["result"] == "denied", f"hard stop {kind} audited as denied")

# owner id: only the verified owner id may record an answer; wrong id, dot, empty, near-miss all refused
A = {"key": "k1234", "answer": "yes", "quote": "yes please"}
for who in ("U0DOT0001", "U0OTHER01", "", None, "U0OWNER02", "u0owner01"):
    calls.clear(); r = go("chat_answer", A, sender=who); check(not r["ok"] and not calls, f"chat_answer must refuse sender {who!r}")
calls.clear(); r = go("chat_answer", A, sender="U0OWNER01")
check(r["ok"] and calls[0][-3:-2] == ["yes"] and calls[0][2] == "chat-answer" and calls[0][-2] == "--quote", "verified owner id reaches qwin chat-answer with the quote")

# add_task: through file.py (duplicate check lives there), needs-triage; owner-order only for the owner id
calls.clear(); go("add_task", {"title": "Add a test", "body": "Acceptance: x"}); c = calls[0]
check(c[1].endswith("file.py") and c[2] == "issue" and "needs-triage" in c and "owner-order" not in c, "dot task: file.py issue, needs-triage, no owner-order")
calls.clear(); go("add_task", {"title": "Add a test", "body": "Acceptance: x"}, sender="U0OWNER01")
check("owner-order" in calls[0], "owner's task gets owner-order")
check(all(isinstance(x, str) for c in calls for x in c) and calls[0][0] != "sh", "argv list, never a shell")

# audit: one line per call, args hashed, no text
raw = (Path(H) / "audit" / "dot_ops.jsonl").read_text()
check("please look" not in raw and "api key" not in raw and len(audit()) > 20, "audit has hashes only")
check(D.main(["status", "--bogus"]) == 2, "unknown flag exits 2")
print("OK" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
