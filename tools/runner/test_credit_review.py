"""#1460 API credit review lane: off switch, used-up fallback, restart, key handling, budget, ledger. Run: python3 tools/runner/test_credit_review.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-apicredit-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()                       # #1161: never the real gh
import json, re, asyncio, time
from pathlib import Path
from types import SimpleNamespace as NS
try: import claude_agent_sdk                       # CI's tools job has no SDK: a stand-in with the same option names keeps the options test running
except ImportError:
    import sys, types
    _m = types.ModuleType("claude_agent_sdk"); _m.ClaudeAgentOptions = lambda **kw: NS(**kw); sys.modules["claude_agent_sdk"] = _m
import credit_review as A

KEY = "sk-ant-test-SECRET-123"
tmp = Path(tempfile.mkdtemp(prefix="apic-"))
kf = tmp / "anthropic_key"; kf.write_text(KEY + "\n", encoding="utf-8")
ENV = {"OREN_API_KEY_FILE": str(kf)}
ON = {"credit_review": {"enabled": True, "autoreload_off_confirmed": True, "retry_minutes": 60, "max_budget_usd": 2.5}}
T0 = 1_800_000_000
GOOD = "Looks fine.\nTEST: T1\nREAD: diff=ok issue=ok gate=ok\nVERDICT: PASS"

def runs(): return tempfile.mkdtemp(prefix="apic-runs-", dir=tmp)
def rows(r):
    p = Path(r) / "credit_review_ledger.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

# fake SDK streams (same message class names the collector looks at)
class AssistantMessage:
    def __init__(s, text="", error=None): s.content = [NS(text=text)] if text else []; s.error = error
class ResultMessage:
    def __init__(s, result="", is_error=False, cost=0.4, turns=7, errors=None): s.result, s.is_error, s.total_cost_usd, s.num_turns, s.errors = result, is_error, cost, turns, errors
def stream(*msgs, boom=None):
    calls = []
    async def q(prompt, options):
        calls.append((prompt, options))
        for m in msgs: yield m
        if boom: raise boom
    q.calls = calls
    return q

def go(q, r, now=T0, cfg=ON, env=ENV):
    return A.review(1460, 5, "PROMPT", ".", "opus", "high", cfg, env=env, now=now, runs=r, query_fn=q)

# 1. switch off: nothing is called, nothing is written (config off / owner has not confirmed auto-reload / no key)
for cfg, env, why in [({}, ENV, "config credit_review.enabled"),
                      ({"credit_review": {"enabled": True}}, ENV, "auto-reload"),
                      (ON, {"OREN_API_KEY_FILE": str(tmp / "nokey")}, "no key file")]:
    r = runs(); q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))
    assert go(q, r, cfg=cfg, env=env) is None and not q.calls and not rows(r), (cfg, env)
    assert why in A.off_reason(cfg, env), A.off_reason(cfg, env)
assert A.off_reason(ON, ENV) == ""

# 2. a complete review comes back as (comment, VERDICT line); one ledger line; the key only in the call's env, never in state/ledger/os.environ
r = runs(); q = stream(AssistantMessage("part"), ResultMessage(GOOD))
assert go(q, r) == (GOOD, "VERDICT: PASS")
assert os.environ.get(A.KEY_ENV) is None and KEY not in json.dumps(os.environ.copy().values().__repr__())
assert len(rows(r)) == 1 and rows(r)[0]["status"] == "ok" and rows(r)[0]["issue"] == 1460 and rows(r)[0]["cost_usd"] == 0.4, rows(r)
assert KEY not in (Path(r) / "credit_review_ledger.jsonl").read_text(encoding="utf-8")
assert not A.cooling(ON, T0 + 1, r)                                        # a good run never starts the cool-down

# 2b. #5109: the SDK's bundled CLI only knows the old models, so the options point at the INSTALLED claude (never the bundled one); no call is made
def tree(*files):
    d = Path(tempfile.mkdtemp(prefix="cli-", dir=tmp))
    for f in files: (d / f).parent.mkdir(parents=True, exist_ok=True); (d / f).write_text("x", encoding="utf-8")
    return d
NPM = "node_modules/@anthropic-ai/claude-code/bin/claude.exe"
def finder(**found): return lambda name: found.get(name.replace(".", "_"))
assert A.installed_cli("posix", finder(claude="/usr/bin/claude"), tmp) == "/usr/bin/claude"
assert A.installed_cli("nt", finder(claude_exe="C:/x/claude.exe", claude="C:/npm/claude.cmd"), tmp) == "C:/x/claude.exe"
home = tree(".local/bin/claude.exe")
assert A.installed_cli("nt", finder(), home) == str(home / ".local/bin/claude.exe")           # native install, not on PATH
npm = tree("claude.cmd", NPM)
assert A.installed_cli("nt", finder(claude=str(npm / "claude.cmd")), tmp) == str(npm / NPM)    # the SDK refuses the .cmd shim: the exe behind it
assert A.installed_cli("nt", finder(claude=str(tree("claude.cmd") / "claude.cmd")), tmp) == "claude.exe"   # none found: a name (the run fails, plan review), never None = bundled
assert A.installed_cli("posix", finder(), tmp) == "claude"
assert A._options(".", "opus", "high", KEY, A.settings(ON), ENV).cli_path == A.installed_cli()

# 3. the SDK call itself: read-only tools, Opus + the run's effort, budget limit per run, key in the options env only, no merge/comment tools
opts = A._options(".", "opus", "high", KEY, A.settings(ON))
assert opts.model == "opus" and opts.effort == "high" and opts.max_budget_usd == 2.5 and opts.env == {A.KEY_ENV: KEY}, opts
assert opts.permission_mode == "dontAsk" and not {"Edit", "Write"} & set(opts.allowed_tools)
assert not [t for t in opts.allowed_tools if re.match(r"Bash\((gh pr (merge|comment|review)|gh api|gh issue comment)", t)], opts.allowed_tools
assert "Bash(gh pr merge:*)" in opts.disallowed_tools and "Bash(gh pr comment:*)" in opts.disallowed_tools
# the reviewer may not Read the key file (it reads untrusted PR text): an absolute-path deny rule (Windows C:\ -> //c/), also for the env override
assert A.read_deny(r"C:\Users\97254\.oren\anthropic_key") == "Read(//c/Users/97254/.oren/anthropic_key)"
assert A.read_deny("/home/u/.oren/anthropic_key") == "Read(//home/u/.oren/anthropic_key)"
assert A.read_deny(kf) in A._options(".", "opus", "high", KEY, A.settings(ON), ENV).disallowed_tools
assert A.read_deny(A.key_file()) in opts.disallowed_tools and A.read_deny(kf) == f"Read(/{kf.as_posix()})"

# 4. credit used up (billing error flag, or the API's own sentence): never a verdict, partial text discarded, cool-down starts, normal way runs
for msgs in [(AssistantMessage("half a review\nVERDICT: PASS", error="billing_error"), ResultMessage("", True)),
             (AssistantMessage("half a review\nVERDICT: FIX x"), ResultMessage("Your credit balance is too low to access the Anthropic API.", True))]:
    r = runs()
    assert go(stream(*msgs), r) is None
    assert rows(r)[0]["status"] == "credit" and A.cooling(ON, T0 + 60, r) and A.load_state(r)["used_up_count"] == 1
# an exception whose text says so (the CLI raising) is the same normal switch, and the key is never in a note
r = runs(); assert go(stream(boom=RuntimeError("400 credit balance is too low " + KEY)), r) is None and rows(r)[0]["status"] == "credit"
assert KEY not in json.dumps(rows(r)) and KEY not in json.dumps(A.load_state(r))

# 5. restart: during the cool-down the lane is not called at all (the plan reviews); after retry_minutes ONE try; a new grant starts it again by itself
r = runs(); go(stream(AssistantMessage("x", error="billing_error"), ResultMessage("", True)), r)
q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))
assert go(q, r, now=T0 + 30 * 60) is None and not q.calls                  # cooling: straight to the plan
q2 = stream(AssistantMessage("x", error="billing_error"), ResultMessage("", True))
assert go(q2, r, now=T0 + 61 * 60) is None and len(q2.calls) == 1 and A.cooling(ON, T0 + 62 * 60, r)   # still empty: cool-down starts over
assert go(q, r, now=T0 + 100 * 60) is None and not q.calls
assert go(q, r, now=T0 + 125 * 60) == (GOOD, "VERDICT: PASS") and len(q.calls) == 1                     # a new grant: works again, by itself
assert "used_up_at" not in A.load_state(r) and not A.cooling(ON, T0 + 126 * 60, r)
assert [x["status"] for x in rows(r)] == ["credit", "credit", "ok"], rows(r)  # one ledger line per run actually made

# 6. an unfinished run (budget / turn limit / no VERDICT line / SDK error / crash) is never a verdict and does NOT start the cool-down
for msgs, boom in [((AssistantMessage("cut off"), ResultMessage("cut off, no verdict line", False)), None),
                   ((AssistantMessage("x"), ResultMessage("", True, errors=["error_max_budget_usd"])), None),
                   ((AssistantMessage("x"),), None),                                  # stream ended without a result
                   ((), RuntimeError("socket closed"))]:
    r = runs(); assert go(stream(*msgs, boom=boom), r) is None
    assert rows(r)[0]["status"] in ("incomplete", "error") and not A.cooling(ON, T0 + 1, r), rows(r)

# 6b. expired / revoked / invalid key (not the credit case): the review runs on the plan, ONE owner alert (its own text), no call again until the key
#     file changes; credit used up sends NO alert; a renewed key file starts the lane again by itself
AUTH = lambda: stream(AssistantMessage("x", error="authentication_failed"), ResultMessage("Invalid API key", True))
for q in [AUTH(), stream(AssistantMessage("x"), ResultMessage("", True, errors=["401 invalid x-api-key"])), stream(boom=RuntimeError("authentication_error: invalid x-api-key"))]:
    r = runs(); alerts = []; kf2 = tmp / "key2"; kf2.write_text(KEY, encoding="utf-8"); env2 = {"OREN_API_KEY_FILE": str(kf2)}
    assert A.review(1, 5, "P", ".", "opus", "high", ON, env=env2, now=T0, runs=r, query_fn=q, alert=alerts.append) is None
    assert rows(r)[0]["status"] == "key" and not A.cooling(ON, T0 + 1, r) and len(alerts) == 1
    assert "expired, revoked or invalid" in alerts[0] and "used up" not in alerts[0] and KEY not in alerts[0] and str(kf2) in alerts[0]
    q2 = stream(AssistantMessage(GOOD), ResultMessage(GOOD))                  # same bad key: no call, no second alert
    assert A.review(2, 6, "P", ".", "opus", "high", ON, env=env2, now=T0 + 99999, runs=r, query_fn=q2, alert=alerts.append) is None and not q2.calls and len(alerts) == 1
    kf2.write_text(KEY + "-new", encoding="utf-8")                              # the owner renewed the key file: tried again, works, clean state
    assert A.review(3, 7, "P", ".", "opus", "high", ON, env=env2, now=T0 + 100000, runs=r, query_fn=q2, alert=alerts.append) == (GOOD, "VERDICT: PASS")
    assert len(q2.calls) == 1 and "key_bad" not in A.load_state(r) and len(alerts) == 1
# credit used up: ONE alert per stop since #3447 (was none)
r = runs(); alerts = []
assert A.review(1, 5, "P", ".", "opus", "high", ON, env=ENV, now=T0, runs=r, alert=alerts.append, query_fn=stream(AssistantMessage("x", error="billing_error"), ResultMessage("", True))) is None and len(alerts) == 1
# a finished review that only mentions billing / a 401 in its text is a normal verdict, not an error
r = runs(); assert go(stream(AssistantMessage("x"), ResultMessage("We saw billing_error and HTTP 401 handling.\nREAD: diff=ok issue=ok gate=ok\nVERDICT: PASS")), r)[1] == "VERDICT: PASS"
# owner-set expiry date on the key: past it the lane is off, the review runs on the plan, ONE alert; on/before the date it runs
from datetime import date
EXP = {"credit_review": {**ON["credit_review"], "key_expires": "2026-12-20"}}
r = runs(); alerts = []; q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))
assert A.review(1, 5, "P", ".", "opus", "high", EXP, env=ENV, now=T0, runs=r, query_fn=q, alert=alerts.append, today=date(2026, 12, 20)) == (GOOD, "VERDICT: PASS")
for day in (date(2026, 12, 21), date(2027, 1, 5)):
    assert A.review(1, 5, "P", ".", "opus", "high", EXP, env=ENV, now=T0, runs=r, query_fn=q, alert=alerts.append, today=day) is None
assert len(q.calls) == 1 and len(alerts) == 1 and "expired" in alerts[0]
assert not A.key_expired(ON, date(2099, 1, 1)) and not A.key_expired({"credit_review": {"key_expires": "oops"}}, date(2099, 1, 1))

# 7. key file default: <home>\.oren\anthropic_key, override OREN_API_KEY_FILE; a missing file reads as no key
assert A.key_file({"USERPROFILE": "C:/u"}) == Path("C:/u") / ".oren" / "anthropic_key"
assert A.key_file({"OREN_API_KEY_FILE": "/x/k", "USERPROFILE": "C:/u"}) == Path("/x/k") and A.read_key(tmp / "none") == "" and A.read_key(kf) == KEY

# 3b. #1577: the reviewer may run what its prompt names (diff, issue + comments, owner gate) and nothing that writes or pushes
# The SDK has no public rule matcher, so this is a small prefix matcher of our own: `Bash(<prefix>:*)` allows any command that starts with <prefix>.
def _allowed(cmd, rules): return any(r.startswith("Bash(") and cmd.startswith(r[5:-3]) and r.endswith(":*)") for r in rules)
for cmd in ["gh pr diff 5 --repo x/y", "python3 tools/runner/view.py issue 7", "python3 tools/runner/owner_q.py gate #7", "gh issue view 7 --comments", "gh pr view 5 --comments", "git diff main"]:
    assert _allowed(cmd, A.TOOLS) and not _allowed(cmd, A.DENY), cmd
for cmd in ["gh pr merge 5", "gh pr comment 5", "gh api -X POST repos/x/y", "git push origin main", "git commit -m x", "python3 tools/runner/owner_q.py answer #7", "gh issue comment 7", "rm -rf x"]:
    assert not _allowed(cmd, A.TOOLS) or _allowed(cmd, A.DENY), cmd
assert "Edit" in A.DENY and "Write" in A.DENY and not [t for t in A.TOOLS if t in ("Edit", "Write", "Bash(gh:*)", "Bash(git:*)", "Bash(python3:*)")]
import runner as _r
pr = _r.api_review_prompt(7, 5, "")
# 3b2. #1744: every command the prompt tells the reviewer to run is allowed (exact `python3 tools/runner/...`, no full interpreter path, no loop or chain)
cmds = [c for c in re.findall(r"`((?:python3|gh|git|python|py) [^`]*?)`", pr) if not re.match(r"gh pr (merge|comment|review)|gh api", c)]    # the prohibitions (NO_MERGE) are not commands to run
PYX = A.helper_py()
import shutil
assert shutil.which(PYX) or Path(PYX).exists(), PYX    # #1766: the interpreter the prompt names must exist (a dead python3 Store alias was the bug)
cmds = [c for c in re.findall(r"`((?:" + re.escape(PYX) + r"|gh|git) [^`]*?)`", pr) if not re.match(r"gh pr (merge|comment|review)|gh api", c)]
assert any(c.startswith(PYX + " tools/runner/view.py issue 7") for c in cmds) and any(c.startswith(PYX + " tools/runner/owner_q.py gate '#7'") for c in cmds), cmds
for c in cmds: assert _allowed(c, A.TOOLS) and not _allowed(c, A.DENY), c
assert "exactly as written" in pr
# 3b3. #1766: on the PC (nt) the prompt names this runner's interpreter with forward slashes, never python3; both slash forms are allowed
_real = os.name
try:
    A.os.name = "nt"; assert A.helper_py() == A.PY_FWD and "\\" not in A.PY_FWD
    assert shutil.which(A.PY_FWD) or Path(A.PY_FWD).exists(), A.PY_FWD      # #1766: the named interpreter exists
    assert " " not in A.PY_FWD, A.PY_FWD                                    # an unquoted path with a space would break in bash
    pr_pc = _r.api_review_prompt(7, 5, ""); assert "python3" not in pr_pc.replace(A.PY_FWD, "") and A.PY_FWD + " tools/runner/view.py issue 7" in pr_pc
    pc_cmds = re.findall(r"`(" + re.escape(A.PY_FWD) + r" [^`]*?)`", pr_pc); assert len(pc_cmds) >= 2, pc_cmds
    for c in pc_cmds: assert _allowed(c, A.TOOLS) and not _allowed(c, A.DENY), c
finally: A.os.name = _real
assert _allowed(A.PY_FWD + " tools/runner/owner_q.py gate #7", A.TOOLS) and "Bash(" + A.PY_FWD + " tools/runner/view.py:*)" in A.TOOLS
import sys as _sys
assert _allowed(f"{_sys.executable} tools/runner/view.py issue 7", A.TOOLS) and _allowed(f"{_sys.executable} tools/runner/owner_q.py gate #7", A.TOOLS)   # the config interpreter path is allowed too
assert "READ: diff=ok issue=ok gate=ok" in pr and "owner_q.py gate '#7'" in pr          # the prompt names the READ line the lane checks

# 3c. #1577: a review that could not read the diff / issue comments / gate is no verdict: status 'unread', nothing posted, the old reviewer runs
for bad in ["Bash was denied.\nREAD: diff=no issue=ok gate=ok\nVERDICT: PASS-NOTES", "Looks fine.\nVERDICT: PASS", "READ: diff=ok issue=no gate=ok\nVERDICT: PASS", "READ: diff=ok issue=ok gate=unknown\nVERDICT: PASS"]:
    r = runs(); q = stream(AssistantMessage(bad), ResultMessage(bad))
    assert go(q, r) is None and rows(r)[0]["status"] == "unread" and not A.cooling(ON, T0 + 1, r), bad
r = runs(); assert go(stream(AssistantMessage(GOOD), ResultMessage(GOOD)), r) == (GOOD, "VERDICT: PASS")

# 3c2. #1672: a real run formats the READ line with backticks / bold / a list dash: still a complete read; the ledger records the READ line and any denied tool call
for fmt in ["`READ: diff=ok issue=ok gate=ok`", "**READ: diff=ok issue=ok gate=ok**", "- READ: diff=ok  issue=ok  gate=ok", "**READ:** diff=ok issue=ok gate=ok"]:
    t = f"Fine.\n{fmt}\nVERDICT: PASS"; r = runs()
    assert go(stream(AssistantMessage(t), ResultMessage(t)), r) == (t, "VERDICT: PASS"), fmt
r = runs(); bad = "x\nREAD: diff=no issue=ok gate=ok\nVERDICT: PASS"
def result_with_denials(text, denials):      # a ResultMessage (the collector matches on the class name) that also carries permission_denials
    m = ResultMessage(text); m.permission_denials = denials; return m
DENIED = [{"tool_name": "Bash", "tool_input": {"command": f"cd x && python3 tools/runner/view.py issue 5 {KEY}"}}]
assert go(stream(AssistantMessage(bad), result_with_denials(bad, DENIED)), r) is None
row = rows(r)[0]; assert row["status"] == "unread" and row["read_line"] == "READ: diff=no issue=ok gate=ok", row
assert row["denied"] and row["denied"][0].startswith("Bash: cd x && python3") and KEY not in json.dumps(row), row
# 3c3. #1672 review: the key straddles char 80 of a denied command and of the READ line: no piece of it reaches the ledger (mask first, then cut)
def no_key_piece(row):
    j = json.dumps(row); return KEY not in j and not any(KEY[i:i + 6] in j for i in range(len(KEY) - 5))
pre = "curl -s https://api.example/v1 -H x-api-key:"; cmd = pre + "a" * (70 - len("Bash: ") - len(pre)) + KEY + " -d @body.json"
assert len("Bash: " + cmd.split(KEY)[0]) == 70
bad2 = "x\nREAD: diff=no issue=ok gate=ok " + "n" * (70 - len("READ: diff=no issue=ok gate=ok ")) + KEY + " tail\nVERDICT: PASS"
r = runs(); assert go(stream(AssistantMessage(bad2), result_with_denials(bad2, [{"tool_name": "Bash", "tool_input": {"command": cmd}}])), r) is None
row = rows(r)[0]; assert row["status"] == "unread" and no_key_piece(row) and "***" in row["denied"][0] and "***" in row["read_line"], row
# a README line is never taken for the READ line
r = runs(); t3 = "x\nREADME says hi\nVERDICT: PASS"; assert go(stream(AssistantMessage(t3), ResultMessage(t3)), r) is None and rows(r)[0]["read_line"] == "(no READ line)", rows(r)[0]

# 8. the usage governor and pacing never see this lane
here = Path(__file__).parent
for f in ["usage_monitor.py", "usage_alarms.py", "usage_entities.py", "lanes.py"]:
    assert "credit_review" not in (here / f).read_text(encoding="utf-8"), f
assert (here / "config.toml").read_text(encoding="utf-8").count("[credit_review]") == 1
import tomllib; allcfg = tomllib.loads((here / "config.toml").read_text(encoding="utf-8")); c = allcfg["credit_review"]
assert "jobs" not in c and A._state_path(tmp).name != "api_credit.json"
assert c["enabled"] is False and c["autoreload_off_confirmed"] is False         # shipped OFF: the owner's confirmation switches it on

# 9. runner glue: a complete API review is posted by the runner as the PR comment; credit used up / off -> None and nothing posted, the
#    SAME round then runs the old reviewer; a partial result is never posted
import runner
posted = []
real_run = runner.run; assert callable(runner.owner_push)
runner.run = lambda cmd, **k: (posted.append(cmd) or (0, "")) if cmd[:3] == ["gh", "pr", "comment"] else real_run(cmd, **k)
runner.CFG = {**runner.CFG, "credit_review": ON["credit_review"]}
runner.credit_review.RUNS = Path(runs()); os.environ["OREN_API_KEY_FILE"] = str(kf)
d = Path(tempfile.mkdtemp(dir=tmp)); lg = d / "run.log"
got = runner.api_review(1460, 5, "", "opus", "high", d, lg, query_fn=stream(AssistantMessage("x"), ResultMessage(GOOD)))
assert got == (GOOD, "VERDICT: PASS") and len(posted) == 1 and posted[0][3] == "5" and "--body-file" in posted[0]
assert (d / "api_review_comment.md").read_text(encoding="utf-8") == GOOD
posted.clear(); runner.credit_review.RUNS = Path(runs())
assert runner.api_review(1460, 5, "", "opus", "high", d, lg, query_fn=stream(AssistantMessage("VERDICT: PASS", error="billing_error"), ResultMessage("", True))) is None
assert not posted                                                              # the partial verdict was thrown away: no comment, no pass/fail
assert runner.api_review(1460, 5, "", "opus", "high", d, lg, query_fn=stream(AssistantMessage(GOOD), ResultMessage(GOOD))) is None and not posted   # cooling
runner.CFG = {k: v for k, v in runner.CFG.items() if k != "credit_review"}
assert runner.api_review(1460, 5, "", "opus", "high", d, lg, query_fn=stream(AssistantMessage(GOOD), ResultMessage(GOOD))) is None and not posted   # switched off
# 9b. the key never reaches the PR comment (public repo): a reply that quotes the key is posted, saved and returned with *** only
runner.CFG = {**runner.CFG, "credit_review": ON["credit_review"]}; runner.RUNS = Path(runs()); posted.clear()
LEAK = f"I read the key: {KEY}\nTEST: T0\nREAD: diff=ok issue=ok gate=ok\nVERDICT: FIX remove {KEY}"
got = runner.api_review(1460, 5, "", "opus", "high", d, lg, query_fn=stream(AssistantMessage("x"), ResultMessage(LEAK)))
body = (d / "api_review_comment.md").read_text(encoding="utf-8")
assert len(posted) == 1 and KEY not in body and body.count("***") == 2 and body == LEAK.replace(KEY, "***"), body
assert KEY not in got[0] and got[1] == "VERDICT: FIX remove ***", got   # the runner writes review{rnd}.out from this text
assert A.mask("a " + KEY, KEY) == "a ***" and A.mask("x", "") == "x" and A.mask("", KEY) == ""

# 9c. one API review at a time: lanes run in parallel, but while one holds the lock a second call goes the normal way at once (no SDK call)
runner.RUNS = Path(runs()); posted.clear()
with runner.FileLock("credit-review"):
    q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))
    assert runner.api_review(1461, 6, "", "opus", "high", d, lg, query_fn=q) is None and not q.calls and not posted
    assert "another API review runs" in lg.read_text(encoding="utf-8")
assert runner.api_review(1461, 6, "", "opus", "high", d, lg, query_fn=q) == (GOOD, "VERDICT: PASS") and len(q.calls) == 1   # free again: it runs
assert not (runner.RUNS / "credit-review.lock").exists()                                                                    # and the lock is released

# the review round tries the lane first and only then the normal reviewer (the old path stays reachable)
src = (here / "runner.py").read_text(encoding="utf-8")
assert src.index("api_review(n, pr, rred, plan[") < src.index("elif where == \"remote\" or tk[0] == \"held\":   # #134: the reviewer is a cloud session too")
# the reviewer prompt is the same task, only the comment is posted by the runner; same colours and gates
p = runner.api_review_prompt(1460, 5, "")
assert "VERDICT:" in p and "`python3 tools/runner/owner_q.py gate '#1460'`" in p and "post nothing" in p and runner.review_colours("") in p

# 11. #1511: the review plan reaches the API prompt (polish PR: NO_POLISH; docs-only: LIGHT_REVIEW + opus plan); a failed `gh pr comment` -> None (normal way)
pol = runner.review_plan([], runner.POLISH_TITLE + " x", "", None); assert pol["polish"]
assert runner.NO_POLISH in runner.api_review_prompt(1, 2, "", pol) and runner.NO_POLISH not in runner.api_review_prompt(1, 2, "")
doc = runner.review_plan([], "t", "diff --git a/docs/x.md b/docs/x.md\n--- a/docs/x.md\n+++ b/docs/x.md\n@@ -1 +1 @@\n-a\n+b\n", None)
assert doc["light"] and doc["model"] == "opus" and runner.LIGHT_REVIEW in runner.api_review_prompt(1, 2, "", doc)
runner.RUNS = Path(runs()); runner.CFG = {**runner.CFG, "credit_review": ON["credit_review"]}; seen = []
q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))
runner.api_review(1462, 7, "", doc["model"], doc["effort"], d, lg, query_fn=q, plan=doc); assert q.calls and runner.LIGHT_REVIEW in q.calls[0][0]
runner.RUNS = Path(runs()); runner.run = lambda cmd, **k: (1, "boom") if cmd[:3] == ["gh", "pr", "comment"] else real_run(cmd, **k)
assert runner.api_review(1463, 8, "", "opus", "high", d, lg, query_fn=stream(AssistantMessage(GOOD), ResultMessage(GOOD))) is None
assert "failed" in lg.read_text(encoding="utf-8")
# the plan is computed before the API lane in the review round
assert src.index('review_plan(issue["labels"], issue.get("title"), pr_diff(pr), reff0))   # #1478/#1511') < src.index("api_review(n, pr, rred, plan[")
# the expiry alert tells the owner to change the config date too
assert "key_expires" in A.ALERT and "by itself" not in A.ALERT

# #3968 the "used up" stop text: reviews run on the plan until the renewal, asks nothing, leaves no owner to-do card
assert "renew" in A.STOP["credit"][0].lower() and "add credit" not in A.STOP["credit"][0].lower() and "owner item" not in A.STOP["credit"][0].lower(), A.STOP["credit"][0]
assert not A.STOP["credit"][2] and "להוסיף" not in A.STOP["credit"][1], A.STOP["credit"]
_cards = []; A.CARD = lambda c, he: _cards.append(c); A.ALARM = lambda *a: None; _r = runs(); _p = []
A.raise_stop("credit", "", T0, _r, _p.append); assert not _cards and _p and "renew" in _p[0].lower(), (_cards, _p)
A.raise_stop("key", "", T0 + 1, _r, _p.append); assert _cards == ["key"], _cards              # a key stop still asks for its fix
A.CARD = A.ALARM = None
# 10. compare: runs read-only for (issue, pr) pairs, prints api vs current verdict colours, posts nothing, ledger line marked compare; off lane says so
out = []; posted.clear(); runner.CFG = {**runner.CFG, "credit_review": ON["credit_review"]}; runner.credit_review.RUNS = Path(runs())
res = A.compare([(1460, 5), (1461, 6)], runner.CFG, env=ENV, runs=runs(), query_fn=stream(AssistantMessage("x"), ResultMessage(GOOD)), out=out.append,
                old_verdict=lambda p: {5: "VERDICT: PASS", 6: "VERDICT: FIX a"}[p])
assert [o.split("| ")[-1] for o in out] == ["SAME", "DIFFERENT"] and "api=VERDICT: PASS | current=VERDICT: FIX a" in out[1] and not posted, out
out.clear(); assert A.compare([(1, 2)], {}, env=ENV, out=out.append) == [] and "lane off" in out[0]
# #5699 compare goes through credit_cap.reserve: over the approved monthly amount it starts no run and writes no ledger line; a run's reservation is released
r = runs(); Path(r, "credit_review_ledger.jsonl").write_text(json.dumps({"ts": int(time.time()), "status": "ok", "cost_usd": 199.0}) + "\n", encoding="utf-8")
out.clear(); assert A.compare([(1460, 5)], runner.CFG, env=ENV, runs=r, query_fn=stream(boom=AssertionError("no run may start")), out=out.append) == []
assert "monthly" in out[0] and len(rows(r)) == 1, out
r = runs(); A.compare([(1460, 5)], runner.CFG, env=ENV, runs=r, query_fn=stream(AssistantMessage("x"), ResultMessage(GOOD)), out=out.append, old_verdict=lambda p: "VERDICT: PASS")
assert not json.loads(Path(r, "credit_cap.json").read_text(encoding="utf-8"))["reserved"]

# #1952 the real error text of an 'error' run reaches the ledger and the credit error log (key masked, one line, cut), so the cause is visible
r = runs(); go(stream(boom=RuntimeError(f"Command failed with exit code 1\nboom {KEY} bad flag")), r)
assert rows(r)[0]["status"] == "error" and "exit code 1" in rows(r)[0]["note"] and "bad flag" in rows(r)[0]["note"], rows(r)
assert KEY not in json.dumps(rows(r)) and "\n" not in rows(r)[0]["note"]
el = (Path(r) / "credit_errors.log").read_text(encoding="utf-8"); assert "exit code 1" in el and KEY not in el and "#1460" in el, el
r = runs(); go(stream(AssistantMessage("x", error="server_error"), ResultMessage("API Error: 500 oops " + KEY, True, cost=None)), r)     # an SDK result error: its text is kept
assert rows(r)[0]["status"] == "error" and "oops" in rows(r)[0]["note"] and "server_error" in rows(r)[0]["note"] and KEY not in json.dumps(rows(r)), rows(r)
r = runs(); go(stream(), r)                                                                                    # the stream ends with no result message at all
assert rows(r)[0]["status"] == "error" and "no result" in rows(r)[0]["note"], rows(r)
r = runs(); go(stream(AssistantMessage(GOOD), ResultMessage(GOOD)), r); assert "note" not in rows(r)[0] and not (Path(r) / "credit_errors.log").exists()   # ok runs write no note
# the CLI's own stderr tail is part of the note of a crashed run (the SDK exception text alone says only 'exit code 1'); masked, last lines only
nt = A.err_note(RuntimeError("Command failed with exit code 1"), ["old line"] * 5 + ["Error: key rejected " + KEY], KEY)
assert "exit code 1" in nt and "key rejected ***" in nt and KEY not in nt and "\n" not in nt and len(nt) <= 400, nt
assert A.err_note(asyncio.TimeoutError(), [], KEY).startswith("TimeoutError"), A.err_note(asyncio.TimeoutError(), [], KEY)
o = A._options(".", "opus", "high", KEY, A.settings(ON), ENV, tail=[]); assert callable(getattr(o, "stderr", None))

# #1983: the usage-limit error pauses the lane until its date, one alarm, no retry, a different error does not pause
LIM = "You have reached your specified API usage limits. You will regain access on 2027-02-01 at 00:00 UTC."
UNTIL = 1801440000        # 2027-02-01 00:00 UTC
assert A.limit_until(LIM, T0) == (UNTIL, True) and A.limit_until("usage limit reached", T0) == (T0 + 86400, False)
assert A.limit_until("regain access on 2020-01-01", T0) == (T0 + 86400, False)         # a date in the past is not a date
assert A.is_limit_error(LIM) and not A.is_limit_error("credit balance is too low") and not A.is_credit_error(LIM)
r = runs(); alerts = []; logs = []; NOW = UNTIL - 5 * 86400
lq = lambda: stream(AssistantMessage("x", error="rate_limit"), ResultMessage(LIM, True))
q = lq()
assert A.review(1, 5, "P", ".", "opus", "high", ON, env=ENV, now=NOW, runs=r, query_fn=q, alert=alerts.append, log=logs.append) is None and len(q.calls) == 1
assert A.limit_active(ON, NOW + 60, r) and A.cooling(ON, NOW + 60, r) and not A.limit_active(ON, UNTIL + 1, r)
assert len(alerts) == 1 and "2027-02-01 00:00 UTC" in alerts[0] and "Owner item" in alerts[0] and len([l for l in logs if "paused until" in l]) == 1, (alerts, logs)
q = lq()
for dt in (900, 1800, 86400):                       # every later pass before the date: no call, no alarm, no log line
    assert A.review(2, 6, "P", ".", "opus", "high", ON, env=ENV, now=NOW + dt, runs=r, query_fn=q, alert=alerts.append, log=logs.append) is None
assert not q.calls and len(alerts) == 1 and len([l for l in logs if "paused until" in l]) == 1
import credit_lane
assert credit_lane.state(ON, r, now=NOW + 900, env=ENV)[0] == "used up" and credit_lane.state(ON, r, now=UNTIL + 1, env=ENV)[0] == "idle"
q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))           # after the date the lane starts again; a good run clears the alarm mark
assert A.review(3, 7, "P", ".", "opus", "high", ON, env=ENV, now=UNTIL + 10, runs=r, query_fn=q, alert=alerts.append) == (GOOD, "VERDICT: PASS") and len(q.calls) == 1
assert not A.load_state(r).get("limit_until") and not A.load_state(r).get("limit_alerted")
q = lq(); assert A.review(4, 8, "P", ".", "opus", "high", ON, env=ENV, now=UNTIL + 99, runs=r, query_fn=q, alert=alerts.append) is None and len(alerts) == 2   # failed again after recovering: alarms again
r = runs(); alerts = []; q = stream(AssistantMessage("x"), ResultMessage("something else broke", True))        # a different error: no pause, no alarm
assert A.review(1, 5, "P", ".", "opus", "high", ON, env=ENV, now=T0, runs=r, query_fn=q, alert=alerts.append) is None and not A.limit_active(ON, T0 + 1, r) and not alerts
r = runs(); alerts = []; q = stream(boom=RuntimeError(LIM))          # an exception with the limit text pauses too
assert A.review(1, 5, "P", ".", "opus", "high", ON, env=ENV, now=NOW, runs=r, query_fn=q, alert=alerts.append) is None and A.limit_active(ON, NOW + 1, r) and len(alerts) == 1

# #3447: every stop (usage limit, credit used up, key bad) raises ONE alert through raise_stop: journal alarm + orchestrator + owner card + phone push; retried until delivered
class Hooks:
    def __init__(s, push_ok=True): s.alarm, s.card, s.push, s.ok, s.closed = [], [], [], push_ok, []
    def p(s, t): s.push.append(t); return 1 if s.ok else 0
def hook(h): A.ALARM = lambda cause, text, now, runs: h.alarm.append((cause, text)); A.CARD = lambda cause, he: h.card.append((cause, he)) or True; A.CLOSE = lambda cause, now, runs: h.closed.append(cause)
for cause, mk in (("limit", lambda r, al: A.note_limit(LIM, NOW, r, al)),
                  ("credit", lambda r, al: A.review(1, 5, "P", ".", "opus", "high", ON, env=ENV, now=NOW, runs=r, query_fn=stream(AssistantMessage("x", error="billing_error"), ResultMessage("credit balance is too low", True)), alert=al)),
                  ("key", lambda r, al: A.review(1, 5, "P", ".", "opus", "high", ON, env=ENV, now=NOW, runs=r, query_fn=stream(AssistantMessage("x", error="authentication_failed"), ResultMessage("invalid x-api-key", True)), alert=al))):
    h = Hooks(); hook(h); r = runs(); mk(r, h.p)
    assert [c for c, _ in h.alarm] == [cause] and [c for c, _ in h.card] == ([] if cause == "credit" else [cause]) and len(h.push) == 1, (cause, h.alarm, h.card, h.push)
    assert re.search("[\u05d0-\u05ea]", (h.card[0][1] if h.card else h.push[0])) and not re.search(r"\$|USD|sk-ant|\d+\.\d\d", "".join(c[1] for c in h.card) + h.push[0] + h.alarm[0][1]), (h.card, h.push)   # plain Hebrew, no money, no key
    A.stop_tick(NOW + 60, r, h.p); A.stop_tick(NOW + 120, r, h.p)           # exactly one alert per stop: ticks repeat nothing
    assert len(h.alarm) == len(h.push) == 1 and len(h.card) == (0 if cause == "credit" else 1) and A.stop_open(r), cause
    q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))                  # the first good run closes the incident and the card
    assert A.review(9, 9, "P", ".", "opus", "high", ON, env=ENV, now=UNTIL + 10, runs=r, query_fn=q, alert=h.p, today=None) is not None or cause == "key"
    if cause != "key": assert h.closed == [cause] and not A.stop_open(r), (cause, h.closed)
# not delivered (push says 0): no mark; the next tick tries only the push again; marked after delivery
h = Hooks(push_ok=False); hook(h); r = runs(); A.note_limit(LIM, NOW, r, h.p)
assert A.stop_open(r) and not A.load_state(r).get("stop_sent")        # open, but not marked sent
A.stop_tick(NOW + 60, r, h.p); assert len(h.push) == 2 and len(h.alarm) == len(h.card) == 1
h.ok = True; A.stop_tick(NOW + 120, r, h.p); assert len(h.push) == 3 and A.load_state(r).get("stop_sent") == "limit"
A.stop_tick(NOW + 180, r, h.p); assert len(h.push) == 3
# a stop already on when this deploys (state from the old code, no stop_sent) raises once
h = Hooks(); hook(h); r = runs(); A.save_state({"limit_until": NOW + 3600, "limit_alerted": NOW + 3600}, r)
A.stop_tick(NOW, r, h.p); A.stop_tick(NOW + 5, r, h.p); assert len(h.push) == 1 and len(h.alarm) == 1
# the daily cap raises nothing here
h = Hooks(); hook(h); r = runs(); A.stop_tick(NOW, r, h.p); assert not h.push and not h.alarm

# #3447 fix round: the PHONE push decides "sent": the console accepting is not enough
h = Hooks(); hook(h); r = runs(); console = []; phone = []
A.note_limit(LIM, NOW, r, alert=lambda t: console.append(t) or 1, phone=lambda t: phone.append(t) or 0)      # console takes it, phone fails
assert console == [] and len(phone) == 1 and not A.load_state(r).get("stop_sent"), (console, phone)
A.stop_tick(NOW + 60, r, lambda t: phone.append(t) or 1); assert len(phone) == 2 and A.load_state(r).get("stop_sent") == "limit"
# push never delivered, then a good run: the incident and the card still close
h = Hooks(push_ok=False); hook(h); r = runs(); A.note_limit(LIM, NOW, r, h.p)
assert not A.load_state(r).get("stop_sent") and A.load_state(r).get("stop_cause") == "limit"
q = stream(AssistantMessage(GOOD), ResultMessage(GOOD))
assert A.review(9, 9, "P", ".", "opus", "high", ON, env=ENV, now=UNTIL + 10, runs=r, query_fn=q, alert=h.p) is not None and h.closed == ["limit"], h.closed
# a card that was not made (returns False) is tried again on the next tick
h = Hooks(push_ok=False); hook(h); tries = []; A.CARD = lambda cause, he: tries.append(1) or len(tries) > 1
r = runs(); A.note_limit(LIM, NOW, r, h.p); A.stop_tick(NOW + 60, r, h.p); A.stop_tick(NOW + 120, r, h.p); assert len(tries) == 2 and len(h.alarm) == 1, (tries, h.alarm)
# key cause: a new key file + a good run closes
h = Hooks(); hook(h); r = runs(); kf2 = tmp / "key2"; kf2.write_text(KEY + "\n", encoding="utf-8"); env_k = {"OREN_API_KEY_FILE": str(kf2)}
A.review(1, 5, "P", ".", "opus", "high", ON, env=env_k, now=NOW, runs=r, query_fn=stream(AssistantMessage("x", error="authentication_failed"), ResultMessage("invalid x-api-key", True)), alert=h.p)
assert A.load_state(r).get("stop_sent") == "key"; kf2.write_text(KEY + "-new-key-longer\n", encoding="utf-8")
assert A.review(2, 6, "P", ".", "opus", "high", ON, env=env_k, now=NOW + 5, runs=r, query_fn=stream(AssistantMessage(GOOD), ResultMessage(GOOD)), alert=h.p) is not None and h.closed == ["key"], h.closed
# #3447 fix round 2: a stop of a DIFFERENT cause while one is sent is a new stop: second alarm, card and push; the old card closes; ticks repeat nothing
h = Hooks(); hook(h); r = runs(); A.note_limit(LIM, NOW, r, h.p); assert A.load_state(r).get("stop_sent") == "limit"
A.review(1, 5, "P", ".", "opus", "high", ON, env=ENV, now=UNTIL + 10, runs=r, query_fn=stream(AssistantMessage("x", error="billing_error"), ResultMessage("credit balance is too low", True)), alert=h.p)
assert [c for c, _ in h.alarm] == ["limit", "credit"] and [c for c, _ in h.card] == ["limit"] and len(h.push) == 2 and h.closed == ["limit"], (h.alarm, h.card, h.push, h.closed)
assert A.load_state(r).get("stop_sent") == "credit" and A.stop_open(r)
A.stop_tick(UNTIL + 60, r, h.p); A.stop_tick(UNTIL + 120, r, h.p); assert len(h.push) == 2 and len(h.alarm) == 2
# key -> credit (a new key file, then credit used up): the key card closes, the credit stop is told once, ticks do not flip back to the old key mark
h = Hooks(); hook(h); r = runs(); kf3 = tmp / "key3"; kf3.write_text(KEY + "\n", encoding="utf-8"); env_k = {"OREN_API_KEY_FILE": str(kf3)}
A.review(1, 5, "P", ".", "opus", "high", ON, env=env_k, now=NOW, runs=r, query_fn=stream(AssistantMessage("x", error="authentication_failed"), ResultMessage("invalid x-api-key", True)), alert=h.p)
kf3.write_text(KEY + "-renewed-key\n", encoding="utf-8")
A.review(2, 6, "P", ".", "opus", "high", ON, env=env_k, now=NOW + 5, runs=r, query_fn=stream(AssistantMessage("x", error="billing_error"), ResultMessage("credit balance is too low", True)), alert=h.p)
assert [c for c, _ in h.card] == ["key"] and len(h.push) == 2 and h.closed == ["key"], (h.card, h.push, h.closed)
A.stop_tick(NOW + 60, r, h.p); A.stop_tick(NOW + 120, r, h.p); assert len(h.push) == 2 and h.closed == ["key"] and A.load_state(r).get("stop_sent") == "credit"
A.ALARM = A.CARD = A.CLOSE = None

print("test_credit_review: ok")
