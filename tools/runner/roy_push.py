#!/usr/bin/env python3
"""#2281 Every new open owner question (a KEEP card; #3114: never a merge-OK card, those stay in the owner console and chat) is pushed automatically to Roy as ONE top-level `FACTORY CONFIRM <id> ...` in #factory-to-dot,
with a decision brief (scope + revision, background, options incl. defer, trade-offs, recommendation, answer route). Slack-safe: no link, no dollar amount, no secret.
- Works on the older route (the public-to-dot channel post); when the private owner channel exists the #2087/#2197 code route is queued too (`route`).
- Once per card; again only when the PR head changes; two cards for the same PR head push once; a test card is never pushed.
- A card that is closed or answered posts nothing: it is marked closed and its code is revoked (`close`).
- Alarm (once per card) when a card has been open over ALARM_S and was not pushed.
The push is not an approval: the answer stays in owner_q / the private code route. Watchdog hook: `tick()`."""
import hashlib, json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import slack_bridge as B

ALARM_S, TEXT_MAX, PART_MAX = 10 * 60, 1400, 260
URL_RE = re.compile(r"<[^>]*>|https?://\S+|www\.\S+|\b[\w.-]+\.(?:com|io|dev|org|net)/\S*")
MONEY_RE = re.compile(r"[$€£]\s?\d[\d.,]*|\b\d[\d.,]*\s?(?:dollars?|usd|nis|shekels?)\b|\bdollars?\b", re.I)
PR_RE = re.compile(r"\bPR\s*#?(\d+)", re.I); HEAD_RE = re.compile(r"\bhead\s+([0-9a-f]{6,40})\b", re.I)
REC_RE = re.compile(r"Recommend(?:ed|ation)?:?\s*([^.\n]{1,200})", re.I)

def _safe(t, n=PART_MAX):
    t = URL_RE.sub("", t or ""); t = MONEY_RE.sub("[amount]", t)
    return " ".join(B.clean(t).split())[:n]

def ident(c):
    """-> (dedupe, rev, pr): one push per dedupe+rev. A PR card dedupes on its PR number and revises on its head; any other card dedupes on its key (rev constant)."""
    txt = f"{c.get('en') or ''} {c.get('text') or ''} {c.get('window') or ''}"
    pr, h = PR_RE.search(txt), HEAD_RE.search(txt)
    if pr and h: return f"pr{pr[1]}", h[1].lower()[:12], pr[1]
    return c["key"], "1", ""

DOT_RE = re.compile(r"Dot\s+recommend(?:s|ed|ation)?:?\s*([^.\n]{1,200})", re.I)
REF_RE = re.compile(r"\b(?:PR|issue)\s*#?\d+(?:\s+head\s+[0-9a-f]{6,40})?\s*[:?,-]?", re.I)

def plain(c):
    """-> (name, sentence): a plain-language lead with no PR or issue number (#2281 owner preference). The reference comes after, in SCOPE."""
    t = _safe(REF_RE.sub("this change", c.get("en") or c.get("text") or ""), 600)
    t = re.sub(r"^\s*merge OK for\s*", "Merge approval for ", t, flags=re.I)
    first, _, rest = t.partition(". ")
    return _safe(first, 80) or "Owner decision", _safe(rest or first, 220)

def is_merge_card(c):
    """#3114: a merge-OK card (kind merge_ok, or the merge-OK words the card text starts with; a PR number or head alone does not count, #3125) is answered only in the owner console and the owner chat, never pushed to the Dot."""
    txt = f"{c.get('en') or ''} {c.get('text') or ''}".lstrip()
    return c.get("kind") == "merge_ok" or txt.startswith("Merge OK") or txt.startswith("אישור מיזוג")

def brief(c, rev, pr, private):
    raw = c.get("en") or c.get("text") or ""
    name, sent = plain(c)
    rec, dot = REC_RE.search(raw), DOT_RE.search(raw)
    ref = f"PR {pr} head {rev}" if pr else f"question {c['key']}"
    parts = [f"{name}. {sent}",
             "WHAT: the exact action is in the card; the choices are approve as asked, defer, or no change (keep the current state)",
             "TRADE-OFFS: approving moves the work on now; deferring or no change keeps it blocked, nothing is lost; waiting only costs time and a stuck lane",
             f"FACTORY RECOMMENDATION: {_safe(rec[1], 160) if rec else 'none recorded, the owner decides'}",
             f"DOT RECOMMENDATION: {_safe(dot[1], 160) if dot else 'Dot adds its own when it reviews this'}",
             "ANSWER ROUTE: " + ("owner console card, and a one-time code in the private owner channel" if private else "owner console card"),
             f"SCOPE: {ref}, revision {rev}"]
    return " | ".join(parts)[:TEXT_MAX]

def push_tick(cards, st, now, post, alarm, close=None, route=None, private=False, names=()):
    """cards = open owner questions [{key, window, en, text, at}]. State st persists {sent, cards}. post(text)->bool, alarm(key, msg), close(key), route(card, rev, pid)."""
    sent, known = st.setdefault("sent", {}), st.setdefault("cards", {})
    opened = {c["key"] for c in cards}
    for c in cards:
        key = c["key"]
        if str(key).startswith("7e57") or str(c.get("window", "")).startswith("test-"): continue      # a test card never reaches Roy
        if is_merge_card(c): continue                                      # #3114: a merge card never reaches the Dot (no push, no code route, no alarm)
        k = known.setdefault(key, {"seen": now})
        dedupe, rev, pr = ident(c); k.update(dedupe=dedupe, rev=rev); k.pop("closed", None)
        if sent.get(dedupe) == rev:
            k["pushed"] = True; continue                                  # already pushed (same head), or a duplicate card for it
        text = brief(c, rev, pr, private)
        pid = f"oq-{key}-{hashlib.sha1(rev.encode()).hexdigest()[:6]}"
        ok = False
        if not B.scan(text, names): ok = bool(post(f"FACTORY CONFIRM {pid} {text}"))
        if ok:
            sent[dedupe] = rev; k["pushed"] = True; k["alarmed"] = False
            if k.get("routed") and k["routed"] != pid and close:               # head moved: the old head's code is closed before the new one is registered
                close(k.pop("routed"))
            k["pid"] = pid
            if private and route:
                try: route(c, rev, pid); k["routed"] = pid
                except Exception: pass
        elif now - k["seen"] > ALARM_S and not k.get("alarmed"):
            k["alarmed"] = True; alarm(key, f"owner question {key} has been open over {ALARM_S // 60} min and was not pushed to Roy ({'blocked by the safety scan' if B.scan(text, names) else 'post failed'}). Next step: check the Slack bridge, then push by hand.")
    for key, k in known.items():
        if key not in opened and not k.get("closed"):
            k["closed"] = True
            if close and k.get("routed"): close(k.pop("routed"))             # same key route() registered
    return st

# ---------- the real glue (watchdog) ----------
def _private():
    try: import slack_bridge as SB; c = SB.load_conf(); return bool(getattr(c, "owner_channel", ""))
    except Exception: return False

def load_state(path):
    """#2566: .runs/roy_push.json (what was pushed); {} when missing or torn."""
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(now=None):
    """Every watchdog tick: read the open owner cards and push the new ones. Never raises. -> number of cards seen, -1 when GitHub is unreadable
    (transient: the next tick reads again), or -2 when the tick itself failed (logged in roy_push.log)."""
    import runner as R, owner_q, slack_io
    now = now or time.time(); path = R.RUNS / "roy_push.json"
    st = load_state(path)
    try:
        cs = owner_q.question_comments()
        if cs is None: return -1
        cards = owner_q.open_questions(cs)
        import dot_request
        post = lambda t: __import__("dot_digest").slack_post(R.run, t)
        def alarm(k, m):
            import alerts; alerts.raise_alarm("owner-card-not-pushed", k, m)
        def close(pid): slack_io.queue_as({"op": "approval_close", "key": pid[:40]}, "inspector")
        def route(c, rev, pid):
            pr = ident(c)[2]
            if pr: slack_io.queue_as({"op": "approval_expect", "key": pid[:40], "cls": "A", "kind": "merge_ok", "ref": f"pr-{pr}-{rev}", "action": f"merge PR {pr} head {rev}"}, "inspector")
        push_tick(cards, st, now, post, alarm, close=close, route=route, private=_private(), names=dot_request._names())
        R.RUNS.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(st), encoding="utf-8")
        return len(cards)
    except Exception as e:
        R.log_to(R.RUNS / "roy_push.log", f"tick failed: {type(e).__name__}: {e}"); return -2

if __name__ == "__main__": print(tick())
