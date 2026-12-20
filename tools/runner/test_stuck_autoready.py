"""#4826: a stuck issue that only lacks ready-for-agent and has every triage part gets the label by code, no alarm; the rest alarms as today.
Run: python3 tools/runner/test_stuck_autoready.py (injected gh, tell and owner: no real sends)"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import calendar, json, sys
sys.argv.append("--dry-run")
import stuck as S

now = calendar.timegm((2026, 12, 19, 14, 0, 0, 0, 0, 0))
ACC = "goal\n\n## Acceptance\n- [ ] x works\n"
FULL = ["P2", "pack", "model:sonnet", "effort:medium"]
def I(n, labels, body=ACC, upd=8):
    return {"number": n, "title": f"t{n}", "state": "OPEN", "labels": labels, "body": body, "updatedAt": S.PK.iso(now - upd * 3600), "createdAt": S.PK.iso(now - 30 * 3600)}

# --- the pure check ---
ok = S.auto_ready_ok
assert ok(I(1, FULL))
assert ok(I(1, ["P1", "area:factory", "model:opus", "effort:high"])), "an area: label counts as the lane/area part"
assert not ok(I(1, FULL, body="no acceptance here")), "no Acceptance -> inbox"
assert not ok(I(1, ["pack", "model:sonnet", "effort:medium"])), "no P label -> inbox"
assert not ok(I(1, ["P2", "model:sonnet", "effort:medium"])), "no lane or area -> inbox"
assert not ok(I(1, ["P2", "pack", "effort:medium"])), "no model -> inbox"
assert not ok(I(1, ["P2", "pack", "model:sonnet"])), "no effort -> inbox"
for hold in ("needs-info", "needs-triage", "blocked", "owner-worker", "manual", "wontfix", "later", "ready-for-human"):
    assert not ok(I(1, FULL + [hold])), hold
assert not ok({}), "unknown issue -> inbox"

# --- tick: #20 auto-readied (no alarm), #21 (no Acceptance) and #22 (no P) still alarmed ---
issues = [I(20, list(FULL)), I(21, list(FULL), body="x"), I(22, ["pack", "model:sonnet", "effort:medium"])]
calls, told, logs = [], [], []
def gh(*a):
    calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in issues])
    if a[:2] == ("pr", "list"): return 0, "[]"
    return 0, ""
mem = {}
al = S.tick(gh=gh, tell=told.append, log=logs.append, now=now, questions=lambda: [], st=mem, mark=lambda k, t: True, owner=lambda t, silent=False: 1)
assert ("issue", "edit", "20", "--add-label", "ready-for-agent") in calls, calls
assert not any(c[:3] == ("issue", "edit", "21") or c[:3] == ("issue", "edit", "22") for c in calls), calls
assert [n for n, _ in al] == [21, 22], al
assert len(told) == 1 and "#21" in told[0] and "#22" in told[0] and "#20" not in told[0], told
assert any("auto-ready #20" in l for l in logs), logs
assert mem["auto_ready"] == [20]

# --- once per issue: stuck again later (label removed by someone) -> the alarm as today, no second write ---
calls.clear(); told.clear()
issues[:] = [I(20, list(FULL))]
al = S.tick(gh=gh, tell=told.append, log=logs.append, now=now + 700, questions=lambda: [], st=mem, mark=lambda k, t: True, owner=lambda t, silent=False: 1)
assert not any(c[:2] == ("issue", "edit") for c in calls), calls
assert [n for n, _ in al] == [20] and "#20" in told[0], (al, told)

# --- a failed label write -> the alarm as today, not marked done ---
def gh_fail(*a):
    if a[:2] == ("issue", "edit"): return 1, ""
    return gh(*a)
told.clear(); m2 = {"x": 1}         # non-empty: the saved state file is not loaded
al = S.tick(gh=gh_fail, tell=told.append, log=logs.append, now=now, questions=lambda: [], st=m2, mark=lambda k, t: True, owner=lambda t, silent=False: 1)
assert [n for n, _ in al] == [20] and m2["auto_ready"] == [], (al, m2)
print("test_stuck_autoready ok")
