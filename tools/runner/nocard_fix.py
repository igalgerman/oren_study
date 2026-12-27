"""#5056: WAITS-NO-CARD acts by itself. An issue the board shows as waiting for the owner with no open card (#3727) gets, per issue:
- it has an open PR -> the merge card now (card_now.ask: the sweep's rules, once per head);
- #5721: no merge card is due and it is labelled ready-for-human: with no recorded question or owner step it goes back to the agents (blocked + needs-orchestrator,
  one comment), with NO card: the owner is never asked whether to ask. A recorded one (owner_record) stays with the owner; nothing owner-only moves.
  #6060: a question he already answered is no recorded question (unanswered): the task goes back too.
- #5953: an issue whose card is now held for the daily round (often the card this step just made) has a card: it leaves the alarm; with none left there is no alarm.
handle(text) is what the watchdog calls before it sends the alarm (at most once per 15 min, alerts.due); the alarm text then says what was done per issue. Never raises.
Test: tools/runner/test_5056_stall.py"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import no_lane as NL
import trust

NOTHING = "nothing to ask now"      # card_now.outcome: no merge card is due for this head
RETURNED = "no question recorded: returned to the agents, no card"
RETURNED_ANSWERED = "its question is already answered: returned to the agents, no card"      # #6060
OWNER_LABELS = NL.NO_LANE | {"owner-action", "owner-merge", "keep-owner", "owner-worker", "owner-now", "needs-info"}
OWNER_STEP_RE = re.compile(r"(?m)^\s*OWNER-ACTION:\s*\S")
QUESTION_RE = re.compile(r"(?m)^\s*(QUESTION:.*)")
PURPLE_RE = re.compile(r"\AReviewer PURPLE question for the owner \([^)]*\): (.*)", re.S)      # runner.ask_owner
PURPLE, PARKED, ANSWER = "Reviewer PURPLE question", ("Parked: window", "Parked (cloud)"), "<!-- owner-answer:"
NOTE = ("Runner: this task was marked as waiting for the owner, but no question and no owner step is recorded. It goes back to the agents (no card, nothing is approved). "
        "Whoever takes it: find what is missing; if only the owner can do a part, record it as an `OWNER-ACTION:` line or ask one precise question.")
NOTE_ANSWERED = ("Runner: this task was marked as waiting for the owner, but its question is already answered. It goes back to the agents (no card, nothing is approved). "
                 "Whoever takes it: do not ask again; continue with the recorded answer (the last answer comment here, or `python3 tools/runner/owner_q.py gate '#{n}'` for an answer on the card).")

def unanswered(n, comments, answered):
    """Pure (#6060): True when a question in the trusted comments of task n still waits for the owner. An answer record (the App bot's) answers everything asked before it; `answered()` -> the keys
    he answered on the question card itself (a reaction leaves no record on the task), read only when needed. A 'Parked' note is about the question above it, or a question of its own when there is none."""
    import owner_q as OQ
    asked, other = [], False      # the QUESTION: lines since the last answer record; any other kind of question since then
    for c in trust.only(comments):
        b = str(c.get("body") or "")
        if ANSWER in b and trust.answer_ok(c): asked, other = [], False; continue
        p = PURPLE_RE.match(b)
        lines = ["QUESTION: " + p[1]] if p else [x.strip() for x in QUESTION_RE.findall(b)]
        asked += lines
        if not lines and (b.startswith(PURPLE) or b.startswith(PARKED) and not asked): other = True
    return other or bool(asked) and not {OQ.key_of(f"#{n}", q) for q in asked} <= answered()

def owner_record(n, issue, answered):
    """Pure: why the task stays with the owner, or '' (no label of an owner-only kind, no owner step and no unanswered question in a trusted text). answered: see unanswered()."""
    held = sorted(OWNER_LABELS & {l.get("name") if isinstance(l, dict) else l for l in issue.get("labels") or []})
    if held: return f"label {held[0]}"
    comments = [str(c.get("body") or "") for c in trust.only(issue.get("comments") or [])]
    texts = ([str(issue.get("body") or "")] if trust.ok(issue) else []) + comments
    if any(OWNER_STEP_RE.search(t) for t in texts): return "a recorded owner step"
    if unanswered(n, issue.get("comments") or [], answered): return "a recorded question"
    return ""

def had_question(issue):
    """Pure (#6060): a question or an answer record is in the trusted comments (owner_record found nothing that still waits: it is answered)."""
    return any(QUESTION_RE.search(b := str(c.get("body") or "")) or b.startswith((PURPLE, *PARKED)) or ANSWER in b and trust.answer_ok(c) for c in trust.only(issue.get("comments") or []))

def give_back(n, issue):
    """The task returns to the orchestrator. -> one line of what was done."""
    import runner as R
    have = {l.get("name") if isinstance(l, dict) else l for l in issue.get("labels") or []}
    if not R.set_labels(n, add=R.stuck_labels(), remove=[x for x in ("question", "ready-for-human") if x in have]): return "label write failed, tried again"
    done = had_question(issue)
    R.gh("issue", "comment", str(n), "--body", NOTE_ANSWERED.replace("{n}", str(n)) if done else NOTE)
    return RETURNED_ANSWERED if done else RETURNED

def make_cards(issues, read, find_pr, ask_pr, give_back, asked_about, answered):
    """-> {issue: one line of what was done}. Pure: every read and write is injected. read(n) -> {labels, title, body, comments}, raises when it cannot be read;
    asked_about(n) -> True when the question channel holds an open question of n, answered() -> the keys of the questions he answered there; both raise when it cannot be read."""
    out = {}
    for n in issues:
        try:
            pr, line = find_pr(n), ""
            if pr:
                line = ask_pr(pr)
                if NOTHING not in line: out[n] = line; continue
            i = read(n)
            if "ready-for-human" in {l.get("name") if isinstance(l, dict) else l for l in i["labels"]}:
                why = owner_record(n, i, answered) or ("a recorded question" if asked_about(n) else "")
                out[n] = (line + "; " if line else "") + (f"stays with the owner: {why}, but no card" if why else give_back(n, i))
            else: out[n] = line or "no open PR: the owner wait is wrong, correct the label/reason"
        except Exception as e: out[n] = f"card step failed: {type(e).__name__}: {e}"
    return out

def _real():
    import runner as R, owner_q, card_now
    def read(n):
        rc, o = R.gh("issue", "view", str(n), "--json", "labels,title,body,author,comments")
        if rc: raise OSError(f"issue could not be read (gh exit {rc})")
        return json.loads(o)
    return dict(read=read, find_pr=R.find_pr, ask_pr=lambda pr: card_now.ask(pr)[1], give_back=give_back, asked_about=owner_q.has_question, answered=owner_q.owner_done)

def handle(text, make=None, now=None):
    """The board's WAITS-NO-CARD text -> the same text + ' Cards: #n: <done>; ...'. Any other text is returned unchanged; a failing step keeps the alarm.
    #5953: issues whose card is held for the daily round are taken out; '' = every one is, nothing to send."""
    if not str(text or "").startswith("WAITS-NO-CARD"): return text
    try:
        iss = [int(x) for x in re.findall(r"#(\d+)", text.split(":", 1)[1].split(". Action", 1)[0])]
        done = (make or (lambda i: make_cards(i, **_real())))(iss)
        import owner_q
        held = owner_q.held_issues(now); left = [n for n in iss if n not in held]
        if iss and not left: return ""
        if len(left) < len(iss):
            text = text.replace(f"{len(iss)} issue(s)", f"{len(left)} issue(s)", 1).replace(", ".join(f"#{n}" for n in iss), ", ".join(f"#{n}" for n in left), 1); iss = left
        return text + " Cards: " + "; ".join(f"#{n}: {done.get(n, '?')}" for n in iss)
    except Exception as e: return text + f" (card step failed: {type(e).__name__}: {e})"
