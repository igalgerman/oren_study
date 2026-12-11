"""#3364 the GO line before the deploy flip: --check changes nothing, GO / NO-GO since when, ONE owner question after 8 h of GO with 3 mirrored merges.
Run: python3 tools/split/test_go_line.py"""
import json, os, sys, tempfile
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="goline-"))
os.environ["RUNNER_RUNS"] = str(tmp / "runs"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "runner"))
import deploy_flip as F, go_line as GL, three_repos as T

H, NOW = 3600, 1_800_000_000.0
writes = []
def world(p0=(), tests=("completed", "success"), preview="success", running=False, merged=0):
    """a fake gh: every repo green by default; records any write (must stay empty for --check)."""
    def run(cmd, input=None):
        if "-X" in cmd: writes.append(cmd); return 0, "{}"
        path = next(x for x in cmd if x.startswith("repos/")); repo = "/".join(path.split("/")[1:3])
        if path.endswith("/commits/main"): return 0, json.dumps({"sha": "h1"})
        if "/workflows/tests.yml/runs" in path: return 0, json.dumps({"workflow_runs": [{"status": tests[0], "conclusion": tests[1], "head_sha": "h1"}]})
        if path.endswith("/commits/h1/status"): return 0, json.dumps({"statuses": [{"context": "preview-compare", "state": preview}]})
        if "/workflows/deploy.yml/runs?status=" in path: return 0, json.dumps({"total_count": 1 if running else 0})
        if "/issues?" in path and "labels=P0" in path: return 0, json.dumps([{"number": n} for n in p0])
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
for kw, word in (({"tests": ("completed", "failure")}, "tests"), ({"preview": "failure"}, "preview"), ({"running": True}, "deploy.yml"), ({"p0": [7]}, "#7")):
    go, bad, _ = chk(**kw); assert not go and len(bad) >= 1 and word in " ".join(bad), (kw, bad)
go, bad, _ = chk(lag0=lambda: False); assert not go and "lag 0" in " ".join(bad)
# a watch item that FAILS blocks, except merges in the game repo (that one is expected before the flip)
go, bad, _ = chk(watch=lambda s, n, f: {"merges": ("FAIL", "o/g: 0"), "access": ("FAIL", "o/g missing")}); assert not go and "access" in " ".join(bad) and "merges" not in " ".join(bad), bad
go, bad, _ = chk(watch=lambda s, n, f: {"merges": ("FAIL", "o/g: 0")}); assert go, bad
go, bad, _ = chk(watch=lambda s, n, f: {"canary": ("unknown", "?")}); assert go    # unknown is not a FAIL
def boom(*a): raise RuntimeError("x")
go, bad, _ = chk(watch=boom); assert not go and "cutover watch" in " ".join(bad), bad      # unreadable = NO-GO, never a guess
go, bad, _ = chk(run=lambda cmd, input=None: (1, "HTTP 502")); assert not go and len(bad) >= 4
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
def tick(now, go=True, merged=3, open_q=False):
    return GL.tick("o/i", "o/g", lambda: go, world(merged=merged), OKW, ask=lambda w, q: asked.append((w, q)) or "url", open_q=lambda: open_q, now=now)
(tmp / "runs" / GL.STATE).unlink()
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
print("ok go_line (#3364)")
