"""#3364 the GO line before the deploy flip: --check changes nothing, GO / NO-GO since when, ONE owner question after 8 h of GO with 3 mirrored merges.
Run: python3 tools/split/test_go_line.py"""
import json, os, sys, tempfile
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="goline-"))
os.environ["RUNNER_RUNS"] = str(tmp / "runs"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "runner"))
import deploy_flip as F, go_line as GL, three_repos as T

H, NOW = 3600, 1_800_000_000.0
real_rooms = GL.read_rooms; GL.read_rooms = lambda: {"App": 9000, "owner login": 4800}      # #6829
writes = []
def world(p0=(), tests=("completed", "success"), preview="success", running=False, merged=0, var=None, perms=None, open_non_p0=(), unreadable_issue=None, canary_p0=(), path_state="success"):
    """a fake gh: every repo green by default; records any write (must stay empty for --check)."""
    def run(cmd, input=None):
        if "-X" in cmd: writes.append(cmd); return 0, "{}"
        path = next(x for x in cmd if x.startswith("repos/")); repo = "/".join(path.split("/")[1:3])
        if path.endswith("/actions/variables/DEPLOY_ENABLED"): return (var or {}).get(repo) or (0, json.dumps({"value": "1" if repo == "o/i" else "0"}))
        if path == f"repos/{repo}": return 0, json.dumps({"full_name": repo, "permissions": {"push": (perms or {}).get(repo, True)}})
        if path.endswith("/commits/main"): return 0, json.dumps({"sha": "h1"})
        if "/workflows/tests.yml/runs" in path: return 0, json.dumps({"workflow_runs": [{"status": tests[0], "conclusion": tests[1], "head_sha": "h1"}]})
        if path.endswith("/commits/h1/status"):
            return 0, json.dumps({"statuses": [{"context": "preview-compare", "state": preview}] + ([{"context": "deploy-path", "state": path_state}] if path_state else [])})
        if "/workflows/deploy.yml/runs?status=" in path: return 0, json.dumps({"total_count": 1 if running else 0})
        if path == f"repos/{repo}/issues?state=open&labels=P0,creator%3Acanary&per_page=100&page=1":
            return 0, json.dumps([{"number": number} for number in canary_p0])
        if "/issues/" in path:
            number = int(path.rsplit("/", 1)[-1])
            if number == unreadable_issue:
                return 1, "HTTP 502"
            return 0, json.dumps({
                "state": "open" if number in p0 or number in open_non_p0 else "closed",
                "labels": [] if number in open_non_p0 else [{"name": "P0"}],
            })
        if "/pulls?" in path: return 0, json.dumps([{"merged_at": "2030-01-01T00:00:00Z", "labels": [{"name": "mirror"}]}] * merged)
        return 1, "HTTP 404 " + path
    return run
OKW = lambda *a: {"merges": ("FAIL", "o/g: 0 (a repo has no merge yet)"), "access": ("ok", "x"), "game-deploys": ("pending", "none yet")}
def chk(run=None, watch=None, lag0=lambda: True, **kw):
    return GL.check("o/i", "o/g", lag0, run or world(**kw), watch or OKW, now=NOW)

# all green -> GO, every precondition printed, nothing written
go, bad, lines = chk(); text = "\n".join(lines)
assert go and bad == [], bad
for name in ("mirror", "tests", "preview", "deploy", "P0", "cutover"): assert name.lower() in text.lower(), (name, text)
assert not writes, writes
# one test per refusal; each names its reason
for kw, word in (({"tests": ("completed", "failure")}, "tests"), ({"preview": "failure"}, "preview"), ({"running": True}, "deploy.yml")):
    go, bad, _ = chk(**kw); assert not go and len(bad) >= 1 and word in " ".join(bad), (kw, bad)
# #6803: the game's current main must be able to walk the whole production deploy path (deploy.yml, status `deploy-path`)
go, bad, lines = chk(path_state="failure")
assert not go and len(bad) == 1 and "production deploy path" in bad[0] and "o/g" in bad[0] and not F.is_wait(bad[0]) and lines[-1].startswith("NO-GO"), bad
go, bad, _ = chk(path_state=None)                      # no result (also: a game main without the change): NO-GO, but not a failure yet
assert not go and len(bad) == 1 and "production deploy path" in bad[0] and F.is_wait(bad[0]), bad
rc, line = F.flip("o/i", "o/g", run=world(path_state="failure"), runs=tmp / "runs")
assert rc == 1 and line.startswith("refused") and "production deploy path" in line and not writes, line
# #6270: the other P0s can stay open while each cutover blocker independently holds NO-GO.
other_p0s = (5789, 4671, 5772, 5708)
go, bad, _ = chk(p0=other_p0s)
assert go and not bad, bad
go, bad, lines = chk(p0=(*other_p0s, 6282), canary_p0=(6282,))
assert not go and bad == ["open P0 issue #6282"] and lines[-1] == "NO-GO: open P0 issue #6282", lines
for blocker in (5314, 6260, 6240):
    go, bad, _ = chk(p0=(*other_p0s, blocker))
    assert not go and bad == [f"open P0 issue #{blocker}"], bad
go, bad, _ = chk(p0=(*other_p0s, 5314, 6260, 6240))
assert not go and bad == ["open P0 issue #5314, #6260, #6240"], bad
go, bad, _ = chk(p0=other_p0s, open_non_p0=(5314, 6260, 6240))
assert go and not bad, bad
go, bad, _ = chk(unreadable_issue=6260)
assert not go and bad == ["cutover P0 issue #6260 in o/i could not be read"], bad
for blocker, unreadable in ((5314, 6260), (6260, 5314)):
    go, bad, lines = chk(p0=(blocker,), unreadable_issue=unreadable)
    assert not go and lines[-1] == (
        f"NO-GO: open P0 issue #{blocker}; cutover P0 issue #{unreadable} in o/i could not be read"
    ), lines
go, bad, _ = chk(lag0=lambda: False); assert not go and "lag 0" in " ".join(bad)
# a watch item that FAILS blocks, except merges in the game repo (that one is expected before the flip)
go, bad, _ = chk(watch=lambda s, n, f: {"merges": ("FAIL", "o/g: 0"), "access": ("FAIL", "o/g missing")}); assert not go and "access" in " ".join(bad) and "merges" not in " ".join(bad), bad
go, bad, _ = chk(watch=lambda s, n, f: {"merges": ("FAIL", "o/g: 0")}); assert go, bad
go, bad, _ = chk(watch=lambda s, n, f: {"canary": ("unknown", "?")}); assert go    # unknown is not a FAIL
def boom(*a): raise RuntimeError("x")
# #6829: before the flip GitHub's state NOW decides; a stall that ended does not
import cutover_watch as W
bf = tmp / "runs" / "gh_budget_watch.json"; bf.parent.mkdir(parents=True, exist_ok=True)
def stalled(st): bf.write_text(json.dumps(st))
past = {"level": "normal", "stalls": [[NOW - 4 * H, NOW - 3.5 * H]]}; stalled(past)
w = lambda s, n, f: {"budget": W.budget(past, s)}
assert w(NOW - 24 * H, NOW, False)["budget"][0] == "FAIL", "the watch itself is unchanged: after the flip a stall still fails"
go, bad, _ = chk(watch=w); assert go, bad
for st in ({"level": "critical", "stall_at": NOW - 60}, {"level": "slow", "stall_at": NOW - H, "stall_sent": True}):      # still running
    stalled(st); go, bad, _ = chk(watch=w); assert not go and "stall is running" in bad[0], bad
bf.unlink()
_rooms = GL.read_rooms
for left, word in (({"App": 9000, "owner login": GL.ROOM_MIN - 1}, "owner login"), ({"App": GL.ROOM_MIN - 1, "owner login": 4800}, "App"), ({"App": 9000, "owner login": None}, "could not be read")):
    GL.read_rooms = lambda left=left: left; go, bad, lines = chk()
    assert not go and len(bad) == 1 and word in bad[0] and lines[-1].startswith("NO-GO"), bad
assert F.is_wait(bad[0]) and not F.is_wait(GL.github_room(lambda: {"App": 0})), "too few calls is a refusal, one unreadable read passes by itself"
GL.read_rooms = lambda: {"App": GL.ROOM_MIN, "owner login": GL.ROOM_MIN}; assert chk()[0]
# the flip command itself refuses too, before anything is read or switched; the way back is never held
import repos
GL.read_rooms = lambda: {"App": 9000, "owner login": 10}
_flip, _g, _i, ran = F.flip, repos.GAME, repos.INFRA, []
F.flip = lambda *a, **k: (ran.append(a[2]), (0, "x"))[1]; repos.GAME, repos.INFRA = "o/g", "o/i"
try:
    assert F.main(["--game", str(tmp)]) == 1 and not ran
    assert F.main(["--game", str(tmp), "--back"]) == 0 and ran == [True]
finally: F.flip, repos.GAME, repos.INFRA = _flip, _g, _i
GL.read_rooms = _rooms
go, bad, _ = chk(watch=boom); assert not go and "cutover watch" in " ".join(bad), bad      # unreadable = NO-GO, never a guess
go, bad, _ = chk(run=lambda cmd, input=None: (1, "HTTP 502")); assert not go and len(bad) >= 4
# #5128: the access the flip itself needs: DEPLOY_ENABLED readable and writable in BOTH repos, else NO-GO naming the repo
F403 = (1, "gh: Resource not accessible by integration (HTTP 403)")
for r in ("o/i", "o/g"):
    go, bad, lines = chk(var={r: F403}); assert not go and len(bad) == 1 and "DEPLOY_ENABLED" in bad[0] and r in bad[0] and "403" in bad[0] and lines[-1].startswith("NO-GO"), bad
    assert not F.is_wait(bad[0]), "a forbidden switch does not clear by itself"
    go, bad, _ = chk(perms={r: False}); assert not go and len(bad) == 1 and "write" in bad[0] and r in bad[0] and not F.is_wait(bad[0]), bad     # readable, but the login may not write
go, bad, _ = chk(var={"o/i": F403, "o/g": F403}); assert "o/i" in " ".join(bad) and "o/g" in " ".join(bad), bad
go, bad, _ = chk(var={"o/g": (1, "HTTP 502")}); assert not go and F.is_wait(bad[0]), bad               # one unreadable read passes by itself
go, bad, _ = chk(var={"o/g": (1, "API rate limit exceeded (HTTP 403)")}); assert not go and F.is_wait(bad[0]), bad     # a rate limit is not a missing right
go, bad, _ = chk(var={"o/g": (1, "HTTP 404: Not Found")}); assert go, bad                              # not set yet = off, the flip creates it
# #5085: a missing or expired owner login (HTTP 401, or gh asking for `gh auth login`) does not clear by itself, like a 403
for out in ("gh: Bad credentials (HTTP 401)", "To get started with GitHub CLI, please run:  gh auth login"):
    go, bad, _ = chk(var={"o/g": (1, out)}); assert not go and len(bad) == 1 and "401" in bad[0] and "o/g" in bad[0] and not F.is_wait(bad[0]), bad
# #5085: the row does not claim "writable": the write right comes from the repo role, not the token's scopes
assert any("role allows write" in l for l in chk()[2]) and not any("writable" in l for l in chk()[2]), chk()[2]
# #5085: the flip itself checks the write right before it switches anything off (GAME missing it: INFRA must not be toggled)
rc, line = F.flip("o/i", "o/g", run=world(perms={"o/g": False}), runs=tmp / "runs")
assert rc == 1 and line.startswith("refused") and "may not write" in line and "o/g" in line and line.endswith("nothing changed"), line
assert not writes, writes
# #5128: the real runner sends the switch's reads and writes as the owner's login, everything else as the App
import runner as R, ghauth
seen, _run = [], R.run
R.run = lambda cmd, env=None, **k: (seen.append((env or {}).get(ghauth.OWNER)), (0, json.dumps({"resources": {"core": {"used": 100, "limit": 5000, "remaining": 4900, "reset": 1}}})))[1]
try: assert real_rooms() == {"App": 4900, "owner login": 4900} and seen == [None, "1"], seen      # #6829: one free reading per login
finally: R.run = _run
sent, _run = [], R.run
R.run = lambda cmd, env=None, **k: (sent.append((" ".join(cmd), (env or {}).get(ghauth.OWNER) == "1")), (1, "HTTP 404"))[1]
try:
    F.read_switch("o/i", F.default_run); F.set_switch("o/i", "1", F.default_run); owner_calls = list(sent); sent.clear()
    F.switch_access("o/i", F.default_run); access_calls = list(sent); sent.clear()
    F.tests_green("o/i", F.default_run); F.preview_green("o/g", F.default_run); F.deploy_running("o/g", F.default_run); GL.open_p0("o/i", F.default_run)
    F.default_run(["gh", "api", "repos/o/i/actions/variables/OTHER"]); F.default_run(["gh", "api", "-X", "POST", "repos/o/i/actions/variables", "-f", "name=OTHER", "-f", "value=1"])
finally: R.run = _run
assert len(owner_calls) == 3 and all(o for _, o in owner_calls), owner_calls      # read, PATCH, POST (created when missing)
assert access_calls and all(o for _, o in access_calls), access_calls             # --check asks as the same login
assert len(sent) >= 6 and not any(o for _, o in sent), sent
# several failures at once are all named, in the one NO-GO line
go, bad, lines = chk(tests=("completed", "failure"), preview="failure", lag0=lambda: False)
assert not go and lines[-1].startswith("NO-GO: ") and lines[-1].count(";") >= 2, lines[-1]
assert chk()[2][-1] == "GO"
# the no-write test: F.main --check goes through check() and the state file is not touched
import io, contextlib
F_state = GL.state_path(); assert not F_state.exists()
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = GL.main_check("o/i", "o/g", lambda: True, world(), OKW, now=NOW)
assert rc == 0 and buf.getvalue().strip().endswith("GO") and not F_state.exists() and not writes

# the state: since when GO / NO-GO holds, written by the tick only
st = GL.record(True, NOW); assert st["go"] and st["since"] == NOW
assert GL.record(True, NOW + 5 * H)["since"] == NOW, "still GO: since does not move"
assert GL.record(False, NOW + 6 * H)["since"] == NOW + 6 * H and not GL.load()["go"]
GL.record(True, NOW + 7 * H)
line = T.deploy_go_line(); assert line.startswith("deploy flip: GO since ") and "-" in line, line      # three_repos.py line shows it
GL.record(False, NOW + 8 * H); assert T.deploy_go_line().startswith("deploy flip: NO-GO since ")
assert "one_line" and T.deploy_go_line(runs=tmp / "nowhere").startswith("deploy flip: unknown")
assert T.deploy_go_line() in T.main_text(["line"]) if hasattr(T, "main_text") else True

# the watchdog step: ONE question after 8 h of GO with >= 3 mirrored merges
asked = []
def tick(now, go=True, merged=3, open_q=False, wait=False, running=False):
    """go=False = a real failure (red tests); wait=True = a passing state (the mirror PR in flight, #4984)."""
    return GL.tick("o/i", "o/g", lambda: not wait, world(merged=merged, running=running, tests=("completed", "success" if go else "failure")), OKW,
                   ask=lambda w, q: asked.append((w, q)) or "url", open_q=lambda: open_q, now=now)
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-", dir=tmp)
tick(NOW); assert not asked, "just became GO"
tick(NOW + 7 * H + 3000); assert not asked, "GO for less than 8 h"
tick(NOW + 8 * H, merged=2); assert not asked, "only 2 mirrored merges"
tick(NOW + 8 * H, go=False); assert not asked and not GL.load()["go"], "NO-GO: no question"
tick(NOW + 9 * H); assert not asked, "GO restarted"
tick(NOW + 17 * H, open_q=True); assert not asked, "a question is already open"
tick(NOW + 17 * H); assert len(asked) == 1, asked
w, q = asked[0]; assert w == "deploy-go" and any("֐" <= c <= "׿" for c in q) and "QUESTION" in q, q       # Hebrew, one recommended slot
assert q.count("21:00") == 1 and "(מומלץ)" in q or "מומלץ" in q, q
tick(NOW + 18 * H); tick(NOW + 30 * H); assert len(asked) == 1, "never a second one in the same GO period"
tick(NOW + 31 * H, go=False); tick(NOW + 32 * H); tick(NOW + 41 * H); assert len(asked) == 2, "a new GO period may ask once more (the first is no longer open)"
tick(NOW + 42 * H, open_q=True); assert len(asked) == 2

# #4984: passing states (tests running for a new head, a deploy running, a mirror PR in flight) keep the GO clock for up to WAIT_MAX_S in a row
for why, w in (("tests of o/i are not green for the current main yet", True), ("tests are not green in o/i (in_progress/None)", True),
               ("a deploy.yml run is active in o/i (in_progress)", True), ("the mirror is not at lag 0 (#854)", True),
               ("no preview comparison for the current main of o/g", True), ("tests are not green in o/i (completed/failure)", False),
               ("the preview comparison is not green (failure)", False), ("open P0 issue #6260", False), ("cutover watch FAIL: access (x)", False)):
    assert F.is_wait(why) is w, why
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-", dir=tmp); asked.clear()
T0 = NOW + 100 * H
tick(T0); tick(T0 + 2 * H, wait=True); st = GL.load(); assert st["go"] and st["since"] == T0 and st["wait_since"] == T0 + 2 * H, st
assert "passing state" in T.deploy_go_line() and T.deploy_go_line().startswith("deploy flip: GO since "), T.deploy_go_line()
tick(T0 + 3 * H, running=True); assert GL.load()["since"] == T0 and GL.load()["wait_since"] == T0 + 2 * H     # still the same wait episode
tick(T0 + 4 * H); st = GL.load(); assert st["go"] and st["since"] == T0 and "wait_since" not in st, st             # GO again: the episode ends, clock kept
tick(T0 + 8 * H, wait=True); assert not asked, "no question while waiting"
tick(T0 + 9 * H); assert len(asked) == 1, "8 h of GO with passing states in between -> the ONE question"
asked.clear(); os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-", dir=tmp)
tick(T0); tick(T0 + 1 * H, wait=True); tick(T0 + 4 * H + 1, wait=True); st = GL.load()
assert not st["go"] and st["since"] == T0 + 4 * H + 1, "waiting longer than WAIT_MAX_S in a row is a real NO-GO"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-", dir=tmp)
tick(T0); tick(T0 + H, go=False); assert not GL.load()["go"], "a real failure resets at once"
tick(T0 + 2 * H, wait=True); assert not GL.load()["go"] and "wait_since" not in GL.load(), "a passing state never turns NO-GO into GO"
print("ok go_line (#3364, #4984)")
