# #854: python tools/split/test_mirror.py  (two fixture repos with local remotes, a fake gh; no network)
import io, json, os, subprocess, sys, tempfile, contextlib
from pathlib import Path
os.environ["PRIVATE_NAMES"] = "Zorro,זורו"; os.environ["PRIVATE_NAMES_FILE"] = os.devnull
tmp = Path(tempfile.mkdtemp(prefix="mirror-test-")); os.environ["RUNNER_RUNS"] = str(tmp / "runs")
personal_list = tmp / "personal_paths.txt"
personal_list.write_text("*.pdf\n", encoding="utf-8")
os.environ["SPLIT_PERSONAL_LIST"] = str(personal_list)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C, export as E, mirror as M
if not C.name_check_available():   # game-tree-optional (#1378): the export's verify step runs the GAME's name check; with no game tree there is nothing to export (#797)
    print("SKIP: no game tree in this checkout (the split tools retire with #797)"); sys.exit(0)

NEUTRAL, OTHER = C.neutral_email(), "someone" + "@" + "example.org"
def sh(cwd, *a, ok=False):
    e = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": OTHER, "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": OTHER}
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, env=e); assert r.returncode == 0 or ok, (a, r.stderr); return r.stdout.strip()
def put(root, files):
    for p, t in files.items():
        f = Path(root) / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(t, encoding="utf-8", newline="\n")

FILES = {"oren2/index.html": "".join(f"line {i}\n" for i in range(1, 21)), "oren2/talents.js": "// t\n", "tools/split/game_CLAUDE.md": "# game rules\n",
         "HOWTO.md": "flow\n", "tools/runner/x.py": "infra\n"}
infra = tmp / "infra"; infra.mkdir(); put(infra, FILES)
ibare, gbare, gw = tmp / "i.git", tmp / "g.git", tmp / "game"
for b in (ibare, gbare): subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(b)], check=True)
subprocess.run(["git", "init", "-q", "-b", "main", str(infra)], check=True)
sh(infra, "remote", "add", "origin", str(ibare)); sh(infra, "add", "-A"); sh(infra, "commit", "-qm", "start"); sh(infra, "push", "-q", "-u", "origin", "main")
subprocess.run(["git", "clone", "-q", str(gbare), str(gw)], check=True, capture_output=True)
calls = []
def fake_gh(cmd, input=None):
    calls.append(cmd)
    if cmd[:3] == ["gh", "pr", "view"]: return 0, json.dumps({"state": pr_state[0], "autoMergeRequest": {"mergeMethod": "SQUASH"} if armed[0] else None, "statusCheckRollup": checks[0]})
    if "rerun-failed-jobs" in " ".join(cmd): reruns.append(cmd); return 0, ""
    if cmd[:3] == ["gh", "pr", "close"]: closes.append(cmd); pr_state[0] = "CLOSED"; sh(gbare, "branch", "-D", "mirror/" + sh(infra, "rev-parse", "HEAD")[:12]) if "--delete-branch" in cmd else None; return 0, ""
    if cmd[:3] == ["gh", "pr", "merge"]:
        if refuse_arm[0]: return 1, "GraphQL refused"
        armed[0] = True; return 0, ""
    if "pulls" in " ".join(cmd):
        prs.append(cmd); return 0, json.dumps({"html_url": f"https://example.test/o/g/pull/{len(prs)}"})
    return 0, ""
prs, pr_state, alarms, armed, refuse_arm = [], ["OPEN"], [], [False], [False]
checks, reruns, closes = [[]], [], []
E.RUN = fake_gh
with contextlib.redirect_stdout(io.StringIO()): assert E.sync(infra, gw, "o/g") == 0          # first import
assert sh(gbare, "for-each-ref", "--format=%(refname:short)").split() == ["main"]             # #1370: the first import IS main, no rename step
sh(gw, "fetch", "-q", "origin"); assert M.last_mirrored(gw) == sh(infra, "rev-parse", "HEAD")    # the mirror starts from the import's Synced-From trailer
rerun_rc = [0]
def fake_rerun(rid): reruns.append(["rerun", rid]); return rerun_rc[0], ("" if not rerun_rc[0] else "Resource not accessible")
def tick(now=1000.0):
    sh(gw, "fetch", "-q", "origin"); return M.tick(infra, gw, run=fake_gh, say=alarms.append, now=now, rerun=fake_rerun)
def merge_pr():                                       # the mirror PR is merged (squash = the branch tip becomes main here)
    br = "mirror/" + sh(infra, "rev-parse", "HEAD")[:12]
    sh(gbare, "update-ref", "refs/heads/main", f"refs/heads/{br}"); sh(gbare, "branch", "-D", br); pr_state[0] = "MERGED"
def commit_infra(files, msg="infra"):
    put(infra, files); sh(infra, "add", "-A"); sh(infra, "commit", "-qm", msg); sh(infra, "push", "-q", "origin", "main")
def reset_gw(): sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "--detach", "origin/main")

# ---- no change: no PR, no gh call, and again
assert "no allowlisted" in tick() and not prs
# an INFRA commit outside the allowlist: no PR
commit_infra({"HOWTO.md": "flow2\n"}); assert "no allowlisted change" in tick() and not prs
n = len(calls); assert tick() == "nothing to mirror" and len(calls) == n          # idle tick: zero gh calls
print("ok no change")

# ---- one delta: PR, neutral author, label, auto-merge, range only in title/body, state file, patch not overwrite
commit_infra({"oren2/talents.js": "// t2\n", "tools/split/game_CLAUDE.md": "# game rules v2\n", "HOWTO.md": "flow3 SECRET-PR-TEXT\n"}, "do not leak this text")
r = tick(); assert r.startswith("mirror PR #1"), r
assert len(prs) == 1 and "head=mirror/" + sh(infra, "rev-parse", "HEAD")[:12] in prs[0] and "base=main" in prs[0]
joined = " ".join(prs[0]); assert "leak" not in joined and "SECRET" not in joined and "Mirror INFRA " in joined
assert any("labels[]=mirror" in " ".join(c) for c in calls) and any(c[:3] == ["gh", "pr", "merge"] and "--auto" in c for c in calls)
br = "mirror/" + sh(infra, "rev-parse", "HEAD")[:12]
assert sh(gbare, "show", f"{br}:oren2/talents.js") == "// t2" and sh(gbare, "show", f"{br}:CLAUDE.md") == "# game rules v2"
assert sh(gbare, "show", f"{br}:.mirror-state") == sh(infra, "rev-parse", "HEAD") and C.commits_bad(gbare, f"main..{br}") == 0
assert sh(gbare, "show", f"{br}:HOWTO.md", ok=True) == ""
n = len(calls); assert "still open" in tick() and len(calls) == n + 1            # one call while a PR is open
merge_pr(); assert "no allowlisted" in tick(); assert len(prs) == 1
print("ok one delta")

# ---- several INFRA merges inside one tick = ONE PR; a commit made directly in GAME survives
sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "-B", "w", "origin/main"); put(gw, {"oren2/index.html": "line 1\nline 2\nline 3\nline 4\nline 5\nline 6\nline 7\nline 8\nline 9\nline 10\nGAME EDIT\nline 11\nline 12\nline 13\nline 14\nline 15\nline 16\nline 17\nline 18\nline 19\nline 20\n"})
C.git(gw, "add", "-A"); C.commit(gw, "direct game commit"); C.git(gw, "push", "-q", "origin", "w:main"); reset_gw()
idx = FILES["oren2/index.html"].replace("line 18\n", "line 18 INFRA\n")
commit_infra({"oren2/index.html": idx}, "one"); commit_infra({"oren2/new.js": "// new\n"}, "two")
prs.clear(); r = tick(); assert r.startswith("mirror PR") and len(prs) == 1, r
br = "mirror/" + sh(infra, "rev-parse", "HEAD")[:12]
got = sh(gbare, "show", f"{br}:oren2/index.html"); assert "GAME EDIT" in got and "line 18 INFRA" in got and sh(gbare, "show", f"{br}:oren2/new.js") == "// new"
merge_pr(); tick()
print("ok several deltas + direct GAME commit survives")

# ---- status: lag 0 only while the trees are equal; GAME-only edit shows as not equal
reset_gw(); out = "\n".join(M.status_lines(infra, gw)); assert "0 INFRA commits behind" in out
commit_infra({"oren2/talents.js": "// t3\n"}); out = "\n".join(M.status_lines(infra, gw)); assert "1 INFRA commits behind" in out and "(lag 0)" not in out, out
tick(); merge_pr(); tick(); reset_gw(); out = "\n".join(M.status_lines(infra, gw)); assert "0 INFRA commits behind" in out, out
print("ok status")

# ---- #2273: a refused auto-merge arm is re-armed by the next tick; a stuck mirror PR gives exactly one alert
commit_infra({"oren2/other2273.js": "// x\n"}); prs.clear(); alarms.clear(); refuse_arm[0] = True; armed[0] = False; pr_state[0] = "OPEN"
T0 = 50000.0; r = tick(T0); assert r.startswith("mirror PR") and not armed[0], r
refuse_arm[0] = False; r = tick(T0 + 60); assert armed[0] and "still open" in r and "refused" not in r, r   # next tick re-armed it
n = len(calls); tick(T0 + 120); assert not any(c[:3] == ["gh", "pr", "merge"] for c in calls[n:])             # armed: no more arm calls
armed[0] = False; refuse_arm[0] = True; r = tick(T0 + 180); assert "refused" in r and not armed[0], r          # an arm that fails again is reported, not hidden
assert not alarms
tick(T0 + 31 * 60); tick(T0 + 40 * 60); tick(T0 + 90 * 60)
assert len(alarms) == 1 and "stuck" in alarms[0], alarms                                                       # lag alarm even with the PR open: exactly one
refuse_arm[0] = False; merge_pr(); armed[0] = False; reset_gw(); assert "no allowlisted" in tick(T0 + 100 * 60)
print("ok re-arm + stuck PR alert (#2273)")

# ---- conflict: nothing half-applied, ONE alarm, mirror pauses, no new PR
sh(gw, "checkout", "-q", "-B", "w", "origin/main"); put(gw, {"oren2/talents.js": "// GAME wins\n"}); C.git(gw, "add", "-A"); C.commit(gw, "game edits same line"); C.git(gw, "push", "-q", "origin", "w:main"); reset_gw()
commit_infra({"oren2/talents.js": "// infra other\n"}); prs.clear(); alarms.clear()
r = tick(); assert r == "paused: conflict" and len(alarms) == 1 and sh(infra, "rev-parse", "HEAD")[:12] in alarms[0] and not prs, (r, alarms)
# #3780: a pause is ONE action line: the commit, the reason, the first git error line (path and reason, never text) and what to do
a0 = alarms[0]; assert a0.startswith(M.ACTION) and "Do:" in a0 and "mirror.py --resume" in a0 and "oren2/talents.js" in a0 and "patch failed" in a0, a0
assert "GAME wins" not in a0 and "infra other" not in a0, a0
assert M.rule_of(a0) == "MIRROR-PAUSED" and M.rule_of("MIRROR PR #1: rerun failed for run 5; will retry") == "MIRROR"
pause1 = M.load()["pauses"]; assert f"pause #{pause1}" in a0
assert sh(gw, "status", "--porcelain") == "" and not [x for x in sh(gbare, "for-each-ref", "--format=%(refname:short)").split() if x.startswith("mirror/")]
assert tick(2000.0) == "paused" and len(alarms) == 1 and len(prs) == 0
# lag alarm: paused for over 30 minutes = ONE alarm, once
tick(1000.0 + 31 * 60); tick(1000.0 + 40 * 60); assert len(alarms) == 2 and "lag" in alarms[1]
assert alarms[1].startswith(M.ACTION) and "Do:" in alarms[1] and "mirror.py --resume" in alarms[1] and M.rule_of(alarms[1]) == "MIRROR-PAUSED", alarms[1]   # #3780: the lag alarm of a paused mirror is an action line too
assert M.load()["pauses"] == pause1                      # the lag alarm is not a new pause
print("ok conflict pause + lag alarm")

# ---- --resume after the conflict is solved in GAME (the clashing edit is undone there): the mirror goes on
sh(gw, "checkout", "-q", "-B", "w", "origin/main"); put(gw, {"oren2/talents.js": "// t3\n"}); C.git(gw, "add", "-A"); C.commit(gw, "owner undoes the GAME edit"); C.git(gw, "push", "-q", "origin", "w:main"); reset_gw()
M.resume(); alarms.clear()
r = tick(5000.0); assert r.startswith("mirror PR") or "no allowlisted" in r, r
if r.startswith("mirror PR"): merge_pr()
print("ok resume")

# ---- verify hit: stops with one alarm naming path and count, never the text
commit_infra({"oren2/leak.js": "hi Zorro\n"}); prs.clear(); alarms.clear()
r = tick(6000.0); assert r == "paused: verify" and len(alarms) == 1 and "oren2/leak.js" in alarms[0] and "Zorro" not in alarms[0] and not prs, (r, alarms)
assert sh(gw, "status", "--porcelain") == ""
assert M.load()["pauses"] == pause1 + 1 and f"pause #{pause1 + 1}" in alarms[0] and alarms[0].startswith(M.ACTION) and "Do:" in alarms[0], alarms   # #3780: a new pause after a resume is a new line
print("ok verify hit")

# ---- restart: state in GAME + runs file; a PR closed without merge pauses; --stop
M.resume(); commit_infra({"oren2/leak.js": "clean\n"})
r = tick(7000.0); assert r.startswith("mirror PR"), r
n_state = M.load(); assert n_state["pr"]
import importlib; importlib.reload(M)                                  # "restart": a fresh process reads the files again
pr_state[0] = "CLOSED"; alarms.clear(); assert "paused" in tick(7100.0) and len(alarms) == 1
M.resume(); assert M.load()["paused"] == "" and "stopped" in M.stop()
assert M.tick(infra, gw, run=fake_gh, say=alarms.append) == "stopped"
print("ok restart + stop")
# ---- #2050: the exec bit follows the INFRA index in a mirror tick (delta patch + one-off drift fix); Windows-like: filemode off, disk bit lost
sh(infra, "config", "core.filemode", "false"); sh(gw, "config", "core.filemode", "false")
def mode_main(path):
    sh(gw, "fetch", "-q", "origin"); o = sh(gw, "ls-tree", "origin/main", path); return o.split()[0] if o else None
put(infra, {"oren2/tests/run.sh": "#!/bin/sh\n"}); sh(infra, "add", "-A"); sh(infra, "update-index", "--chmod=+x", "oren2/tests/run.sh")
os.chmod(infra / "oren2/tests/run.sh", 0o644); sh(infra, "commit", "-qm", "add exec"); sh(infra, "push", "-q", "origin", "main")
M.resume(); M.save({**M.load(), "stopped": False, "pr": None}); r = tick(5000.0); assert "mirror PR" in r, r
merge_pr(); reset_gw()
assert mode_main("oren2/tests/run.sh") == "100755", mode_main("oren2/tests/run.sh")
sh(gw, "update-index", "--chmod=-x", "oren2/tests/run.sh"); sh(gw, "commit", "-qm", "lost bit (old import)"); sh(gw, "push", "-q", "origin", "HEAD:main")
assert mode_main("oren2/tests/run.sh") == "100644"
commit_infra({"HOWTO.md": "flow2\n"}, "unrelated")
r = tick(6000.0); assert "mirror PR" in r, r
merge_pr(); reset_gw()
assert mode_main("oren2/tests/run.sh") == "100755"        # the one-off fix of an existing GAME file rides the next mirror PR
print("ok exec bit kept by mirror (#2050)")
# ---- #2064: drift is repaired on an idle tick too (no new INFRA commit): a chmod-only mirror PR by the neutral author
sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "-B", "main", "origin/main")
sh(gw, "update-index", "--chmod=-x", "oren2/tests/run.sh"); sh(gw, "commit", "-qm", "lost bit again"); sh(gw, "push", "-q", "origin", "HEAD:main")
assert mode_main("oren2/tests/run.sh") == "100644"
r = tick(8000.0); assert "mirror PR" in r, r
assert sh(gw, "log", "-1", "--format=%ae", "origin/mirror/" + M.infra_head(infra)[:12]) == NEUTRAL
merge_pr(); reset_gw()
assert mode_main("oren2/tests/run.sh") == "100755"
assert tick(9000.0) in ("nothing to mirror", "no allowlisted change") and tick(9100.0) == "nothing to mirror"   # nothing differs: no PR
sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "-B", "main", "origin/main")
sh(gw, "update-index", "--chmod=-x", "oren2/tests/run.sh"); sh(gw, "commit", "-qm", "lost bit a third time"); sh(gw, "push", "-q", "origin", "HEAD:main")
r = tick(9600.0); assert "mirror PR" in r, r                # the idle fast path (seen == head) still sees the drift
merge_pr(); reset_gw(); assert mode_main("oren2/tests/run.sh") == "100755"
print("ok idle drift repair (#2064)")
# fix round: an INFRA-100755 file missing from GAME is no drift (no raise, no PR); a bit GAME has and INFRA lacks is cleared
sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "-B", "main", "origin/main")
sh(gw, "rm", "-q", "oren2/tests/run.sh"); sh(gw, "commit", "-qm", "deleted in GAME"); sh(gw, "push", "-q", "origin", "HEAD:main")
assert tick(9900.0) in ("nothing to mirror", "no allowlisted change") and tick(10000.0) == "nothing to mirror"
assert sh(gw, "branch", "--show-current") != "mirror/" + M.infra_head(infra)[:12]
sh(gw, "checkout", "-q", "-B", "main", "origin/main"); put(gw, {"oren2/talents.js": "// t\n"})
sh(gw, "update-index", "--chmod=+x", "oren2/talents.js"); sh(gw, "commit", "-qm", "GAME bit INFRA lacks"); sh(gw, "push", "-q", "origin", "HEAD:main")
assert mode_main("oren2/talents.js") == "100755"
r = tick(10500.0); assert "mirror PR" in r, r
merge_pr(); reset_gw(); assert mode_main("oren2/talents.js") == "100644"
print("ok drift both ways, missing file ignored (#2064 fix round)")
# #4263: INFRA removing the exec bit reaches GAME too (the mode change rides a mirror PR, both ways)
def infra_bit(path, plus):
    sh(infra, "update-index", "--chmod=" + ("+x" if plus else "-x"), path); sh(infra, "commit", "-qm", "bit " + ("on" if plus else "off")); sh(infra, "push", "-q", "origin", "main")
infra_bit("oren2/talents.js", True); r = tick(10800.0); assert "mirror PR" in r, r
merge_pr(); reset_gw(); assert mode_main("oren2/talents.js") == "100755"
infra_bit("oren2/talents.js", False); r = tick(11000.0); assert "mirror PR" in r, r
merge_pr(); reset_gw(); assert mode_main("oren2/talents.js") == "100644"
print("ok INFRA removing the exec bit is mirrored (#4263)")
# ---- #3811: a file newly added to GAME_FILES reaches GAME on the next mirror run (its content did not change since the last mirrored commit, so no delta names it)
# cause: the mirror applies only the files that CHANGED between the last mirrored INFRA commit and INFRA main; an allowlist change alone changes no file.
NEWF = "tools/newgame.txt"
commit_infra({NEWF: "new game file\n"}, "add a file the allowlist does not name yet")
assert "no allowlisted change" in tick(11500.0) and not M.load()["pr"]
commit_infra({"oren2/c3811.js": "// x\n"}, "an unrelated game change moves the last mirrored commit past the new file")
r = tick(11600.0); assert r.startswith("mirror PR"), r
merge_pr(); reset_gw(); assert mode_main(NEWF) is None
_d = C.is_game_path.__defaults__; C.is_game_path.__defaults__ = (_d[0], _d[1] + (NEWF,), _d[2])      # the allowlist change: GAME_FILES gets the file (HEAD does not move; the main sync brings the change itself)
try:
    commit_infra({"HOWTO.md": "flow after allowlist\n"}, "the allowlist commit itself (outside the allowlist)")
    r = tick(11700.0); assert r.startswith("mirror PR"), r                                                  # before the fix: 'no allowlisted change'
    brn = "mirror/" + sh(infra, "rev-parse", "HEAD")[:12]
    assert sh(gbare, "show", f"{brn}:{NEWF}") == "new game file", "the new file is in the mirror PR"
    assert sh(gbare, "diff", "--name-only", "main", brn).split().count(NEWF) == 1
    merge_pr(); reset_gw(); assert mode_main(NEWF) == "100644"
    assert tick(11800.0) in ("nothing to mirror", "no allowlisted change") and not M.load()["pr"]           # now in GAME: no second PR
    # a file a GAME commit deleted on purpose (it WAS in GAME) is not brought back
    sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "-B", "main", "origin/main"); sh(gw, "rm", "-q", NEWF); sh(gw, "commit", "-qm", "deleted in GAME on purpose"); sh(gw, "push", "-q", "origin", "HEAD:main")
    assert tick(12500.0) in ("nothing to mirror", "no allowlisted change") and not M.load()["pr"] and tick(12600.0) == "nothing to mirror"
finally: C.is_game_path.__defaults__ = _d
print("ok a newly allowlisted file is mirrored once, a deliberate GAME delete stays (#3811)")
# ---- #2450: an idle tick (INFRA unchanged, fetched < 5 min ago) runs no git fetch (only the one rev-parse of INFRA main)
import subprocess as _sp
_calls = []; _real = _sp.run
_sp.run = lambda *a, **k: _calls.append(a) or _real(*a, **k)
try:
    M.save({**M.load(), "fetched": 20000.0, "seen": M.infra_head(infra), "behind_since": None, "pr": None})
    _r = M.tick(infra, gw, run=fake_gh, say=alarms.append, now=20100.0); assert _r == "nothing to mirror", (_r, M.load(), M.infra_head(infra))
    assert not [c for c in _calls if c and c[0] and c[0][0] == "git" and "fetch" in c[0]], _calls   # no fetch, so no console-window flash
finally: _sp.run = _real
print("ok idle tick skips git (#2450)")

# ---- #3362: a mirror PR with a red check is rerun once; still red -> closed and replaced at the current head; the lag alarm repeats daily and names the red check
RED = [{"name": "tests (5)", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "https://github.com/o/g/actions/runs/777/job/1"}, {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": "https://github.com/o/g/actions/runs/777/job/2"}]
M.resume(); M.save({**M.load(), "stopped": False, "pr": None, "paused": "", "behind_since": None, "lag_alarmed": False, "seen": ""})
commit_infra({"oren2/c3362.js": "// a\n"}); pr_state[0] = "OPEN"; armed[0] = True; prs.clear(); alarms.clear(); reruns.clear(); closes.clear(); checks[0] = []
K0 = 300000.0; r = tick(K0); assert r.startswith("mirror PR"), r; first = M.load()["pr"]
checks[0] = RED; r = tick(K0 + 60); assert len(reruns) == 1 and reruns[0][1] == "777" and not closes and "rerun" in r, (r, reruns)
checks[0] = [{**RED[0], "status": "IN_PROGRESS", "conclusion": ""}]; tick(K0 + 120); assert len(reruns) == 1 and not closes   # rerun running: wait
checks[0] = RED; prs.clear(); r = tick(K0 + 240)                                                                       # still red after the rerun
assert len(closes) == 1 and r.startswith("mirror PR") and len(prs) == 1, (r, closes, prs)
print("ok red mirror PR: rerun once, then replace (#3362)")
# ---- #3456: a refused rerun is reported as such (not 'still red'), is not counted as done, and is retried next tick
M.save({**M.load(), "pr": first, "rerun": None, "red": ""}); pr_state[0] = "OPEN"; checks[0] = RED; reruns.clear(); closes.clear(); alarms.clear(); rerun_rc[0] = 1
r = tick(K0 + 400); assert "rerun failed" in r and "still red" not in r and not closes and M.load()["rerun"] is None, (r, closes)
assert any("rerun" in a and "failed" in a for a in alarms) and not any("still red" in a for a in alarms), alarms
rerun_rc[0] = 0; r = tick(K0 + 460); assert "rerun once" in r and M.load()["rerun"] == first and len(reruns) == 2, (r, reruns)
print("ok failed rerun call is reported, not 'still red' (#3456)")
# ---- the lag clock restarts when the mirror PR merges (back-to-back PRs must not add up)
M.save({**M.load(), "pr": first, "behind_since": K0, "lag_alarmed": True, "paused": "", "rerun": None}); pr_state[0] = "MERGED"; checks[0] = []; alarms.clear()
r = tick(K0 + 3000); st = M.load(); assert st["behind_since"] in (None, K0 + 3000) and not st["lag_alarmed"] and not alarms, (st, alarms)   # cleared; a follow-up PR starts a NEW clock at now
print("ok lag clock reset on merge")
# lag alarm: after 24 h behind it repeats once a day and names the red check
st = {**M.load(), "pr": 5, "paused": "", "behind_since": K0, "lag_alarmed": False, "red": "tests (5)"}; alarms.clear()
M.lag_check(st, alarms.append, K0 + 31 * 60); assert len(alarms) == 1 and "tests (5)" in alarms[0], alarms
M.lag_check(st, alarms.append, K0 + 10 * 3600); assert len(alarms) == 1                                                  # not daily yet
M.lag_check(st, alarms.append, K0 + 25 * 3600); assert len(alarms) == 2 and "tests (5)" in alarms[1], alarms
M.lag_check(st, alarms.append, K0 + 26 * 3600); assert len(alarms) == 2                                                  # once a day
M.lag_check(st, alarms.append, K0 + 50 * 3600 + 120); assert len(alarms) == 3
print("ok lag alarm repeats daily and names the red check (#3362)")
# ---- #3457: the mirror branch is built in a temporary worktree; the game checkout is never dirty or detached, and the worktree is always removed
def wt_count(): return len([l for l in sh(gw, "worktree", "list").splitlines() if l.strip()])
M.resume(); M.save({**M.load(), "pr": None, "paused": "", "behind_since": None, "lag_alarmed": False, "seen": ""}); pr_state[0] = "OPEN"; armed[0] = True; prs.clear(); alarms.clear()
sh(gw, "fetch", "-q", "origin"); sh(gw, "checkout", "-q", "main"); sh(gw, "reset", "-q", "--hard", "origin/main")
head0 = sh(gw, "rev-parse", "HEAD"); seen_during = []
def spy_gh(cmd, input=None):
    if "pulls" in " ".join(cmd): seen_during.append((sh(gw, "status", "--porcelain"), sh(gw, "rev-parse", "--abbrev-ref", "HEAD"), wt_count()))
    return fake_gh(cmd, input)
commit_infra({"oren2/c3457.js": "// w\n"}); sh(gw, "fetch", "-q", "origin")
r = M.tick(infra, gw, run=spy_gh, say=alarms.append, now=K0 + 9000, rerun=fake_rerun); assert r.startswith("mirror PR"), r
assert seen_during == [("", "main", 2)], seen_during          # clean, still on main, one extra worktree while it worked
assert sh(gw, "rev-parse", "HEAD") == head0 and sh(gw, "rev-parse", "--abbrev-ref", "HEAD") == "main" and not sh(gw, "status", "--porcelain")
assert wt_count() == 1 and not sh(gw, "branch", "--list", "mirror/*"), sh(gw, "worktree", "list")
# a failing run (conflict) removes the worktree too
merge_pr(); M.save({**M.load(), "pr": None, "seen": "", "paused": ""}); sh(gw, "fetch", "-q", "origin")
put(gw.parent / "g2", {}); g2 = gw.parent / "g2"; subprocess.run(["git", "clone", "-q", str(gbare), str(g2)], check=True, capture_output=True)
put(g2, {"oren2/talents.js": "// changed in game\n"}); sh(g2, "add", "-A"); sh(g2, "commit", "-qm", "game"); sh(g2, "push", "-q", "origin", "main")
commit_infra({"oren2/talents.js": "// changed in infra\n"}); sh(gw, "fetch", "-q", "origin"); head1 = sh(gw, "rev-parse", "HEAD"); alarms.clear()
r = M.tick(infra, gw, run=fake_gh, say=alarms.append, now=K0 + 20000, rerun=fake_rerun); assert r == "paused: conflict", r
assert wt_count() == 1 and sh(gw, "rev-parse", "HEAD") == head1 and not sh(gw, "status", "--porcelain") and not sh(gw, "branch", "--list", "mirror/*")
print("ok mirror works in a temporary worktree (#3457)")
# ---- #4568: the mirror branch name is already on the remote (replaced PR, stale branch): the push is accepted under a suffixed name, the old branch stays
M.resume(); last0 = M.last_mirrored(gw); t0 = sh(infra, "show", f"{last0}:oren2/talents.js") + "\n"
sh(g2, "pull", "-q", "origin", "main"); put(g2, {"oren2/talents.js": t0}); sh(g2, "add", "-A"); sh(g2, "commit", "-qm", "game catches up"); sh(g2, "push", "-q", "origin", "main")
commit_infra({"oren2/talents.js": t0, "oren2/c4568.js": "// n\n"}); head2 = sh(infra, "rev-parse", "HEAD"); br2 = "mirror/" + head2[:12]
sh(gw, "fetch", "-q", "origin"); stale = sh(gw, "commit-tree", "-m", "stale", "origin/main^{tree}"); sh(gw, "push", "-q", "origin", f"{stale}:refs/heads/{br2}")
M.save({**M.load(), "pr": None, "seen": "", "paused": "", "rerun": None}); prs.clear(); alarms.clear()
r = tick(K0 + 30000); assert r.startswith("mirror PR"), (r, alarms)
assert sh(gbare, "rev-parse", br2) == stale, "the old remote branch is left untouched"
assert f"head={br2}-{int(K0 + 30000)}" in " ".join(prs[0]), prs[0]
assert sh(gbare, "show", f"{br2}-{int(K0 + 30000)}:oren2/c4568.js") == "// n"
# two mirror PRs for the same head with the same clock value do not collide
M.save({**M.load(), "pr": None, "seen": "", "paused": "", "rerun": None}); prs.clear(); sh(gw, "fetch", "-q", "origin")
r = tick(K0 + 30000); assert r.startswith("mirror PR"), (r, alarms)
assert f"head={br2}-{int(K0 + 30000)}-2" in " ".join(prs[0]), prs[0]
assert sh(gbare, "rev-parse", br2) == stale
print("ok mirror branch name already on the remote (#4568)")
# ---- #6495: the copy is off or more than 24 h behind while #796 is open -> one line for the orchestrator
import time as _time
behind_game = tmp / "behind-game"; subprocess.run(["git", "init", "-q", "-b", "main", str(behind_game)], check=True)
def mirrored_up_to(sha):
    put(behind_game, {M.STATE_FILE: sha + "\n"}); sh(behind_game, "add", "-A"); sh(behind_game, "commit", "-qm", "m", "--allow-empty")
    sh(behind_game, "update-ref", "refs/remotes/origin/main", "HEAD")
M.save({})
def off(game=behind_game, hours=0, is_open=True):
    got = []; M.off_alarm(infra, game, lambda: is_open, got.append, now=_time.time() + hours * 3600); return got
mirrored_up_to(sh(infra, "rev-parse", "HEAD"))
assert not off(hours=30), "nothing to copy"
commit_infra({"HOWTO.md": "flow6495\n"}); assert not off(hours=30), "a commit outside the game paths is no lag"
commit_infra({"oren2/talents.js": "// 6495\n"}); assert not off(hours=23), "less than 24 h behind"
line = off(hours=25); assert len(line) == 1 and "24 hours behind" in line[0] and line == off(hours=49), line   # the same text each time: the alarm dedupe holds it
assert not off(hours=25, is_open=False), "#796 closed"
for missing in ("", None): assert "game_checkout is not set" in off(missing)[0], missing
# the Do line names a step that works: the script is owner-only in the registry, so script_gate.py refuses it
assert "owner runs: python3 tools/owner_scripts/796_game_checkout.py" in off("")[0] and "script_gate" not in off("")[0], off("")
assert "not a git repo" in off(tmp / "nowhere")[0]
M.save({"paused": "does not apply"}); assert "paused: does not apply" in off()[0]
M.save({"stopped": True}); assert not off("", hours=25), "stopped with --stop"
M.save({})
print("ok #6495 mirror off / 24 h behind alarm")
# ---- #6495: a catch-up copy (changes older than 24 h) opens with auto-merge OFF and stays off; it waits for a review
M.save({}); pr_state[0] = "OPEN"; armed[0] = False; checks[0] = []; alarms.clear()
commit_infra({"oren2/talents.js": "// catch-up 6495\n"}); n = len(calls); late = _time.time() + 25 * 3600
assert "mirror PR #" in tick(late), alarms
again = tick(late + 3600)
merges = [c for c in calls[n:] if c[:3] == ["gh", "pr", "merge"]]
assert not merges and not armed[0] and "waits for a review" in again, (merges, again)
assert any(a.startswith(M.ACTION) and "auto-merge is off" in a and "review" in a for a in alarms), alarms
print("ok #6495 catch-up mirror PR has auto-merge off")
# ---- #6495: no GAME workflow reaches the production site unless DEPLOY_ENABLED is 1: every job with a deploy step hangs on the switch or deploys a preview
import re as _re
deploying = {}
for wf in (p for p in C.GAME_FILES if p.startswith(".github/workflows/")):
    text = (C.ROOT / wf).read_text(encoding="utf-8").split("\njobs:\n")[1]
    for name, body in _re.findall(r"(?ms)^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", text):
        if _re.search(r"deploy\.sh 2>&1|deploy_ci\.py voicemove|wrangler\S* (pages )?deploy", body): deploying[name] = body
assert sorted(deploying) == ["deploy", "preview-main", "voice-move"], sorted(deploying)
assert "if: needs.plan.outputs.sha != ''" in deploying["deploy"]
assert "vars.DEPLOY_ENABLED == '1'" in deploying["voice-move"] and "needs.deploy.outputs.deployed == 'true'" in deploying["voice-move"]
assert "PREVIEW: '1'" in deploying["preview-main"] and "PAGES_PROJECT: ${{ vars.PREVIEW_PROJECT }}" in deploying["preview-main"]
plan = (C.ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
assert "if: hashFiles('oren2/ci/deploy_ci.py') != '' && steps.switch.outputs.on == 'true'" in plan and "DEPLOY_ENABLED: ${{ vars.DEPLOY_ENABLED }}" in plan
print("ok #6495 every deploy step of a GAME workflow hangs on the deploy switch")
# a job with the Cloudflare token can write to production (voicecheck, voice key, database): with the switch off its `if` must be false
def runs_with_switch_off(body):
    cond = _re.search(r"(?m)^    if:\s*(.+?)(?:\s+#.*)?$", body)
    if not cond: return True
    expr = cond[1].strip().removeprefix("${{").removesuffix("}}")
    # with the switch off: the variable is not 1, `plan` gives no sha and `deploy` deploys nothing; every other condition may hold
    off_atoms = r"vars\.DEPLOY_ENABLED == '1'|needs\.deploy\.outputs\.deployed == 'true'|needs\.plan\.outputs\.sha != ''"
    expr = _re.sub(off_atoms, " False ", expr).replace("!cancelled()", " True ").replace("always()", " True ")
    expr = _re.sub(r"[\w.]+ [!=]= '[^']*'", " True ", expr).replace("&&", " and ").replace("||", " or ")
    return eval(expr.strip())
assert runs_with_switch_off("    steps: []\n") and runs_with_switch_off("    if: github.ref == 'refs/heads/main'\n")
assert not runs_with_switch_off("    if: vars.DEPLOY_ENABLED == '1'\n")
open_jobs = []
for wf in (p for p in C.GAME_FILES if p.startswith(".github/workflows/")):
    text = (C.ROOT / wf).read_text(encoding="utf-8").split("\njobs:\n")[1]
    for name, body in _re.findall(r"(?ms)^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", text):
        if "secrets.CLOUDFLARE_API_TOKEN" in body and name != "preview-main" and runs_with_switch_off(body):   # preview-main: the preview project only, checked above
            open_jobs.append(f"{wf}:{name}")
assert not open_jobs, f"these jobs can write to production with DEPLOY_ENABLED off: {open_jobs}"
print("ok #6495 every GAME job with the Cloudflare token hangs on the deploy switch")
print("test_mirror ok")

# #815: the guarded deploy flip (deploy_flip.py) and the merge hold that expires by itself
import deploy_flip as F, guards as G
VARS, ORDER = {}, []
# #1372: a fake GitHub for the switch's other preconditions (tests, preview comparison, running deploy) and the GAME deploy it starts
import re as _re
W = {}
def world_reset():
    W.clear(); W.update(head={"o/i": "i1", "o/g": "g1"}, tests={"o/i": ("completed", "success", "i1"), "o/g": ("completed", "success", "g1")},
                        preview=("success", "g1"), running={}, dispatched=[], dispatch_rc=0, job=["in_progress", "completed"], conclusion="success", polls=0)
world_reset()
def world(cmd, path, repo):
    if cmd[-1].endswith("/dispatches") or any(x.endswith("/dispatches") for x in cmd):
        if W["dispatch_rc"]: return 1, "HTTP 403"
        W["dispatched"].append(repo); return 0, ""
    if path.endswith("/cancel"): ORDER.append(("cancel", path.split("/")[-2])); return 0, "{}"
    if path.endswith("/commits/main"): return 0, json.dumps({"sha": W["head"][repo]})
    if "/workflows/tests.yml/runs" in path:
        t = W["tests"].get(repo); return 0, json.dumps({"workflow_runs": [{"status": t[0], "conclusion": t[1], "head_sha": t[2]}] if t else []})
    m = _re.search(r"/commits/(\w+)/status$", path)
    if m: st, sha = W["preview"]; return 0, json.dumps({"statuses": [{"context": "deploy-path", "state": "success"}] + ([{"context": "preview-compare", "state": st}] if sha == m.group(1) and st else [])})
    m = _re.search(r"/workflows/deploy.yml/runs\?status=(\w+)", path)
    if m: return 0, json.dumps({"total_count": 1 if m.group(1) in W["running"].get(repo, ()) else 0})
    if "/workflows/deploy.yml/runs?event=workflow_dispatch" in path:
        return 0, json.dumps({"workflow_runs": [{"id": 100, "status": "in_progress"}] if W["dispatched"] else []})
    if path.endswith("/runs/100/jobs?per_page=100"):
        W["polls"] += 1; i = min(W["polls"] - 1, len(W["job"]) - 1); stj = W["job"][i]
        return 0, json.dumps({"jobs": [{"name": "plan", "status": "completed", "conclusion": "success"},
                                       {"name": "deploy", "status": stj, "conclusion": W["conclusion"] if stj == "completed" else None}]})
    return 1, "HTTP 404: Not Found " + path
def vgh(cmd, input=None):
    path = next(x for x in cmd if x.startswith("repos/")); repo = "/".join(path.split("/")[1:3])
    if path == f"repos/{repo}": return 0, json.dumps({"permissions": {"push": True}})       # #5085: the owner login's role
    if "/actions/variables" not in path: return world(cmd, path, repo)
    if "-X" in cmd:
        val = next(x for x in cmd if x.startswith("value="))[6:]
        if repo in FAIL: return 1, "HTTP 403"
        if cmd[cmd.index("-X") + 1] == "PATCH" and repo not in VARS: return 1, "HTTP 404: Not Found"
        ORDER.append((repo, val)); VARS[repo] = val; return 0, "{}"
    if repo in READ403: return 1, "HTTP 403: Resource not accessible by integration"      # #1346: the App cannot read Actions variables
    if repo not in VARS: return 1, "HTTP 404: Not Found"
    return 0, json.dumps({"name": "DEPLOY_ENABLED", "value": VARS[repo]})
FAIL, READ403, R0 = set(), set(), tmp / "flip-runs"
rc, line = F.flip("o/i", "o/g", lag0=lambda: False, run=vgh, runs=R0); assert rc == 1 and "lag 0" in line and not ORDER, line          # refuse on lag
VARS.update({"o/i": "1", "o/g": "1"})
rc, line = F.flip("o/i", "o/g", run=vgh, runs=R0); assert rc == 1 and "both" in line and not ORDER, line                               # refuse when both are on
VARS.clear(); VARS["o/i"] = "1"                                                                                                       # GAME has no variable yet
held = []
_sh = G.set_hold; G.set_hold = lambda on, runs=None, now=None: (held.append((on, G.load(runs)["hold"])), _sh(on, runs, now))[1]
rc, line = F.flip("o/i", "o/g", run=vgh, runs=R0, sleep=lambda s: None); assert rc == 0 and ORDER == [("o/i", "0"), ("o/g", "1")] and "flipped" in line, (line, ORDER)
assert held[0][0] is True and held[-1][0] is False and [h[0] for h in held].count(False) == 1 and not G.load(R0)["hold"]                                                              # held during, released after
ORDER.clear(); FAIL.add("o/i"); held.clear()
rc, line = F.flip("o/i", "o/g", back=True, lag0=lambda: False, run=vgh, runs=R0)                                                       # back: GAME off, INFRA on fails
assert rc == 1 and VARS == {"o/i": "0", "o/g": "1"} and ORDER == [("o/g", "0"), ("o/g", "1")] and not G.load(R0)["hold"], (line, VARS, ORDER)   # GAME back on, hold released
G.set_hold = _sh; FAIL.clear()
G.set_hold(True, R0, now=1000.0)
assert G.load(R0, now=1000 + 60)["hold"] and G.tree_refusal(["oren2/a.js"], state=G.load(R0, now=1060))                            # held for a few minutes
assert not G.load(R0, now=1000 + 16 * 60)["hold"] and G.tree_refusal(["oren2/a.js"], state=G.load(R0, now=1000 + 16 * 60)) == ""   # expired by itself after 15 min
(R0 / G.STATE).write_text(json.dumps({"hold": True}), encoding="utf-8"); assert not G.load(R0)["hold"]                               # a hold without its time never sticks

# #1372 (#796 part C): one test per refusal (each names its precondition and changes nothing), the GAME deploy, a failed deploy
NOSLEEP = dict(run=vgh, runs=R0, sleep=lambda s: None)
def fresh(**kw):
    world_reset(); VARS.clear(); VARS["o/i"] = "1"; ORDER.clear(); W.update(kw)
fresh(); W["tests"]["o/g"] = ("completed", "failure", "g1")
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "tests" in line and "o/g" in line and not ORDER and not W["dispatched"], line    # red tests in GAME
fresh(); W["tests"]["o/i"] = ("completed", "failure", "i1")
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "tests" in line and "o/i" in line and not ORDER, line                    # red tests in INFRA
fresh(); W["tests"]["o/g"] = ("in_progress", None, "g1")
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "tests" in line and not ORDER, line                                       # tests not finished = not green
fresh(); W["tests"]["o/g"] = ("completed", "success", "old")
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "tests" in line and not ORDER, line                                       # green, but for an older main
fresh(); W["preview"] = (None, "g1")
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "preview" in line and not ORDER, line                                     # no preview comparison
fresh(); W["preview"] = ("failure", "g1")
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "preview" in line and not ORDER, line                                     # red preview comparison
fresh(); W["preview"] = ("success", "older")
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "preview" in line and not ORDER, line                                     # green, but for an older main
fresh(); W["running"] = {"o/g": ("in_progress",)}
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "deploy.yml run is active" in line and "o/g" in line and not ORDER, line         # a running deploy in GAME
fresh(); W["running"] = {"o/i": ("queued",)}
rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 1 and "deploy.yml run is active" in line and "o/i" in line and not ORDER, line         # a queued one in INFRA
fresh(); W["tests"]["o/i"] = ("completed", "failure", "i1"); W["preview"] = (None, "g1")
rc, line = F.flip("o/i", "o/g", lag0=lambda: False, **NOSLEEP); assert rc == 1 and "lag 0" in line and "tests" in line and "preview" in line, line   # all failures named at once
# a read that fails is a refusal too
def blind(cmd, input=None): return (1, "HTTP 502") if "/actions/variables" not in " ".join(cmd) else vgh(cmd)
fresh(); rc, line = F.flip("o/i", "o/g", run=blind, runs=R0, sleep=lambda s: None); assert rc == 1 and not ORDER, line
# all green: the switch, then the GAME deploy is started and confirmed BEFORE the hold is released
fresh(); held = []; _sh = G.set_hold; G.set_hold = lambda on, runs=None, now=None: (held.append((on, len(W["dispatched"]), W["polls"])), _sh(on, runs, now))[1]
rc, line = F.flip("o/i", "o/g", **NOSLEEP)
assert rc == 0 and ORDER == [("o/i", "0"), ("o/g", "1")] and W["dispatched"] == ["o/g"] and "deploy" in line and "live" in line, (line, ORDER)
rel = [h for h in held if h[0] is False]; assert len(rel) == 1 and rel[0][1] == 1 and rel[0][2] >= 2, held               # released after the dispatch and after the job completed
assert [h[0] for h in held if h[0]] and all(h[0] is not None for h in held) and not G.load(R0)["hold"]
G.set_hold = _sh
# already on in GAME only and nothing running: nothing to do, no second deploy
fresh(); VARS.clear(); VARS["o/g"] = "1"; rc, line = F.flip("o/i", "o/g", **NOSLEEP); assert rc == 0 and "nothing to do" in line and not W["dispatched"] and not ORDER, line
# #4984: a deploy.yml run whose only unfinished job is the voice pregen is no running deploy; any other unfinished job (or no job list) is
def runs_world(jobs):
    def run(cmd, input=None):
        path = next(x for x in cmd if x.startswith("repos/"))
        if "status=in_progress" in path: return 0, json.dumps({"total_count": 1, "workflow_runs": [{"id": 7}]})
        if "/workflows/deploy.yml/runs?status=" in path: return 0, json.dumps({"total_count": 0, "workflow_runs": []})
        if path.endswith("/runs/7/jobs?per_page=100"): return (0, json.dumps({"jobs": jobs})) if jobs is not None else (1, "HTTP 502")
        return 1, "HTTP 404 " + path
    return run
done = lambda n: {"name": n, "status": "completed"}
assert F.deploy_running("o/i", runs_world([done("plan"), done("deploy"), {"name": "pregen", "status": "in_progress"}])) == ""
assert "active" in F.deploy_running("o/i", runs_world([done("plan"), {"name": "deploy", "status": "in_progress"}, {"name": "pregen", "status": "queued"}]))
assert "active" in F.deploy_running("o/i", runs_world([done("plan"), {"name": "preview-main", "status": "in_progress"}]))
assert "active" in F.deploy_running("o/i", runs_world([])) and "active" in F.deploy_running("o/i", runs_world(None))     # no jobs yet / unreadable = active
# #4984: the flip waits for passing states (tests still running) with game-tree merges held, then flips; a real failure refuses at once
fresh(); W["tests"]["o/g"] = ("in_progress", None, "g1"); slept = []
def finish(s): slept.append(s); W["tests"]["o/g"] = ("completed", "success", "g1") if len(slept) >= 2 else W["tests"]["o/g"]
rc, line = F.flip("o/i", "o/g", run=vgh, runs=R0, sleep=finish, wait_s=600)
assert rc == 0 and "flipped" in line and len(slept) >= 2 and ORDER[:2] == [("o/i", "0"), ("o/g", "1")] and not G.load(R0)["hold"], (line, slept)
fresh(); W["tests"]["o/g"] = ("completed", "failure", "g1"); slept.clear()
rc, line = F.flip("o/i", "o/g", run=vgh, runs=R0, sleep=finish, wait_s=600); assert rc == 1 and not slept and not ORDER, line
fresh(); W["running"] = {"o/i": ("in_progress",)}; tick_t = [0]
def clk(): tick_t[0] += 100; return tick_t[0]
rc, line = F.flip("o/i", "o/g", run=vgh, runs=R0, sleep=lambda s: None, clock=clk, wait_s=600)
assert rc == 1 and "refused" in line and "active" in line and not ORDER and not G.load(R0)["hold"], line           # waited too long: refused, hold released
# #4984: --check without --game reads config `game_checkout` (by hand it read 'not at lag 0' every time)
assert F.game_checkout() is None or Path(F.game_checkout()).is_dir()
import go_line as _GL
seen, _gc, _ml, _mc = [], F.game_checkout, F.mirror_lag0, _GL.main_check
F.game_checkout = lambda: str(tmp); F.mirror_lag0 = lambda src, game: seen.append(Path(game)) or True
_GL.main_check = lambda infra, game, lag0, run, watch, now=None: 0 if lag0() else 1
try: assert F.main(["--check"]) == 0 and seen == [Path(tmp)], seen      # --check with no --game reads the mirror of config game_checkout
finally: F.game_checkout, F.mirror_lag0, _GL.main_check = _gc, _ml, _mc
# #4984: a wait that ends green and then an early refusal (switch unreadable) still releases the hold
fresh(); W["tests"]["o/g"] = ("in_progress", None, "g1"); slept.clear(); green_reads = []
def late403(cmd, input=None):      # #5085: the preconditions read the switch too, so it turns unreadable only after they passed
    if len(slept) >= 2 and "repos/o/i/actions/variables/DEPLOY_ENABLED" in cmd and "-X" not in cmd:
        green_reads.append(1)
        if len(green_reads) > 1: return 1, "HTTP 403: Resource not accessible by integration"
    return vgh(cmd)
rc, line = F.flip("o/i", "o/g", run=late403, runs=R0, sleep=finish, wait_s=600)
assert rc == 1 and "cannot read" in line and slept and not G.load(R0)["hold"], line
# a failed GAME deploy: exactly ONE switch on, and the line says which (INFRA, as before the switch)
for why, setup in (("job failed", lambda: W.update(conclusion="failure")), ("could not start", lambda: W.update(dispatch_rc=1)), ("job skipped", lambda: W.update(conclusion="skipped"))):
    fresh(); setup(); rc, line = F.flip("o/i", "o/g", **NOSLEEP)
    assert rc == 1 and VARS == {"o/i": "1", "o/g": "0"} and "o/i" in line and "deploy" in line and "on in" in line and not G.load(R0)["hold"], (why, line, VARS)
fresh(); W.update(conclusion="failure"); _v = vgh                              # the rollback cannot turn GAME off: GAME stays the one that is on, and it says so
def flaky(cmd, input=None):
    if "-X" in cmd and "/actions/variables" in " ".join(cmd) and "o/g" in " ".join(cmd) and "value=0" in " ".join(cmd) and W["polls"] >= 2: return 1, "HTTP 403"
    return _v(cmd)
rc, line = F.flip("o/i", "o/g", run=flaky, runs=R0, sleep=lambda s: None)
assert rc == 1 and VARS["o/g"] == "1" and VARS["o/i"] == "0" and "o/g" in line and "stays on" in line, (line, VARS)
# the wait never lets the hold lapse: it is renewed on every poll
fresh(); W.update(job=["queued"] * 4 + ["completed"]); stamps = []; _sh = G.set_hold
G.set_hold = lambda on, runs=None, now=None: (stamps.append(on), _sh(on, runs, now))[1]
rc, line = F.flip("o/i", "o/g", **NOSLEEP); G.set_hold = _sh; assert rc == 0 and stamps.count(True) >= 5 and stamps[-1] is False, stamps
# a deploy that never ends is a failed deploy (timeout)
fresh(); W.update(job=["in_progress"]); t = [0.0]
rc, line = F.flip("o/i", "o/g", run=vgh, runs=R0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]); assert rc == 1 and VARS["o/i"] == "1" and "o/g" in VARS and VARS["o/g"] == "0" and "timed out" in line, (line, VARS)
# #1576: the timed-out run is cancelled BEFORE the switch is turned back
assert "run 100 cancelled" in line and ORDER.index(("cancel", "100")) < ORDER.index(("o/g", "0")) and ORDER.count(("cancel", "100")) == 1, (line, ORDER)
# #1576: a failed re-on of GAME (INFRA on also fails) is 'no switch on', not a guess
fresh(); W.update(conclusion="failure"); _v = vgh
def noon(cmd, input=None):
    j = " ".join(cmd)
    if "-X" in cmd and "/actions/variables" in j and "value=1" in j and W["polls"] >= 2: return 1, "HTTP 403"
    return _v(cmd)
rc, line = F.flip("o/i", "o/g", run=noon, runs=R0, sleep=lambda s: None)
assert rc == 1 and VARS == {"o/i": "0", "o/g": "0"} and "no switch on" in line, (line, VARS)
# #1651: the cancel itself fails -> the line says the run could NOT be cancelled
fresh(); W.update(job=["in_progress"]); t = [0.0]; _w = world
def nocancel(cmd, input=None): return (1, "HTTP 403") if any(x.endswith("/cancel") for x in cmd) else vgh(cmd)
rc, line = F.flip("o/i", "o/g", run=nocancel, runs=R0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
assert rc == 1 and "could NOT be cancelled" in line and "timed out" in line and ("cancel", "100") not in ORDER, (line, ORDER)
# #1651: the run is never seen (no run id) -> timeout line says so and nothing is cancelled
fresh(); W.update(job=["in_progress"]); t = [0.0]
def unseen(cmd, input=None):
    if any("workflow_dispatch" in x for x in cmd) and "-X" not in cmd: return 0, json.dumps({"workflow_runs": []})
    return vgh(cmd)
rc, line = F.flip("o/i", "o/g", run=unseen, runs=R0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
assert rc == 1 and "never seen" in line and not any(o[0] == "cancel" for o in ORDER), (line, ORDER)
# #1651: GAME re-on whose read-back fails (the write is accepted, the read is refused) -> not trusted, 'no switch on'
fresh(); W.update(conclusion="failure"); _v = vgh
def noread(cmd, input=None):
    if "-X" not in cmd and "/actions/variables" in " ".join(cmd) and "o/g" in " ".join(cmd) and W["polls"] >= 2 and VARS.get("o/g") == "1": return 1, "HTTP 502"
    if "-X" in cmd and "/actions/variables" in " ".join(cmd) and "o/i" in " ".join(cmd) and "value=1" in " ".join(cmd) and W["polls"] >= 2: return 1, "HTTP 403"
    return _v(cmd)
rc, line = F.flip("o/i", "o/g", run=noread, runs=R0, sleep=lambda s: None)
assert rc == 1 and "no switch on" in line, (line, VARS)
# #6853: the App has `actions: read` only: in a whole flip (real default_run, runner.run faked) the deploy start and the cancel of a timed-out run
# go as the owner's login, next to the switch and its repo read (#5128); every other call stays the App's
import runner as R, ghauth
fresh(); W.update(job=["in_progress"]); t = [0.0]; sent, _run = [], R.run
def as_app(cmd, env=None, **k):
    owner = (env or {}).get(ghauth.OWNER) == "1"
    path = next(x for x in cmd if x.startswith("repos/")); sent.append((cmd, path, owner))
    if not owner and path.endswith(("/dispatches", "/cancel")): return 1, "HTTP 403: Resource not accessible by integration"
    return vgh(cmd)
R.run = as_app
try: rc, line = F.flip("o/i", "o/g", runs=R0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
finally: R.run = _run
assert rc == 1 and W["dispatched"] == ["o/g"] and "run 100 cancelled" in line, line
login = lambda path: "/actions/variables" in path or path.count("/") == 2
changed = sorted(p for c, p, o in sent if o and not login(p))
assert changed == ["repos/o/g/actions/runs/100/cancel", "repos/o/g/actions/workflows/deploy.yml/dispatches"], changed
assert all(o for c, p, o in sent if login(p)) and any(not o for c, p, o in sent), sent
FAIL.clear(); VARS.clear(); ORDER.clear(); world_reset()
print("ok deploy flip preconditions + GAME deploy (#1372)")
print("ok deploy flip (#815): refuse on lag, refuse when both on, order, hold released + expires")

# #815 RED 1: --init = the starting state before the switch is merged: INFRA on (created when missing), read back; never with GAME on
VARS.clear(); ORDER.clear(); FAIL.clear(); filed = []
todo = lambda repo: filed.append(repo) or "added"
rc, line = F.init("o/i", "o/g", run=vgh, todo=todo); assert rc == 0 and VARS == {"o/i": "1"} and "ok" in line and "read back" in line and not filed, line
rc, line = F.init("o/i", "o/g", run=vgh, todo=todo); assert rc == 0 and "nothing to do" in line and ORDER == [("o/i", "1")], line   # idempotent
VARS.clear(); VARS["o/g"] = "1"; ORDER.clear()
rc, line = F.init("o/i", "o/g", run=vgh, todo=todo); assert rc == 1 and "refused" in line and not ORDER and not filed, line           # GAME on: never both
VARS.clear(); FAIL.add("o/i")
rc, line = F.init("o/i", "o/g", run=vgh, todo=todo); assert rc == 1 and filed == ["o/i"] and "owner to-do item: added" in line and VARS == {}, line   # App cannot write: ONE item
FAIL.clear(); filed.clear()
rc, line = F.init("o/i", "o/g", run=lambda cmd, input=None: (1, "HTTP 502"), todo=todo); assert rc == 1 and "cannot read" in line and not filed, line
rc, line = F.init("o/i", "", run=vgh, todo=todo); assert rc == 0 and VARS == {"o/i": "1"}, line                                       # one-repo mode
print("ok deploy flip --init (#815)")

# #1346: a 403 on READING the switch is 'cannot read' (never unset, never set): --init files the owner to-do item (once) and says so, writes nothing
VARS.clear(); ORDER.clear(); FAIL.clear(); filed.clear(); READ403.add("o/i")
assert F.read_switch("o/i", vgh) is None and F.read_switch_why("o/i", vgh) == (None, "forbidden"), "403 is unreadable, not unset"
VARS["o/g"] = "0"
rc, line = F.init("o/i", "o/g", run=vgh, todo=todo)
assert rc == 1 and filed == ["o/i"] and "owner to-do item: added" in line and "cannot read" in line and "403" in line and ORDER == [], (line, ORDER)
rc, line = F.init("o/i", "o/g", run=vgh, todo=lambda repo: "exists"); assert rc == 1 and "owner to-do item: exists" in line and ORDER == [], line   # asked again: the to-do list itself de-duplicates
READ403.clear(); READ403.add("o/g"); VARS.clear(); filed.clear()
rc, line = F.init("o/i", "o/g", run=vgh, todo=todo); assert rc == 1 and filed == ["o/i"] and "cannot read the deploy switch of o/g" in line and ORDER == [], (line, ORDER, filed)   # GAME's switch unreadable: the same item (INFRA's switch is what the owner sets, never GAME's)
READ403.clear(); FAIL.clear(); filed.clear(); VARS.clear(); ORDER.clear()
rc, line = F.init("o/i", "o/g", run=lambda cmd, input=None: (1, "HTTP 502"), todo=todo); assert rc == 1 and "cannot read" in line and not filed, line   # a transient error is not an owner item
print("ok deploy flip --init on an unreadable switch (#1346)")
