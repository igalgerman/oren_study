"""#3425 card_push: an open card is pushed by the script route after 10 min (no idle session needed), merge cards too, an alarm after 30 min, each once.
Run: python3 tools/runner/test_card_push.py (CI only)"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import card_push as CP

NOW = 1_800_000_000
Q = {"key": "q1", "text": "להחליט על X?\n- א\n- ב"}
MERGE = {"key": "m1", "text": "Merge OK for PR #5 (head abc)?"}
sent, alarms = [], []
notify = lambda t: sent.append(t) or True
alarm = lambda r, s, t: alarms.append((r, s, t))
st = {}
def run(qs, dt): return CP.tick(qs, st, NOW + dt, notify, alarm)

assert run([Q, MERGE], 0) == []                      # fresh: nothing yet
assert run([Q, MERGE], 599) == []
d = run([Q, MERGE], 600)                             # 10 min: both pushed, merge card included
assert sorted(d) == [("push", "m1"), ("push", "q1")] and len(sent) == 2, d
assert run([Q, MERGE], 900) == [] and len(sent) == 2  # once
assert alarms == []
d = run([Q, MERGE], 1800)                            # 30 min: one alarm per card, naming it
assert sorted(d) == [("alarm", "m1"), ("alarm", "q1")] and "להחליט" in alarms[0][2] + alarms[1][2], alarms
assert run([Q, MERGE], 2400) == [] and len(alarms) == 2
run([], 2500); assert st["cards"] == {}              # answered cards are forgotten
# a failed push is retried next pass
st.clear(); sent.clear(); fails = [True, False]
n2 = lambda t: sent.append(t) or not fails.pop(0)
assert CP.tick([Q], st, NOW, n2, alarm) == [] and CP.tick([Q], st, NOW + 600, n2, alarm) == [] and CP.tick([Q], st, NOW + 700, n2, alarm) == [("push", "q1")]
# a test card is never pushed
st.clear(); sent.clear(); T = {"key": "7e57abc", "text": "test?"}
assert CP.tick([T], st, NOW, notify, alarm) == [] and CP.tick([T], st, NOW + 2000, notify, alarm) == [] and not sent
# #971: a card text with the kid's name yields a notice and an alarm without it
st.clear(); sent.clear(); alarms.clear(); K = {"key": "q9", "text": "האם Zzkidname משחק היום?"}
CP.tick([K], st, NOW, notify, alarm); CP.tick([K], st, NOW + 1800, notify, alarm)
assert len(sent) == 1 and "zzkidname" not in sent[0].lower() and "the kid" in sent[0], sent
assert len(alarms) == 1 and "zzkidname" not in alarms[0][2].lower(), alarms
# console_mirror hands card_push only the non-held cards (#1079)
import console_mirror as CM, owner_round as ORD
ORD.held = lambda items, *a, **k: {"q1"}; CM.http = lambda *a, **k: (200, {}); CM.QW.log = lambda m: None
st2 = {}; CM.push([Q, MERGE], {"url": "https://x.test", "push_key": "k"}, st2, "p", NOW)
assert [q["key"] for q in CM.shown([Q, MERGE], st2)] == ["m1"]      # the held question reaches card_push never
st.clear(); sent.clear(); alarms.clear()
CP.tick(CM.shown([Q, MERGE], st2), st, NOW, notify, alarm); CP.tick(CM.shown([Q, MERGE], st2), st, NOW + 2000, notify, alarm)
assert len(sent) == 1 and len(alarms) == 1 and alarms[0][1] == "m1"

# #3619: a merge-OK card of the merge system that is no KEEP kind (money, keys, logins, privacy, deletes) is not pushed and does not ring; a KEEP card keeps both
import merge_ok as MOK
H = "a" * 40
mcard = lambda k, pr, why: {"key": k, "text": MOK.question(pr, H, "t", "VERDICT: PASS", "o/r", why=why)}
RULES = mcard("mr", 61, "חוקי האישור והמיזוג עצמם")          # merge system, no KEEP kind
SETT = mcard("ms", 62, "הוראות, הרשאות או הגדרות")
MONEY = mcard("mk", 63, "סודות, מפתחות, כניסות או כסף")      # KEEP kind
DEL = mcard("md", 64, "מחיקה שאי אפשר להחזיר")                # KEEP kind
NOWHY = mcard("mn", 65, "")                                   # reason unknown: fail safe, still rings
st.clear(); sent.clear(); alarms.clear()
cards3 = [RULES, SETT, MONEY, DEL, NOWHY]
CP.tick(cards3, st, NOW, notify, alarm); d = CP.tick(cards3, st, NOW + 600, notify, alarm)
assert sorted(k for _, k in d) == ["md", "mk", "mn"], d                       # the KEEP cards push, the merge-system cards do not
d = CP.tick(cards3, st, NOW + 1800, notify, alarm)
assert sorted(k for _, k in d) == ["md", "mk", "mn"] and sorted(a[1] for a in alarms) == ["md", "mk", "mn"], (d, alarms)
assert "inspector to ring" not in alarms[0][2]                                # the alarm asks for an action somebody can do (no ring tool, 13 Dec)
import owner_areas as OA
assert set(CP.QUIET_AREAS_HE) <= {he for _, he in OA.HE} and not {"סודות, מפתחות, כניסות או כסף", "מחיקה שאי אפשר להחזיר"} & set(CP.QUIET_AREAS_HE)      # the quiet areas are real owner_areas names, never a KEEP kind
# a held merge-system card (one question at a time) reaches card_push never, yet stays on the console list
ORD.held = lambda items, *a, **k: {"mk"}
st3 = {}; CM.push(cards3, {"url": "https://x.test", "push_key": "k"}, st3, "p", NOW)
assert "mk" not in [q["key"] for q in CM.shown(cards3, st3)]
assert "mr" in [q["key"] for q in CM.listed_of(cards3, st3)]      # a silent merge-system card is still listed on the console (and in the round)

# #5654: self-managed = no 10-minute push of its own, except a card asked with --urgent; the 30-minute alarm to the agents stays
import owner_auto
U = {"key": "u1", "text": "money stops now?", "urgent": True}
for on, want in ((True, ["u1"]), (False, ["q1", "u1"])):
    owner_auto.self_managed = lambda home=None, v=on: v
    st.clear(); sent.clear(); alarms.clear()
    CP.tick([Q, U], st, NOW, notify, alarm); d = CP.tick([Q, U], st, NOW + 600, notify, alarm)
    assert sorted(k for _, k in d) == want and len(sent) == len(want), (on, d, sent)
    CP.tick([Q, U], st, NOW + 1800, notify, alarm)
    assert sorted(a[1] for a in alarms) == ["q1", "u1"], (on, alarms)
print("OK")
