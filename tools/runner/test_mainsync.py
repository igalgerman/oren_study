"""#326 main sync + reloads: alarm when the main checkout is behind 10+ min or the sync is skipped twice in a row (names the
dirty files); after a sync that changes the panel mod -> /reload-plugins to the orchestrator when idle; CLAUDE.md /
ORCHESTRATOR.md / the inbox prompt changed -> that session is told to re-read it (one send, when idle); nightly: helper
worktrees under .claude/worktrees whose branch is pushed and merged/closed are removed. All with fakes.
Run: python3 tools/runner/test_mainsync.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229
import json, subprocess, sys
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R
import mainsync as M
import nightly as N
import watchdog as W

NOW = 1_800_000_000.0

# ---- 1. health: pure alarm rules ----
st = {}
skip = {"act": "skip", "behind": 3, "why": "main checkout has uncommitted changes", "dirty": ["oren2/index.html", "FLOW.md"]}
st, al = M.health(st, skip, NOW)
assert al and "oren2/index.html" in al and "FLOW.md" in al and "3 commits behind" in al, al     # #1877: a dirty tree alarms at once
st, al = M.health(st, skip, NOW + 360)
assert al is None, "same episode: not again within the hour"
st, al = M.health(st, skip, NOW + 3600)
assert al, "still stuck an hour later: once more"
st, al = M.health(st, {"act": "pull", "behind": 3}, NOW + 4000)
assert al is None and not st.get("since") and st.get("skips") == 0, st
# #1877: skip without dirty files (wrong branch): the old rule, two skips in a row
st, al = M.health({}, {"act": "skip", "behind": 1, "why": "main checkout is on x, not main", "dirty": []}, NOW); assert al is None
st, al = M.health(st, {"act": "skip", "behind": 1, "why": "main checkout is on x, not main", "dirty": []}, NOW + 60)
assert al and "2 times in a row" in al, al
# #1877: a failed fast-forward alarms AT ONCE and names it
st, al = M.health({}, {"act": "fail", "behind": 2, "why": "ff-only rc 128 diverged", "dirty": []}, NOW)
assert al and "fast-forward failed" in al and "diverged" in al, al
# #1877: up to date but dirty: alarm at once, no behind clock; clean again -> reset
st, al = M.health({}, {"act": "none", "behind": 0, "dirty": ["FLOW.md"]}, NOW)
assert al and "up to date but the tree is dirty" in al and "FLOW.md" in al and "since" not in st, (al, st)
st, al = M.health(st, {"act": "none", "behind": 0, "dirty": ["FLOW.md"]}, NOW + 600); assert al is None, "once an hour"
st, al = M.health(st, {"act": "none", "behind": 0, "dirty": []}, NOW + 700); assert al is None and st == {"skips": 0}, st
# behind 15+ min without two skips in a row (e.g. ff-only failures alternating with network errors) -> alarm
st = {}
fail = {"act": "net", "behind": 2, "dirty": []}
st, al = M.health(st, fail, NOW)
assert al is None
st, al = M.health(st, {"act": "net", "behind": None}, NOW + 300)   # network error: unknown, the clock keeps running
assert al is None
st, al = M.health(st, {"act": "net", "behind": None}, NOW + 899)
assert al is None, "behind 14 min: not yet"
st, al = M.health(st, {"act": "net", "behind": None}, NOW + 901)
assert al and "behind origin/main for 15 min" in al, al
# up to date -> reset
st, al = M.health(st, {"act": "none", "behind": 0}, NOW + 700)
assert al is None and st.get("skips") == 0 and not st.get("since")

# ---- 2. reload plan: pure ----
assert M.reload_plan(["oren2/talents.js"], "a", "a") == {}
p = M.reload_plan(["tools/mods/oren-lanes/hooks/lanes.ts", "CLAUDE.md"], "a", "a")
assert p["orchestrator"][0] == "/reload-plugins" and len(p["orchestrator"]) == 2 and "CLAUDE.md" in p["orchestrator"][1], p
assert len(p["inbox"]) == 1 and "CLAUDE.md" in p["inbox"][0], p
assert "inspector" not in p
p = M.reload_plan(["ORCHESTRATOR.md", "CLAUDE.md"], "a", "a")
assert len(p["orchestrator"]) == 1 and "ORCHESTRATOR.md" in p["orchestrator"][0] and "CLAUDE.md" in p["orchestrator"][0], "ONE send per session"
assert "ORCHESTRATOR.md" not in p["inbox"][0]
p = M.reload_plan(["tools/runner/recover.py"], "old prompt", "NEW PROMPT")
assert list(p) == ["inbox"] and "NEW PROMPT" in p["inbox"][0], p
assert M.reload_plan(["tools/runner/recover.py"], "same", "same") == {}, "recover.py changed elsewhere: no send"

# inbox prompt read from a recover.py source
src = 'X = 1\nINBOX_PROMPT = ("You are the INBOX. "\n                "Wait.")\n'
assert M.inbox_prompt(src) == "You are the INBOX. Wait."
assert M.inbox_prompt('R = " rule."\nINBOX_PROMPT = "Inbox."\nINBOX_PROMPT += R\n') == "Inbox. rule."      # #3205: a later += with an earlier name is part of the prompt
assert M.inbox_prompt('INBOX_PROMPT = "a"\nINBOX_PROMPT += make()\n') is None
assert M.inbox_prompt("x = 1") == "" and M.inbox_prompt("nothing here") is None and M.inbox_prompt("def (") is None
# #1043: the real recover.py source renders exactly as a fresh inbox gets it (repo name filled in, no source text)
import recover as RC, repos
real = (Path(__file__).parent / "recover.py").read_text(encoding="utf-8")
assert M.inbox_prompt(real) == RC.INBOX_PROMPT and repos.INFRA in RC.INBOX_PROMPT, "rendered prompt differs"
assert "repos.INFRA" not in M.inbox_prompt(real) and '" +' not in M.inbox_prompt(real)
# not evaluable -> None, never source
assert M.inbox_prompt('INBOX_PROMPT = make()') is None and M.inbox_prompt('INBOX_PROMPT = "a" + os.name') is None
# same rendered prompt, different source layout -> no send
assert M.inbox_prompt('INBOX_PROMPT = ("a " + repos.INFRA)') == M.inbox_prompt('INBOX_PROMPT = "a " + repos.INFRA')
assert M.reload_plan(["tools/runner/recover.py"], M.inbox_prompt('INBOX_PROMPT = ("a " + repos.INFRA)'), M.inbox_prompt('INBOX_PROMPT = "a " + repos.INFRA')) == {}

# ---- 3. deliver: one message per session per tick, only when idle; a failed send is kept ----
pending = {"orchestrator": ["/reload-plugins", "re-read"], "inbox": ["re-read inbox"]}
sent = []
status = {"orchestrator": "idle", "inbox": "working"}
left = M.deliver(pending, lambda n: status[n], lambda n, t: (sent.append((n, t)), 0)[1])
assert sent == [("orchestrator", "/reload-plugins")] and left == {"orchestrator": ["re-read"], "inbox": ["re-read inbox"]}, (sent, left)
left = M.deliver(left, lambda n: "working", lambda n, t: (sent.append((n, t)), 0)[1])
assert len(sent) == 1, "busy: nothing sent"
left = M.deliver(left, lambda n: "done", lambda n, t: 1)             # hc send failed: kept
assert left == {"orchestrator": ["re-read"], "inbox": ["re-read inbox"]}
left = M.deliver(left, lambda n: "blocked", lambda n, t: 0)          # a menu is open: never type into it
assert left == {"orchestrator": ["re-read"], "inbox": ["re-read inbox"]}
left = M.deliver(left, lambda n: "idle", lambda n, t: 0)
assert left == {}

# ---- 4. after_sync + tick with fakes: state on disk (a watchdog reload must not lose a pending send) ----
M.STATE = R.RUNS / "mainsync.json"
said, logs = [], []
shows = {"OLD:tools/runner/recover.py": 'INBOX_PROMPT = ("old")', "NEW:tools/runner/recover.py": 'INBOX_PROMPT = ("new one")'}
M.show = lambda rev, path: shows.get(f"{rev}:{path}", "")
info = {"act": "pull", "behind": 2, "old": "OLD", "new": "NEW",
        "changed": ["tools/mods/oren-lanes/hooks/lanes.ts", "tools/runner/recover.py"]}
M.after_sync(info, NOW, say=said.append, log=logs.append)
st = json.loads(M.STATE.read_text(encoding="utf-8"))
assert st["pending"] == {"orchestrator": ["/reload-plugins"], "inbox": [M.reload_plan(["x"], "old", "new one")["inbox"][0]]}, st
assert any("/reload-plugins" in l for l in logs), logs
sends = []
R.hc_json = lambda *a: {"state": "live", "status": {"state": "idle"}}
R.hc = lambda *a, timeout=300: (sends.append(a), (0, ""))[1]
M.deliver_tick(log=logs.append)
assert ("send", "orchestrator", "/reload-plugins") in sends and any(s[1] == "inbox" and "new one" in s[2] for s in sends), sends
assert json.loads(M.STATE.read_text(encoding="utf-8"))["pending"] == {}
# #1043: an unevaluable prompt -> one alarm, no source text queued
shows["NEW:tools/runner/recover.py"] = 'INBOX_PROMPT = build()'
said2, pend0 = [], None
M.save({}); M.after_sync(info, NOW, say=said2.append, log=logs.append)
st = json.loads(M.STATE.read_text(encoding="utf-8"))
assert len(said2) == 1 and "cannot be evaluated" in said2[0] and "inbox" not in st["pending"], (said2, st)
assert "build()" not in json.dumps(st)
shows["NEW:tools/runner/recover.py"] = 'INBOX_PROMPT = ("new one")'
# skips -> the alarm goes to say() (the watchdog: orchestrator + inspector)
M.save({}); M.after_sync(skip, NOW, say=said.append, log=logs.append)
M.after_sync(skip, NOW + 180, say=said.append, log=logs.append)
assert len(said) == 1 and "FLOW.md" in said[0], said

# ---- 5. sync_main fills info (real git, two temp repos) ----
REAL_SYNC = R.sync_main
tmp = Path(tempfile.mkdtemp(prefix="sync-"))
def git(*a, cwd): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()
origin, main = tmp / "origin.git", tmp / "main"
git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp)
git("clone", "-q", str(origin), str(main), cwd=tmp)
for k, v in (("user.email", "t@t"), ("user.name", "t")): git("config", k, v, cwd=main)
(main / "CLAUDE.md").write_text("v1\n"); git("add", ".", cwd=main); git("commit", "-qm", "1", cwd=main); git("push", "-q", "origin", "main", cwd=main)
other = tmp / "other"; git("clone", "-q", str(origin), str(other), cwd=tmp)
for k, v in (("user.email", "t@t"), ("user.name", "t")): git("config", k, v, cwd=other)
(other / "CLAUDE.md").write_text("v2\n"); git("commit", "-qam", "2", cwd=other); git("push", "-q", "origin", "main", cwd=other)
R.MAIN_CHECKOUT, R.REMOTE, R.BRANCH = main, "origin", "main"
R.run = lambda cmd, timeout=None, **kw: (lambda p: (p.returncode, p.stdout + p.stderr))(subprocess.run(cmd, capture_output=True, text=True))
(main / "CLAUDE.md").write_text("local edit\n")                     # dirty -> skip, names the file
info = {}
assert "uncommitted" in R.sync_main(info=info)
assert info["act"] == "skip" and info["behind"] == 1 and info["dirty"] == ["CLAUDE.md"], info
git("checkout", "--", "CLAUDE.md", cwd=main)
info = {}
assert "fast-forwarded" in R.sync_main(info=info)
assert info["act"] == "pull" and info["changed"] == ["CLAUDE.md"] and info["old"] != info["new"], info
info = {}
assert R.sync_main(info=info) == "" and info["act"] == "none" and info["behind"] == 0, info

# #3555: the mirror leaves the game checkout on a clean DETACHED head; the sync must still update it, with no skip alarm
(other / "CLAUDE.md").write_text("v3\n"); git("commit", "-qam", "3", cwd=other); git("push", "-q", "origin", "main", cwd=other)
git("checkout", "-q", "--detach", cwd=main)                       # what mirror.py leave() does
(main / "CLAUDE.md").write_text("dirty detached\n")              # dirty + detached: still skipped (never touches work)
info = {}
R.sync_main(info=info)
assert info["act"] == "skip" and "uncommitted" in info["why"], info
git("checkout", "--", "CLAUDE.md", cwd=main)
info = {}
msg = R.sync_main(info=info)
assert "fast-forwarded" in msg and info["act"] == "pull" and info["why"] == "", (msg, info)
assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=main) == "main"
st_, al_ = M.health({}, info, NOW); assert al_ is None, al_
git("checkout", "-q", "-b", "feature", cwd=main)                  # a real other branch is still never switched (check not weakened)
(other / "CLAUDE.md").write_text("v4\n"); git("commit", "-qam", "4", cwd=other); git("push", "-q", "origin", "main", cwd=other)
info = {}
assert "not main" in R.sync_main(info=info) and info["act"] == "skip", info
assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=main) == "feature"
git("checkout", "-q", "main", cwd=main)
R.sync_main(info={})                                               # back to current for the sections below

REAL_AFTER = M.after_sync
# ---- 6. watchdog sync_tick wires it: info to mainsync, pending delivered every tick ----
calls = []
R.sync_main = lambda log=None, info=None: (info.update(act="pull", behind=1, changed=[]), "main checkout fast-forwarded (1 commits)")[1]
M.after_sync = lambda info, now, say, log: calls.append(("after", info["act"]))
M.deliver_tick = lambda log: calls.append(("deliver",))
W.log = lambda m: None
W._sync.update(last=0.0, msg=""); W._net.clear()
W.sync_tick()
assert calls == [("deliver",), ("after", "pull")], calls
W.sync_tick()                                                        # within sync_minutes: no sync, but delivery still runs
assert calls[-1] == ("deliver",) and len(calls) == 3, calls

# ---- 7. nightly: helper worktrees under .claude/worktrees ----
prs = [{"headRefName": "worktree-a", "headRefOid": "aaa", "state": "MERGED"},
       {"headRefName": "worktree-b", "headRefOid": "bbb", "state": "CLOSED"},
       {"headRefName": "worktree-c", "headRefOid": "ccc", "state": "OPEN"},
       {"headRefName": "worktree-d", "headRefOid": "old", "state": "MERGED"}]
rows = [{"path": "wa", "branch": "worktree-a", "head": "aaa", "dirty": False, "remote_has_head": False},   # PR merged at its head
        {"path": "wb", "branch": "worktree-b", "head": "bbb", "dirty": False, "remote_has_head": True},    # closed
        {"path": "wc", "branch": "worktree-c", "head": "ccc", "dirty": False, "remote_has_head": True},    # PR still open: keep
        {"path": "wd", "branch": "worktree-d", "head": "new", "dirty": False, "remote_has_head": False},   # commits after the PR, not pushed: keep
        {"path": "we", "branch": "worktree-e", "head": "eee", "dirty": False, "remote_has_head": True},    # no PR: keep
        {"path": "wf", "branch": "worktree-a", "head": "aaa", "dirty": True, "remote_has_head": True},     # uncommitted work: keep
        {"path": "wg", "branch": "HEAD", "head": "aaa", "dirty": False, "remote_has_head": True}]         # detached: keep
assert N.stale_worktrees(rows, prs) == ["wa", "wb"], N.stale_worktrees(rows, prs)
assert N.stale_worktrees(rows, prs + [{"headRefName": "worktree-a", "headRefOid": "aaa", "state": "OPEN"}]) == ["wb"], "an open PR keeps it"

N.STATE = R.RUNS / "nightly.state.json"; N.save_state({})
real_rows = N.worktree_rows
removed, logs = [], []
N.worktree_rows = lambda: rows
N.GH = lambda argv, **kw: (0, json.dumps(prs))
R.remove_worktree = lambda wt, log=None: removed.append(wt)
assert N.worktrees_if_due(logs.append, now=NOW) == ["wa", "wb"] and removed == ["wa", "wb"]
assert any("worktree" in l and "wa" in l for l in logs), logs
assert N.worktrees_if_due(logs.append, now=NOW + 60) is None and len(removed) == 2, "once a day"
N.save_state({}); N.GH = lambda argv, **kw: (1, "Could not resolve host")
assert N.worktrees_if_due(logs.append, now=NOW) is None and len(removed) == 2 and not N.load_state().get("worktrees_day"), "gh down: retried"

# worktree_rows reads real git worktrees (temp repo)
wt_root = main / ".claude" / "worktrees"
git("worktree", "add", "-q", "-b", "worktree-x", str(wt_root / "x"), cwd=main)
N.R.MAIN_CHECKOUT = main
got = real_rows()
assert len(got) == 1 and got[0]["branch"] == "worktree-x" and got[0]["dirty"] is False and got[0]["remote_has_head"] is False, got
assert got[0]["head"] == git("rev-parse", "HEAD", cwd=wt_root / "x")

# #793: the GAME checkout gets the same behind / dirty alarm (text names the game checkout)
st, al = M.health({}, skip, NOW, path="/g/game")
assert al and "game checkout /g/game" in al and "in the main checkout" not in al and "in the game checkout" in al, al
print("test_mainsync: game checkout alarm ok")

# ---- 8. #1837: config.local.toml never makes the checkout dirty; any other dirty tracked file still skips; the fix line + one alarm a day ----
assert R.dirty_files(" M tools/runner/config.local.toml\n M tools/runner/runner.py\n?? x\n") == ["tools/runner/runner.py"]
# #2679: git warnings (stderr merged into the output) are no dirty files
assert R.dirty_files("warning: LF will be replaced by CRLF in a.txt.\n M tools/runner/runner.py\nfatal: x\nAM new.py\nR  a.py -> b.py\n") == ["tools/runner/runner.py", "new.py", "a.py -> b.py"], R.dirty_files("warning: LF will be replaced by CRLF in a.txt.\n M tools/runner/runner.py\nfatal: x\nAM new.py\nR  a.py -> b.py\n")
def push_other(name, text):
    p = other / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
    git("add", ".", cwd=other); git("commit", "-qm", "c " + text, cwd=other); git("push", "-q", "origin", "main", cwd=other)
push_other("tools/runner/runner.py", "x = 1\n")
(main / "tools" / "runner").mkdir(parents=True, exist_ok=True)
(main / "tools" / "runner" / "config.local.toml").write_text("remote_lanes = 3\n")                  # the owner's local overrides are there: pull
info = {}; REAL_SYNC(info=info)
assert info["act"] == "pull" and info["changed"] == ["tools/runner/runner.py"], info
(main / "tools" / "runner" / "runner.py").write_text("x = 2\n")                                       # any other dirty tracked file: skip
push_other("tools/runner/mainsync.py", "y = 1\n")
info = {}; assert "uncommitted" in REAL_SYNC(info=info)
assert info["act"] == "skip" and info["dirty"] == ["tools/runner/runner.py"], info
git("checkout", "--", "tools/runner/runner.py", cwd=main)

# ---- 8b. #2067: a dirty tools/runner/config.toml alone does not block the fast-forward while main leaves config.toml alone ----
push_other("tools/runner/config.toml", "a = 1\n")
info = {}; REAL_SYNC(info=info); assert info["act"] == "pull", info                                      # clean tree: config.toml arrives
(main / "tools" / "runner" / "config.toml").write_text("a = 1\ngame_checkout = \"/x\"\n")              # the owner's local edit
push_other("tools/runner/mainsync.py", "y = 2\n")
info = {}; msg = REAL_SYNC(info=info)
assert info["act"] == "pull" and info["changed"] == ["tools/runner/mainsync.py"] and "fast-forwarded" in msg, (msg, info)
assert (main / "tools" / "runner" / "config.toml").read_text() == "a = 1\ngame_checkout = \"/x\"\n", "the owner's edit is kept"
assert info["dirty"] == ["tools/runner/config.toml"], "still reported dirty (the daily alarm names the fix)"
(main / "tools" / "runner" / "runner.py").write_text("x = 3\n")                                       # config.toml + another dirty file: skip as before
push_other("tools/runner/mainsync.py", "y = 3\n")
info = {}; assert "uncommitted" in REAL_SYNC(info=info) and info["act"] == "skip", info
git("checkout", "--", "tools/runner/runner.py", cwd=main)
push_other("tools/runner/config.toml", "a = 2\n")                                                        # main touches config.toml too: skip
info = {}; assert "uncommitted" in REAL_SYNC(info=info) and info["act"] == "skip", info
git("checkout", "--", "tools/runner/config.toml", cwd=main)
info = {}; REAL_SYNC(info=info); assert info["act"] == "pull", info
# CODE OLD clears on the next tick: caught up -> no behind clock
st, al = M.health({"since": NOW, "behind": 2, "skips": 1, "dirty": ["tools/runner/config.toml"]}, {"act": "pull", "behind": 2, "dirty": []}, NOW + 3600)
assert al is None and "since" not in st, (st, al)

# the owner's config.toml edit is the known case: the alarm names the one-line fix and comes ONE time a day
cfg_skip = {"act": "skip", "behind": 15, "why": "main checkout has uncommitted changes", "dirty": ["tools/runner/config.toml"]}
st, al = M.health({}, cfg_skip, NOW)
assert al and "git show origin/main:tools/owner_scripts/1837_config_local.py > ../1837.py" in al and "python3 ../1837.py --check" in al and "tools/runner/config.toml" in al, al
for k in range(1, 24):                                                                                     # hourly checks for 23 h: no second alarm
    st, al2 = M.health(st, cfg_skip, NOW + k * 3600)
    assert al2 is None, (k, al2)
st, al3 = M.health(st, cfg_skip, NOW + 24 * 3600)
assert al3 and "1837_config_local.py" in al3, "again after a day"
other_skip = {"act": "skip", "behind": 3, "why": "main checkout has uncommitted changes", "dirty": ["FLOW.md"]}
st, al = M.health({}, other_skip, NOW)
assert al and "1837_config_local" not in al, "other dirty files: the old text"
st, al = M.health(st, other_skip, NOW + 3600)
assert al, "other dirty files: still hourly"
mixed = {"act": "skip", "behind": 3, "why": "main checkout has uncommitted changes", "dirty": ["tools/runner/config.toml", "tools/runner/runner.py"]}
st, al = M.health({}, mixed, NOW)
assert al and "commit, stash or revert them" in al and "1837_config_local" not in al and "tools/runner/runner.py" in al, al
st, al = M.health(st, mixed, NOW + 3600)
assert al, "config.toml plus another dirty file: still hourly, as before"

# ---- 9. #1837: a pull that changed tools/runner/*.py or config.toml -> ONE logged restart line (the watchdog and the next runner pass load the new code) ----
assert M.restart_files(["oren2/talents.js", "tools/runner/runner.py", "tools/runner/test_x.py", "tools/runner/config.toml"]) == ["tools/runner/runner.py", "tools/runner/config.toml"]
assert M.restart_files(["tools/runner/config.local.toml", "FLOW.md", "tools/runner/sub/x.py"]) == []
M.save({}); logs = []
REAL_AFTER({"act": "pull", "behind": 2, "old": "OLD", "new": "NEW1234", "changed": ["tools/runner/runner.py", "tools/runner/mainsync.py"]}, NOW, say=said.append, log=logs.append)
rl = [l for l in logs if "restart" in l]
assert len(rl) == 1 and "runner.py" in rl[0] and "NEW1234" in rl[0], logs
st = json.loads(M.STATE.read_text(encoding="utf-8"))
assert st["restart"] == {"new": "NEW1234", "files": ["tools/runner/runner.py", "tools/runner/mainsync.py"], "at": NOW}, st
logs.clear(); REAL_AFTER({"act": "pull", "behind": 1, "old": "A", "new": "B", "changed": ["FLOW.md"]}, NOW + 200, say=said.append, log=logs.append)
assert not [l for l in logs if "restart" in l], "no runner code changed: no restart line"
logs.clear(); REAL_AFTER({"act": "pull", "behind": 1, "old": "B", "new": "C", "changed": ["tools/runner/config.toml"]}, NOW + 300, say=said.append, log=logs.append)
rl = [l for l in logs if "restart" in l]
assert len(rl) == 1 and "config.toml is read again at that runner pass and at the next watchdog restart" in rl[0], logs
print("test_mainsync: #1837 ok")

# ---- 10. #1877: running code older than main -> alarm after 15 min; newer code on disk -> the watchdog restarts itself ----
files = ["tools/runner/runner.py"]
st, al = M.code_age({}, files, NOW); assert al is None and st["since"] == NOW
st, al = M.code_age(st, files, NOW + 44 * 60); assert al is None
st, al = M.code_age(st, files, NOW + 45 * 60); assert al and "CODE OLD" in al and "runner.py" in al, al
st, al = M.code_age(st, files, NOW + 50 * 60); assert al is None, "once an hour"
st, al = M.code_age(st, files, NOW + 45 * 60 + 3600); assert al, "again an hour later"
assert M.code_age(st, [], NOW) == ({}, None), "current code: reset"
assert M.restart_due({}, files, NOW) and not M.restart_due({}, [], NOW)
assert not M.restart_due({"tried": NOW}, files, NOW + 60) and M.restart_due({"tried": NOW}, files, NOW + 301), "retry after 5 min only"
# #2031: coalesced: one self-restart per 30 min unless the change is marked bug-fix
assert not M.restart_due({}, files, NOW + 600, last_restart=NOW), "10 min after a restart: held"
assert M.restart_due({}, files, NOW + 1801, last_restart=NOW), "30 min later: due"
assert not M.restart_due({}, files, NOW + 600, last_restart=NOW, bugfix=True), "#2270: bug-fix waits the 30 min too"
assert M.is_bugfix(["#1 Bug-fix: x"]) and M.is_bugfix(["bugfix y"]) and not M.is_bugfix(["add feature", ""])
# code_tick with fakes
diffs = {("BOOT", "HEAD"): ["tools/runner/runner.py", "FLOW.md"], ("BOOT", "origin/main"): ["tools/runner/runner.py"]}
M._diff = lambda a, b: diffs.get((a, b), [])
subj = []; M._subjects = lambda a, b: list(subj)
R.REMOTE, R.BRANCH = "origin", "main"
M.save({}); said, logs, restarts = [], [], []
os.environ.pop(M.BOOT_ENV, None)
assert M.code_tick(NOW, said.append, logs.append, lambda: restarts.append(1) or True) is False and not restarts, "no boot head: nothing"
os.environ[M.BOOT_ENV] = "BOOT"
assert M.code_tick(NOW, said.append, logs.append, lambda: restarts.append(1) or True) is True and restarts == [1], "newer code on disk: restart"
assert any("restart (#1877)" in l and "runner.py" in l for l in logs), logs
assert M.code_tick(NOW + 60, said.append, logs.append, lambda: restarts.append(1) or True) is False and restarts == [1], "tried a minute ago: not again"
assert any("reason:" in l and "#2031" in l for l in logs), logs      # each restart logs its reason
assert M.code_tick(NOW + 16 * 60, said.append, logs.append, lambda: False) is False and not any("CODE OLD" in t for t in said), said   # held on purpose by the 30 min rule: NO false alarm
assert any("waits" in l and "#2031" in l for l in logs), logs
assert M.code_tick(NOW + 46 * 60, said.append, logs.append, lambda: False) is False and any("CODE OLD" in t for t in said), said   # restart still not done after 45 min: alarm
subj.append("Bug-fix: watchdog")
assert M.code_tick(NOW + 52 * 60, said.append, logs.append, lambda: restarts.append(1) or True) is True and len(restarts) == 2, "bug-fix restarts once the 30 min gap has passed (#2270)"
subj.clear()
diffs.clear()
assert M.code_tick(NOW + 99999, said.append, logs.append, lambda: restarts.append(1)) is False and M.load()["code"] == {}, "up to date again"
# #2919: a successful restart (boot head changed) resets the age counter; the same boot head keeps it
diffs.update({("BOOT", "HEAD"): ["tools/runner/runner.py"], ("BOOT", "origin/main"): ["tools/runner/runner.py"],
              ("BOOT2", "HEAD"): [], ("BOOT2", "origin/main"): ["tools/runner/runner.py"]})
M.save({"code": {"since": NOW - 50 * 60, "boot": "BOOT"}, "last_restart": NOW}); said, logs = [], []
os.environ[M.BOOT_ENV] = "BOOT2"
M.code_tick(NOW, said.append, logs.append, lambda: False)
assert not any("CODE OLD" in t for t in said), said        # restarted: old since must not carry over
assert M.load()["code"]["since"] == NOW, M.load()
M.code_tick(NOW + 20 * 60, said.append, logs.append, lambda: False)
assert not any("CODE OLD" in t for t in said), said        # still inside STALE_MIN from the new start
M.code_tick(NOW + 46 * 60, said.append, logs.append, lambda: False)
assert any("CODE OLD" in t for t in said), said            # never picked up: alarms after STALE_MIN from the new start
M.save({"code": {"since": NOW - 50 * 60, "boot": "BOOT"}, "last_restart": NOW}); said = []
os.environ[M.BOOT_ENV] = "BOOT"
M.code_tick(NOW, said.append, logs.append, lambda: False)
assert any("CODE OLD" in t for t in said), said            # same boot head: restart failed, alarm stays
diffs.clear()
# restart_self (the real one): the child must not inherit the old BOOT_ENV; a failed spawn takes the lock back
# #5689: the new code is imported (a real child process) BEFORE the old watchdog gives up; a broken import keeps it alive, one alarm
assert W.import_check() == "", "the code in this checkout imports"
_here, _alarm, told = W.R.HERE, W.alarm, []
W.alarm = lambda rule, subject, text, **k: told.append((rule, subject, text))
_popen, popens = subprocess.Popen, []
W.R.FileLock("watchdog", note="watchdog loop").__enter__()
for bad, word in (("watchdog.py", "no_such_module_5689"), ("mainsync.py", "no_such_module_5689")):
    W.R.HERE = Path(tempfile.mkdtemp(prefix="broken-5689-"))
    for f in ("watchdog.py", "mainsync.py"): (W.R.HERE / f).write_text(f"import {word}\n" if f == bad else "", encoding="utf-8")
    told.clear()
    spawned_ok = []
    class NoChild(_popen):
        def __init__(self, cmd, *a, **k):
            if str(cmd[-1]).endswith("watchdog.py"): spawned_ok.append(cmd)
            super().__init__(cmd, *a, **k)
    subprocess.Popen = NoChild
    assert W.restart_self() is False and not spawned_ok, (bad, spawned_ok)
    subprocess.Popen = _popen
    assert W.R.FileLock("watchdog").info()[0] == os.getpid(), "the old watchdog keeps its lock"
    assert len(told) == 1 and word in told[0][2], told
W.R.FileLock("watchdog").__exit__()
W.R.HERE, W.alarm = _here, _alarm
_check, W.import_check = W.import_check, lambda: ""      # below: Popen is a fake
subprocess.Popen = lambda *a, **k: popens.append({**k, "argv": a[0]}) or None
W.R.pythonw = lambda: "pythonw"
os.environ[M.BOOT_ENV] = "OLDHEAD"
assert W.restart_self() is True and len(popens) == 1
assert popens[0]["argv"][0] == "pythonw" and popens[0].get("creationflags") == W.R.no_window(), "#2031: the self-restart starts hidden (no_window)"
assert M.BOOT_ENV not in popens[0]["env"] and popens[0]["env"].get("PATH") == os.environ.get("PATH"), "child env has no old boot head"
assert os.environ[M.BOOT_ENV] == "OLDHEAD", "own env untouched"
def _boom(*a, **k): raise OSError("spawn failed")
subprocess.Popen = _boom
assert W.restart_self() is False and W.R.FileLock("watchdog").info() and W.R.FileLock("watchdog").info()[0] == os.getpid(), "lock taken back on failure"
subprocess.Popen, W.import_check = _popen, _check
# the new child (no BOOT_ENV) sets its boot head to the checkout head (also over a stale value) and then does not restart again
os.environ[M.BOOT_ENV] = "OLDHEAD"; M.boot_head = lambda: "NEWHEAD"
os.environ[M.BOOT_ENV] = M.boot_head()
assert os.environ[M.BOOT_ENV] == "NEWHEAD"
diffs.clear(); diffs[("NEWHEAD", "HEAD")] = []; diffs[("NEWHEAD", "origin/main")] = []
M.save({}); again = []
assert M.code_tick(NOW + 300, said.append, logs.append, lambda: again.append(1) or True) is False and not again, "child on current code: no second restart"
# watchdog: a restart ends the process (fake _exit / spawn)
exits, spawned = [], []
W._exit = exits.append; W.restart_self = lambda: spawned.append(1) or True
M.code_tick = lambda now, say, log, restart: restart()
W._sync["last"] = 0.0; W.R.sync_main = lambda info=None, checkout=None: ""
M.after_sync = lambda *a, **k: None
W.sync_tick()
assert spawned == [1] and exits == [0], (spawned, exits)
print("test_mainsync: #1877 ok")
print("test_mainsync: ok")
