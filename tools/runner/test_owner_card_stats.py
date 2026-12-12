"""#3596 point 1: merge-OK cards per day by class (money-or-keys, deletes, privacy, merge system, other) from the owner_q record, and the count of cards
asked again for the SAME PR because its head moved (its own line). Numbers only (days, classes, counts): no titles, no play data.
Run: python3 tools/runner/test_owner_card_stats.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import owner_card_stats as S, merge_ok as MO, owner_q as OQ

# class of a card: from the plain reason the card shows ('אצלך כי')
assert S.class_of("חוקי האישור והמיזוג עצמם") == "merge system" and S.class_of("הוראות, הרשאות או הגדרות") == "merge system"
assert S.class_of("הרשאות או סודות בתהליכי GitHub") == "merge system" and S.class_of("קובץ של מנגנון המיזוג או תהליכי העבודה") == "merge system"
assert S.class_of("סודות, מפתחות, כניסות או כסף") == "money-or-keys" and S.class_of("מחיקה שאי אפשר להחזיר") == "deletes"
assert S.class_of("פרטיות הילד") == "privacy" and S.class_of("קבצי הפרטיות של הילד") == "privacy"
assert S.class_of("גרסה יציבה") == "other" and S.class_of("") == "other" and S.class_of(None) == "other"

def c(day, pr, head, why="חוקי האישור והמיזוג עצמם"): return {"day": day, "pr": pr, "head": head * 40, "why": why}
cards = [c("2026-12-10", 3500, "a"), c("2026-12-11", 3566, "a"), c("2026-12-11", 3558, "b"), c("2026-12-11", 3558, "c"), c("2026-12-11", 3462, "d", "גרסה יציבה"),
         c("2026-12-11", 3582, "e", "סודות, מפתחות, כניסות או כסף"), c("2026-12-11", 3583, "f"), c("2026-12-11", 3556, "1"), c("2026-12-11", 3558, "c")]       # the last one: the SAME head asked twice = one card
st = S.stats(cards)
assert st["days"]["2026-12-10"] == {"total": 1, "by_class": {"merge system": 1}}
d = st["days"]["2026-12-11"]
assert d["total"] == 7 and d["by_class"] == {"merge system": 5, "other": 1, "money-or-keys": 1}, d
assert d["total"] == sum(d["by_class"].values())
assert st["repeat"] == {"2026-12-11": 1} and st["repeat_total"] == 1, "PR 3558 was asked for 2 heads: ONE extra card because the head moved"
assert S.stats([])["days"] == {} and S.stats([])["repeat_total"] == 0
out = S.render(st)
lines = out.splitlines()
assert lines[0].startswith("2026-12-10") and any(l.startswith("2026-12-11: 7 cards") for l in lines), out
assert any(l.startswith("asked again for the same PR because the head moved:") and l.endswith("1") for l in lines), out
assert not any(str(n) in out for n in (3566, 3558, 3462)), "no PR numbers or titles in the output"
assert S.render(S.stats([])) == "no merge-OK cards in the period\nasked again for the same PR because the head moved: 0"

# reading the record: question comments (marker + createdAt) + the private state (why text), Israel day
H1, H2 = "a" * 40, "b" * 40
TEXTS = {}
def q(pr, head, why, at):
    t = MO.question(pr, head, "t", "VERDICT: PASS", "o/r", why); key = OQ.key_of("#5", t)
    TEXTS[key] = {"text": t}
    return {"body": OQ.body(key, "#5", t, gates=(5,)), "createdAt": at, "author": {"login": "igalgerman"}}
cs = [q(5, H1, "חוקי האישור והמיזוג עצמם", "2026-12-10T22:30:00Z"), q(5, H2, "חוקי האישור והמיזוג עצמם", "2026-12-11T08:00:00Z"), {"body": "no card", "createdAt": "2026-12-11T09:00:00Z"}]
import trust; _l = trust.login; trust.login = lambda c: _l(c) or "igalgerman"
got = S.cards_from(cs, texts=TEXTS)
assert [(x["pr"], x["day"], x["head"]) for x in got] == [(5, "2026-12-11", H1), (5, "2026-12-11", H2)], "22:30 UTC in December is 00:30 the next day in Israel"
assert got[0]["why"] == "חוקי האישור והמיזוג עצמם"
print("ok #3596 owner card stats per day and class")
assert S.cards_from(cs, texts={})[0]["why"] == "" and S.stats(S.cards_from(cs, texts={}))["days"]["2026-12-11"]["by_class"] == {"other": 2}, "no stored text: counted as other, nothing invented"
k0 = list(TEXTS)[0]
assert S.cards_from(cs, texts={}, whys={k0: {"why_you": "מחיקה שאי אפשר להחזיר"}})[0]["why"] == "מחיקה שאי אפשר להחזיר", "the stored reason when the text is gone"
