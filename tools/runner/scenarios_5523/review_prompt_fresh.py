def scenario():
    """#6491 (29 Dec): a run started before a fix to the cloud review instructions reached review after the fix was on disk and still sent the old post command; the reviewer
    could not post and ended STUCK. A copy of the factory runs here as a run does (runner.py as __main__); its files then change on disk and it reaches review."""
    global R, Path, REAL_PROCESSES,json, os, shutil, sys, tempfile
    import subprocess
    driver = r'''
import json, os, subprocess, sys, time, importlib.util
from pathlib import Path
HERE = Path(sys.argv[1]) / "tools" / "runner"
sys.path.insert(0, str(HERE))
ISSUE = json.dumps({"number": 9, "title": "T", "body": "## Acceptance\n- ACC-POINT", "author": {"login": "igalgerman"}, "user": {"login": "igalgerman"}})      # `gh issue view` is read over REST
def fake(cmd, *a, **k):      # only the outside world is fake: every command of every loaded copy lands here
    view = str(cmd[-1]).endswith("/issues/9")
    return subprocess.CompletedProcess(cmd, 0 if view else 1, ISSUE if view else "", "")
subprocess.run = fake
spec = importlib.util.spec_from_file_location("runner", HERE / "runner.py")
R = importlib.util.module_from_spec(spec); sys.modules["runner"] = R; spec.loader.exec_module(R)
R.__name__ = "__main__"; sys.modules["__main__"] = R      # a run is `python runner.py <n>`
LOG = []      # the "fresh:" lines the factory prints, from whichever loaded copy
class Out:
    def write(self, text): LOG.extend(l for l in text.splitlines() if l.startswith("fresh: ")); return sys.__stdout__.write(text)
    def flush(self): sys.__stdout__.flush()
sys.stdout = Out()
STAMP = [time.time()]

def change(name, old, new):
    p = HERE / name; text = p.read_text(encoding="utf-8")
    assert text.count(old) == 1, (name, old, text.count(old))
    p.write_text(text.replace(old, new), encoding="utf-8"); STAMP[0] += 10; os.utime(p, (STAMP[0], STAMP[0]))

def review():
    """The lane's cloud review through the real wait: -> the task the reviewer session was launched with."""
    got = []
    start = lambda n, task, cwd, **k: got.append(task) or {"ok": True}
    done = {"state": "done", "line": "VERDICT: PASS", "body": "VERDICT: PASS"}
    R.cloud_review(9, 3, "", start, lambda since: dict(done), task=getattr(R, "fresh_prompts", lambda: R)().remote_review_prompt(9, 3, "", {}), sleep=lambda s: None, clock=time.time)
    return got[0]

def one_block(task): return task[task.index("ONE CONTEXT (A/B trial"):task.index("=== END ACCEPTANCE ===")]

first = review()
assert "NEW-" not in first and "ACC-POINT" in one_block(first), first

# 1. runner.py and severity.py change while the run works; it then reaches review
change("runner.py", "running unattended in a cloud session. Change NO files", "NEW-RUNNER running unattended in a cloud session. Change NO files")
change("severity.py", "The command guard can refuse other shapes)", "NEW-HOW1 The command guard can refuse other shapes)")
task = review()
assert "NEW-RUNNER" in task, "a change in runner.py did not reach the review"
assert "NEW-HOW1" in task.replace(one_block(task), ""), "a change in severity.py did not reach the review"
# 2. the one-context block
assert "NEW-HOW1" in one_block(task), "the one-context block has the old post command"

# 2. the second reviewer and the tie-breaker: severity.py changes again during the review wait
post = lambda: R.severity.rest_post(R.cur_repo(), 3)      # as the runner does: built from the loaded severity.py at the moment of the call
change("severity.py", "NEW-HOW1", "NEW-HOW2")
change("severity.py", "comments -F body=@{name}", "comments -F body=@{name} --new-rest")
sides = {}
def side(tag, prompt):
    sides[tag] = prompt
    return "TIEBREAK: ACCEPT fine\nVERDICT: PASS-NOTES accepted: fine" if tag == "tiebreak" else "VERDICT: FIX x"
rv = "FINDING: 1 [security] @api/x.js:40 token in the log input: any request effect: key goes to the public log\nVERDICT: FIX the token is written to the log"
for rnd in (1, 2, 3):
    R.severity_round(9, 3, rnd, rv, "VERDICT: FIX the token is written to the log", side=side, state_runs=os.environ["RUNNER_RUNS"], post=post())
assert set(sides) == {"second", "tiebreak"}, sides
for tag, prompt in sides.items():
    assert "NEW-HOW2" in prompt and "--new-rest" in prompt, f"the {tag} prompt has the old post command: {prompt}"

# 3. the new code cannot be loaded: the old text, one log line
good = (HERE / "runner.py").read_text(encoding="utf-8")
del LOG[:]
change("runner.py", "NEW-RUNNER running", "NEW-BROKEN \")\n (running")
for _ in range(2):
    task = review()
    assert "NEW-RUNNER" in task and "NEW-BROKEN" not in task, task
assert len([l for l in LOG if "runner.py not reloaded" in l]) == 1 and len(LOG) == 1, LOG
(HERE / "runner.py").write_text(good, encoding="utf-8"); STAMP[0] += 10; os.utime(HERE / "runner.py", (STAMP[0], STAMP[0]))

# a file that fails half way through its load leaves no new name behind
review(); del LOG[:]
p = HERE / "severity.py"
p.write_text(p.read_text(encoding="utf-8") + "\ndef post_how(post): return 'HALF-LOADED'\nraise RuntimeError('broken')\n", encoding="utf-8")
STAMP[0] += 10; os.utime(p, (STAMP[0], STAMP[0]))
for _ in range(2):
    task = review()
    assert "HALF-LOADED" not in task and "NEW-HOW2" in task, task
assert len(LOG) == 1 and "severity.py not reloaded" in LOG[0], LOG
print("driver ok")
'''
    with tempfile.TemporaryDirectory() as tmp:
        repo, root = Path(tmp), Path(R.ROOT)
        shutil.copytree(root / "tools", repo / "tools", ignore=shutil.ignore_patterns(".runs", "__pycache__", "node_modules", "test_*", "scenarios_5523"))
        shutil.copy(root / "projects.toml", repo / "projects.toml")
        (repo / "tools" / "runner" / "config.local.toml").write_text("review_one_context = true\n", encoding="utf-8")
        (repo / "driver.py").write_text(driver, encoding="utf-8")
        p = REAL_PROCESSES[1]([sys.executable, str(repo / "driver.py"), str(repo)], stdout=-1, stderr=-2, encoding="utf-8", errors="replace",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "RUNNER_RUNS": tempfile.mkdtemp(dir=tmp)})
        out = p.communicate(timeout=60)[0]
        assert p.returncode == 0 and "driver ok" in out, out[-3000:]
    src = (root / "tools" / "runner" / "runner.py").read_text(encoding="utf-8")      # the lane's two review launches take the text the same way
    for call in ("task=fresh_prompts().remote_review_prompt(n, pr, rred, plan)", "task=fresh_prompts().rereview_prompt(n, pr, base, new, plan)",
                 "task = task or fresh_prompts().remote_review_prompt(n, pr, round1)"):
        assert call in src, call
