"""#5315: one code base for every machine: a Linux-style config.local.toml gives Linux paths everywhere (runner tools, the prompts they send,
owner cards), no local file gives the values of the owner's PC as before. Each case runs in its own process, on its own copy of the settings.
Run: python3 tools/runner/test_machine_settings.py"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
from unittest import mock
os.environ["RUNNER_RUNS"] = os.environ.get("RUNNER_RUNS") or tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"

HERE = Path(__file__).resolve().parent
LINUX = """
worktree_prefix = "/srv/factory/wt-"
bash = "/usr/bin/bash"
extra_path = "/srv/factory/bin"
owner_python = "/usr/bin/python3"
main_checkout = "/srv/factory/a"
shots_dir = "/srv/factory/shots"
reports_dir = "/srv/factory/reports"
system_root = ""
hc = "/usr/local/bin/hc"
herdr_app = "/usr/local/bin/herdr-app"
executor_queue = "/srv/factory/executor_queue.md"
inspector_handoff = "/srv/factory/INSPECTOR_HANDOFF.md"
github_app_key = "/srv/factory/keys/app.pem"
"""

PC_PATH = re.compile(r"""(?<![A-Za-z0-9])[A-Za-z]:[/\\]{1,2}(?=[A-Za-z0-9])|97254|/c/|Oren_study""")

def probe(folder):
    """In the child: every place that knows a path, read through the settings in `folder`. Nothing is started and nothing outside .runs is written."""
    sys.path[:0] = [str(HERE), str(HERE.parent)]
    import localcfg
    conf = Path(folder) / "config.toml"; localcfg.load = lambda here=None: localcfg.load_file(conf)
    import owner_run; owner_run._py._cfg = localcfg.load
    import codex_launch, ghauth, handoff, owner_task, owner_todo, remote, runner as R
    child_path = R.run([sys.executable, "-c", "import os; print(os.environ['PATH'])"])[1].strip().removesuffix(os.environ["PATH"]).rstrip(os.pathsep)
    os.environ.pop("SystemRoot", None)
    openssl = []      # patched for this one call only: without the `cryptography` package (CI) the prompts below sign with openssl too
    with mock.patch("shutil.which", lambda *_: None), mock.patch("os.path.exists", lambda p: openssl.append(str(p)) or False): ghauth._openssl()
    return dict(cfg=json.dumps(R.CFG, ensure_ascii=False), child_path=child_path, bash=[R.BASH, remote.BASH], hc=[R.HC, remote.HC], herdr_app=R.HERDR_APP,
        integ=R.INTEG.as_posix(), main=R.MAIN_CHECKOUT.as_posix(), worker=R.worker_prompt(7, "pack"), review=R.review_prompt(7, 8),
        tab=owner_task.spawn_cmd(R.HC, 7, "t", "local", R.MAIN_CHECKOUT.as_posix()), progress=handoff.owner_task_progress(7), openssl=openssl,
        system32=Path(codex_launch.system32("cmd.exe")).as_posix(),
        steps=[x for s in json.loads(owner_todo.SEED.read_text(encoding="utf-8")) for x in owner_todo.expand_steps(s.get("steps_he", []))])

def run_probe(local=None):
    d = Path(tempfile.mkdtemp(prefix="ms-")); (d / "runs").mkdir()
    (d / "config.toml").write_text((HERE / "config.toml").read_text(encoding="utf-8"), encoding="utf-8")
    if local: (d / "config.local.toml").write_text(local, encoding="utf-8")
    p = subprocess.run([sys.executable, __file__, "--probe", str(d)], capture_output=True, text=True, encoding="utf-8", timeout=100,
                       env={**os.environ, "RUNNER_RUNS": str(d / "runs"), "PYTHONIOENCODING": "utf-8"})
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout.splitlines()[-1])

if "--probe" in sys.argv:
    print(json.dumps(probe(sys.argv[-1]))); sys.exit(0)

# no local file: today's values (literals, as the code held them before #5315)
pc = run_probe()
assert pc["bash"] == ["C:/Program Files/Git/bin/bash.exe"] * 2 and pc["hc"] == ["C:/Users/97254/AppData/Local/Programs/herdr-core/hc.exe"] * 2, pc
assert pc["herdr_app"] == "C:/Users/97254/AppData/Local/Programs/herdr-app/herdr-app.exe" and pc["child_path"] == "C:/work/Oren_study/bin", pc
assert pc["main"] == "C:/work/Oren_study/a" and pc["integ"] == "C:/work/Oren_study/wt-integrate" and pc["system32"] == "C:/Windows/System32/cmd.exe", pc
assert "into C:/work/Oren_study/shots/7/ and LOOK" in pc["worker"] and "C:/work/Oren_study/shots/7/ (look at them" in pc["review"]
assert pc["progress"] == "C:/work/Oren_study/reports/owner-task-7-progress.md" and pc["progress"] in pc["tab"][-1]
assert pc["openssl"] == ["C:/Program Files/Git/usr/bin/openssl.exe", "C:/Program Files/Git/mingw64/bin/openssl.exe"], pc["openssl"]
assert any(x.endswith("C:/Users/97254/miniforge3/python.exe C:/work/Oren_study/a/tools/owner_run.py --only 1837") for x in pc["steps"])

# a Linux-style local file: Linux paths everywhere, nothing of the PC left (a new path key in config.toml must be added to LINUX above)
lx = run_probe(LINUX)
left = {k: m[0] for k, v in lx.items() if (m := PC_PATH.search(v if isinstance(v, str) else "\n".join(v)))}
assert not left, f"PC paths left with a Linux settings file: {left}"
assert lx["bash"] == ["/usr/bin/bash"] * 2 and lx["hc"] == ["/usr/local/bin/hc"] * 2 and lx["child_path"] == "/srv/factory/bin", lx
assert "into /srv/factory/shots/7/ and LOOK" in lx["worker"] and "/srv/factory/shots/7/ (look at them" in lx["review"] and lx["integ"] == "/srv/factory/wt-integrate"
assert lx["progress"] == "/srv/factory/reports/owner-task-7-progress.md" and lx["progress"] in lx["tab"][-1]
assert any(x.endswith("/usr/bin/python3 /srv/factory/a/tools/owner_run.py --only 1837") for x in lx["steps"])
assert not any("{{" in x for x in pc["steps"] + lx["steps"]), "every token of the seed is filled in"

import localcfg
assert localcfg.native_path("/c/work/x") == "C:/work/x" and localcfg.native_path("/srv/c/x") == "/srv/c/x" and localcfg.native_path("D:/x") == "D:/x"
print("machine settings OK")
