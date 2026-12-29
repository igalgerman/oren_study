#!/usr/bin/env python3
"""#2602 Owner asks ledger: every owner chat message is split into items, each item is one ledger line (words, issue or answer, status);
an item with no issue and no answer after 10 min raises ONE alarm to the orchestrator; the inspector prints `asks: asked N, answered or filed N`
and a mismatch blocks its reply; a repeated ask is REPEAT, first in the queue with its first date; the watchdog tick catches a dropped item.
Synthetic data only. Run: python3 tools/runner/test_ask_ledger.py"""
import os, sys, tempfile, subprocess, json
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="ledger-runs-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ask_ledger as L

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

H = tempfile.mkdtemp(prefix="ledger-")
T0 = 1_700_000_000

# 1. a message is split into items; each item is one ledger line with the words, no issue/answer, status open
items = L.split_items("Make the clock bigger.\n- add a sound to the win screen\n2) why is the build slow?  Also fix the menu.")
check(items == ["Make the clock bigger.", "add a sound to the win screen", "why is the build slow?", "Also fix the menu."], f"split into items: {items}")
ids = L.add("Make the clock bigger.\n- add a sound to the win screen", home=H, now=T0)
led = L.load(H)
check(len(ids) == 2 and len(led["items"]) == 2, "two items -> two ledger lines")
it = led["items"][0]
check(it["words"] == "Make the clock bigger." and it["status"] == "open" and not it["issue"] and not it["answer"], f"line holds words, open, no issue/answer: {it}")
check(L.add("   \n\n", home=H, now=T0) == [], "an empty message adds nothing")

# 2. a closing step: issue number or answer -> done
a, b = ids
L.file_issue(a, 2610, home=H, now=T0 + 5)
L.answer(b, "done in chat: yes", home=H, now=T0 + 6)
led = L.load(H); byid = {i["id"]: i for i in led["items"]}
check(byid[a]["issue"] == 2610 and byid[a]["status"] == "done", "issue number closes the line")
check(byid[b]["answer"] and byid[b]["status"] == "done", "an answer closes the line")
check(L.counts(H) == (2, 2), f"counts after closing: {L.counts(H)}")

# 3. the count line and the gate: mismatch blocks, match passes
H3 = tempfile.mkdtemp(prefix="ledger3-")
x, y, z = L.add("one thing\nsecond thing\nthird thing", home=H3, now=T0)
ok, line = L.gate(H3)
check(not ok and "asked 3" in line and "answered or filed 0" in line, f"mismatch blocks: {ok} {line}")
L.file_issue(x, 1, H3, T0); L.answer(y, "ok", H3, T0)
ok, line = L.gate(H3); check(not ok and "asked 3" in line and "answered or filed 2" in line, f"still short: {line}")
L.file_issue(z, 2, H3, T0)
ok, line = L.gate(H3); check(ok and line == "asks: asked 3, answered or filed 3", f"match passes: {line}")
check("words" not in line and "thing" not in line, "the count line holds numbers only")

# 4. repeat: same words twice -> REPEAT, first date kept, first in the queue
H4 = tempfile.mkdtemp(prefix="ledger4-")
p, = L.add("fix the menu", home=H4, now=T0)
q, = L.add("another thing", home=H4, now=T0 + 100)
r, = L.add("  Fix the MENU!! ", home=H4, now=T0 + 200)
byid = {i["id"]: i for i in L.load(H4)["items"]}
check(byid[r]["repeat"] and byid[r]["first_at"] == T0 and byid[r]["repeat_of"] == p, f"repeat marked with the first date: {byid[r]}")
check(byid[p]["repeat"], "the first one is marked REPEAT too")
check(not byid[q]["repeat"], "a different ask is not a repeat")
qu = L.queue(H4)
check({qu[0]["id"], qu[1]["id"]} == {p, r} and qu[2]["id"] == q, f"repeats go first: {[i['id'] for i in qu]}")
check(L.render(H4).splitlines()[0].startswith("REPEAT"), "the queue text starts with the REPEAT item")
L.file_issue(p, 9, H4, T0 + 300)
check(all(i["id"] != p for i in L.queue(H4)), "a closed item leaves the queue")

# 5. alarm: no issue and no answer after 10 min -> ONE alarm line to the orchestrator, ids and counts only
H5 = tempfile.mkdtemp(prefix="ledger5-")
d1, d2 = L.add("dropped one\nhandled one", home=H5, now=T0)
L.file_issue(d2, 5, H5, T0 + 60)
check(L.due(L.load(H5), T0 + 9 * 60) == [], "9 min: quiet")
sent = []
got = L.tick(lambda who, t: sent.append((who, t)), home=H5, now=T0 + 11 * 60)
check(len(got) == 1 and sent and sent[0][0] == "orchestrator", f"watchdog tick catches the dropped item: {sent}")
check(d1 in sent[0][1] and "dropped one" not in sent[0][1] and "inspector" in sent[0][1], f"alarm names the id and the inspector, not the words: {sent}")
check(L.tick(lambda *a: sent.append(a), home=H5, now=T0 + 99 * 60) == [] and len(sent) == 1, "ONE alarm per item")
check(next(i for i in L.load(H5)["items"] if i["id"] == d1)["alarmed"], "the line is marked alarmed")

# a send that fails is retried on the next tick (item not marked)
H6 = tempfile.mkdtemp(prefix="ledger6-")
L.add("lost one", home=H6, now=T0)
def boom(w, t): raise OSError("hc down")
try: L.tick(boom, home=H6, now=T0 + 700)
except OSError: pass
check(len(L.tick(lambda *a: None, home=H6, now=T0 + 760)) == 1, "a failed send is retried next tick")

# the old/empty/garbage file reads without raising
Hg = tempfile.mkdtemp(prefix="ledger-g-"); (Path(Hg) / "ask_ledger.json").write_text("not json", encoding="utf-8")
check(L.load(Hg) == {"items": []} and L.counts(Hg) == (0, 0) and L.gate(Hg)[0], "garbage file reads as empty")

# 6. CLI: add / file / answer / check (exit 1 on mismatch) / unknown flag exits 2
def cli(*a):
    return subprocess.run([sys.executable, str(HERE / "ask_ledger.py"), *a], capture_output=True, text=True, env={**os.environ, "OREN_HOME": H3 + "-cli"})
r = cli("add", "ask one\nask two")
check(r.returncode == 0 and "asked" not in r.stdout and r.stdout.split(), f"cli add prints ids: {r.stdout!r} {r.stderr!r}")
r = cli("check"); check(r.returncode == 1 and "asked 2" in r.stdout, f"cli check mismatch exits 1: {r.returncode} {r.stdout!r}")
iid = r"".join(cli("add", "ask three").stdout.split())
r = cli("--bogus"); check(r.returncode == 2, "unknown flag exits 2")

# 7. the Stop hook: blocks only the inspector, only on a mismatch, never loops
HOOK = HERE.parent.parent / ".claude" / "hooks" / "ask_gate.py"
check(HOOK.exists(), "the Stop hook file exists")
if HOOK.exists():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ask_gate", HOOK); G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
    Hh = tempfile.mkdtemp(prefix="ledger-h-"); L.add("an open ask", home=Hh, now=T0)
    block = G.decide({"hook_event_name": "Stop"}, role="inspector", home=Hh)
    check(block and block.get("decision") == "block" and "asked 1" in block.get("reason", ""), f"inspector with an open item is blocked: {block}")
    check(G.decide({"hook_event_name": "Stop"}, role="orchestrator", home=Hh) is None, "other roles are never blocked")
    check(G.decide({"hook_event_name": "Stop", "stop_hook_active": True}, role="inspector", home=Hh) is None, "already continuing from this hook: no loop")
    Hk = tempfile.mkdtemp(prefix="ledger-k-")
    check(G.decide({"hook_event_name": "Stop"}, role="inspector", home=Hk) is None, "no open items: reply passes")

# 8. #5702: the hooks of the inspector's REAL start settings, run as Claude Code runs them for it: started in the parent folder of the checkout
import json, recover
H8 = tempfile.mkdtemp(prefix="ledger-5702-")
_cwd, _argv = recover.control_argv("inspector", str(HERE.parent.parent), "/pd", python=sys.executable)
_hooks = json.loads(_argv[_argv.index("--settings") + 1])["hooks"]
_tp = Path(H8) / "transcript.jsonl"
_tp.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": _argv[-1]}, "cwd": _cwd}) + "\n", encoding="utf-8")
def hook(event, **ev):
    """every command of the event that is not the Agent-only one -> [(exit code, stdout, stderr)]"""
    cmds = [h["command"] for g in _hooks.get(event, []) if g.get("matcher") != "Agent" for h in g["hooks"]]
    ev = {"hook_event_name": event, "session_id": f"t5702-{os.getpid()}", "transcript_path": str(_tp), "cwd": _cwd, **ev}
    env = {**os.environ, "OREN_HOME": H8, "CLAUDE_PROJECT_DIR": _cwd, "LANE_A_MARKS": str(Path(H8) / "marks")}
    runs = [subprocess.run(c, shell=True, cwd=_cwd, input=json.dumps(ev), capture_output=True, text=True, encoding="utf-8", env=env) for c in cmds]
    return [(r.returncode, r.stdout, r.stderr) for r in runs]
r = hook("UserPromptSubmit", prompt="make the map bigger")
check([i["words"] for i in L.load(H8)["items"]] == ["make the map bigger"], f"a new owner message reaches the asks ledger: {r} {L.load(H8)}")
r = hook("Stop")
check(len(r) == 1 and '"block"' in r[0][1] and "asked 1" in r[0][1], f"the ask gate blocks the reply of the inspector: {r}")
r = hook("PreToolUse", tool_name="Bash", tool_input={"command": "sleep 100"})
check([c for c, _, _ in r] == [2] and "#5345" in r[0][2], f"the guard holds a slow foreground command of the inspector: {r}")

# #3450 relayed messages and the Slack signature line are no owner asks; a typed ask still is
H3 = tempfile.mkdtemp(prefix="ledger-3450-")
check(L.add("ROY NACK a12 not allowed", home=H3, now=T0) == [] and L.add("Roy: please check PR 3593", home=H3, now=T0) == [], "relayed Roy text creates no item")
check(L.add("DOT TASK t1 idle\nsecond line", home=H3, now=T0) == [] and L.add("[from dot>inspector REQUEST x] do it", home=H3, now=T0) == [], "Dot / hc-tagged text creates no item")
check(L.add("Sent using Slack", home=H3, now=T0) == [] and L.load(H3)["items"] == [], "a signature line alone creates no item")
i1 = L.add("make the map bigger\n*Sent using* Slack", home=H3, now=T0)
check([x["words"] for x in L.load(H3)["items"]] == ["make the map bigger"], "the footer is stripped, the owner's words stay")
i2 = L.add("Sent using Slack", home=H3, now=T0 + 5); L.add("other ask\nSent using Slack", home=H3, now=T0 + 6)
check(not any(x.get("repeat") for x in L.load(H3)["items"]), "a signature line is never REPEAT")

# #5661 `merge`: the ledger of the other machine is added to this one: nothing here is overwritten, no entry twice, no secret comes in
KEY = "ghp_" + "a1B2" * 9
pc, srv = tempfile.mkdtemp(prefix="ledger-pc-"), tempfile.mkdtemp(prefix="ledger-srv-")
L.add("make the sun yellow", home=pc, now=T0); L.add("make the sun yellow", home=pc, now=T0 + 10); L.add(f"use {KEY} there", home=pc, now=T0 + 20)
L.file_issue("a1", 2610, home=pc)
L.add("a new ask on the server", home=srv, now=T0 + 500)
src = Path(pc) / "ask_ledger.json"
r = subprocess.run([sys.executable, str(HERE / "ask_ledger.py"), "merge", "-"], input=src.read_bytes(), capture_output=True, env={**os.environ, "OREN_HOME": srv})
check(r.returncode == 0 and b"added 3" in r.stdout and b"removed from a4" in r.stdout and KEY.encode() not in r.stdout + r.stderr and b"sun" not in r.stdout + r.stderr, f"merge from stdin, numbers only: {r.stdout} {r.stderr}")
got = L.load(srv)["items"]; by = {i["id"]: i for i in got}
check(len(got) == 4 and len(by) == 4 and got[0]["words"] == "a new ask on the server", f"the server's own entry stays, ids are new and unique: {got}")
suns = [i for i in got if i["words"] == "make the sun yellow"]
check(len(suns) == 2 and suns[0]["issue"] == 2610 and suns[0]["status"] == "done" and suns[1]["repeat_of"] == suns[0]["id"], f"the entries keep their state and their repeat link: {suns}")
check(KEY not in (Path(srv) / "ask_ledger.json").read_text(), "no token comes in")
check(L.merge(src.read_bytes(), home=srv) == 0 and len(L.load(srv)["items"]) == 4, "a second merge adds nothing")
r = subprocess.run([sys.executable, str(HERE / "ask_ledger.py"), "merge", "-"], input=b"not a ledger", capture_output=True, env={**os.environ, "OREN_HOME": srv})
check(r.returncode == 2 and len(L.load(srv)["items"]) == 4, f"a bad file changes nothing: {r.returncode}")

if fails: print(f"{len(fails)} failed"); sys.exit(1)
print("ask_ledger: all ok")
