"""#5056: WAITS-NO-CARD makes the missing card itself. An issue the board shows as waiting for the owner with no open card (#3727) gets, per issue:
- its PR waits for the merge-OK -> the merge card now (card_now.ask: the sweep's rules, once per head);
- labelled ready-for-human -> one question card (owner_q.post: Hebrew, one recommendation; it follows the daily round hold like every card).
handle(text) is what the watchdog calls before it sends the alarm; the alarm text then says what was done per issue. Never raises.
Test: tools/runner/test_5056_stall.py"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

def question(n, title):
    return (f"QUESTION: #{n} ({title}) מסומנת כמחכה להחלטה שלך, אבל לא נשאלה עליה שאלה. "
            "המלצה: כן, להמשיך בה (הסוכנים יבצעו). אפשר גם: לא, לסגור אותה.")

def make_cards(issues, labels_of, title_of, find_pr, ask_pr, ask_q):
    """-> {issue: one line of what was done}. Pure: every read and write is injected."""
    out = {}
    for n in issues:
        try:
            if "ready-for-human" in (labels_of(n) or []):
                r = ask_q(n, question(n, title_of(n)))
                out[n] = "question card " + ("asked" if r else "held for the daily round" if type(r).__name__ == "Held" else "refused: " + str(r) if type(r).__name__ == "Refused" else "already asked" if r == "" else "queued (GitHub write failed, retried)")
                continue
            pr = find_pr(n)
            out[n] = ask_pr(pr) if pr else "no open PR: the owner wait is wrong, correct the label/reason"
        except Exception as e: out[n] = f"card step failed: {type(e).__name__}: {e}"
    return out

def _real():
    import runner as R, owner_q, card_now
    def issue(n):
        rc, o = R.gh("api", f"repos/{R.cur_repo()}/issues/{n}")
        try: return json.loads(o) if rc == 0 else {}
        except ValueError: return {}
    return dict(labels_of=lambda n: [l.get("name") for l in issue(n).get("labels") or []], title_of=lambda n: str(issue(n).get("title") or "")[:80],
                find_pr=R.find_pr, ask_pr=lambda pr: card_now.ask(pr)[1],
                ask_q=lambda n, q: owner_q.post(f"#{n}", q, why="המשימה מסומנת כמחכה להחלטה שלך ולא נשאלה שאלה", keep="judgment", card=owner_q.worker_card(f"#{n}")))

def handle(text, make=None):
    """The board's WAITS-NO-CARD text -> the same text + ' Cards: #n: <done>; ...'. Any other text is returned unchanged; a failing step keeps the alarm."""
    if not str(text or "").startswith("WAITS-NO-CARD"): return text
    try:
        iss = [int(x) for x in re.findall(r"#(\d+)", text.split(":", 1)[1].split(". Action", 1)[0])]
        done = (make or (lambda i: make_cards(i, **_real())))(iss)
        return text + " Cards: " + "; ".join(f"#{n}: {done.get(n, '?')}" for n in iss)
    except Exception as e: return text + f" (card step failed: {type(e).__name__}: {e})"
