"""#1079 owner round in the console: items only the owner can judge (voice, story/text, screen design, weekly report) are collected into ONE round,
one item at a time, each with a recommendation, under a weekly time cap from config. Fake items only (#786). Run: python3 tools/runner/test_owner_round.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import owner_round as O

def it(n, kind, minutes, rec="כן", asked=0, text="פריט"):
    return {"key": f"k{n}", "kind": kind, "text_he": text, "options": ["כן", "לא"], "recommended": rec, "minutes": minutes, "asked_at": asked}

items = [it(1, "voice", 5, asked=3), it(2, "story", 10, asked=1), it(3, "screen", 8, asked=2), it(4, "weekly-report", 6, asked=4),
         it(5, "money", 2, asked=0),                        # not a judgment kind: never in the round
         it(6, "voice", 4, rec=None, asked=0)]              # no recommendation: left out, reported as such
cfg = {"owner_round_week_min": 20}
r = O.plan(items, spent_min=0, cfg=cfg)
# oldest first; the first item that does not fit stops the round (nothing jumps the queue): 10 + 8 = 18, the next 5 would pass 20
assert [x["key"] for x in r["round"]] == ["k2", "k3"], r
assert [x["key"] for x in r["waiting"]] == ["k1", "k4"], r                     # wait for next week
assert [x["key"] for x in r["no_recommendation"]] == ["k6"] and all(x["key"] != "k5" for x in r["round"] + r["waiting"] + r["no_recommendation"]), r
assert all(x["recommended"] and x["options"][0] == x["recommended"] for x in r["round"])      # each item carries its recommendation, first
assert r["minutes"] == 18 and r["cap"] == 20
# time already spent this week lowers the room
r2 = O.plan(items, spent_min=12, cfg=cfg); assert [x["key"] for x in r2["round"]] == [] and len(r2["waiting"]) == 4, r2   # 8 left: k2 (10) does not fit, nothing jumps it
r3 = O.plan(items, spent_min=10, cfg=cfg); assert [x["key"] for x in r3["round"]] == ["k2"] and r3["minutes"] == 10, r3   # exactly fits
r4 = O.plan(items, spent_min=2, cfg=cfg); assert [x["key"] for x in r4["round"]] == ["k2", "k3"] and r4["minutes"] == 18
assert O.plan(items, 0, {"owner_round_week_min": 0})["round"] == []              # cap 0 = nothing this week
assert O.plan([], 0, cfg)["round"] == []
# an item with minutes None counts as 0 and is stored as 0 (no TypeError when summing)
rn = O.plan([it(9, "voice", None)], 0, cfg); assert rn["round"][0]["minutes"] == 0 and rn["minutes"] == 0, rn
# one item at a time
assert O.next_item(r)["key"] == "k2" and O.next_item({"round": []}) is None
# the weekly counter: minutes are added per Israel ISO week and start again on the next week
O.STATE = O.Path(tempfile.mkdtemp()) / "round.json"
d1, d2 = 1_800_000_000, 1_800_000_000 + 7 * 86400
assert O.spent(d1) == 0
O.record(7, d1); O.record(3, d1 + 60); assert O.spent(d1 + 120) == 10 and O.spent(d2) == 0
# collection from open questions (marker in the text), one at a time, held ones stay off the console
qs = [{"key": f"q{n}", "text": f"שאלה? 1) כן (מומלץ) 2) לא <!-- round:{k} min:{m} -->", "at": a} for n, k, m, a in [(1, "voice", 5, "2026-01-01T00:00:00Z"), (2, "story", 10, "2026-01-02T00:00:00Z")]] + [{"key": "q3", "text": "money"}]
pay = lambda q, project, repo: {"text_he": q["text"], "options": ["כן", "לא"], "recommended": "כן", "asked_at": int(q["key"][1:])}   # fake payload (the real one is console_mirror.question_payload)
assert O.kind_of(qs[0]) == ("voice", 5) and O.kind_of(qs[2]) == (None, 0)
assert [i["key"] for i in O.collect(qs, pay)] == ["q1", "q2"]
O.STATE = O.Path(tempfile.mkdtemp()) / "r2.json"
assert O.held(qs, pay, d1, cfg=cfg) == {"q2"}                                   # only q1 (oldest) is on the console, q3 is not a round item
O.note_shown("q1", 5); assert O.answered("q1", d1) == 5 and O.spent(d1) == 5 and O.answered("q1", d1) == 0   # counted once
assert O.held(qs, pay, d1, cfg=cfg) == {"q2"}                              # q1 still open: still the current one
assert O.held(qs, pay, d1, cfg={"owner_round_week_min": 0}) == {"q1", "q2"}     # cap used up: nothing shown this week
# the console mirror pushes only the current round item; the held one stays off until the first is answered
import console_mirror as CM
sent = []; CM.http = lambda m, u, k, b=None: (sent.append(b["key"]), (200, {}))[1]
O.STATE = O.Path(tempfile.mkdtemp()) / "r3.json"; CM.R.CFG["owner_round_week_min"] = 20
CM.push(qs, {"url": "http://x", "push_key": "k"}, {}, "game", d1)
assert sorted(sent) == ["q1", "q3"], sent                                       # q2 held; the plain question q3 goes as always
# the cap comes from config.toml, and the repo's own config sets it
import tomllib
assert tomllib.loads(O.Path(O.__file__).with_name("config.toml").read_text(encoding="utf-8"))["owner_round_week_min"] > 0
print("ok")
