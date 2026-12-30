"""#5068 (owner, 21 Dec 2026): the ONE place that names the labels `manual` and `hand`. Before this the label `manual` meant four things (a step only the owner can do, an owner worker's live task,
hand work of the executor / codex / the orchestrator, "no lane takes it"), so an issue that carried it looked handled and nobody owned it.
  OWNER_STEP = 'manual': ONLY a step only the owner can do. It MUST have an open owner card or owner question at once (label_rules.findings); no card = it is not manual (a task held by a future Due or an open Blocked by is not flagged, #5195).
  HAND       = 'hand'  : an agent outside the lanes works on it (owner worker tab, executor, codex, the orchestrator's parked run). Never the owner.
  no_lane(labels): no lane may start it = either of the two. Every lane-skip test in tools/ calls this (test_5068_labels.py fails with the list of files that test the bare literal).
An issue that still carries the older `manual` for hand work is kept away from the lanes by no_lane(), but reads as an owner step until it is relabelled; label_rules.findings names it (no open card)."""
import re
from severity import FP_TOKEN

OWNER_STEP = "manual"
HAND = "hand"
LIST = "rolling-list"      # a rolling list (polish backlog, follow-ups, health readings, intake lists): collects notes, is never worked as one task, never blocks
MAILBOX = "standing"       # a pinned system mailbox (owner questions, desk links, observer feed): never a task. Both are SYSTEM markers: outside every task count, never startable, never a blocker, never flagged
NOT_TASK = "not-a-task"    # #5344: the ONE label of an issue that is not a task (standing list, epic, mailbox, record); set by file.py for a new one, by the watchdog's tree pass for an open one
# Undoing a wrong mark (#5414): remove `not-a-task` itself. It wins over `ready-for-agent`; an epic/list title or label also needs `ready-for-agent` added.
SYSTEM = frozenset((LIST, MAILBOX, NOT_TASK))
NOT_TASK_LABELS = SYSTEM | {"retro", "epic", "tracker", "ai-observer"}
NOT_TASK_TITLE = re.compile(r"^(Polish backlog \(|Follow-up \(|Epic\b|Daily retro( \d{4}-\d\d-\d\d)?$)")
OWNER_Q_TITLE = "Questions for the owner"   # #5160: the owner-questions mailbox by title, also when its label is missing
NO_LANE = frozenset((OWNER_STEP, HAND))      # labels that keep a lane away from an issue (a set: `labels & NO_LANE`, or `{...} | NO_LANE` for a bigger skip set)

def _set(labels): return {l.get("name") if isinstance(l, dict) else l for l in labels or ()}

# #6594: `blocked` = waits for another open task. A reading, a refusal or failed runs, and the owner's turn have their own labels (wait_labels.py sets them).
WAIT_STATES = ("verifying", "stuck", "waiting-owner")
HELD = frozenset(("blocked", *WAIT_STATES))      # no lane starts any of these: every test of `blocked` that means "parked" reads this set

def held(labels):
    """True when the task carries `blocked` or one of the wait states (#6594)."""
    return bool(HELD & _set(labels))

def is_task(issue):
    """#5344: THE rule of what counts as work: every number the owner sees counts these only. A marker label says no; else a `ready-for-agent` issue is work
    (a polish list promoted to be worked); else the kind of the issue (label or title) decides."""
    L = _set(issue.get("labels"))
    if L & SYSTEM: return False
    if "ready-for-agent" in L: return True
    return not (L & NOT_TASK_LABELS or NOT_TASK_TITLE.match(str(issue.get("title") or "")))

def no_lane(labels):
    """True when no lane may take the issue: `manual` (owner step, or an older hand mark) or `hand`."""
    return bool(NO_LANE & _set(labels))

def system_item(labels):
    """True for a rolling list or a pinned mailbox (the marker, not `manual`/`later`)."""
    return bool(SYSTEM & _set(labels))

def is_owner_step(labels): return OWNER_STEP in _set(labels)

# #5945: the signs of a task that ends in a private report: the title `Private report: ...`, or a sentence that hands the report over privately
PRIVATE_TITLE = re.compile(r"(?i)^\s*private report\b")
PRIVATE_TEXT = re.compile(r"(?i)\breport (privately to the (orchestrator|inspector|owner)|to the (orchestrator|inspector|owner) privately)\b|\b(orchestrator|inspector|owner) (has|gets|got|receives) (the|a) private report\b")

def private_report(title, body):
    """#5945: True when the task needs a private report. No lane takes it: a cloud worker cannot send it (no msg.py window, no private folder) and it may not go to GitHub.
    runner.start_waits labels it `hand`, task_trigger.py sends it to the executor on the PC. A review-finding line (`fp:`) only quotes the words: it is no sign (#5982)."""
    text = "\n".join(l for l in (body or "").splitlines() if not FP_TOKEN.search(l))
    return bool(PRIVATE_TITLE.search(title or "") or PRIVATE_TEXT.search(text))

def is_hand_work(labels):
    """Agent work outside the lanes: the label `hand` only. A `manual` issue always reads as an owner step; label_rules.findings names the ones with no open owner card."""
    return HAND in _set(labels)
