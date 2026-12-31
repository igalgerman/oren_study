"""#5720 (owner, 24 Dec 2026): ONE priority ladder for every task of every project. It reads the labels that already exist (P0..P3, showstopper, main-red, owner-order,
owner-now, express, the project labels): no new label. Every task has exactly one rung:
  1 show stopper   showstopper / main-red / P0 (blocks work, breaks the product, safety or privacy)
  2 owner order or fast lane    owner-order / owner-now / express
  3 project        a project of projects.toml whose kind is not infra (label <name>, area:<name> or project:<name>; `core` = the game core): a new block there needs no code change
  4 high           factory work P1 / P2 (P2 = no P label)
  5 nice to have   factory work P3: NO worker starts it (#5716); one that blocks a more urgent task is raised (unblock_priority.py) and starts
Used by: the start order and the ready list (runner_rungs.py, runner.py), the factory cap (runner.side_of), eta.py, startable.py, dashboard.py, console_state.py,
console_now.py and the panel (board.py). Pure but for the registry read."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import projects as PJ

RUNGS = {1: "show stopper", 2: "owner order", 3: "project", 4: "high", 5: "nice to have"}
RUNGS_HE = {1: "עוצר הכול", 2: "הזמנה שלך", 3: "פרויקט", 4: "חשוב", 5: "נחמד שיהיה"}
STOPPERS = frozenset(("showstopper", "main-red", "P0"))
ORDERS = frozenset(("owner-order", "owner-now"))
FAST_LANE, FAST_LANE_HE = "fast lane", "נתיב מהיר"
ALWAYS_STARTS = frozenset(("canary", "fast-path"))      # their own slot: never "nice to have"

def project_marks(reg=None):
    """The labels that make a task project work. An unreadable registry = the game only (the runner never stops on it)."""
    marks = {"core"}
    try: names = [n for n, p in PJ.projects(reg).items() if p.get("kind") != "infra"]
    except Exception as e:
        sys.stderr.write(f"#5720: projects.toml unreadable ({e!r:.100}): only the game ranks as a project\n"); names = ["game"]
    for n in names: marks |= {n, f"area:{n}", PJ.tag(n)}      # PJ.tag = `project:<n>`, the only project label of a task of an added project (tools/add_project.py)
    return marks

def is_project(labels, marks=None):
    l = set(labels or ())
    return "infra" not in l and bool(l & (project_marks() if marks is None else marks))

def rung_of(labels, raised=None, marks=None):
    """-> 1..5. raised = the priority unblock_priority lifted the task to (None = not raised)."""
    l = set(labels or ())
    if l & STOPPERS: return 1
    if l & ORDERS or "express" in l: return 2
    if is_project(l, marks): return 3
    p3 = "P3" in l and not l & {"P1", "P2"}
    return 5 if p3 and raised is None and not l & ALWAYS_STARTS else 4


def rung_name(labels, rung, *, hebrew=False):
    """Describe the task for display, independently of its scheduling rung."""
    names = RUNGS_HE if hebrew else RUNGS
    if rung == 2 and "express" in labels:
        if ORDERS.intersection(labels):
            return names[2]
        return FAST_LANE_HE if hebrew else FAST_LANE
    return names[rung]
