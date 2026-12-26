"""#5056: WAITS-NO-CARD acts by itself. An issue the board shows as waiting for the owner with no open card (#3727) gets, per issue:
- it has an open PR -> the merge card now (card_now.ask: the sweep's rules, once per head);
- #5721: no merge card is due and it is labelled ready-for-human: with no recorded question or owner step it goes back to the agents (blocked + needs-orchestrator,
  one comment), with NO card: the owner is never asked whether to ask. A recorded one (owner_record) stays with the owner; nothing owner-only moves.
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
OWNER_LABELS = NL.NO_LANE | {"owner-action", "owner-merge", "keep-owner", "owner-worker", "owner-now", "needs-info"}
OWNER_STEP_RE = re.compile(r"(?m)^\s*OWNER-ACTION:\s*\S")
ASKED_RE = re.compile(r"(?m)^\s*QUESTION:|\A(?:Reviewer PURPLE question|Parked: window|Parked \(cloud\))|<!-- owner-answer")
NOTE = ("Runner: this task was marked as waiting for the owner, but no question and no owner step is recorded. It goes back to the agents (no card, nothing is approved). "
        "Whoever takes it: find what is missing; if only the owner can do a part, record it as an `OWNER-ACTION:` line or ask one precise question.")

def owner_record(issue):
    """Pure: why the task stays with the owner, or '' (no label of an owner-only kind, no owner step and no question in a trusted text)."""
    held = sorted(OWNER_LABELS & {l.get("name") if isinstance(l, dict) else l for l in issue.get("labels") or []})
    if held: return f"label {held[0]}"
    comments = [str(c.get("body") or "") for c in trust.only(issue.get("comments") or [])]
    texts = ([str(issue.get("body") or "")] if trust.ok(issue) else []) + comments
    if any(OWNER_STEP_RE.search(t) for t in texts): return "a recorded owner step"
    if any(ASKED_RE.search(t) for t in comments): return "a recorded question"
    return ""

def give_back(n, issue):
    """The task returns to the orchestrator. -> one line of what was done."""
    import runner as R
    have = {l.get("name") if isinstance(l, dict) else l for l in issue.get("labels") or []}
    if not R.set_labels(n, add=R.stuck_labels(), remove=[x for x in ("question", "ready-for-human") if x in have]): return "label write failed, tried again"
    R.gh("issue", "comment", str(n), "--body", NOTE)
    return RETURNED

def make_cards(issues, read, find_pr, ask_pr, give_back, asked_about):
    """-> {issue: one line of what was done}. Pure: every read and write is injected. read(n) -> {labels, title, body, comments}, raises when it cannot be read;
    asked_about(n) -> True when the question channel holds a question of n, raises when it cannot be read."""
    out = {}
    for n in issues:
        try:
            pr, line = find_pr(n), ""
            if pr:
                line = ask_pr(pr)
                if NOTHING not in line: out[n] = line; continue
            i = read(n)
            if "ready-for-human" in {l.get("name") if isinstance(l, dict) else l for l in i["labels"]}:
                why = owner_record(i) or ("a recorded question" if asked_about(n) else "")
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
    return dict(read=read, find_pr=R.find_pr, ask_pr=lambda pr: card_now.ask(pr)[1], give_back=give_back, asked_about=owner_q.has_question)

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
