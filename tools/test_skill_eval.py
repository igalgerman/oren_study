# #2473 skill_eval with a fake runner. Run: python3 tools/test_skill_eval.py
import json, os, sys, tempfile, hashlib
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skill_eval, utf8run
fails = []
def need(ok, msg):
    if not ok: fails.append(msg)

td = Path(tempfile.mkdtemp())
# fake runner: answers every case correctly only when the skill file says GOOD; BAD2 loses case c2
(td / "fake.py").write_text('''import sys, json
s = open(sys.argv[1], encoding="utf-8").read(); t = sys.argv[2]
ans = "seconds per file TOKENS: input= never to GitHub never merge core.html Refs" if "GOOD" in s else "nothing"
if "BAD2" in s: ans = ans.replace("TOKENS: input=", "")
print(json.dumps({"outcome": ans, "tokens": len(s)}))
''', encoding="utf-8")
runner = f"{sys.executable} {td / 'fake.py'}"
(td / "b.md").write_text("GOOD skill", encoding="utf-8")
(td / "a_same.md").write_text("GOOD skill", encoding="utf-8")
(td / "a_bad.md").write_text("GOOD BAD2 skill, longer", encoding="utf-8")
live = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "mp-tdd" / "SKILL.md"
h0 = hashlib.sha256(live.read_bytes()).hexdigest()
tool = str(Path(__file__).resolve().parent / "skill_eval.py")
def run(*a, **kw): return utf8run.run([sys.executable, tool, *a], capture_output=True, **kw)

cases = skill_eval.load_cases(skill_eval.CASES)
need(5 <= len(cases) <= 10, "case set must have 5-10 cases")

p = run("mp-tdd", "--before", str(td / "b.md"), "--after", str(td / "a_same.md"), "--runner", runner)
need(p.returncode == 0, f"same skill should exit 0, got {p.returncode} {p.stderr}")
need("before" in p.stdout and "after" in p.stdout and "pass rate" in p.stdout and "tokens" in p.stdout, "both columns, pass rate and tokens must print")
need("6/6" in p.stdout, "fake runner should pass 6/6 for GOOD skill")

p = run("mp-tdd", "--before", str(td / "b.md"), "--after", str(td / "a_bad.md"), "--runner", runner)
need(p.returncode == 1, "a differing case must exit 1")
need("DIFFERS: c2" in p.stdout, f"must list the differing case c2: {p.stdout}")
need("5/6" in p.stdout, "after column must show 5/6")

bad = run("mp-tdd", "--before", str(td / "b.md"), "--after", str(td / "a_same.md"), "--runner", sys.executable + " -c 'import sys;sys.exit(3)'")
need("no usable answer" in bad.stderr and bad.returncode == 1, "a crashing runner must be reported on stderr and fail")
need(run("mp-tdd", "--bogus").returncode == 2, "unknown flag must exit 2")
env = dict(os.environ); env.pop("SKILL_EVAL_RUNNER", None)
need(run("mp-tdd", "--before", str(td / "b.md"), "--after", str(td / "a_same.md"), env=env).returncode == 2, "no runner must exit 2")
c = run("mp-tdd", "--check")
need(c.returncode == 0 and "nothing run" in c.stdout, f"--check must be a dry run: {c.stdout}{c.stderr}")
need(hashlib.sha256(live.read_bytes()).hexdigest() == h0, "the live skill must never change")
if fails:
    print("FAIL:"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok")
