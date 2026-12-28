"""#5068: the pure readers of batch issues, moved unchanged from parked.py (which re-exports them) so the tree check (tree_check.py) can use them without importing the runner.
A batch issue is titled 'Batch: ...'; its members are the '(#a, #b)' in the title plus its '- [ ] #n' list lines; a member carries the comment 'In batch #N' (batch_plan.py, the inbox batch skill)."""
import re

BATCH_RE = re.compile(r"(?im)^\s*In batch #(\d+)")

def is_batch(i): return (i.get("title") or "").startswith("Batch:")
def is_polish(i): return (i.get("title") or "").startswith("Polish backlog (")

def members(b):
    """Member numbers of a batch issue: the '(#a, #b)' in its title + its '- [ ] #n' list lines."""
    t = re.search(r"\(([^)]*)\)\s*$", b.get("title") or "")
    out = {int(x) for x in re.findall(r"#(\d+)", t[1])} if t else set()
    out |= {int(x) for x in re.findall(r"(?m)^\s*-\s*\[[ xX]\]\s*#(\d+)", b.get("body") or "")}
    return out

def _closed(i): return str(i.get("state") or "OPEN").upper() == "CLOSED"

def open_members(issues):
    """#5435: every number an OPEN batch lists (no state field = open)."""
    return {n for b in issues if is_batch(b) and not _closed(b) for n in members(b) - {b["number"]}}

def batch_map(issues):
    """member number -> its batch issue: the newest OPEN batch that lists it, else the newest closed one (#5435)."""
    out = {}
    for b in sorted((i for i in issues if is_batch(i)), key=lambda i: (not _closed(i), i["number"])):
        for n in members(b) - {b["number"]}: out[n] = b
    return out

def named_batch(i):
    """The batch number the issue's LAST 'In batch #N' comment names, else None."""
    out = None
    for c in i.get("comments") or []:
        m = BATCH_RE.match(str((c or {}).get("body") or ""))
        if m: out = int(m[1])
    return out
