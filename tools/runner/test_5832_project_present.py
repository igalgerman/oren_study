# #5832: with a project registered, the factory's own tests still pass: python3 tools/runner/test_5832_project_present.py
import os, subprocess, sys, tempfile; os.environ["OREN_TEST"] = "1"
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import testreg, add_project as A, projects as P

# the files that read the registry through runner code and count or name the repos
FILES = ("repos", "remote", "add_project", "canary", "console", "live_cmd", "journal_view", "4587_main_loop",
         "5036_pass_snapshot", "5523_scenarios", "watchdog_gh_budget", "repeat_reads")
o = type("O", (), dict(repo="acme/demo", path="demo/", test="npm test", checkout=""))
reg = Path(tempfile.mkdtemp(prefix="withproj-")) / "projects.toml"
reg.write_text(testreg.REG.read_text(encoding="utf-8") + A.block("demo", o, True, []), encoding="utf-8")
assert "demo" in P.added(P.load(reg)), "the block is a real added project"
env = {**{k: v for k, v in os.environ.items() if not k.startswith("OREN_TEST")}, "PROJECTS_TOML": str(reg)}   # each file as CI starts it

def run(name):
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "runner" / f"test_{name}.py")], cwd=ROOT, env=env,
                       capture_output=True, text=True, errors="replace", timeout=240)
    return name, r.returncode, (r.stdout + r.stderr)[-1500:]

with ThreadPoolExecutor(4) as ex: bad = [(n, out) for n, rc, out in ex.map(run, FILES) if rc]
for n, out in bad: print(f"== test_{n}\n{out}")
assert not bad, f"fail with a project registered: {[n for n, _ in bad]}"
print("ok #5832 the tool tests pass with a project registered")
