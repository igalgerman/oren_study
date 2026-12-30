"""#4884 ZERO-TOKEN-RUNS at 20 pct: the run lines that carried no tokens were mostly the runner's own auto-resume (`resuming at merge/review
(no new worker)`): a worker_done line with no model call. Each run line now either carries the session's TOKENS line or says it made no
model call (via "none"), and the alarm counts only real model calls. Run: python3 tools/runner/test_4884_zero_tokens.py"""
import os, re, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-4884-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import usage_monitor as M
import usage_entities as UE
import runner as R
R.RUNS = Path(RUNS)
rows = lambda n: [json.loads(l) for l in (Path(RUNS) / "stats.jsonl").read_text().splitlines() if json.loads(l)["issue"] == n]

# 1. a run line with no model call (auto-resume, a resolve whose cloud start failed) says so: via "none"; the alarm leaves it out
R.stat(1, "pack", "start"); R.no_call(1, "worker"); R.stat(1, "pack", "worker_done", where="remote")
wd = rows(1)[-1]; assert wd["event"] == "worker_done" and wd.get("via") == "none" and wd["input"] == 0, wd
ok, why = M.zero_token_check([wd], 0); assert ok and "0 of 0" in why, why
assert "none" in UE.NO_MODEL_VIA and "credit" in UE.NO_MODEL_VIA and "script" in UE.NO_MODEL_VIA
R.stat(1, "pack", "worker_done", where="remote")          # the mark is used once: the next run line is a real run again
assert "via" not in rows(1)[-1], rows(1)[-1]
R.no_call(1, "worker"); R.note_tokens(1, "worker", ["TOKENS: input=3 output=2 cache_read=1"]); R.stat(1, "pack", "worker_done")
assert "via" not in rows(1)[-1] and rows(1)[-1]["input"] == 3, rows(1)[-1]      # real tokens win over a stale mark

# 2. a cloud resolve whose start failed made no model call: its resolve_done line says so
out = R.remote_task(2, "resolve x", lambda *a: {"ok": False, "error": "refused"}, lambda: {}, lambda s: None, lambda: 0)
assert out.startswith("RESULT: STUCK"), out
R.stat(2, "pack", "resolve_done", where="remote"); assert rows(2)[-1].get("via") == "none", rows(2)[-1]

# 3. the owner-answer resume (remote_resume) asks for the TOKENS line and copies it to the worker_done line
sent = []
st = lambda: {"state": "done", "line": "RESULT: DONE https://p", "comments": ["RESULT: DONE https://p\nTOKENS: input=40 output=5 cache_read=900"]}
assert R.remote_resume(3, "pack", False, "s1", "yes", lambda s, t: sent.append(t) or {"ok": True}, None, st, lambda s: None, lambda: 0) == "RESULT: DONE https://p"
assert "run_tokens.py" in sent[0], sent[0]
R.stat(3, "pack", "worker_done", where="remote"); assert (rows(3)[-1]["input"], rows(3)[-1]["cache_read"]) == (40, 900), rows(3)[-1]

# 4. guard: every run kind with a model call has a path that copies its TOKENS line (note_tokens with its role), and every cloud prompt of a run
#    kind asks for it; the auto-resume and the failed resolve start mark their line no-call. A new run kind without one fails here.
src = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8")
                for name in ("runner.py", "runner_resume.py", "runner_review.py"))
noted = set(re.findall(r'note_tokens\(n, "(\w+)"', src))
missing = sorted(set(M.RUN_ROLE.values()) - noted)
assert not missing, f"run roles with a model call but no note_tokens (their run lines carry no tokens): {missing}"
body = lambda fn: src.split(f"def {fn}(", 1)[1].split("\ndef ", 1)[0]
assert "TOKEN_NOTE" in body("remote_resume") and 'note_tokens(n, "worker"' in body("remote_resume")
assert 'no_call(n, "worker")' in src.split("auto-resume at {step}", 1)[1][:600], "the auto-resume worker_done line must be marked no-call"
assert 'no_call(n, "resolver")' in body("remote_task")

# 5. (20 Dec re-check) a review verdict that came with no review run (3361: same-head skip; 3382: the known red verdict of an auto-resume at fix) says via none;
#    a real review run (ran set) and a pre-check (VIA script) are untouched
R.stat(5, "pack", "start"); R.no_review_mark(5, {}, "pass"); R.stat(5, "pack", "review_pass", model="opus")
assert rows(5)[-1].get("via") == "none" and rows(5)[-1]["input"] == 0, rows(5)[-1]
R.no_review_mark(5, {}, "fix"); R.stat(5, "pack", "review_fix", model="opus"); assert rows(5)[-1].get("via") == "none", rows(5)[-1]
R.no_review_mark(5, {"model": "opus"}, "pass"); R.stat(5, "pack", "review_pass"); assert "via" not in rows(5)[-1], rows(5)[-1]
R.VIA[5] = "script"; R.no_review_mark(5, {}, "fix"); R.stat(5, "pack", "review_fix"); assert rows(5)[-1].get("via") == "script", rows(5)[-1]
R.no_review_mark(5, {}, "none"); R.stat(5, "pack", "review_pass"); assert "via" not in rows(5)[-1], "a verdict that is not a PASS/FIX is no mark"
assert "no_review_mark(n, ran, kind)" in src.split("kind, text, extra = parse_verdict(verdict)", 1)[1][:400], "the review line of process_locked must call no_review_mark"

# 6. (20 Dec re-check) a worker ended by the quiet-PR rule (no RESULT line yet, 4233 and 4923) gets a grace to post its TOKENS line; without it the line has no tokens
clock = [0]; polls = [0]
def get_status():
    polls[0] += 1
    return {"state": "working", "line": "", "comments": ["RESULT: DONE https://p\nTOKENS: input=7 output=2 cache_read=30"] if polls[0] >= 3 else []}
byp = {"state": "done", "line": f"RESULT: DONE https://p ({R.remote.BY_PR})", "comments": []}
got = R.token_grace(byp, get_status, lambda s: clock.__setitem__(0, clock[0] + s), lambda: clock[0], grace_s=300)
assert R.usage_monitor.parse_tokens(got["comments"]) == {"input": 7, "output": 2, "cache_read": 30} and polls[0] == 3, (got, polls)
polls[0] = -99; clock[0] = 0; assert R.token_grace(byp, get_status, lambda s: clock.__setitem__(0, clock[0] + s), lambda: clock[0], grace_s=100) is byp      # nothing came: unchanged, bounded
assert clock[0] >= 100
ok_st = {"state": "done", "line": "RESULT: DONE https://p", "comments": ["TOKENS: input=1 output=1 cache_read=1"]}
assert R.token_grace(ok_st, get_status, lambda s: 1 / 0, lambda: 0, grace_s=300) is ok_st      # a complete report takes no grace
assert "token_grace(st, get_status, sleep, clock)" in body("remote_worker"), "remote_worker must wait the grace before it copies the TOKENS line"
assert body("remote_worker").index("token_grace(") < body("remote_worker").index('note_tokens(n, "worker"'), "grace first, then the copy"
# 7. (#4976) token_grace_min is in config.toml, and a by-PR end never blocks the worker thread longer than the cap, whatever the setting
import tomllib
assert "token_grace_min" in tomllib.loads((Path(__file__).parent / "config.toml").read_text(encoding="utf-8")), "token_grace_min must be in config.toml"
assert R.TOKEN_GRACE_CAP_S == 300      # #4870: TOKEN_GRACE_S is the raw setting; token_grace applies the cap (checked below)
clock[0] = 0; polls[0] = -10**6
assert R.token_grace(byp, get_status, lambda s: clock.__setitem__(0, clock[0] + s), lambda: clock[0], grace_s=3 * 3600, poll_s=70) is byp
assert clock[0] <= 300, f"a 3 h setting blocked the worker {clock[0]} s (cap 300 s)"
assert "run_tokens.py" in R.remote_worker_prompt(12, "review", labels=[R.OWNER_ORDER]), "the lane A cloud prompt must request tokens"

# A complete zero report must not displace a real count from the same run.
assert M.parse_tokens([
    "TOKENS: input=7 output=2 cache_read=30",
    "TOKENS: input=0 output=0 cache_read=0",
]) == {"input": 7, "output": 2, "cache_read": 30}
assert M.parse_tokens(["TOKENS: input=0 output=0 cache_read=0"]) is None
sample = {"event": "worker_done", "input": 1, "output": 0, "cache_read": 0}
gap = {**sample, "input": 0}
assert M.zero_token_check([gap] + [sample] * 49)[0], "1 in 50 is within the 2% limit"
assert not M.zero_token_check([gap] + [sample] * 48)[0], "1 in 49 is over the 2% limit"

# Claude can keep the transcript under a custom configuration directory.
import run_tokens as RT
config = Path(RUNS) / "claude-config"
project = config / "projects" / "-checkout"
project.mkdir(parents=True)
main = project / "active.jsonl"
main.write_text(json.dumps({"type": "assistant", "message": {"id": "m", "usage": {"input_tokens": 7, "output_tokens": 2}}}))
subs = project / "active" / "subagents"
subs.mkdir(parents=True)
(subs / "agent.jsonl").write_text(json.dumps({"type": "assistant", "message": {"id": "sub", "usage": {"input_tokens": 3, "cache_read_input_tokens": 30}}}))
os.environ["CLAUDE_CONFIG_DIR"] = str(config)
assert RT.line(sid="active") == "TOKENS: input=10 output=2 cache_read=30", RT.line(sid="active")
assert RT.line(sid="missing") == "TOKENS: input=0 output=0 cache_read=0", "never report a different session when the ID is known"
assert RT.line(path=main) == RT.line(sid="active"), "an explicit main transcript must include its subagents"
# A live prompt reload between reading a verdict and logging it keeps the usage.
import importlib
review_body = "VERDICT: PASS\nTOKENS: input=12 output=3 cache_read=4"
R.remote_review(13, 130, "", lambda *args: {"ok": True},
                lambda: {"state": "done", "line": "VERDICT: PASS", "body": review_body,
                         "comments": ["VERDICT: PASS"]},
                lambda s: None, lambda: 0, task=R.TOKEN_NOTE)
importlib.reload(R.token_settlement)
importlib.reload(R)
R.RUNS = Path(RUNS)
R.stat(13, "pack", "review_pass", where="remote")
assert M.zero_token_check(rows(13))[0], rows(13)
assert rows(13)[-1]["input"] == 12, rows(13)

# Quiet-PR completion is usable immediately. A later receipt updates just its
# original worker row, even when a newer run of the same issue also has usage.
import stats
import token_settlement as TS
from unittest.mock import patch

prompts = []
late = ["TOKEN-RUN: " + "f" * 32 + "\nTOKENS: input=900 output=1 cache_read=1"]
def worker_status():
    return {**byp, "comments": late.copy()}
with patch.object(R, "_tools_issue", return_value=True), patch.object(R, "TOKEN_GRACE_S", 0):
    assert R.remote_worker(
        14, "pack", True, lambda n, prompt, cwd: prompts.append(prompt) or {"ok": True},
        worker_status, lambda s: None, lambda: 0,
    ) == byp["line"]
R.stat(14, "pack", "worker_done", where="remote")
R.stat(14, "pack", "start")
R.note_tokens(14, "worker", ["TOKENS: input=100 output=8 cache_read=4"])
R.stat(14, "pack", "worker_done", where="remote")
assert not M.zero_token_check(M.jsonl("stats.jsonl", runs=Path(RUNS))[-3:])[0]
receipt = re.search(r"TOKEN-RUN: [a-f0-9]{32}", prompts[0])[0]
late.extend(["TOKENS: input=999 output=1 cache_read=1",
             "RESULT: DONE https://p\n" + receipt + "\nTOKENS: input=20 output=3 cache_read=6"])
for _ in range(2):
    TS.settle(Path(RUNS), lambda n: [{"body": b} for b in late] if n == 14 else [])
worker_rows = [r for r in stats.read_events(Path(RUNS) / "stats.jsonl")
               if r.get("issue") == 14 and r["event"] == "worker_done"]
assert [r["input"] for r in worker_rows] == [20, 100], worker_rows
assert M.zero_token_check(worker_rows)[0]
assert len([r for r in rows(14) if r["event"] == "tokens_settled"]) == 1

# Codex reports per-turn usage in its JSON output even when the rollout cannot
# be read from the factory account.
import codex_task
out = "\n".join(map(json.dumps, [
    {"type": "thread.started", "thread_id": "t"},
    {"type": "turn.completed", "usage": {"input_tokens": 15, "cached_input_tokens": 5, "output_tokens": 3}},
    {"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 6, "output_tokens": 2}},
    {"type": "item.completed", "item": {"type": "agent_message", "text": "RESULT: DONE"}},
]))
codex = codex_task.parse(out, "", 0, False)
R.stat(15, "codex", "worker_done", harness="codex", **codex["tokens"])
assert M.zero_token_check(rows(15))[0]
assert [rows(15)[-1][k] for k in M.TOK_FIELDS] == [14, 5, 11]

# Reusing a completed tester claim must not book another model call.
with patch.object(R, "tester_claim", return_value=("answered", {}, {"body": "TEST: PASS", "line": "TEST: PASS"}, "")):
    assert R.claimed_tester(16, 160, "T2", None, None, lambda: 0)[1] == "TEST: PASS"
R.stat(16, "pack", "test_pass")
assert rows(16)[-1].get("via") == "none", rows(16)
assert "0 of 0" in M.zero_token_check(rows(16))[1]

# A resumed lane can also reuse the finding before it attempts a tester claim.
assert R.tester_gate(17, "VERDICT: PASS", lambda level: 1 / 0,
                     existing={"line": "TEST: FAIL repro", "body": "TEST: FAIL repro"})[0] == "fix"
R.stat(17, "pack", "test_fail")
assert rows(17)[-1].get("via") == "none", rows(17)

# A resolver that timed out can report after the lane has recorded its end.
sent = []
R.remote_task(18, "Resolve the merge.", lambda n, prompt, cwd: sent.append(prompt) or {"ok": True},
              lambda: {"state": "working"}, lambda s: None, lambda: 0, timeout_s=0)
R.stat(18, "pack", "resolve_done", where="remote")
assert not M.zero_token_check(rows(18))[0]
marker = re.search(r"TOKEN-RUN: [a-f0-9]{32}", sent[0])[0]
TS.settle(Path(RUNS), lambda n: [{"body": marker + "\nTOKENS: input=8 output=1 cache_read=11"}] if n == 18 else [])
resolve = [r for r in M.jsonl("stats.jsonl", runs=Path(RUNS)) if r["issue"] == 18]
assert len(resolve) == 1 and resolve[0]["input"] == 8 and M.zero_token_check(resolve)[0], resolve

# 30 Dec: 22 of 163 lines stayed at zero although 18 of the comments held the receipt AND the tokens. The late read below goes through the real
# remote.sh seam with GitHub's REST shape; a refusal is the budget guard's own answer (rc 1 + text), never an empty list.
import time, provider_run
from datetime import datetime, timezone
T0 = 1798570000
iso = lambda ts: datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def world(name, events, posted, refuse=lambda n: False):
    """A fresh runs folder with these stats rows; posted = {issue: [(ts, login, body)]}. -> (settle at a time, rows, the issues read)."""
    d = Path(tempfile.mkdtemp(prefix=f"runs-4884-{name}-")); reads = []
    (d / "stats.jsonl").write_text("".join(json.dumps({"lane": "pack", **e}) + "\n" for e in events), encoding="utf-8")
    def sh(cmd, env=None):
        m = re.fullmatch(r"repos/[\w.-]+/[\w.-]+/issues/(\d+)/comments\?per_page=100&page=(\d+)", cmd[2])
        assert cmd[:2] == ["gh", "api"] and m, cmd
        n = int(m[1]); reads.append(n)
        if refuse(n): return 1, "GitHub budget guard: under 40% left for the time to the reset (app:core), watchdog reads at most every 15 s, retry in 12 s"
        return 0, json.dumps([{"user": {"login": who}, "body": body, "created_at": iso(ts), "html_url": "", "author_association": "OWNER"} for ts, who, body in posted.get(n, [])])
    def at(now):
        with patch.object(R.remote, "sh", sh): return TS.settle(d, now=now)
    return at, lambda: M.jsonl("stats.jsonl", runs=d), reads
zero_row = lambda n, ts, mark=None, **k: {"ts": ts, "issue": n, "event": "worker_done", "where": "remote", "role": "worker", "input": 0, "output": 0, "cache_read": 0,
                                          **({"token_receipt": TS.RECEIPT + mark} if mark else {}), **k}
used = lambda rows, n, event="worker_done": [r["input"] for r in rows if r["issue"] == n and r["event"] == event]

# a. a refused read is said, not taken for "no comment yet", and the row is still settled when GitHub answers hours later (the old limit was 3 h)
down = [True]
late_at, late_rows, _ = world("refused", [zero_row(n, T0, f"{n:032x}") for n in (61, 62, 63)],
                              {n: [(T0 + 300, "igalgerman", f"{TS.RECEIPT}{n:032x}\nTOKENS: input={n} output=1 cache_read=1\nRESULT: DONE https://p")] for n in (61, 62, 63)}, lambda n: down[0])
said = late_at(T0 + 1800)
assert "0 of 3" in said and "3 not read" in said and "budget guard" in said, said
down[0] = False
assert "3 of 3" in late_at(T0 + 5 * 3600)
assert [used(late_rows(), n) for n in (61, 62, 63)] == [[61], [62], [63]] and M.zero_token_check(late_rows())[0]
assert late_at(T0 + 6 * 3600) == "", "nothing open = nothing to say"

# b. slow mode lets one read through per tick: a row whose comment never comes must not take that one read every time
allowed = [0]
def one(n): allowed[0] += 1; return allowed[0] > 1
slow_at, slow_rows, _ = world("slow", [zero_row(70, T0, "a" * 32), zero_row(71, T0, "b" * 32), zero_row(72, T0, "c" * 32)],
                              {n: [(T0 + 300, "igalgerman", f"{TS.RECEIPT}{c * 32}\nTOKENS: input={n} output=1 cache_read=1")] for n, c in ((71, "b"), (72, "c"))}, one)
for k in range(1, 8): allowed[0] = 0; slow_at(T0 + 1800 * k)
assert used(slow_rows(), 71) == [71] and used(slow_rows(), 72) == [72], slow_rows()

# c. the session left the receipt line out (#6576, #6583): its RESULT comment of this run counts; a fix round's, another receipt's, a stranger's or an older run's never does
run = [{"ts": T0, "issue": 80, "event": "start"}, zero_row(80, T0 + 900, "d" * 32), {"ts": T0 + 1500, "issue": 80, "event": "review_fix", "via": "script"},
       {"ts": T0 + 4000, "issue": 80, "event": "start"}]
not_mine = [(T0 - 50, "igalgerman", "RESULT: DONE https://p\nTOKENS: input=1 output=1 cache_read=1"),
            (T0 + 950, "stranger", "RESULT: DONE https://p\nTOKENS: input=2 output=1 cache_read=1"),
            (T0 + 960, "igalgerman", "TOKENS: input=3 output=1 cache_read=1"),
            (T0 + 970, "igalgerman", f"RESULT: DONE https://p\nTOKENS: input=4 output=1 cache_read=1\n{TS.RECEIPT}{'e' * 32}"),
            (T0 + 1600, "igalgerman", "RESULT: DONE https://p\nTOKENS: input=5 output=1 cache_read=1")]
no_at, no_rows, _ = world("other", run, {80: not_mine}); no_at(T0 + 5000)
assert used(no_rows(), 80) == [0], "a comment of another session was booked on this run"
bare_at, bare_rows, _ = world("bare", run, {80: not_mine + [(T0 + 1200, "igalgerman", "RESULT: DONE https://p\nTOKENS: input=86898 output=12744 cache_read=2847767 model=claude-sonnet-5-6")]})
bare_at(T0 + 5000); assert used(bare_rows(), 80) == [86898], bare_rows()

# d. the owner-answer run gets a receipt too: both the live session and a new one are asked for it, and a late report is booked
for alive in (True, False):
    asked = []; n = 90 + alive
    with patch.object(R, "TOKEN_GRACE_S", 0), patch.object(R, "resume_where", return_value=(".", "", "")):
        R.remote_resume(n, "pack", False, "s1", "yes", lambda s, t: alive and asked.append(t) or {"ok": alive}, lambda n, t, cwd: asked.append(t) or {"ok": True},
                        lambda: {**byp, "comments": []}, lambda s: None, lambda: 0)
    R.stat(n, "pack", "worker_done", where="remote")
    assert rows(n)[-1]["token_receipt"] == re.search(r"TOKEN-RUN: [a-f0-9]{32}", asked[-1])[0], (alive, rows(n)[-1])

# e. #6565: a code reload between a Codex test and its stats line lost who ran it: the line named a Claude model call with no tokens
provider_run.TESTED[95] = {"model": "gpt-x", "provider": "codex"}
importlib.reload(provider_run)
assert provider_run.test_fields(95, "sonnet") == {"tester_model": "gpt-x", "via": "codex"}

# f. the usage tick writes what settle said to the log, and `usage_monitor.py zero <since>` reads the settled rows (the raw file still shows zeros)
logged = []
with patch.object(TS, "settle", return_value="token settlement: 0 of 3 late runs booked"): M.tick(lambda *a: None, logged.append, now=time.time())
assert "token settlement: 0 of 3 late runs booked" in logged, logged
import subprocess, sys
out = subprocess.run([sys.executable, str(Path(__file__).with_name("usage_monitor.py")), "zero", iso(0)], capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, "RUNNER_RUNS": RUNS})
assert out.returncode in (0, 1) and M.zero_token_check(M.jsonl("stats.jsonl", runs=Path(RUNS)))[1] in out.stdout, (out.stdout, out.stderr)
print("ok")
