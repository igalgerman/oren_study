"""#5056: WAITS-NO-CARD makes the missing card itself. An issue the board shows as waiting for the owner with no open card (#3727) gets, per issue:
- it has an open PR -> the merge card now (card_now.ask: the sweep's rules, once per head);
- no merge card is due and it is labelled ready-for-human -> one question card: give it back to the agents to find out what is missing? It approves nothing:
  owner_q.post_not_gate records it as no gate before it is asked. It follows the daily round hold like every card.
handle(text) is what the watchdog calls before it sends the alarm (at most once per 15 min, alerts.due); the alarm text then says what was done per issue. Never raises.
Test: tools/runner/test_5056_stall.py"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

NOTHING = "nothing to ask now"      # card_now.outcome: no merge card is due for this head
CARD = {"title": "משימה #{n} מחכה לך בלי שאלה", "reco": "כן, להחזיר לבירור", "yes": "הסוכנים בודקים מה חסר, ושואלים שאלה מדויקת רק אם באמת צריך אותך",
        "no": "המשימה נשארת אצלך ולא זזה"}
WHY = "אף אחד לא רשם מה בדיוק מחכה לך, ולכן המשימה עומדת"

def question(n, title):
    return (f"QUESTION: משימה #{n} ({title}) מחכה לך, אבל לא נרשמה שאלה. להחזיר לסוכנים לבירור? "
            "המלצה: כן. זה לא מאשר שום שינוי או מיזוג. 1) כן, לבירור 2) לא, זה צעד שלי")

def card(n): return {**CARD, "title": CARD["title"].format(n=n)}

def asked(r):
    """owner_q.post's result in words."""
    import owner_q
    if isinstance(r, owner_q.Held): return "question card held for the daily round"
    if isinstance(r, owner_q.Refused): return "question card refused (see the owner-q log)"
    if r is None: return "question card not posted now (GitHub write failed), tried again"
    return "question card asked" if r else "question card was already asked: act on its answer, then remove ready-for-human"

def make_cards(issues, read, find_pr, ask_pr, ask_q):
    """-> {issue: one line of what was done}. Pure: every read and write is injected. read(n) -> {labels, title}, raises when it cannot be read."""
    out = {}
    for n in issues:
        try:
            pr, line = find_pr(n), ""
            if pr:
                line = ask_pr(pr)
                if NOTHING not in line: out[n] = line; continue
            i = read(n)
            if "ready-for-human" in i["labels"]: out[n] = (line + "; " if line else "") + asked(ask_q(n, question(n, i["title"])))
            else: out[n] = line or "no open PR: the owner wait is wrong, correct the label/reason"
        except Exception as e: out[n] = f"card step failed: {type(e).__name__}: {e}"
    return out

def _real():
    import runner as R, owner_q, card_now
    def read(n):
        rc, o = R.gh("api", f"repos/{R.cur_repo()}/issues/{n}")
        if rc: raise OSError(f"issue could not be read (gh exit {rc})")
        d = json.loads(o); return {"labels": [l.get("name") for l in d.get("labels") or []], "title": str(d.get("title") or "")[:80]}
    return dict(read=read, find_pr=R.find_pr, ask_pr=lambda pr: card_now.ask(pr)[1],
                ask_q=lambda n, q: owner_q.post_not_gate(f"#{n}", q, "WAITS-NO-CARD card (#5056): approves nothing", why=WHY, keep="judgment", card=card(n)))

def handle(text, make=None):
    """The board's WAITS-NO-CARD text -> the same text + ' Cards: #n: <done>; ...'. Any other text is returned unchanged; a failing step keeps the alarm."""
    if not str(text or "").startswith("WAITS-NO-CARD"): return text
    try:
        iss = [int(x) for x in re.findall(r"#(\d+)", text.split(":", 1)[1].split(". Action", 1)[0])]
        done = (make or (lambda i: make_cards(i, **_real())))(iss)
        return text + " Cards: " + "; ".join(f"#{n}: {done.get(n, '?')}" for n in iss)
    except Exception as e: return text + f" (card step failed: {type(e).__name__}: {e})"
