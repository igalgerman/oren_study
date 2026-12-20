"""#4851: `owner_cards.py list` showed a PR as the owner's ('no readable file list') when one GitHub read of its file list failed.
A failed read is read once more; still failed = one plain 'could not read now, retry' line, never the owner's. A cut list (over 3000 files) stays the owner's.
Run: python3 tools/runner/test_owner_cards_unread.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json
sys.argv.append("--dry-run")
import owner_cards as OC, runner as R

GOOD = [{"path": "oren2/talents.js", "previous": "", "status": "modified"}]
# PR 1: ok; PR 2: failed then ok; PR 3: failed twice; PR 4: cut (over 3000 files)
plan = {1: ["ok"], 2: ["failed", "ok"], 3: ["failed", "failed"], 4: ["cut"]}
reads = {n: 0 for n in plan}
def fake_read(pr, log=None):
    st = plan[pr][min(reads[pr], len(plan[pr]) - 1)]; reads[pr] += 1
    return (GOOD, {"oren2/talents.js": "@@ x"}, "ok") if st == "ok" else (None, {}, st)
def fake_run(cmd, **kw):
    if "/pulls?" in cmd[2] and "page=1" in cmd[2]:
        return 0, json.dumps([{"number": n, "title": f"t{n}", "updated_at": "2026-12-01T00:00:00Z", "labels": []} for n in plan])
    return 0, "[]"
R.run, R._approver_files_read = fake_run, fake_read

rows = OC._rows()
by = {r["number"]: r for r in rows}
assert reads == {1: 1, 2: 2, 3: 2, 4: 1}, f"a failed read is read once more, nothing else: {reads}"
assert not by[1].get("unread") and not by[2].get("unread") and by[3]["unread"] and not by[4].get("unread")
assert by[2]["files"] == GOOD, "the second read's files are used"

d = {x["number"]: x for x in OC.classify(rows)}
assert not d[1]["owner"] and not d[2]["owner"], "a plain game file is no owner card"
assert not d[3]["owner"] and not d[3]["owner_before"] and d[3]["why"] == "" and d[3]["unread"], "an unread PR is never the owner's"
assert d[4]["owner"] and d[4]["why"] == "no readable file list", "a cut list (GitHub lists fewer files than the PR changed) stays the owner's"

text = OC.short_list(rows)
lines = text.splitlines()
assert len(lines) == 2, text
assert lines[0].startswith("#3 t3 - ") and "אצלך" not in lines[0] and "רשימת הקבצים" not in lines[0] and "שוב" in lines[0], lines[0]
assert lines[1].startswith("#4 t4 - אצלך כי: ") and "רשימת הקבצים" in lines[1], lines[1]
only_unread = OC.short_list([r for r in rows if r["number"] in (1, 3)])
assert "אין כרגע" not in only_unread and only_unread.startswith("#3 "), "an unread PR is not hidden behind 'nothing waits'"
assert OC.short_list([r for r in rows if r["number"] == 1]) == "אין כרגע שינויים שמחכים לאישורך."

rep = OC.audit_table(rows)
assert "| #3 |" in rep and "could not read" in rep and "| #4 |" in rep and "| #1 |" not in rep, rep
print("test_owner_cards_unread ok")
