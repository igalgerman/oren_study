#!/usr/bin/env python3
"""Exercise the trial hold through the worker CLI with a fake agy and PR service."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

if os.name == "nt":
    raise SystemExit(0)

root = Path(tempfile.mkdtemp(prefix="agy-trial-"))
os.environ["OREN_TEST"] = "1"
os.environ.update(OREN_HOME=str(root), AGY_SETTINGS=str(root / "agy.json"))
import agy_launch as A
import agy_safety as S
import agy_task as G

work = root / "work"
work.mkdir()
exe = root / "agy"
exe.write_text(f"#!{sys.executable}\n" + '''import json, sys
from pathlib import Path
status = Path(__file__).with_name("mode").read_text()
if sys.argv[1:] == ["models"]:
    print("fake-high" if status != "missing" else "fake-high-extra")
elif sys.argv[1:] == ["login", "--status"]:
    pass
elif sys.argv[1:] == ["usage", "--json"]:
    print(json.dumps({"command": {"data": {"groups": [{"buckets": [
        {"window": "weekly", "remaining_fraction": 0.9},
        {"window": "5h", "remaining_fraction": 0.9},
    ]}]}}}))
else:
    with Path(__file__).with_name("starts").open("a") as out:
        print("started", file=out)
    if status != "fail":
        Path("tools/trial.txt").write_text("changed")
        print(json.dumps({"type": "result", "status": "SUCCESS", "response": "RESULT: DONE"}))
''')
exe.chmod(0o700)
(root / "agy.json").write_text(json.dumps({"user": "agy", "agy": str(exe), "work": str(work)}))
tree = root / "checkout"
(tree / "tools").mkdir(parents=True)
(tree / "tools/trial.txt").write_text("before")
trial_file = root / "agy_trial.json"
prs = {}
TRIAL = ["infra", "tier:small", "provider:agy"]

class System(A.System):
    def home(self, user):
        return str(root / "home")

    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        if str(exe) not in line:
            return 0, b"", b"", False
        p = subprocess.run(line, input=stdin, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr, False

class Env:
    on = True
    row = {"ids": {"trial": "fake"}, "models": {"trial": ["high"]}}
    system = System()
    private, main, runs, repo, gh_hosts = root, tree, root / "runs", "test/tools", None

    def __init__(self, labels):
        self.labels = labels
        self.said = []
        self.say = self.said.append

    def busy(self):
        return False

    def stat(self, *args, **kwargs):
        pass

    def sh(self, cmd, cwd=None):
        # Responses at the factory process boundary. No VCS command is executed.
        if cmd[1:3] == ["issue", "view"]:
            return 0, json.dumps({"title": "Small tool fix", "state": "OPEN",
                                  "labels": [{"name": l} for l in self.labels]})
        if cmd[1:3] == ["pr", "list"] and "--head" in cmd:
            pr = prs.get(cmd[cmd.index("--head") + 1])
            return 0, json.dumps([pr] if pr else [])
        if cmd[0] == sys.executable:
            return 0, "Fix the tool."
        if cmd[1:] == ["ls-files", "-z"]:
            return 0, "tools/trial.txt\0"
        raise AssertionError(cmd)


def deliver(sh, wt, n, repo, title, changed, model, effort, secrets, pr, out_dir, *, who):
    assert who == "agy" and changed == ["tools/trial.txt"]
    prs[f"lane/{n}"] = {"number": n, "state": "OPEN", "body": "agy run (model fake)"}
    return f"https://example.invalid/pull/{n}"


def go(n, labels=(), mode="ok"):
    (root / "mode").write_text(mode)
    (tree / "tools/trial.txt").write_text("before")
    env = Env(labels)
    with (patch.object(S, "free", return_value=[]),
          patch.object(S, "proven", return_value="today"),
          patch.object(G.T, "prepare", return_value=(tree, None)),
          patch.object(G, "known_secrets", return_value=set()),
          patch.object(G.T, "deliver", side_effect=deliver),
          patch.object(G.shutil, "rmtree")):
        code = G.main(["run", str(n), "--model", "fake", "--effort", "high"], env)
    return code, env.said[-1]


starts = root / "starts"
assert "small infra issue" in go(1)[1] and not starts.exists()
assert "did not list fake-high" in go(2, TRIAL, "missing")[1] and not trial_file.exists()
assert go(3, TRIAL)[0] == 0 and starts.read_text().count("started") == 1
prs["lane/3"]["body"] = "Updated during review"
assert "still in review" in go(4, TRIAL)[1] and starts.read_text().count("started") == 1
prs["lane/3"]["state"] = "MERGED"
assert go(5)[0] == 0 and json.loads(trial_file.read_text())["status"] == "merged"

trial_file.write_text("{}")
assert go(6, TRIAL, "fail")[0] == 1
assert "no result event" in json.loads(trial_file.read_text())["reason"]
assert go(7)[0] == 0

trial_file.write_text("{}")
assert go(8, TRIAL)[0] == 0
prs["lane/8"]["state"] = "CLOSED"
assert go(9)[0] == 0
assert json.loads(trial_file.read_text())["reason"] == "the trial PR closed without merging"
print("ok #6603 fake agy trial hold and release")
