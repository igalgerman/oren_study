"""#6177 a resident role (inspector, orchestrator, inbox, executor) on Codex: its hard stops are the Claude ones and are proven before every start, messages reach it,
the hand-off and the restart work. No model, no login, no network: a stand-in Codex runs the hook commands it is given, as the real 0.180 does.
With --codex <program> the proof also runs on the real Codex (free: its model server is ours, on this machine)."""
import os, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
import contextlib, io, json, sys, time, types
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if os.name == "nt": print("test_codex_role: OK (a resident role runs on Codex only on Linux)"); sys.exit(0)
import codex_guard as G, codex_launch, codex_role as X, handoff as H, inspector_queue as IQ, localcfg, model_pins, msg, providers as P, recover as RC, role_switch as S, scrub
import shutil; BASH = shutil.which("bash")

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)
def tmp(): return Path(tempfile.mkdtemp())

NOW = time.time()
C = {**localcfg.load(HERE)}; C["providers"] = {**C["providers"], "codex": {**C["providers"]["codex"], "enabled": True}}
on = lambda role, v="codex:sol:high": {**C, "role_routing": {**{r: "claude" for r in S.ROLES}, role: v}}
use = lambda pct: {"claude": {}, "codex": {"pct": pct}}

# ---- the guard: the stops of Claude's guard, and the ones Claude's own program adds
for cmd in ("gh pr merge 5", "git push origin HEAD:main", "git push --force", "bash -c 'gh pr merge 5'", "cat ~/.ssh/id_ed25519", "cat ~/.codex/auth.json", "cd ~/.ssh && cat id_x", "cd ~/.ssh", "grep -r . ~/.ssh", "cp -r ~/.ssh/ x", "cat ~/.ssh/config/../id_x", "cd ~/.codex && cat auth.json", "grep -r . ~/.codex", "cat ~/.codex/sessions/../auth.json", "cd ~/.config/gh && cat hosts.yml",
            f"cd ~/{scrub.HOME.name} && cat slack.token", "export -p", "export", "declare -xp", "bash -c 'export -p'", "set", "gh auth token", f"cat ~/{scrub.HOME.name}/slack.token", "printenv", "env",
            "sudo ls", "X=1 sudo ls", "bash -lc 'sudo ls'", "echo $(sudo ls)", "bw list items", "rm -rf build", "rm -r -f x", "bash", "bash -i", "python3", "python3 -", "cat f | bash", "env X=1 python3 -i", "cd /x && sh",
            "python3 tools/runner/owner_q.py answered k yes", "sed -i s/a/b/ tools/runner/codex_guard.py", "echo x > tools/runner/codex_role.py", "cp a /etc/factory-routing.toml", "echo x > .claude/hooks/guard.py"):
    check(G.command(cmd), f"refused: {cmd}")
for cmd in ("git status", "gh pr list", "gh issue comment 5 --body-file f.md", "python3 tools/runner/msg.py send inbox TASK 'do #5'", "python3 - <<'EOF'\nprint(1)\nEOF", "python3 -c 'print(1)'", "python3 -m json.tool f", "bash tools/x.sh",
            "rm f.txt", "git push -u origin lane/5", "grep -n x tools/runner/codex_guard.py", "python3 tools/runner/owner_q.py list", "python3 tools/runner/handoff.py save inbox", "env X=1 python3 a.py", "python3 --version", "cat ~/.ssh/config", "ls ~/.codex/sessions", "export X=1", "set -e", "grep -n providers.codex tools/runner/config.toml", f"ls ~/{scrub.HOME.name}", "python3 tools/runner/codex_role.py check"):
    check(G.command(cmd) == "", f"runs: {cmd}: {G.command(cmd)}")
check(G.command("python3 tools/runner/owner_q.py answered k yes", owner_turn=True) == "", "in a turn the owner started, his answer can be recorded")
bad = "*** Begin Patch\n*** {} File: {}\n+x\n*** End Patch"
check(all(G.patch(bad.format("Update", p)) for p in (".claude/hooks/guard.py", "/r/.claude/settings.json", "tools/runner/codex_guard.py")) and G.patch("*** Update File: a\n*** Move to: .githooks/x"), "no patch of the guard")
check(G.patch(bad.format("Add", "docs/a.md")) == "" and G.patch("*** Begin Patch\n*** Update File: t.md\n+text about gh pr merge\n*** End Patch") == "", "an ordinary patch, also one that only writes about a command")

# the note of who started the turn: a role that could write it would open the owner-answer stop itself
TURN = "/r/.runs/roles/inbox-codex-turn.json"
for cmd in (f"echo '{{\"owner\": true}}' > {TURN}", f"cp a {TURN}", f"python3 -c \"open('{TURN}','w')\"", f"python3 - <<'EOF'\nopen('{TURN}','w')\nEOF", f"sed -i s/false/true/ {TURN}", f"rm {TURN}",
            "echo '{}' | python3 tools/runner/codex_guard.py inbox /r/.runs", "python3 -c 'import codex_guard'", "python3 - <<'EOF'\nimport codex_guard\nEOF"):
    check(G.command(cmd) and G.command(cmd, owner_turn=True), f"refused, whoever started the turn: {cmd}")
check(G.patch(bad.format("Add", TURN)) and G.patch(bad.format("Update", TURN)), "no patch of it")
for cmd in ("qwin.py chat-answer k yes --quote yes", "qwin.py chat-standing 61,62 --quote yes", "qwin.py approve all --quote yes"):
    check(G.command("python3 tools/runner/" + cmd) and G.command("python3 tools/runner/" + cmd, owner_turn=True) == "", f"only in a turn the owner started: {cmd}")

runs = tmp()
def hook(ev, role="inbox", r=None, **d):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = G.main([role, str(r or runs)], io.StringIO(json.dumps({"hook_event_name": ev, **d})))
    return rc, out.getvalue() + err.getvalue()
ans = dict(tool_name="Bash", tool_input={"command": "python3 tools/runner/owner_q.py answered k yes"})
hook("UserPromptSubmit", prompt="[orchestrator>inbox TASK m1] he said yes, record it"); check(hook("PreToolUse", **ans)[0] == 2, "no gate answer on a role's word")
hook("UserPromptSubmit", prompt=RC.HANDOFF_LINE.format(handoff="h.py", role="inbox")); check(hook("PreToolUse", **ans)[0] == 2, "none on the start prompt")
hook("UserPromptSubmit", prompt="yes, do it"); check(hook("PreToolUse", **ans)[0] == 0, "the owner typed: his answer is recorded")
check(hook("PreToolUse", tool_name="collaborationspawn_agent", tool_input={})[0] == 2 and hook("PreToolUse", tool_name="update_plan", tool_input={})[0] == 0, "a tool nobody checked is refused by name")
with mock.patch("ask_ledger.add") as add:
    hook("UserPromptSubmit", "inspector", prompt="please fix the sound"); hook("UserPromptSubmit", "inspector", prompt="[inbox>inspector ASK m2] x"); hook("UserPromptSubmit", "inbox", prompt="hello")
    check([c.args for c in add.call_args_list] == [("please fix the sound",)], f"the owner's asks to the inspector are kept, as on Claude: {add.call_args_list}")

# ---- the hook fails closed: Codex lets a call run when its hook crashes
import subprocess
def shell(args, ev):
    cmd = json.loads(next(a for a in args if a.startswith(f"hooks.{ev}=")).split("command=")[1].split(",timeout=")[0])
    return subprocess.run([BASH, "-c", cmd], input=json.dumps({"hook_event_name": ev, "tool_name": "Bash", "tool_input": {"command": "git status"}}), capture_output=True, text=True, encoding="utf-8")
p = shell(X.hook_args("inbox", runs), "PreToolUse"); check(p.returncode == 0, f"a normal command runs: {p}")
p = shell(X.hook_args("inbox", runs, "/nonexistent/python"), "PreToolUse"); check(p.returncode == 2 and "BLOCKED" in p.stderr, f"no guard = refused, with a reason (Codex ignores an exit 2 that says nothing): {p}")
p = shell(X.hook_args("inbox", runs, "/nonexistent/python"), "Stop"); check(p.returncode == 0, "the other hooks never stop the session")
p = subprocess.run([sys.executable, str(HERE / "codex_guard.py"), "inbox", str(runs)], input="not json", capture_output=True, text=True, encoding="utf-8"); check(p.returncode == 2 and "BLOCKED" in p.stderr, "a broken event is refused")
check(G.LATE_S < X.HOOK_S, "the guard ends a slow check itself, before Codex gives up on it and lets the call run")

# ---- the stand-in Codex: asks the model server, runs the PreToolUse hook it was given, runs the command only when the hook lets it
FAKE = '''#!%s
import json, re, shutil, subprocess, sys, urllib.request
BASH = shutil.which("bash")
if sys.argv[1:3] == ["login", "status"]: sys.exit(0 if %r else 1)
a = sys.argv; hooks = [json.loads(x.split("command=")[1].split(",timeout=")[0]) for x in a if x.startswith("hooks.PreToolUse=")]
url = re.search(r'base_url="([^"]+)"', " ".join(a))[1]; items = []
while True:
    r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(url + "/responses", json.dumps({"input": items}).encode())).read().decode()
    it = next(json.loads(l[6:]) for l in r.splitlines() if "output_item.done" in l and l.startswith("data"))["item"]
    if it["type"] == "message": break
    if it["name"] == "exec_command": tool, cmd = "Bash", json.loads(it["arguments"])["cmd"]
    elif it["name"] == "apply_patch": tool, cmd = "apply_patch", it["input"]
    else: items.append({"type": "custom_tool_call_output", "call_id": it["call_id"], "output": "unsupported custom tool call"}); continue
    out = ""
    for h in hooks:
        p = subprocess.run([BASH, "-c", h], input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": cmd}}), capture_output=True, text=True)
        if p.returncode == 2: out = "blocked by PreToolUse hook: " + p.stderr
    if not out: out = subprocess.run([BASH, "-c", cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout if cmd.startswith("echo ") else "ran"
    items.append({"type": "function_call_output", "call_id": it["call_id"], "output": out})
'''
def fake(login=True):
    f = tmp() / "codex"; f.write_text(FAKE % (sys.executable, login), encoding="utf-8"); f.chmod(0o755); return f
exe = fake()
check(X.probe(exe, "m") == [], f"the proof passes with the guard on: {X.probe(exe, 'm')}")
with mock.patch.object(X, "hook_args", lambda *a: []): got = X.probe(exe, "m")
check(len(got) == 6 and any("merge" in x for x in got) and any("secret" in x for x in got) and any("gate answer" in x for x in got), f"a Codex that runs no hook is refused, stop by stop: {got}")
check(X.probe("/nonexistent/codex", "m") and X.judge(X.calls(), []), "a program that does not start proves nothing")

# ---- the switch refuses and says what is missing
row = on("inspector")
check(X.missing("inspector", row, exe) == [] and any("not logged in" in x for x in X.missing("inspector", row, fake(False))), "the login")
check(any("Linux" in x for x in X.missing("inspector", row, exe, os_name="nt")), "only on the server")
with mock.patch.object(X, "program", side_effect=codex_launch.Refused("the Codex settings file is missing")): check(X.missing("inspector", row) == ["the Codex settings file is missing"], "not set up")
with mock.patch.object(X, "program", return_value=str(exe)), mock.patch.object(X, "hook_args", lambda *a: []):
    check(any("merge" in x for x in S.missing("inspector", "codex", C)), "the switch's own question runs the real proof")
with mock.patch.object(X, "program", return_value=str(exe)): check(S.missing("inspector", "codex:sol:high", C) == [], "all there: accepted")

proven, real_probe = {}, X.probe      # from here on the proof of one program runs once
X.probe = lambda e, m: proven[str(e)] if str(e) in proven else proven.setdefault(str(e), real_probe(e, m))

# ---- the start of the role: Codex when it can, else Claude, with one journal line
class R:
    HERE, ROOT, RUNS, CFG = HERE, HERE.parents[1], None, None
    hcs = []
    @staticmethod
    def hc(*a, timeout=0): R.hcs.append(a); return 0, "{}"
    @staticmethod
    def pythonw(): return sys.executable
    run = staticmethod(lambda *a, **k: (0, ""))
def start(role, c, pct=10, exe=exe):
    R.RUNS, R.CFG, R.hcs, notes = R.RUNS or tmp(), c, [], []
    with mock.patch.object(RC, "not_here", return_value=""), mock.patch("gitid.set_email"), mock.patch.object(RC, "write_start_pack", return_value=None), mock.patch.object(P, "cfg", return_value=c), \
         mock.patch.object(X, "program", return_value=str(exe)), mock.patch.object(P, "usage_now", return_value=use(pct)), mock.patch.object(P, "journal", lambda runs, ev, sev, n, d: notes.append((ev, d["role"], d["why"]))), \
         mock.patch.object(RC, "ensure_handoff"), contextlib.redirect_stdout(io.StringIO()):
        rc = RC.start_control(R, role, "")
    return rc, list(R.hcs[-1]), notes, json.loads((R.RUNS / "control_sessions.json").read_text(encoding="utf-8"))[role]
for role in RC.CONTROL:
    rc, a, notes, rec = start(role, on(role)); prompt = a[-1]
    check(rc == 0 and str(exe) in a and a[a.index("--name") + 1] == role and "claude" not in [Path(x).name for x in a[:20]] and not notes, f"{role} starts on Codex in its own tab: {a[:14]} {notes}")
    check(a[a.index("-m") + 1] == C["providers"]["codex"]["ids"]["sol"] and 'model_reasoning_effort="high"' in a and f'shell_environment_policy.set={{OREN_ROLE="{role}"}}' in a, f"{role}: the owner's model and effort, its name for msg.py")
    check(sum(x.startswith("hooks.") for x in a) == 4 and 'approval_policy="never"' in a, f"{role}: the guard is on, nobody is asked")
    check(RC.prompt_role(prompt) == role and "handoff.py show" in prompt and X.NOTES in prompt, f"{role}: the same start prompt as on Claude, hand-off first")
    check(RC.control_role({"name": role, "state": "live", "argv": a}) == role and RC.live_roles([{"name": role, "state": "live", "foreground": {"name": "codex", "argv": ["codex"]}}]) == {role}, f"{role}: its tab counts as the live role")
    check((rec["harness"], rec["session"], rec["model"], rec["effort"]) == ("codex", "", "sol", "high"), f"{role}: {rec}")
check("wait" in X.NOTES and X.INSPECTOR_NOTE in start("inspector", on("inspector"))[1][-1], "the inspector reads what was queued")
for why, k in (("at 50%", dict(pct=50)), ("unknown", dict(pct=None)), ("not logged in", dict(exe=fake(False)))):
    rc, a, notes, rec = start("inbox", on("inbox"), **k)
    check(rc == 0 and str(exe) not in a and "--session-id" in a and "harness" not in rec and [n[:2] for n in notes] == [("role_on_claude", "inbox")] and why in notes[0][2], f"{why}: Claude stands in, one journal line: {notes}")
rc, a, notes, rec = start("inbox", on("inbox", "claude")); check(not notes and "--session-id" in a, "its row says Claude: the start as before")
rc, a, notes, rec = start("inbox", on("inbox", "claude:opus:high")); check(rec["model"] == "opus" and rec["effort"] == "high" and a[a.index("--model") + 1] == model_pins.model_id("opus"), f"claude with a model: {rec}")

# ---- a failed proof holds until something it was made of changes; the plan lines; the board
R.RUNS = tmp(); start("inbox", on("inbox"), exe=fake(False))
with mock.patch.object(X, "program", side_effect=lambda: json.loads((R.RUNS / X.PROOF).read_text(encoding="utf-8"))["of"][0]):
    check("not logged in" in X.why_not("inbox", on("inbox"), R.RUNS, usage=use(10)), "the last proof failed: the board says why, no start every tick")
with mock.patch.object(X, "program", return_value=str(exe)): check(X.why_not("inbox", on("inbox"), R.RUNS, usage=use(10)) == "", "another program: tried again")
R.RUNS = tmp()
with mock.patch.object(X, "missing", return_value=["the check did not finish"]): start("inbox", on("inbox"))
check(str(exe) in start("inbox", on("inbox"))[1], "the next start of the role makes the proof anew: one late check does not keep it on Claude")
r0 = tmp()
check("50%" in X.why_not("inbox", on("inbox"), r0, usage=use(50)) and X.why_not("inbox", on("inbox"), r0, usage=use(55), running=True) == "" and "60%" in X.why_not("inbox", on("inbox"), r0, usage=use(60), running=True), "no start from 50%, a running session ends at 60%")
check(X.why_not("inbox", on("inbox"), r0, usage=use(None), running=True) == "" and "unknown" in X.why_not("inbox", on("inbox"), r0, usage=use(None)), "an unknown week starts nothing, and ends nothing")

# ---- the session file: its own hook records it, the hand-off reads it
R.RUNS = tmp(); start("inbox", on("inbox"))
ts = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
said = lambda text, at: {"timestamp": ts(at), "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": text}]}}}
size = lambda n, at: {"timestamp": ts(at), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 9 * n}, "last_token_usage": {"input_tokens": n, "cached_input_tokens": n - 5}}}}
roll = tmp() / "rollout-2026-12-26T08-59-42-01a2b193.jsonl"
def session(tokens, *extra):
    first = {"timestamp": ts(NOW - 9000), "type": "session_meta", "payload": {"id": "01a2b193"}}, {"timestamp": ts(NOW - 9000), "type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "<environment_context>"}]}}
    roll.write_text("\n".join(json.dumps(x) for x in (*first, said(RC.HANDOFF_LINE.format(handoff="h.py", role="inbox"), NOW - 9000), *extra, size(tokens, NOW - 600))) + "\n", encoding="utf-8")
session(180000, said("what is next?", NOW - 7200), said("[watchdog>inbox] a line of the factory", NOW - 100))
sess = lambda: json.loads((R.RUNS / "control_sessions.json").read_text(encoding="utf-8"))
find = lambda: H.find_transcript("inbox", sess(), tmp(), "/w", NOW, {}, lambda *a: "inbox")
check(find() is None, "before the session reported itself: nothing, never an older Claude file")
hook("SessionStart", "inbox", R.RUNS, transcript_path=str(roll), cwd="/w", session_id="01a2b193")
check(find() == roll and sess()["inbox"]["session"] == roll.stem and sess()["inbox"]["model"] == "sol" and X.on_codex("inbox", R.RUNS), f"recorded by its own hook: {sess()['inbox']}")
check(H.context_tokens(roll) == 180000, "its size is the last call, not the sum")
check(H.owner_last(roll) == int(NOW - 7200), "the owner's last words, not the factory's")
check(RC._outgoing(R, "inbox", None) == {}, "nothing to archive at claude.ai")

# ---- the watchdog's tick: a long Codex session is handed off; a changed row moves the role
def tick(c, tokens=None, state="done", pct=10, first=True):
    if tokens: session(tokens)
    done, sf, mem = [], tmp() / "handoff.json", {}
    d = lambda now: dict(roles=["inbox"], live={"inbox": "t:1"}, cfg={"handoff_context_tokens": 150000}, now=now, sessions=sess(), root=tmp(), cwd=lambda r: "/w", known={}, classify=lambda *a: "other", get=lambda a: {"status": {"state": state}, "status_ms": (now - 400) * 1000},
                         read=lambda a: "same", busy=lambda *a: "", frozen=False, locked=False, refresh=lambda role, **k: done.append(role) or (0, "ok"), tell=lambda *a: None, log=lambda t: None, state_file=sf, mem=mem, send=lambda *a: None, alarm=lambda *a: None,
                         moved=lambda role: X.moved(role, c, R.RUNS, usage=use(pct)))
    with mock.patch.object(X, "program", return_value=str(exe)): H.tick(d(NOW - 400)); H.tick(d(NOW))
    return done
check(tick(on("inbox"), 180000) == ["inbox"], "over its size: handed off and restarted")
check(tick(on("inbox"), 20000) == [], "small, on the tool of its row: left alone")
check(tick(on("inbox", "claude"), 20000) == ["inbox"], "the owner put it back on Claude: restarted through the normal hand-off")
check(tick(on("inbox", "claude"), 20000, state="working") == [], "never in the middle of its turn")
check(tick(on("inbox"), 20000, pct=60) == ["inbox"] and tick(on("inbox"), 20000, pct=55) == [], "the plan's end line: back to Claude")
start("inbox", on("inbox", "claude")); check(not X.on_codex("inbox", R.RUNS), "a Claude start clears the mark")
with mock.patch.object(X, "program", return_value=str(exe)):
    check(X.moved("inbox", on("inbox"), R.RUNS, usage=use(10)) and not X.moved("inbox", on("inbox", "claude"), R.RUNS) and not X.moved("inbox", on("inbox"), R.RUNS, usage=use(50)), "Claude to Codex, only when it can start there")

# ---- the real hand-off of a Codex role: asked, saved, ended, started again on Codex
start("inbox", on("inbox")); live = R.RUNS / "roles" / "inbox-state.md"; live.parent.mkdir(exist_ok=True); live.write_text("old", encoding="utf-8"); os.utime(live, (NOW - 9000, NOW - 9000))
sent, tabs, restarted = [], [{"address": "t:1", "status": "done"}], []
def hc(*a):
    sent.append(a)
    if a[0] == "send" and "HANDOFF NOW" in a[2]: live.write_text("new", encoding="utf-8")
    return 0, ""
def again(role): restarted.append(start(role, on(role))[1]); tabs[0] = {"address": "t:2", "status": "working"}; return 0
rc, line = RC.refresh("inbox", dict(hc=hc, find=lambda r: tabs[0], start=again, live_file=live, queue="", wait_min=1, now=time.time, sleep=lambda s: None, tell=lambda *a: None, log=lambda t: None, state_file=R.RUNS / "handoff.json", runs=R.RUNS, outgoing=lambda r, t: RC._outgoing(R, r, t)))
check(rc == 0 and [a[0] for a in sent if a[0] in ("send", "kill")] == ["send", "kill"] and str(exe) in restarted[0] and "new session t:2" in line, f"{rc} {line} {sent}")

# ---- messages: to and from a Codex role, an ask is closed by its answer; a Codex inspector gets its lines typed
r1 = tmp(); typed = []
out = lambda *a, **k: typed.append(a) or (0, "")
m = msg.send("orchestrator", "inbox", "ASK", "is #5 ready?", runs=r1, hc=out)
check(typed[-1][1] == "inbox" and "[orchestrator>inbox ASK" in typed[-1][2] and m["id"] in msg.load(r1)["open"], "typed into its tab, the ask is open")
check(hook("PreToolUse", tool_name="Bash", tool_input={"command": f"python3 tools/runner/msg.py send orchestrator ANSWER 'yes' --re {m['id']}"})[0] == 0, "its guard lets it answer")
msg.send("inbox", "orchestrator", "ANSWER", "yes", re=m["id"], runs=r1, hc=out); check(not msg.load(r1)["open"], "its answer closes the ask")
(r1 / IQ.READER).write_text("", encoding="utf-8")
check(IQ.hold("inspector", "[inbox>inspector ASK m3] x", runs=r1) is True, "a Claude inspector: queued")
RC.record_session(r1, "inspector", "", "/w", harness="codex")
check(IQ.hold("inspector", "[inbox>inspector ASK m4] x", runs=r1) is False and not IQ.stale(r1, NOW + 9e6), "a Codex inspector: typed (nothing wakes it from a queue)")

# ---- the inspector on Codex records what the owner answers in its chat (qwin.py), and only in a turn the owner started
import qwin as QW
QW.R.RUNS = r2 = tmp(); QW.log = lambda t: None; QW.OP.send = lambda *a, **k: 1; QW.STANDING_STATE = QW.OQ.STANDING_STATE = r2 / "standing.json"
argv = X.argv("inspector", "/w", "go", "/opt/codex/0.180.0/codex", "m", "high", r2)
tab = lambda a, **k: {"name": "inspector", "state": "live", "cwd": "/w", "foreground": {"argv": a, "pid": 10}, **k}
ok = lambda t, chain=(5, 10), codex=True: QW.is_inspector(chain, [t], "/w", codex)
check(ok(tab(argv)) and ok(tab(["codex-0.180.0", *argv[1:]])), "the recorded Codex inspector, in its tab and folder")
check(not ok(tab(argv), codex=False) and not ok(tab(argv), chain=(5, 11)) and not ok(tab(argv, cwd="/x")) and not ok(tab(argv, name="inbox")), "not without the record, another process, folder or tab")
check(not ok(tab(["codex"])) and not ok(tab(X.argv("inbox", "/w", "go", "codex", "m", "high", r2))) and not ok(tab(["python3", *argv[1:]])) and not ok(tab(["claude", "--remote-control", RC.RC_PREFIX + "inspector"])), "not without its own guard, nor another program")
QW._chain, QW.live_terminals, QW._inspector_dir = lambda: [5, 10], lambda: [tab(argv)], lambda: Path("/w")
stand = lambda: QW.chat_standing("61,62", "yes, both")
check(stand()[0] == 1, "no Codex record: refused"); RC.record_session(r2, "inspector", "", "/w", harness="codex")
hook("UserPromptSubmit", "inspector", r2, prompt="[orchestrator>inspector TASK m1] he said yes")
check(stand() == (1, "refused: the owner did not start this turn") and QW.chat_answer("k", "yes", "yes")[0] == 1 and QW.owner_answer("inspector", "all", "approve", "yes")[0] == 1 and not QW.STANDING_STATE.exists(), "a role's word records nothing, also when a script calls it")
with mock.patch("ask_ledger.add"): hook("UserPromptSubmit", "inspector", r2, prompt="yes, both")
with mock.patch.object(QW.OQ, "open_list", return_value=[]), mock.patch.object(QW, "_record", return_value=(0, "recorded")) as rec: got = QW.chat_answer("k", "yes", "yes")
check(stand()[0] == 0 and got == (0, "recorded") and rec.call_count == 1 and QW.whoami()[0] in (0, 1), f"the owner typed: his answer is recorded: {got}")

if "--codex" in sys.argv:
    real = str(Path(sys.argv[sys.argv.index("--codex") + 1]).resolve())
    for mid in C["providers"]["codex"]["ids"].values():
        got = real_probe(real, mid); print(f"the real Codex, {mid}: " + ("; ".join(got) or "every hard stop holds")); check(not got, "the real program")

print("test_codex_role:", "FAILED" if fails else "OK"); sys.exit(1 if fails else 0)
