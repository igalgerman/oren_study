#!/usr/bin/env python3
"""#3390: the seen-in-play list (docs/agents/seen-in-play.md) holds only neutral lines, is seeded, and the idle alarm counts / words correctly. Fixtures only.
Run: python3 tools/test_seen_in_play.py"""
import json, re, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import seen_in_play as S

TEXT = (ROOT / "docs" / "agents" / "seen-in-play.md").read_text(encoding="utf-8")

def test_real_list_parses_is_seeded_and_neutral():
    rows = S.parse(TEXT)
    assert len(rows) >= 60, len(rows)
    assert len({r["issue"] for r in rows}) == len(rows), "one line per issue"
    assert all(r["status"] in S.STATUSES for r in rows)
    assert S.problems(TEXT) == [], S.problems(TEXT)
    assert sum(1 for l in TEXT.splitlines() if l.startswith("| #")) == len(rows), "every row parses"

# Acceptance 1: every kid-facing game issue closed in the last 14 days (26 Nov - 10 Dec 2026), found by the `game` label and the kid-facing `core` issues. Pinned, so a dropped line fails.
SEEDED_FROM_14_DAYS = {425, 622, 1011, 1012, 1013, 1014, 1015, 1017, 407, 680, 685, 1023, 1024, 1004, 1005, 1018, 1019, 678, 1077, 1078, 2214, 2215, 2170, 2172, 2243, 2239, 2256, 2262, 2352,
                       2171, 2263, 2350, 2351, 2372, 2381, 2387, 2388, 2389, 2392, 2382, 2390, 2391, 2462, 2463, 2464, 2465, 2466, 2384, 2393, 2686,
                       2840, 3127, 3128, 3179, 3180, 3181, 3183, 3184, 3185, 3186, 3189, 3190, 3191, 3192, 3194, 3195, 3196, 3197}

def test_seed_covers_the_last_14_days_from_26_nov():
    rows = S.parse(TEXT); have = {r["issue"] for r in rows}
    assert SEEDED_FROM_14_DAYS <= have, sorted(SEEDED_FROM_14_DAYS - have)
    assert min(r["since"] for r in rows) == "2026-11-26" and all("2026-11-26" <= r["since"] <= "2026-12-10" for r in rows if r["issue"] in SEEDED_FROM_14_DAYS)
    assert {r["since"] for r in rows if r["issue"] == 425} == {"2026-11-26"}

def test_the_six_finished_changes_of_3314_are_listed_by_close_date():   # #5132
    since = {r["issue"]: r["since"] for r in S.parse(TEXT)}
    want = {3391: "2026-12-11", 3392: "2026-12-12", 3393: "2026-12-11", 3394: "2026-12-12", 3395: "2026-12-12", 3396: "2026-12-13"}
    assert {i: since.get(i) for i in want} == want

def test_a_row_that_is_not_neutral_is_caught():
    head = "| Issue | Check | Status | Since |\n|---|---|---|---|\n"
    for bad in ("| #1 | He typed slowly for 5 minutes | waiting | 2026-12-01 |",     # not a question, a digit, play
                "| #1 | Did he answer 3 questions right? | waiting | 2026-12-01 |",  # a digit
                "| #1 | Did the kid answer wrongly? | waiting | 2026-12-01 |",     # play words
                "| #1 | Does X work as intended? | maybe | 2026-12-01 |",           # unknown status
                "| #1 | Does X work as intended? | waiting |"):                    # missing date
        assert S.problems(head + bad), bad
    assert S.problems(head + "| #1 | Does X work as intended? | follow-up filed #9 | 2026-12-01 |") == []

def test_no_play_data_shape_in_the_file():
    assert not re.search(r"\bsid\b|\bsessions?\b|\bscore\b", TEXT, re.I)
    for r in S.parse(TEXT): assert not re.search(r"\d", r["question"])

def test_idle_count_more_than_seven_days_and_no_real_play():
    rows = S.parse("| #1 | A works? | waiting | 2026-12-01 |\n| #2 | B works? | waiting | 2026-12-02 |\n| #3 | C works? | seen fine | 2026-11-20 |\n| #4 | D works? | waiting | 2026-12-08 |\n")
    assert S.idle_count(rows, None, "2026-12-10") == 2                  # #1 (9 days) and #2 (8 days); #4 is 2 days, #3 is seen
    assert S.idle_count(rows, "2026-12-09", "2026-12-10") == 0          # real play within 7 days: the review is the action, no alarm
    assert S.idle_count(rows, "2026-12-02", "2026-12-10") == 2          # last real play 8 days ago
    assert S.idle_count(rows, None, "2026-12-08") == 0                  # exactly 7 days is not "more than 7"

def test_idle_line_one_line_hebrew():
    assert S.idle_line(0) == "" and "שינוי אחד" in S.idle_line(1) and S.idle_line(5) == "👁 5 שינויים עדיין לא נראו במשחק"

def test_weekly_line_reads_the_list_and_the_private_presence_date():
    with tempfile.TemporaryDirectory() as h:
        lst = Path(h) / "list.md"; lst.write_text("| #1 | A works? | waiting | 2026-12-01 |\n", encoding="utf-8")
        now = time.mktime((2026, 12, 10, 12, 0, 0, 0, 0, -1))
        assert "שינוי אחד" in S.weekly_line(now, home=h, path=lst)         # no presence file: no real play known
        (Path(h) / "game_health").mkdir(); (Path(h) / "game_health" / "presence.json").write_text(json.dumps({"last_real_day": "2026-12-09"}))
        assert S.weekly_line(now, home=h, path=lst) == ""
        assert S.weekly_line(now, home=h, path=Path(h) / "missing.md") == ""

if __name__ == "__main__":
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"): f(); n += 1
    print(f"ok {n} tests")
