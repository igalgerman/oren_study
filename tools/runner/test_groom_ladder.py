"""#4345 design 9.4: the daily token ceiling, the run caps and every ladder and kill rule, enforced by script; a piece moves at most one step per 7 days.
Run: python3 tools/runner/test_groom_ladder.py. No gh, no model (OREN_TEST)."""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, groom_ladder as GL, groom_fake as K
from groom_fake import NOW, issue, FakeGH

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

D = 86400
ev = GL.evaluate
def lvl(lad, p): return GL.level(lad, p)

# nothing to judge (missing numbers) moves nothing
lad, ch, al = ev({}, {}, NOW)
check("missing numbers move nothing", not ch and all(lvl(lad, p) == GL.STEPS[p][0] for p in GL.STEPS), ch)

# does not pay: the costliest piece one step down
m = {"cost7": 5_000_000, "saving7": 1_000_000, "days_on": 8, "cost_by_piece": {"skeptic": 1_000_000, "groom": 4_000_000}}
lad, ch, _ = ev(m, {}, NOW)
check("does not pay: the costliest piece down one step", lvl(lad, "groom") == "nightly" and lvl(lad, "skeptic") == "full", ch)
lad2, ch2, _ = ev(m, lad, NOW + 3 * D)
check("one step per 7 days: no second move inside 7 days", lvl(lad2, "groom") == "nightly" and not any("groom" in c for c in ch2), ch2)
lad3, _, _ = ev(m, lad2, NOW + 7 * D + 60)
check("after 7 days it may move one more step", lvl(lad3, "groom") == "weekly")
check("the ladder holds day stages when groom is nightly", not GL.allows_stage(lad, "intake") and GL.allows_stage(lad, "nightly") and GL.allows_stage(lad3, "weekly") and not GL.allows_stage(lad3, "nightly"))
check("under 7 days on: no does-not-pay move", not ev({**m, "days_on": 3}, {}, NOW)[1])

# wrong too often: over 1 in 10 of at least 20 two-key actions reversed -> two-key shadow, back after 3 days on a good sample
lad, ch, _ = ev({"twokey_applied": 20, "twokey_reversed": 3}, {}, NOW)
check("wrong too often: two-key to shadow", lvl(lad, "two-key") == "shadow", ch)
check("under 20 actions: no move", lvl(ev({"twokey_applied": 19, "twokey_reversed": 5}, {}, NOW)[0], "two-key") == "on")
lad2, _, _ = ev({"sample_ok": {"two-key": True}}, lad, NOW + 2 * D)
check("not back inside 3 days", lvl(lad2, "two-key") == "shadow")
lad3, _, _ = ev({"sample_ok": {"two-key": True}}, lad, NOW + 7 * D + 60)
check("climbs back one step when a 1-day sample passes (7 days after the move)", lvl(lad3, "two-key") == "on")

# the reviewer is a rubber stamp: no reject in 14 days and a decoy confirmed -> two-key shadow
lad, ch, _ = ev({"reviewed14": 12, "rejected14": 0, "decoys_confirmed": 1}, {}, NOW)
check("rubber stamp: two-key to shadow", lvl(lad, "two-key") == "shadow", ch)
check("rubber stamp needs a confirmed decoy", lvl(ev({"reviewed14": 12, "rejected14": 0, "decoys_confirmed": 0}, {}, NOW)[0], "two-key") == "on")

# the groomer is noise: the reviewer rejects over half for 7 days -> groom to the nightly run only
lad, ch, _ = ev({"reviewed7": 10, "rejected7": 6}, {}, NOW)
check("groomer is noise: nightly only", lvl(lad, "groom") == "nightly", ch)

# the skeptic is noise -> narrow; the skeptic's own tick follows the ladder
lad, ch, _ = ev({"skeptic_noise": True}, {}, NOW)
check("skeptic is noise: narrow", lvl(lad, "skeptic") == "narrow")
runs = Path(tempfile.mkdtemp(prefix="groom-runs-"))
import skeptic
for k in range(6):
    skeptic._append(runs, {"ts": NOW - 20 * D, "issue": 100 + k, "result": "FLAG"}); skeptic._append(runs, {"ts": NOW - 20 * D, "issue": 200 + k, "result": "PASS"})
fixes = [{"issue": 100, "event": "review_fix"}, {"issue": 200, "event": "review_fix"}, {"issue": 201, "event": "review_fix"}]
check("skeptic noise: flags that predict no more fixes than passes", GL.skeptic_noise(NOW, runs, fixes) is True)
check("skeptic not noise: flagged tasks get fixes 1.5 times as often", GL.skeptic_noise(NOW, runs, [{"issue": 100 + k, "event": "review_fix"} for k in range(3)] + [{"issue": 200, "event": "review_fix"}]) is False)
check("skeptic noise: too few to judge", GL.skeptic_noise(NOW, Path(tempfile.mkdtemp()), fixes) is None)
K.setup(G, FakeGH([]), runs=runs); GL.save(runs, {"levels": {"skeptic": "off"}})
src = (HERE / "skeptic.py").read_text(encoding="utf-8")
check("the skeptic's tick reads the ladder and the ceiling", "groom_ladder" in src and "model_parts_off" in src)
calls = []
r = skeptic.tick(NOW, runs, ask_fn=lambda t: calls.append(t) or (True, "", 0), cache={"open": [issue(1)], "closed": [], "prs": []}, mode="on", comment=lambda *a: None, send=lambda *a: None)
check("skeptic off on the ladder: no model call", not calls)

# no use: 14 days with fewer than 5 applied actions -> event runs down, "no payoff"
lad, ch, _ = ev({"days_on": 15, "applied14": 2}, {}, NOW)
check("no use: events down, no payoff", lvl(lad, "events") == "reduced" and lad.get("no_payoff") and GL.events_per_day(lad) == 4, ch)

# thrash: 3 issues in 7 days with two reversed actions each -> every close, merge and text update off for 7 days + an alarm
lad, ch, al = ev({"thrash_issues": 3}, {}, NOW)
check("thrash: closes and texts off 7 days, alarm", GL.closes_off(lad, NOW + D) and GL.texts_off(lad, NOW + D) and not GL.closes_off(lad, NOW + 8 * D) and al == ["thrash"], (ch, al))

# protected hit -> every close and merge off until resumed + alarm
lad, ch, al = ev({"protected_hit": True}, {}, NOW)
check("protected hit: closes off until resume", GL.closes_off(lad, NOW + 60 * D) and al == ["protected"])

# summary too long 3 days -> the two-key cap halves; waste not falling -> one cause line each
lad, _, _ = ev({"summary_long_3d": True, "waste_not_falling": ["W1", "W3"]}, {}, NOW)
check("summary long 3 days: cap halved; waste not falling: cause lines", lad["cap_halved"] and lad["cause_lines"] == ["W1", "W3"])
check("the halved cap is used", G.capped({"action": "PRIORITY"}, "ordinary", {"total": 15}, G.CAPS["total"] // 2) != "" and G.capped({"action": "PRIORITY"}, "ordinary", {"total": 15}) == "")
gh = FakeGH([issue(1)]); K.flags(groom="on"); seen = []
r = K.setup(G, gh, propose=lambda t: (seen.append(t) or (True, "", 1)))
GL.save(r, {"cause_lines": ["W2"]})
G.run("nightly", NOW, r)
check("the nightly run asks one cause line per number not falling", seen and "WASTE NOT FALLING" in seen[0] and "W2" in seen[0])

# the caps of 4.6 by script
used = {}
for k in range(20): G.count_use(used, {"action": "CLOSE"}, "ordinary")
check("cap: 20 closes a day", G.capped({"action": "CLOSE"}, "ordinary", used) != "")
check("cap: 30 actions a day", G.capped({"action": "SHELF"}, "ordinary", {"total": 30}) != "" and G.capped({"action": "IMPORTANCE"}, "ordinary", {"total": 30}) == "")
check("cap: 3 splits, 8 folds, 10 priority", all(G.capped({"action": a}, "ordinary", {k: n}) for a, k, n in (("SPLIT", "SPLIT", 3), ("MERGE-INTO", "fold", 8), ("PRIORITY", "PRIORITY", 10))))
check("cap: 5 destructive on careful tasks", G.capped({"action": "CLOSE"}, "careful", {"careful_destructive": 5}) != "")

# the daily token ceiling: every model part off until the next Israel day
K.setup(G, gh, tokens=G.CEILING)
check("ceiling: model parts off", G.model_parts_off(NOW))
K.setup(G, gh, tokens=G.CEILING - 1)
check("under the ceiling: on", not G.model_parts_off(NOW))
check("the ceiling counts the skeptic, the groomer and the reviewer", set(G.ENTITIES) == {"skeptic", "groom", "groom-review"})

# the tick runs once per Israel day and raises one alarm per kill rule
runs = Path(tempfile.mkdtemp(prefix="groom-runs-")); K.setup(G, FakeGH([]), runs=runs); alarms = []
orig = GL.metrics; GL.metrics = lambda now, runs: {"thrash_issues": 3}
try:
    GL.tick(NOW, runs, lambda s, t: alarms.append(s)); GL.tick(NOW + 600, runs, lambda s, t: alarms.append(s))
finally: GL.metrics = orig
check("ladder tick: once a day, one alarm", alarms == ["groom-ladder"], alarms)
m = GL.metrics(NOW, runs)
check("metrics read without error from empty logs", isinstance(m, dict) and m["applied14"] == 0)

if fails: print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok test_groom_ladder")
