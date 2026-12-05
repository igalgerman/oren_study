"""#2328: a push to main must never have its `tests` run cancelled by a newer merge.
`cancel-in-progress: false` is not enough: GitHub still cancels the PENDING run of
the same group when a newer one queues, so deploy.yml (needs a green push run)
never fires. Main runs must therefore get a group of their own per commit sha."""
import re, sys, pathlib

txt = (pathlib.Path(__file__).resolve().parent.parent / ".github/workflows/tests.yml").read_text(encoding="utf-8")
m = re.search(r"^concurrency:\n\s+group:\s*(.+)$", txt, re.M)
assert m, "tests.yml has no concurrency group"
group = m.group(1)
assert "github.sha" in group, "main push runs share one group per ref: a newer merge cancels the queued run (#2328): " + group
assert "refs/heads/main" in group, "the per-sha group must apply only to main (PR runs keep one group per ref): " + group
assert "github.ref" in group, "PR runs must still group by ref: " + group
assert re.search(r"cancel-in-progress:\s*\$\{\{\s*github.ref != 'refs/heads/main'", txt), "cancel-in-progress must stay off for main"
print("ok")
