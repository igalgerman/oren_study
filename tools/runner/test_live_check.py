"""#1827 (2): after a deploy, the live build id must equal the build the deploy made (recorded on the merge's `deploy` status), and the voice step must
have reported; a mismatch fails loudly (exit 1 + one alarm per sha). Fake page, fake commits, fake clock. Run: python3 tools/runner/test_live_check.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import live_check as L

T0 = 1_800_000_000; H = 3600
def page(i): return f"<html><script>const B0='{i}',BUILD=B0.includes('@')?'dev':B0;</script></html>"
def c(oid, build=None, voice=True, deploy="SUCCESS", title="merge"):
    ctx = {}
    if deploy: ctx["deploy"] = {"state": deploy, "description": ("deployed" + (f" build={build}" if build else "")) if deploy == "SUCCESS" else "deploy or live smoke check failed", "url": "u"}
    if voice: ctx["voice-missing"] = {"state": "SUCCESS", "description": "3 missing", "url": ""}
    return {"oid": oid * 40, "title": title, "ctx": ctx}

assert L.build_id(page("1a2b3c4")) == "1a2b3c4" and L.build_id("<html>") == "" and L.build_id(page("@@BUILD@@")) == ""
OK = [c("a", "1a2b3c4")]
# all fine: live equals the deployed build, the voice step reported
assert L.check(OK, page("1a2b3c4"), {}, T0) == []
# the live site shows another build than the merge's deploy made -> a mismatch that names both ids and the merge
p = L.check(OK, page("9f9f9f9"), {}, T0); assert len(p) == 1 and p[0][0] == "build" and "9f9f9f9" in p[0][1] and "1a2b3c4" in p[0][1] and "aaaaaaa" in p[0][1], p
# the page has no build id at all (a dummy build went live!) -> also a mismatch
p = L.check(OK, page("@@BUILD@@"), {}, T0); assert [x[0] for x in p] == ["build"] and "no build id" in p[0][1], p
# the live page cannot be read: that is not a mismatch (nothing changes, no false alarm)
assert L.check(OK, None, {}, T0) == []
# the newest deploy that SUCCEEDED is the one live; a newer failed deploy leaves the older build live (the deploy-failed issue is another watcher's)
cs = [c("b", deploy="FAILURE", voice=False), c("a", "1a2b3c4")]
assert L.check(cs, page("1a2b3c4"), {}, T0) == []
assert [x[0] for x in L.check(cs, page("0000000"), {}, T0)] == ["build"]
# an old deploy status without a build id (before #1827): nothing to compare, no alarm
assert L.check([c("a", None)], page("1a2b3c4"), {}, T0) == []
# a newest commit with no deploy status yet: within 40 min it may still be deploying (skip); after that it is NOT a mismatch either (infra-only merges never deploy)
seen = {}
nd = [c("b", deploy=None, voice=False), c("a", "1a2b3c4")]
assert L.check(nd, page("1a2b3c4"), seen, T0) == [] and L.check(nd, page("1a2b3c4"), seen, T0 + 2 * H) == []
# during an in-flight deploy the live site may already show the NEW build, that is no mismatch inside the grace time either
assert L.check(nd, page("5555555"), seen, T0 + 10 * 60) == [], "grace: the newest commit is still deploying"
# the voice step: the live deploy's commit has no voice-missing status 3 h after it was first seen -> a `voice` problem, not before
vc = [c("a", "1a2b3c4", voice=False)]; seen = {}
assert L.check(vc, page("1a2b3c4"), seen, T0) == [] and L.check(vc, page("1a2b3c4"), seen, T0 + 2.9 * H) == []
p = L.check(vc, page("1a2b3c4"), seen, T0 + 3.1 * H); assert [x[0] for x in p] == ["voice"] and "aaaaaaa" in p[0][1], p
# tick: one alarm per (problem, sha), reads the page via the injected fetch, exit-style result
alarms, logs = [], []
def alarm(rule, subject, text, **k): alarms.append((rule, subject, text)); return "told"
st = Path(tempfile.mkdtemp(prefix="lc-")) / "live_check.json"
cache = {"deploys": {"o/g": OK}}
r = L.tick(cache, lambda: page("9f9f9f9"), alarm, st, T0, log=logs.append, repo="o/g"); assert [x[0] for x in r] == ["build"] and len(alarms) == 1 and alarms[0][0] == "LIVE-BUILD", (r, alarms)
L.tick(cache, lambda: page("9f9f9f9"), alarm, st, T0 + 600, log=logs.append, repo="o/g"); assert len(alarms) == 1, "once per sha"
L.tick(cache, lambda: page("1a2b3c4"), alarm, st, T0 + 1200, log=logs.append, repo="o/g"); assert len(alarms) == 1 and any("ok" in l for l in logs)
L.tick(cache, lambda: page("7777777"), alarm, st, T0 + 1800, log=logs.append, repo="o/g"); assert len(alarms) == 2, "fixed, then wrong again: alarmed again"
# the first voice grace survives a watchdog restart (first-seen times are in the state file)
st2 = Path(tempfile.mkdtemp(prefix="lc-")) / "l.json"; vcache = {"deploys": {"o/g": vc}}
L.tick(vcache, lambda: page("1a2b3c4"), alarm, st2, T0, log=logs.append, repo="o/g"); n = len(alarms)
L.tick(vcache, lambda: page("1a2b3c4"), alarm, st2, T0 + 3.2 * H, log=logs.append, repo="o/g"); assert len(alarms) == n + 1 and alarms[-1][1].startswith("voice"), alarms[-1]
# #3401: the read result is recorded: a page that could not be fetched is `read: false` (the board then shows the site unknown, never ok)
_stR = Path(tempfile.mkdtemp()) / "lc.json"
L.tick(cache, lambda: None, lambda *a: None, _stR, T0, log=lambda m: None, repo="o/g")
_d = json.loads(_stR.read_text(encoding="utf-8")); assert _d["read"] is False and _d["checked"] == T0, _d
L.tick(cache, lambda: page("1a2b3c4"), lambda *a: None, _stR, T0 + 1200, log=lambda m: None, repo="o/g")
assert json.loads(_stR.read_text(encoding="utf-8"))["read"] is True
# CLI: exit 1 loudly on a problem, 0 when fine
assert L.main(["--fixture", json.dumps({"commits": OK, "html": page("9f9f9f9")})]) == 1
assert L.main(["--fixture", json.dumps({"commits": OK, "html": page("1a2b3c4")})]) == 0
assert "live_check" in (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
print("ok #1827 live build equals the deployed build, the voice step reported")
# #3956: a NEW successful deploy is checked on the next pass (the GAP_S gate is skipped once per deploy), also when the check finds a problem or the page cannot be read
reads = []
def fetcher(h): 
    def f(): reads.append(1); return h
    return f
st3 = Path(tempfile.mkdtemp(prefix="lc-")) / "l.json"
cA = {"deploys": {"o/g": [c("a", "1a2b3c4")]}}; cB = {"deploys": {"o/g": [c("b", "2b3c4d5"), c("a", "1a2b3c4")]}}
nop = lambda *a, **k: None
L.tick(cA, fetcher(page("1a2b3c4")), nop, st3, T0, log=nop, repo="o/g"); assert len(reads) == 1
L.tick(cA, fetcher(page("1a2b3c4")), nop, st3, T0 + 60, log=nop, repo="o/g"); assert len(reads) == 1, "same deploy: still gated by GAP_S"
L.tick(cB, fetcher(page("2b3c4d5")), nop, st3, T0 + 120, log=nop, repo="o/g"); assert len(reads) == 2, "new deploy: checked at once"
L.tick(cB, fetcher(page("2b3c4d5")), nop, st3, T0 + 180, log=nop, repo="o/g"); assert len(reads) == 2, "one extra read per deploy only"
assert json.loads(st3.read_text(encoding="utf-8"))["ok"]["sha"] == "bbbbbbb"
# the new deploy's check finds a problem: still only one extra read; the page cannot be read: also one
cC = {"deploys": {"o/g": [c("c", "3c4d5e6"), c("b", "2b3c4d5")]}}; cD = {"deploys": {"o/g": [c("d", "4d5e6f7"), c("c", "3c4d5e6")]}}
L.tick(cC, fetcher(page("0000000")), nop, st3, T0 + 240, log=nop, repo="o/g"); n = len(reads)
L.tick(cC, fetcher(page("0000000")), nop, st3, T0 + 300, log=nop, repo="o/g"); assert len(reads) == n, "problem found: no re-read inside the gap"
L.tick(cD, fetcher(None), nop, st3, T0 + 360, log=nop, repo="o/g"); n = len(reads)
L.tick(cD, fetcher(None), nop, st3, T0 + 420, log=nop, repo="o/g"); assert len(reads) == n, "unreadable page: no re-read inside the gap"
L.tick(cD, fetcher(page("4d5e6f7")), nop, st3, T0 + 360 + L.GAP_S, log=nop, repo="o/g"); assert len(reads) == n + 1, "after the gap it reads again"
print("ok")
