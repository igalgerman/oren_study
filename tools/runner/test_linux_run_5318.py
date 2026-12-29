"""#5318: one whole watchdog tick and one whole runner pass on Linux, each as its own real process, against a fake gh and a fake terminal tool.
A copy of tools/ in a temp git repo with its own settings file; no token, no network (a dead proxy). Run: python3 tools/runner/test_linux_run_5318.py"""
import json, os, re, shutil, stat, subprocess, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"      # this process only: the two real programs below get their own small environment
if not sys.platform.startswith("linux"): print("skipped: Linux only"); sys.exit(0)
ROOT = Path(__file__).resolve().parents[2]
T = Path(tempfile.mkdtemp(prefix="linux-run-5318-")); repo, b, calls = T / "a", T / "bin", T / "calls.jsonl"
shutil.copytree(ROOT / "tools", repo / "tools", ignore=shutil.ignore_patterns(".runs", "node_modules", "__pycache__", "config.local.toml", "test_*"))
for f in ("CLAUDE.md", "FLOW.md", "projects.toml", "GLOSSARY.md"): (ROOT / f).exists() and shutil.copy(ROOT / f, repo / f)
b.mkdir(); (T / "home").mkdir()

FAKE = f"""#!{sys.executable}
import json, os, sys
a = sys.argv[1:]; s = " ".join(a); tool = os.path.basename(sys.argv[0])
with open({str(calls)!r}, "a") as f: f.write(json.dumps([tool, *a]) + "\\n")
ISSUE = {{"number": 7, "title": "A small task", "state": "OPEN", "labels": [{{"name": "pack"}}, {{"name": "blocked"}}], "createdAt": "2026-12-20T08:00:00Z",
         "updatedAt": "2026-12-20T08:00:00Z", "body": "## Acceptance\\n- [ ] it works", "author": {{"login": "igalgerman"}}, "comments": []}}
if tool == "hc": print(json.dumps({{"terminals": []}}) if a[:1] == ["ls"] else "{{}}")
elif a[:2] == ["issue", "list"]: print(json.dumps([ISSUE] if "--label" not in a else []))
elif a[:2] == ["issue", "create"]: print("https://github.com/x/y/issues/9")
elif " view" in s: print("{{}}")
elif a[:2] == ["api", "graphql"]:      # the watchdog's one read of GitHub: one open issue, nothing else
    page = lambda *n: {{"totalCount": len(n), "pageInfo": {{"hasNextPage": False, "endCursor": None}}, "nodes": list(n)}}
    iss = {{**ISSUE, "labels": {{"nodes": ISSUE["labels"]}}, "comments": {{"totalCount": 0, "nodes": []}}}}
    print(json.dumps({{"data": {{"rateLimit": {{"cost": 1}}, "repository": {{"open": page(iss), "closed": page(), "prs": page(), "openPrs": {{"totalCount": 0}}, "refs": page()}}}}}}))
elif a[:1] == ["api"] or "--json" in a: print("[]")
"""
# watchdog_max_live_steps: on a loaded machine the cap (#5847, tested in test_5847_overload.py) skips steps, also the one that sends the alarm checked below
for name in ("gh", "hc", "claude"): f = b / name; f.write_text(FAKE); f.chmod(f.stat().st_mode | stat.S_IEXEC)
(repo / "tools/runner/config.local.toml").write_text("\n".join(f"{k} = {json.dumps(v)}" for k, v in {
    "hc": str(b / "hc"), "herdr_app": str(b / "no-app"), "bash": "/bin/bash", "extra_path": str(b), "main_checkout": str(repo), "worktree_prefix": str(T / "wt-"),
    "shots_dir": str(T / "shots"), "reports_dir": str(T / "reports"), "owner_python": sys.executable,
    "executor_queue": str(T / "executor_queue.md"), "inspector_handoff": str(T / "INSPECTOR_HANDOFF.md"), "github_app_key": "",
    "watchdog_max_live_steps": 99}.items()) + "\n")
env = {"PATH": f"{b}:/usr/local/bin:/usr/bin:/bin", "HOME": str(T / "home"), "OREN_HOME": str(T / "home/private"), "LANG": "C.UTF-8", "PYTHONUTF8": "1", "GIT_TERMINAL_PROMPT": "0",
       "GIT_CONFIG_GLOBAL": str(T / "gitconfig"), **{k: "http://127.0.0.1:9" for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")}}
(T / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n")
def git(*a, cwd=repo): subprocess.run(["git", *a], cwd=cwd, env=env, check=True, capture_output=True)
git("init", "-q"); (repo / ".gitignore").write_text(".runs/\n__pycache__/\nconfig.local.toml\n"); git("add", "-A"); git("commit", "-qm", "x")
git("clone", "-q", "--bare", str(repo), str(T / "origin.git")); git("remote", "add", "origin", str(T / "origin.git")); git("fetch", "-q", "origin")

BAD = re.compile(r"Traceback|failed: \w+(?:Error|Exception)|(?:File|Module)NotFound|WinError|(?:Name|Attribute|Import|Type|OS|Permission)Error|tasklist|taskkill|powershell|\.exe\b|abandon|refresh failed", re.I)
def go(name, *argv):
    p = subprocess.run([sys.executable, str(repo / "tools/runner" / argv[0]), *argv[1:]], cwd=repo, env=env, capture_output=True, text=True, timeout=240, stdin=subprocess.DEVNULL)
    logs = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted((repo / "tools/runner/.runs").glob("*.log")))
    text = p.stdout + p.stderr + logs
    bad = [l for l in text.splitlines() if BAD.search(l)]
    assert p.returncode == 0 and not bad, f"{name}: exit {p.returncode}\n" + "\n".join(bad or text.splitlines()[-15:])
    return text

runs = repo / "tools/runner/.runs"
out = go("runner pass", "runner.py", "--term=pass-1"); assert "pass: started=0" in out, out[-1500:]
assert not (runs / "pass.lock").exists(), "the pass lock is given back"
(runs / "codex").mkdir(parents=True, exist_ok=True); (runs / "codex" / "approved-5.json").write_text("{}")      # an approved Codex task that came along from the PC
out = go("watchdog tick", "watchdog.py", "--once")
assert (runs / "watchdog.beat").exists() and not (runs / "watchdog.lock").exists(), "the tick wrote its beat and gave the lock back"
pc = json.loads((runs / "pc.json").read_text()); assert pc["text"].startswith("PC: CPU ") and pc["counts"]["python"] >= 1, pc
# #5755: Codex enabled in the config and not set up here = the one alarm; nothing else about Codex, and nothing of it is started
alarm = "PROVIDERS: Codex is enabled but not set up"
assert alarm in out, out[-1500:]
said = [l for l in out.splitlines() if "codex" in l.lower() and " reloaded " not in l and alarm not in l]
assert not said and not (runs / "codex" / "auto.lock").exists() and not any("codex" in " ".join(c).lower() for c in map(json.loads, calls.read_text().splitlines()) if alarm not in " ".join(c)), said
seen = [json.loads(l) for l in calls.read_text().splitlines()]
assert [i["number"] for i in json.loads((runs / "gh_cache.json").read_text())["open"]] == [7], "the tick read GitHub"
assert {"gh", "hc"} <= {c[0] for c in seen}, "both fakes were really asked"
shutil.rmtree(T, ignore_errors=True)
print("ok #5318 linux run")
