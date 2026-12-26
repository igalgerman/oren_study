"""#5615: the one-context review trial: odd PRs (one context) against even PRs (today's review) from review_log and stats, posted on #5615 after 48 h;
a worse odd half switches the trial off by itself. Run: python3 tools/runner/test_review_trial.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, tomllib
from pathlib import Path
import review_cut, review_log as RL, review_trial as T

assert tomllib.loads((Path(T.__file__).parent / "config.toml").read_text(encoding="utf-8"))["review_one_context"] is True, "the trial is on"
H, N, CFG = 3600.0, 10_000_000, {"review_one_context": True}

class Trial:
    """One trial from hour 0: reviews and merges are written like the runner writes them, `at(h)` is a watchdog tick at hour h."""
    def __init__(s): s.runs, s.posts, s.ok = Path(tempfile.mkdtemp(prefix="trial-")), [], True; s.at(0)
    def post(s, n, text):
        if s.ok: s.posts.append((n, text))
        return s.ok
    def at(s, h, cfg=CFG): return T.tick(N + h * H, s.runs, cfg, s.post)
    def review(s, pr, verdict="pass", tok=100_000, cache=1_000_000, h=1, arm=None, kind="review"):
        RL.record(pr, f"h{pr}", "opus", "medium", kind, verdict, s.runs, now=N + h * H, arm=("one" if pr % 2 else "today") if arm is None else arm,
                  tokens=tok and {"input": tok, "output": 0, "cache_read": cache})
    def event(s, **e):
        with open(s.runs / "stats.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(e) + "\n")
    def merge(s, pr, h=2, escaped=False):
        s.event(ts=N + h * H, issue=1000 + pr, event="merged", pr=pr)
        if escaped: s.event(ts=N + (h + 1) * H, issue=1000 + pr, event="start")
    def fill(s, odd=60_000, cache=1_000_000, fix=(5, 5), esc=(1, 1), n=20):
        """n PRs in each half; fix / esc = (odd, even) how many of them got FIX / escaped."""
        for i in range(n):
            for half, pr in ((0, 101 + 2 * i), (1, 100 + 2 * i)):
                s.review(pr, "fix" if i < fix[half] else "pass", (odd, 100_000)[half], (cache, 1_000_000)[half]); s.merge(pr, escaped=i < esc[half])
    def on(s): return review_cut.one_context(CFG, 101, s.runs)

# cheaper with the same FIX and escape rate: posted once, the switch stays on
t = Trial(); t.fill()
assert t.at(47) is None and not t.posts, "quiet before 48 h"
t.ok = False; assert t.at(48) is None; t.ok = True      # a failed post is tried again
res = t.at(49)
assert t.posts == [(5615, res.text)] and res.off is False and t.on(), t.posts
assert "KEEP" in res.text and "0.320 M" in res.text and "0.400 M" in res.text and "25% (5 of 20)" in res.text and "5% (1 of 20 merges)" in res.text, res.text      # (60k + 0.1 x 1M) and (100k + 0.1 x 1M), x 2 = the Opus weight
assert "cache_read 1000000" in res.text, res.text
assert t.at(60) is None and len(t.posts) == 1, "once"

# each worse number alone switches it off by itself, also when the comment could not be posted
for name, kw, word in (("no saving", {"odd": 100_000}, "tokens"), ("cache_read counts", {"odd": 90_000, "cache": 3_000_000}, "tokens"), ("fewer FIX", {"fix": (4, 5)}, "FIX rate"), ("more escapes", {"esc": (2, 1)}, "escape rate")):
    t = Trial(); t.fill(**kw); t.ok = False
    assert t.at(48) is None and not t.on(), name
    t.ok = True; res = t.at(49)
    assert res.off and "OFF" in res.text and word in res.text.split("OFF:")[1] and not t.on(), (name, res.text)
    assert t.at(60) is None and len(t.posts) == 1 and not t.on(), name
t = Trial(); t.fill(fix=(6, 5), esc=(0, 1)); assert not t.at(48).off, "more FIX and fewer escapes are not worse"

# too few on one side: no verdict yet (said once), the trial goes on until there are enough
t = Trial(); t.fill(n=19)
res = t.at(48); assert "NO VERDICT YET" in res.text and not res.off and t.on(), res.text
assert t.at(50) is None and len(t.posts) == 1
t.review(201, tok=60_000); t.merge(201, h=30); t.review(200); t.merge(200, h=30)
assert "KEEP" in t.at(60).text and len(t.posts) == 2
t = Trial(); t.fill()
(t.runs / "stats.jsonl").unlink(); assert "NO VERDICT YET" in t.at(48).text, "no merges to judge the escapes by: no verdict"
t = Trial(); t.fill()
for r in (t.runs / "stats.jsonl",): r.write_text(r.read_text(encoding="utf-8").replace(str(N + 2 * H), str(N + 30 * H)), encoding="utf-8")
assert "NO VERDICT YET" in t.at(48).text and "KEEP" in t.at(55).text, "a merge counts only when its 24 h have passed"

# left out: no half (light, local, credit lane, before the trial, a carried copy), no verdict, an approver, no TOKENS line (counts for the FIX rate only)
t = Trial(); t.fill()
for pr in (301, 300): t.review(pr, "fix", 9_000_000, arm=""); t.review(pr, "", 9_000_000); t.review(pr, "approve", 9_000_000, kind="approver"); t.review(pr, "fix", 9_000_000, h=-1)
RL.carry(101, "h101", "new", t.runs)
t.review(303, "pass", None); t.review(302, "pass", None)
res = t.at(48); assert "0.320 M" in res.text and "24% (5 of 21)" in res.text, res.text

# the config switch off and on again starts a new trial
t = Trial(); t.fill(odd=100_000); assert t.at(48).off and not t.on()
assert t.at(49, {"review_one_context": False}) is None and t.at(50) is None and t.on() and t.at(97) is None and len(t.posts) == 1

import watchdog as W
src = Path(W.__file__).read_text(encoding="utf-8")
assert '("review_trial_tick", review_trial_tick)' in src and callable(W.review_trial_tick), "the watchdog calls it"
W.R.gh = lambda *a, **k: (0, "")
for off, want in ((True, "alarm"), (False, "tell")):      # only a trial that switched itself off is an alarm
    sent = []; W.alarm = lambda *a, **k: sent.append("alarm"); W.tell = lambda *a, **k: sent.append("tell"); W._rtrial["last"] = 0
    T.tick, real = (lambda *a, _o=off: T.Result("x", _o)), T.tick
    W.importlib.reload, rl = (lambda m: m), W.importlib.reload
    try: W.review_trial_tick()
    finally: T.tick, W.importlib.reload = real, rl
    assert sent == [want], (off, sent)
print("ok review trial")
