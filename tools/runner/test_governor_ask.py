# #2411: governor.py status / ask / cap. python3 tools/runner/test_governor_ask.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json, io, contextlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import governor as G

T = 1_800_000_000.0
RUNS = Path(os.environ["RUNNER_RUNS"])
def run(argv, now=T):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = G.main(argv, now=now)
    return rc, out.getvalue()
def ov(): 
    try: return json.loads((RUNS / "override.json").read_text(encoding="utf-8"))
    except OSError: return None

# synthetic usage: week 40 %, 80 h left, need 0.7 %/h, 6 lanes allowed, 2 running
gv = {"lanes": 6, "stop": False, "week_pct": 40, "hours": 80, "need": 0.7, "c": 99, "reserve": 0, "b": 0.3, "fit": False, "why": "core", "rule": "core plan", "core_lanes": 6, "ci_gate": None}
G.log_decision(gv, T - 60, {"labels": [11, 12], "types": {"new": 2}}, None, RUNS)
(RUNS / "governor.json").write_text(json.dumps({**gv, "week_projected": 97.0}), encoding="utf-8")

rc, out = run(["status"])
assert rc == 0, out
for want in ("6 allowed", "2 running", "week 40%", "80 h left", "needs 0.70%/h for lanes (target 99%: (99 - 40) / 80 h = 0.74%/h in all", "cap: none", "reason: core plan"):
    assert want in out, (want, out)
assert G.hourly(T, RUNS).startswith("lanes 2 running, 6 allowed"), G.hourly(T, RUNS)
assert G.hourly(T, RUNS) in out                                   # the hourly line IS the first line of status

# an ask / cap without an exact owner quote is refused, says why, is logged, changes nothing
for argv in (["ask", "please more lanes"], ["cap", "3", "--for", "2", "--reason", "x"], ["cap", "3", "--for", "2", "--reason", "x", "--quote", "  "]):
    rc, out = run(argv); assert rc == 1 and "refused" in out and "quote" in out, (argv, out)
assert ov() is None
rows = [r for r in G.read(RUNS) if r["kind"] == "ask"]
assert len(rows) == 3 and all(r["answer"].startswith("refused") for r in rows), rows

# bounds: a cap needs an expiry within governor_cap_max_h and a number inside floor..ceiling
q = ["--quote", "owner: use fewer lanes tonight"]
for argv, why in ((["cap", "3", "--reason", "r"] + q, "--for"), (["cap", "3", "--for", "500", "--reason", "r"] + q, "hours"),
                  (["cap", "999", "--for", "2", "--reason", "r"] + q, "ceiling"), (["cap", "3", "--for", "2"] + q, "reason")):
    rc, out = run(argv); assert rc == 1 and why in out, (argv, out)
assert ov() is None

# a good cap: override.json with an expiry, one audit line with the quote
rc, out = run(["cap", "3", "--for", "2", "--reason", "owner sleeps"] + q)
assert rc == 0 and "applied" in out, out
o = ov(); assert o["mode"] == "lanes" and o["n"] == 3 and o["until"] == T + 7200 and o["by"] == "governor_ask", o
last = [r for r in G.read(RUNS) if r["kind"] == "ask"][-1]
assert last["quote"] == "owner: use fewer lanes tonight" and last["answer"].startswith("applied") and last["reason"] == "owner sleeps", last
assert "applied" in G.plain(last) and "owner: use fewer lanes tonight" in G.plain(last)
# status shows the cap and its expiry
rc, out = run(["status"], T + 60); assert "cap: lanes 3" in out or "lanes 3" in out, out

# a plain ask (with quote) is only logged: no settings change
(RUNS / "override.json").unlink()
rc, out = run(["ask", "why only 6 lanes?"] + q); assert rc == 0 and "logged" in out and ov() is None, out
# an unknown flag is refused
assert run(["cap", "3", "--bogus"])[0] == 2
print("test_governor_ask: ok")
