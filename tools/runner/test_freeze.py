# Tests for freeze (#139): python tools/runner/test_freeze.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import json, tempfile
from pathlib import Path
import freeze as f

# which windows are running work, and what step
ts = [{"name": "issue-5", "state": "live"}, {"name": "issue-6-fix", "state": "live"}, {"name": "review-7", "state": "live"},
      {"name": "issue-8-resolve1", "state": "live"}, {"name": "issue-9", "state": "exited"}, {"name": "watchdog", "state": "live"},
      {"name": "run-5", "state": "live"}]
assert f.running(ts) == {5: ("issue-5", "worker"), 6: ("issue-6-fix", "fix"), 7: ("review-7", "review"), 8: ("issue-8-resolve1", "resolve")}

# marker: only a real output line counts, not the echoed instruction
assert f.frozen_marker("> push and print FROZEN: N pushed\n", 5) == ""
assert f.frozen_marker("x\n● FROZEN: 5 pushed\n", 5) == "pushed"
assert f.frozen_marker("FROZEN: 6 pushed\n", 5) == ""

def mk(tmp, wins, screens, ticks=0):
    log = {"sent": [], "comments": []}
    t = [0]
    def sleep(s): t[0] += s
    deps = dict(runs=Path(tmp), windows=lambda: wins, send=lambda w, m: log["sent"].append(w),
                read=lambda w: screens(w, t[0]), pr=lambda n: 40 + n, comment=lambda n, b: log["comments"].append((n, b)),
                remote=lambda n: "", sleep=sleep, clock=lambda: t[0], timeout=600, poll=10)
    return deps, log

# all reach the safe point
with tempfile.TemporaryDirectory() as d:
    deps, log = mk(d, ts[:1], lambda w, t: "FROZEN: 5 pushed" if t >= 20 else "")
    r = f.freeze(**deps)
    assert (Path(d) / "frozen").exists()
    assert log["sent"] == ["issue-5"]
    data = json.loads((Path(d) / "freeze.json").read_text(encoding="utf-8"))
    assert data["5"] == {"step": "worker", "branch": "lane/5", "pr": 45, "window": "issue-5", "remote": "", "state": "pushed"}, data
    assert r["open"] == [] and "safe to restart" in r["message"]
    assert [n for n, _ in log["comments"]] == [5]

# one never answers: after the timeout it is parked with a note, and still listed as open
with tempfile.TemporaryDirectory() as d:
    deps, log = mk(d, ts[:3], lambda w, t: "FROZEN: 5 pushed" if w == "issue-5" else "")
    r = f.freeze(**deps)
    assert sorted(r["open"]) == [6, 7]
    assert "safe to restart" not in r["message"] and "#6" in r["message"] and "#7" in r["message"]
    data = json.loads((Path(d) / "freeze.json").read_text(encoding="utf-8"))
    assert data["6"]["state"] == "open"
    assert sorted(n for n, _ in log["comments"]) == [5, 6, 7]

# nothing running: still frozen, safe at once
with tempfile.TemporaryDirectory() as d:
    deps, log = mk(d, [], lambda w, t: "")
    r = f.freeze(**deps)
    assert (Path(d) / "frozen").exists() and "safe to restart" in r["message"]

# is_frozen / unfreeze
with tempfile.TemporaryDirectory() as d:
    assert not f.is_frozen(Path(d)); (Path(d) / "frozen").write_text("x")
    assert f.is_frozen(Path(d)); f.unfreeze(Path(d)); assert not f.is_frozen(Path(d))

# #1288: frozen seconds inside a window (finished spans + the current freeze); timers leave them out
with tempfile.TemporaryDirectory() as d:
    d = Path(d); assert f.frozen_seconds(d, 0, 10**10) == 0
    fl = d / "frozen"; fl.write_text("x"); os.utime(fl, (1000, 1000))
    assert f.frozen_seconds(d, 900, 1500) == 500 and f.frozen_seconds(d, 0, 500) == 0, "the current freeze counts up to the end of the window"
    f.unfreeze(d)                                                    # records the span (flag time .. now)
    sp = json.loads((d / f.SPANS).read_text())
    assert len(sp) == 1 and sp[0][0] == 1000 and sp[0][1] > 1000
    sp[0][1] = 4000; (d / f.SPANS).write_text(json.dumps(sp))
    assert f.frozen_seconds(d, 0, 10**6) == 3000 and f.frozen_seconds(d, 2000, 3000) == 1000 and f.frozen_seconds(d, 5000, 6000) == 0

# #1269: while frozen a usage sample is added every 10 minutes; the config switch turns it off
with tempfile.TemporaryDirectory() as d:
    d = Path(d); (d / "usage.json").write_text(json.dumps({"five_h_pct": 40, "five_h_reset": 9, "week_pct": 30}))
    hist = lambda: [json.loads(l) for l in (d / "usage_hist.jsonl").read_text().splitlines()] if (d / "usage_hist.jsonl").exists() else []
    assert not f.sample_usage(d, 1000) and hist() == []                       # not frozen: the runner pass samples, not this
    (d / "frozen").write_text("x")
    assert f.sample_usage(d, 1000) and len(hist()) == 1
    assert hist()[0]["at"] == 1000 and hist()[0]["pct"] == 40.0 and hist()[0]["week"] == 30
    assert not f.sample_usage(d, 1000 + 599) and len(hist()) == 1             # under 10 minutes: nothing
    assert f.sample_usage(d, 1000 + 600) and len(hist()) == 2                 # 10 minutes: a new sample
    assert not f.sample_usage(d, 5000, enabled=False) and len(hist()) == 2    # config switch off
    (d / "usage.json").unlink(); assert not f.sample_usage(d, 9000)           # no reading: no sample
print("ok")
