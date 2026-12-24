"""#5044 (#2051): the tokens Stop hook and its owner script tools/owner_scripts/install_tokens_stop_hook.py.
Hook: in a cloud session (CLAUDE_CODE_REMOTE=true) that posted a RESULT:/VERDICT:/TEST: comment with gh, but ran neither run_tokens.py nor wrote a TOKENS: line,
the reply may not end once; stop_hook_active, a local session, no result yet and any error all pass (fail open).
Script: --check changes nothing, unknown flags exit 2, backup first, unexpected settings = nothing changed, idempotent, the change reaches main by a PR (local bare origin here).
Run: python3 tools/runner/test_tokens_gate.py (CI only)"""
import contextlib, importlib.util, io, json, os, subprocess, sys, tempfile
os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPT = ROOT / "tools" / "owner_scripts" / "install_tokens_stop_hook.py"
sp = importlib.util.spec_from_file_location("owner5044", SCRIPT); S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)

fails = []
def check(n, c):
    print(("ok   " if c else "FAIL ") + n)
    if not c: fails.append(n)

SETTINGS = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "guard"}]}],
                      "Stop": [{"hooks": [{"type": "command", "command": "usage_record", "timeout": 10}]}]}, "enabledPlugins": {"x": True}}
def tree(settings=SETTINGS):
    t = Path(tempfile.mkdtemp(prefix="t5044-")); (t / ".claude" / "hooks").mkdir(parents=True)
    (t / ".claude" / "settings.json").write_text(settings if isinstance(settings, str) else json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    (t / "tools" / "runner").mkdir(parents=True); (t / "tools" / "runner" / "run_tokens.py").write_text("", encoding="utf-8")
    return t

# --- the hook, as the script installs it
t = tree(); rc, _ = S.install(t)
HOOK = t / ".claude" / "hooks" / "tokens_gate.py"
check("install writes the hook", rc == 0 and HOOK.read_text(encoding="utf-8") == S.HOOK)

def bash(cmd): return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}}
def transcript(*cmds, raw=None):
    f = Path(tempfile.mkdtemp(prefix="t5044tr-")) / "s.jsonl"
    f.write_text(raw if raw is not None else "\n".join(json.dumps(bash(c)) for c in cmds) + "\n", encoding="utf-8"); return str(f)
def run(ev, remote="true"):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
    if remote is not None: env["CLAUDE_CODE_REMOTE"] = remote
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(ev) if not isinstance(ev, str) else ev, capture_output=True, text=True, env=env)
    return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else None)

POST = "gh issue comment 5044 --repo o/r --body 'RESULT: DONE https://x/pull/1'"
rc, out = run({"transcript_path": transcript("git push", POST)})
check("blocks: result posted, no tokens line", rc == 0 and out and out["decision"] == "block" and "run_tokens.py" in out["reason"] and "TOKENS" in out["reason"])
for kind in ("VERDICT: PASS", "TEST: PASS"):
    rc, out = run({"transcript_path": transcript(f"gh api repos/o/r/issues/5/comments -f body='{kind} ok'")})
    check(f"blocks the {kind.split(':')[0]} variant", out is not None and out.get("decision") == "block")
rc, out = run({"transcript_path": transcript(f"gh pr comment 7 --body 'VERDICT: PASS'")})
check("blocks a PR comment verdict", out is not None and out.get("decision") == "block")
rc, out = run({"transcript_path": transcript(POST, "python3 tools/runner/run_tokens.py")})
check("passes after run_tokens.py", rc == 0 and out is None)
rc, out = run({"transcript_path": transcript("gh issue comment 5 --body 'RESULT: DONE x\nTOKENS: input=1 output=2 cache_read=3'")})
check("passes with an inline TOKENS line", rc == 0 and out is None)
rc, out = run({"transcript_path": transcript("git push", POST)}, remote=None)
check("passes locally (not remote)", rc == 0 and out is None)
rc, out = run({"transcript_path": transcript("git push", POST)}, remote="false")
check("passes when CLAUDE_CODE_REMOTE is not true", rc == 0 and out is None)
rc, out = run({"transcript_path": transcript("git push", "gh issue comment 5 --body 'STATUS: working'")})
check("passes with no result posted yet", rc == 0 and out is None)
rc, out = run({"transcript_path": transcript(POST), "stop_hook_active": True})
check("passes with stop_hook_active (never loops)", rc == 0 and out is None)
# #5054: a comment posted from a file made with the Write tool (--body-file / -F / body=@file) counts as posted text
def write(path, content): return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": path, "content": content}}]}}
def mixed(*entries):
    return transcript(raw="\n".join(json.dumps(e if isinstance(e, dict) else bash(e)) for e in entries) + "\n")
for flag in ("--body-file /tmp/s/r.md", "-F /tmp/s/r.md", "--body-file=/tmp/s/r.md"):
    rc, out = run({"transcript_path": mixed(write("/tmp/s/r.md", "RESULT: DONE https://x/pull/1\n"), f"gh issue comment 5 --repo o/r {flag}")})
    check(f"blocks a result posted with {flag.split()[0].split('=')[0]} from a Written file", out is not None and out.get("decision") == "block")
rc, out = run({"transcript_path": mixed(write("/tmp/s/v.md", "VERDICT: PASS\n"), "gh api repos/o/r/issues/5/comments -F body=@/tmp/s/v.md")})
check("blocks a gh api body=@file verdict", out is not None and out.get("decision") == "block")
rc, out = run({"transcript_path": mixed(write("/home/u/repo/r.md", "RESULT: DONE x\n"), "gh pr comment 7 --body-file r.md")})
check("blocks: relative --body-file matches the Written absolute path", out is not None and out.get("decision") == "block")
rc, out = run({"transcript_path": mixed(write("/tmp/s/r.md", "RESULT: DONE x\nTOKENS: input=1 output=2 cache_read=3\n"), "gh issue comment 5 --body-file /tmp/s/r.md")})
check("passes: the Written body file has the TOKENS line", rc == 0 and out is None)
rc, out = run({"transcript_path": mixed(write("/tmp/s/s.md", "STATUS: working\n"), "gh issue comment 5 --body-file /tmp/s/s.md")})
check("passes: a body file with no result", rc == 0 and out is None)
rc, out = run({"transcript_path": mixed(write("/tmp/s/r.md", "RESULT: DONE x\n"))})
check("passes: a result only written, never posted", rc == 0 and out is None)
# #5054: a read of the comments (gh api with no body / POST) is not a post
rc, out = run({"transcript_path": transcript("gh api repos/o/r/issues/5/comments --jq '.[].body | test(\"VERDICT:\")'")})
check("passes: a gh api comments READ that mentions VERDICT:", rc == 0 and out is None)
rc, out = run({"transcript_path": transcript("gh api -X POST repos/o/r/issues/5/comments --input body.json # RESULT: DONE")})
check("blocks: gh api -X POST comments", out is not None and out.get("decision") == "block")
for name, ev in (("missing transcript", {"transcript_path": "/nonexistent/x.jsonl"}), ("no transcript path", {}), ("bad stdin", "not json{"),
                 ("bad transcript lines", {"transcript_path": transcript(raw="{oops\n[1,2]\n\"s\"\n" + json.dumps({"type": "assistant", "message": {"content": "text"}}) + "\n")})):
    rc, out = run(ev)
    check(f"fails open: {name}", rc == 0 and out is None)

(t / "tools" / "runner" / "run_tokens.py").unlink()
rc, out = run({"transcript_path": transcript(POST)})
check("fails open: no runner here (game tree)", rc == 0 and out is None)

# --- install: idempotent, keeps the other hooks, refuses an unexpected file
st = json.loads((t / ".claude" / "settings.json").read_text(encoding="utf-8"))
stop_cmds = [h["command"] for e in st["hooks"]["Stop"] for h in e["hooks"]]
check("Stop entry added, the old Stop hook kept", len(stop_cmds) == 2 and stop_cmds[0] == "usage_record" and "tokens_gate.py" in stop_cmds[1])
check("other settings kept", st["hooks"]["PreToolUse"] == SETTINGS["hooks"]["PreToolUse"] and st["enabledPlugins"] == {"x": True})
before = (t / ".claude" / "settings.json").read_text(encoding="utf-8")
rc, msg = S.install(t)
check("second run changes nothing", rc == 0 and "lready" in msg and (t / ".claude" / "settings.json").read_text(encoding="utf-8") == before)
for name, bad in (("not json", "{oops"), ("hooks not a dict", json.dumps({"hooks": []})), ("Stop not a list", json.dumps({"hooks": {"Stop": {}}}))):
    u = tree(bad); rc, msg = S.install(u)
    check(f"unexpected settings ({name}): nothing changed", rc == 1 and "Nothing changed" in msg and (u / ".claude" / "settings.json").read_text(encoding="utf-8") == bad
          and not (u / ".claude" / "hooks" / "tokens_gate.py").exists())
u = tree(); (u / ".claude" / "hooks" / "tokens_gate.py").write_text("# someone else's\n", encoding="utf-8"); rc, msg = S.install(u)
check("a different tokens_gate.py already there: nothing changed", rc == 1 and json.loads((u / ".claude" / "settings.json").read_text(encoding="utf-8")) == SETTINGS)

# --- main: backup first, the change goes to main by a branch + PR, --check changes nothing
def g(cwd, *a): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
def repo():
    r = Path(tempfile.mkdtemp(prefix="t5044r-"))
    g(r, "init", "-q", "--bare", "-b", "main", "origin.git"); g(r, "clone", "-q", str(r / "origin.git"), "work")
    w = r / "work"; g(w, "config", "user.email", "t@example.invalid"); g(w, "config", "user.name", "t")
    (w / ".claude").mkdir(); (w / ".claude" / "settings.json").write_text(json.dumps(SETTINGS, indent=2) + "\n", encoding="utf-8")
    g(w, "add", "."); g(w, "commit", "-q", "-m", "init"); g(w, "push", "-q", "origin", "HEAD:main"); return r, w
r, w = repo()
q = io.StringIO()
with contextlib.redirect_stdout(q): rc = S.main(w, check=True, open_pr=lambda *a: 1 / 0, tmp=r / "tmpc")
check("--check changes nothing", rc == 0 and "CHECK" in q.getvalue() and not (r / "tmpc").exists() and g(w, "branch", "-a").count("owner/") == 0)
prs = []
with contextlib.redirect_stdout(io.StringIO()) as q: rc = S.main(w, open_pr=lambda root, b: prs.append(b) or 0, tmp=r / "tmp1")
check("real run: backup, branch pushed, PR opened, undo printed", rc == 0 and len(prs) == 1 and (r / "tmp1" / "settings.json.bak-5044").read_text(encoding="utf-8") == json.dumps(SETTINGS, indent=2) + "\n"
      and "Undo" in q.getvalue())
check("branch has the hook and the Stop entry", g(r / "origin.git", "show", f"{prs[0]}:.claude/hooks/tokens_gate.py") == S.HOOK
      and "tokens_gate.py" in g(r / "origin.git", "show", f"{prs[0]}:.claude/settings.json"))
check("main and the working copy unchanged", "tokens_gate" not in g(r / "origin.git", "show", "main:.claude/settings.json") and not (w / ".claude" / "hooks" / "tokens_gate.py").exists())
g(r / "origin.git", "update-ref", "refs/heads/main", prs[0])     # the PR merged
with contextlib.redirect_stdout(io.StringIO()) as q: rc = S.main(w, open_pr=lambda *a: 1 / 0, tmp=r / "tmp2")
check("already on main: nothing changed", rc == 0 and "lready" in q.getvalue() and not (r / "tmp2").exists())

p = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True)
check("unknown flag exits 2", p.returncode == 2)
reg = json.loads((ROOT / "tools" / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"]
check("registered", any(e["file"] == SCRIPT.name for e in reg))

# the hook committed in this repo is the script's copy, the committed settings call it, and the game export ships it (the settings are exported)
committed = ROOT / ".claude" / "hooks" / "tokens_gate.py"
check("committed hook equals the script's copy", committed.is_file() and committed.read_text(encoding="utf-8") == S.HOOK)
stop = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]["Stop"]
check("committed settings call the hook on Stop", any("tokens_gate.py" in h["command"] for g_ in stop for h in g_["hooks"]))
sys.path.insert(0, str(ROOT / "tools" / "split")); import common as C
check("the game export ships the hook", ".claude/hooks/tokens_gate.py" in C.GAME_FILES)

print(f"{len(fails)} failed" if fails else "all passed"); sys.exit(1 if fails else 0)
