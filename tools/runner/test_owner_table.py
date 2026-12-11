"""#3596 point 4: the merge-OK cards waiting for the owner are ONE table in the daily owner round (a row per PR, one answer per row), not one card each.
The answer still goes through the sanctioned inspector chat path (qwin.chat_answer) once per row: nothing here records an answer itself.
Run: python3 tools/runner/test_owner_table.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import owner_cards as OC, merge_ok as MO

REPO = "o/r"
def card(key, pr, title, why="חוקי האישור והמיזוג עצמם", head=None):
    head = head or (f"{pr:x}" * 40)[:40]
    return {"key": key, "text": MO.question(pr, head, title, "VERDICT: PASS", REPO, why), "gates": [pr], "window": f"#{pr}"}
other = {"key": "zz", "text": "איזה צבע לכפתור?", "gates": [9], "window": "#9"}
qs = [card("k2", 3566, "Pace of the PC-off alarm"), other, card("k1", 3462, "Every owner question says why", why=""), card("k3", 3558, "Owner approvals from the Dot", head="a" * 40)]

rows = OC.merge_rows(qs)
assert [r["pr"] for r in rows] == [3462, 3558, 3566], "only merge-OK cards, ordered by PR, the other question is no row"
assert [r["n"] for r in rows] == [1, 2, 3] and rows[1]["head"] == "aaaaaaa" and rows[0]["key"] == "k1" and rows[0]["why"] == "" and rows[2]["why"] == "חוקי האישור והמיזוג עצמם"
t = OC.day_table(qs)
lines = t.splitlines()
assert lines[0].startswith("| ") and sum(1 for l in lines if l.startswith("| ") and "#3" in l) == 3, t
assert "#3558" in t and "aaaaaaa" in t and "Owner approvals from the Dot" in t and "1 = " + MO.OK in t and "2 = " + MO.LATER in t
assert "איזה צבע" not in t, "a non-merge question is not in the table"
assert OC.day_table([other]) == "אין כרגע אישורי מיזוג שמחכים לך." and OC.day_table([]) == OC.day_table(None)
one = OC.day_table(qs[:1]); assert one.count("#3566") == 1

# one answer per row: "1,2,1" -> (key, option) per row, in row order; a wrong count or a wrong digit changes NOTHING
assert OC.picks(rows, "1,2,1") == [("k1", MO.OK), ("k3", MO.LATER), ("k2", MO.OK)]
assert OC.picks(rows, "1 1 1") == [("k1", MO.OK), ("k3", MO.OK), ("k2", MO.OK)] and OC.picks(rows, "2") is None and OC.picks(rows, "1,3,1") is None and OC.picks(rows, "1,2,1,1") is None and OC.picks(rows, "") is None
done = []
def fake(key, text, quote): done.append((key, text, quote)); return 0, "recorded"
TID = OC.table_id(rows)
assert f"קוד הטבלה: {TID}" in t and len(TID) == 8
assert OC.answer_rows(rows, TID, "1,2,1", "yes yes no wait yes", fake) == 0 and done == [("k1", MO.OK, "yes yes no wait yes"), ("k3", MO.LATER, "yes yes no wait yes"), ("k2", MO.OK, "yes yes no wait yes")]
done.clear(); assert OC.answer_rows(rows, TID, "1,2", "q", fake) == 2 and not done, "a wrong count: nothing is recorded"
assert OC.answer_rows(rows, TID, "1,1,1", "", fake) == 2 and not done, "no quote of his words: nothing is recorded"
def refuse(key, text, quote): return 1, "refused: not the inspector"
assert OC.answer_rows(rows, TID, "1,1,1", "q", refuse) == 1, "the sanctioned path refuses (not the inspector): the table reports it"
# a failing row does not hide the others
seen = []
def flaky(key, text, quote): seen.append(key); return (1, "no open question") if key == "k3" else (0, "recorded")
assert OC.answer_rows(rows, TID, "1,1,1", "q", flaky) == 1 and seen == ["k1", "k3", "k2"]
# bound to what he was shown: a list that moved since (a card gone, a new head, a new card) records NOTHING, even when the count of digits still fits
for moved in ([r for r in rows if r["pr"] != 3462],                                                    # a row left: the digits would shift onto other PRs
              [rows[1], rows[0], rows[2]],                                                              # a row swapped
              OC.merge_rows([card("k2", 3566, "Pace of the PC-off alarm", head="9" * 40), other, card("k1", 3462, "Every owner question says why", why=""), card("k3", 3558, "Owner approvals from the Dot", head="a" * 40)]),    # a head moved
              OC.merge_rows(qs[:2] + [card("kz", 3600, "New card")] + qs[3:])):                         # a card replaced
    done.clear(); assert OC.table_id(moved) != TID
    assert OC.answer_rows(moved, TID, "1,1,1", "q", fake) == 2 and not done, "the shown table id no longer matches: nothing recorded"
assert OC.answer_rows(rows, "deadbeef", "1,1,1", "q", fake) == 2 and OC.answer_rows(rows, "", "1,1,1", "q", fake) == 2 and not done
print("ok #3596 one daily table of merge-OK cards, one answer per row")
