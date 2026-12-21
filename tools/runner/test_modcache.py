"""#948 inspector mod cache: owner questions + PRs waiting for the owner's merge OK. Run: python3 tools/runner/test_modcache.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import modcache as M

pr = lambda n, labels, head="lane/%d", draft=False, body="", state="OPEN": {"number": n, "isDraft": draft, "headRefName": head % n if "%d" in head else head,
                                                                 "body": body, "state": state, "labels": [{"name": l} for l in labels]}
prs = [pr(1, ["owner-merge"]), pr(2, ["no-automerge"]), pr(3, ["owner-merge"]), pr(4, []), pr(5, ["owner-merge"], draft=True),
       pr(6, ["owner-merge"], head="claude/x", body="Fixes #60"),
       pr(7, ["owner-merge"], state="MERGED"), pr(8, ["no-automerge"], state="CLOSED")]
# only PASS-reviewed, non-draft, owner-gated PRs count; the issue comes from the lane/<n> branch or the 'Fixes #n' line
assert M.waiting_for_owner(prs, {1, 2, 5, 7, 8, 60}) == [1, 2, 6], M.waiting_for_owner(prs, {1, 2, 5, 7, 8, 60})   # merged / closed PRs (7, 8) never count
assert M.waiting_for_owner(prs, set()) == []

d = Path(tempfile.mkdtemp()); f = d / "inspector_mod.json"
M.write(f, now=1000, owner_q=2, prs_waiting=[1, 2])
assert json.loads(f.read_text()) == {"at": 1000, "owner_q": 2, "prs_waiting": 2, "qs": None, "todos": None, "console_qs": None}   # #1233: no list given = unknown, never []
M.write(f, now=1001, owner_q=None, prs_waiting=[])      # unknown owner_q stays null, never 0
assert json.loads(f.read_text())["owner_q"] is None
# #1233: the board's Answer button and "Needs you" fold read the open questions (text, window, url) from this file
oq = [{"key": "k%d" % i, "window": "#%d" % i, "text": "שאלה %d" % i, "en": "question %d" % i, "url": "https://github.com/x/y/issues/1#c%d" % i, "source": "s", "gates": [1], "at": "t"} for i in range(7)]
slim = M.qs_of(oq)
assert len(slim) == 7 and slim[0] == {"text": "שאלה 0", "en": "question 0", "window": "#0", "url": "https://github.com/x/y/issues/1#c0", "key": "k0", "gates": [1], "at": "t"}, slim   # #3277: every open card (no cap); #3397: + at; #3933: + gates
assert M.qs_of([{"text": "t"}]) == [{"text": "t", "en": "", "window": "", "url": ""}]   # no English original: en 
assert M.qs_of([{"text": "t", "at": "2026-12-10T10:00:00Z"}]) == [{"text": "t", "en": "", "window": "", "url": "", "at": "2026-12-10T10:00:00Z"}]   # #3397: when it was asked, for the oldest wait
assert M.qs_of([{"text": "t", "key": 5}]) == [{"text": "t", "en": "", "window": "", "url": ""}]   # #3409: only a text key is kept
assert M.qs_of(None) is None and M.qs_of([]) == []
M.write(f, now=1002, owner_q=7, prs_waiting=[], qs=oq)
w = json.loads(f.read_text()); assert w["owner_q"] == 7 and w["qs"] == slim and w["qs"][0]["key"] == "k0"   # #3409: the card id (not a secret) rides along for the panel dialog
# #3726: the open to-do steps ride in the same file (one snapshot); unknown stays None, never []
td = M.todos_of([{"key": "k1", "kind": "step", "title_he": "x", "title": "צעד", "at": 5}, {"key": "k2", "title": "עוד", "at": None}, "junk"])
assert td == [{"key": "k1", "kind": "step", "title": "צעד", "at": 5}, {"key": "k2", "kind": "step", "title": "עוד", "at": None}], td
assert M.todos_of(None) is None and M.todos_of([]) == []
M.write(f, now=1003, owner_q=0, prs_waiting=[], qs=[], todos=td); assert json.loads(f.read_text())["todos"] == td
src = (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
assert "qs=modcache.qs_of(qs)" in src, "inspector_mod_tick must pass the open questions to modcache.write"
assert "console_qs=_console_listed()" in src, "inspector_mod_tick must pass the console's own list (#3726)"
assert "todos=modcache.todos_of(" in src, "inspector_mod_tick must pass the open to-do steps to modcache.write (#3726)"
print("ok #948 modcache")
