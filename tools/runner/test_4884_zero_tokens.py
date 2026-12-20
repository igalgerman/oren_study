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
src = (Path(__file__).parent / "runner.py").read_text(encoding="utf-8")
noted = set(re.findall(r'note_tokens\(n, "(\w+)"', src))
missing = sorted(set(M.RUN_ROLE.values()) - noted)
assert not missing, f"run roles with a model call but no note_tokens (their run lines carry no tokens): {missing}"
body = lambda fn: src.split(f"def {fn}(", 1)[1].split("\ndef ", 1)[0]
assert "TOKEN_NOTE" in body("remote_resume") and 'note_tokens(n, "worker"' in body("remote_resume")
assert 'no_call(n, "worker")' in src.split("auto-resume at {step}", 1)[1][:600], "the auto-resume worker_done line must be marked no-call"
assert 'no_call(n, "resolver")' in body("remote_task")
print("ok")
