#!/usr/bin/env python3
"""#2022 dot_ops: allow-list, deny list per hard stop, gate-label deny, no spoofable owner path, status from the script, add_task through file.py. Fakes only.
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
def go(op, args=None): return D.call(op, args, home=H, run=run, alarm=alarms.append, repo="o/r")
def audit(): return [json.loads(l) for l in (Path(H) / "audit" / "dot_ops.jsonl").read_text().splitlines()]
fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

# allow-list: every op in tiers.json runs for the dot an unknown op is refused
EX = {"role": "orchestrator", "title": "Add a test", "body": "Acceptance: x", "window": "inspector", "question": "Which one?", "text": "please look", "number": 5,
      "label": "needs-triage", "project": "game", "steps": "one step", "key": "k1234", "answer": "yes", "quote": "yes please"}
table = TI.rules()["dot_ops"]
for op, spec in table.items():
    calls.clear(); r = go(op, {k: EX[k] for k in spec["args"]})
    check(r["ok"] and len(calls) == 1, f"{op} should run once for the dot: {r}")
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

# no spoofable owner path (review of #2037): the dot passes no sender id, so nothing counts as the owner's word
check("chat_answer" not in table and not any(sp.get("owner_only") for sp in table.values()), "no owner-only op on the dot allow-list")
calls.clear(); r = go("chat_answer", {"key": "k1234", "answer": "yes", "quote": "yes please"}); check(not r["ok"] and not calls, "chat_answer is not an op (refused for everyone)")
check(D.main(["status", "--sender", "U0OWNER01"]) == 2, "--sender is an unknown flag now (a made-up id cannot be passed)")

calls.clear(); r = go("issue_label", {"number": 5, "label": "Owner-Merge"}); check(not r["ok"] and not calls, "a case trick on a gate label is refused too")
# gate labels: add or remove of any gate label is a hard stop (Tier R: owner-merge would let the runner merge without the owner's OK)
for lab in sorted(D.GATE_LABELS):
    for op in ("issue_label", "issue_unlabel"):
        calls.clear(); alarms.clear(); r = go(op, {"number": 5, "label": lab})
        check(not r["ok"] and not calls and "gate_label" in r["reason"] and len(alarms) == 1, f"{op} {lab} must be a hard stop: {r}")
calls.clear(); r = go("issue_label", {"number": 5, "label": "needs-triage"}); check(r["ok"] and calls, "an ordinary label still works")

# add_task: through file.py (duplicate check lives there), needs-triage, never owner-order
calls.clear(); go("add_task", {"title": "Add a test", "body": "Acceptance: x"}); c = calls[0]
check(c[1].endswith("file.py") and c[2] == "issue" and "needs-triage" in c and "owner-order" not in c, "dot task: file.py issue, needs-triage, no owner-order")
check(all(isinstance(x, str) for c in calls for x in c) and calls[0][0] != "sh", "argv list, never a shell")

# audit: one line per call, args hashed, no text
raw = (Path(H) / "audit" / "dot_ops.jsonl").read_text()
check("please look" not in raw and "api key" not in raw and len(audit()) > 20, "audit has hashes only")
check(D.main(["status", "--bogus"]) == 2, "unknown flag exits 2")
# #2126 daily summary: counts only, nothing from the log, silent on an empty day
import time as _t
SH = tempfile.mkdtemp(); sent = []
(Path(SH) / "audit").mkdir()
now = _t.time(); day = _t.strftime("%Y-%m-%d", _t.localtime(now))
rows = [{"at": now, "op": "status", "args": "SECRETHASH1", "result": "done", "why": "ok"}, {"at": now, "op": "notes_board", "args": "h2", "result": "done", "why": "ok"},
        {"at": now, "op": "add_task", "args": "h3", "result": "done", "why": "Alice wrote this"}, {"at": now, "op": "status", "args": "h4", "result": "denied", "why": "DENIED: Bob"},
        {"at": now - 3 * 86400, "op": "status", "args": "old", "result": "done", "why": "old"}]
(Path(SH) / "audit" / "dot_ops.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
line = D.daily_summary(day, SH, send=sent.append)
check(line == f"Dot ops {day}: 2 status answers, 1 tasks added, 1 requests refused." and sent == [line], "summary is counts only: " + line)
check(not any(w in line for w in ("Alice", "Bob", "SECRETHASH1", "wrote", "DENIED")), "no text, names or hashes from the log")
sent.clear(); EH = tempfile.mkdtemp()
check(D.daily_summary(day, EH, send=sent.append) == "" and not sent, "empty day (no log) sends nothing")
check(D.daily_summary("2001-01-01", SH, send=sent.append) == "" and not sent, "a day with no rows sends nothing")
print("OK" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
