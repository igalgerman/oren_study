#!/usr/bin/env python3
"""#4788 (owner 19 Dec) NO unsolicited push: with `dot_approve.CARDS_TO_DOT` off (the default since #4467) this module pushes nothing and reads nothing; it only closes a leftover push id once. The owner approves from the Dot by his own `APPROVE <PR|key|all> "words"` (dot_exec.approve, #4713), which needs no registration.
#2281 Every new open owner question (a KEEP card, and #3553: a merge-OK card too, which replaces #3114/#3125) is pushed automatically to Roy as ONE top-level `FACTORY CONFIRM <id> ...` in #factory-to-dot,
with a decision brief (scope + revision, background, options incl. defer, trade-offs, recommendation, answer route). Slack-safe: no link, no dollar amount, no secret.
- Works on the older route (the public-to-dot channel post); when the private dot channel exists the card is registered for the Dot yes too (`route`; #3767: no private owner channel, no code).
- Once per card; again only when the PR head changes; two cards for the same PR head push once; a test card is never pushed.
- A card that is closed or answered posts nothing: it is marked closed and its code is revoked (`close`).
- Alarm (once per card) when a card has been open over ALARM_S and was not pushed.
The push is not an approval: the answer stays in owner_q / the private code route. Watchdog hook: `tick()`.
#3553 With the private dot channel each pushed card is also REGISTERED (`route_op`: an `approval_expect` op, key = the push id) so the owner's plain yes, relayed by the Dot as `ROY APPROVE <push id> "<his words>"`,
can count (dot_approve.py: verified dot id, one use, 2 h limit, read-back, audit). A merge-OK card is registered as class A; a registration older than the 2 h limit while the card is still open on the same head is pushed and registered again with a fresh pid (the old pid is closed). A merge-OK card is registered with kind merge_ok, its PR head as ref and the action `merge PR <n> head <head>`; a head that moves closes the old push id.
Every other card (a KEEP question: money, keys, privacy, deletes) is never registered as class A (RED1 of the #3553 review): it is registered as class B (a hard stop) with its owner_q key as
`qkey`, so the Dot yes is noted and counts ONLY together with the owner's own console / chat-card yes on that card (owner answer 12 Dec, #3553 re-spec); his console no closes it.
A merge card is found by its machine marker (`mark` from owner_q.open_questions), never by its text: on GitHub a card carries only the console pointer (#877). The real text comes from the
private local store (owner_q state `texts`); a card whose text is not there (only the pointer) is not registered, and a card with numbered options stays console-only (a plain yes names no option)."""
import hashlib, json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import slack_bridge as B
import dot_approve as DA

ALARM_S, TEXT_MAX, PART_MAX = 10 * 60, 1400, 260
URL_RE = re.compile(r"<[^>]*>|https?://\S+|www\.\S+|\b[\w.-]+\.(?:com|io|dev|org|net)/\S*")
MONEY_RE = re.compile(r"[$€£]\s?\d[\d.,]*|\b\d[\d.,]*\s?(?:dollars?|usd|nis|shekels?)\b|\bdollars?\b", re.I)
PR_RE = re.compile(r"\bPR\s*#?(\d+)", re.I); HEAD_RE = re.compile(r"\bhead\s+([0-9a-f]{6,40})\b", re.I)
OPTION_RE = re.compile(r"(?:^|\s)[1-9]\)\s")      # #3553 a numbered option in the card ("1) small 2) big"): a plain yes names none
CONSOLE_POINTER = "בקונסולה (הטקסט לא נשמר כאן)"      # #877 the text a card carries on GitHub instead of the question (owner_q.body); test: test_owner_approvals_3553 section 11
REC_RE = re.compile(r"Recommend(?:ed|ation)?:?\s*([^.\n]{1,200})", re.I)

def _safe(t, n=PART_MAX):
    t = URL_RE.sub("", t or ""); t = MONEY_RE.sub("[amount]", t)
    return " ".join(B.clean(t).split())[:n]

def ident(c):
    """-> (dedupe, rev, pr): one push per dedupe+rev. A PR card dedupes on its PR number and revises on its head; any other card dedupes on its key (rev constant)."""
    txt = f"{c.get('en') or ''} {c.get('text') or ''} {c.get('window') or ''}"
    if _mark(c): return f"pr{c['mark'][0]}", str(c["mark"][1]).lower()[:12], str(c["mark"][0])      # #3553 the machine marker of the card says which PR and head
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

def _mark(c):
    m = c.get("mark"); return m if isinstance(m, (list, tuple)) and len(m) == 2 else None

def is_merge_card(c):
    """A merge-OK card: #3553 its machine marker (`mark`, merge_ok.MARK_RE, the only sure sign: on GitHub the text is the console pointer), else kind merge_ok or the merge-OK words the
    real card text starts with (a PR number or head alone does not count, #3125). #3553: it IS pushed to the Dot now (it was not, #3114)."""
    txt = f"{c.get('en') or ''} {c.get('text') or ''}".lstrip()
    return bool(_mark(c)) or c.get("kind") == "merge_ok" or txt.startswith("Merge OK") or txt.startswith("אישור מיזוג")

def real_text(c):
    """#3553 the card's real question text ('' when only the console pointer, or nothing, is known)."""
    t = f"{c.get('en') or ''} {c.get('text') or ''}".strip()
    return "" if not t or t.startswith(CONSOLE_POINTER) else t

def route_op(c, rev, pid):
    """#3553 -> the `approval_expect` op that registers this pushed card so the owner's plain yes through the Dot can count, or None (console only).
    Class A only for a card that is POSITIVELY class A: a merge-OK card with its exact PR head. An owner_q card carries no class or kind (a KEEP question is by definition a money / key /
    privacy / delete / owner-only decision), so every other card is registered as class B (a hard stop: the Dot yes counts only with his console / chat-card yes on the card `qkey`, no code),
    bound to this push id; a card with numbered options, or whose real text is unknown, stays console-only."""
    if not is_merge_card(c):
        t = real_text(c)
        if not t or OPTION_RE.search(t): return None
        return {"op": "approval_expect", "key": pid[:40], "cls": "B", "action": plain(c)[0].replace('"', "'")[:80], **({"qkey": c["key"]} if re.fullmatch(r"[0-9a-f]{12}", str(c.get("key") or "")) else {})}
    mark = _mark(c)
    if mark: pr, r = str(mark[0]), str(mark[1]).lower()
    else: _, r, pr = ident(c)
    if not pr or not re.fullmatch(r"[0-9a-f]{6,40}", r): return None      # no exact PR head in the card: nothing to bind a yes to
    return {"op": "approval_expect", "key": pid[:40], "cls": "A", "kind": "merge_ok", "ref": r, "action": f"merge PR {pr} head {r}"}

def _route_line(c, rev, pid, private):
    """#3553 what the Dot tells the owner: class A counts on his Dot yes; class B (a hard stop) counts ONLY with his yes on the console card, the Dot yes alone is noted, not counted."""
    op = route_op(c, rev, pid) if private and pid else None
    if not op: return "owner console card"
    if op["cls"] == "B":
        return (f"hard stop: the owner's yes in the Dot counts ONLY together with his yes on the console card (page or Claude chat card); the Dot relays exactly: ROY APPROVE {pid} \"<his words>\" "
                "(one use, 2 h); the Dot yes alone is noted, not counted, and he is told so")
    return f"owner says yes in the Dot chat, the Dot relays exactly: ROY APPROVE {pid} \"<his words>\" (one use, 2 h, read back to him); or the owner console card"

def brief(c, rev, pr, private, pid=""):
    raw = c.get("en") or c.get("text") or ""
    name, sent = plain(c)
    rec, dot = REC_RE.search(raw), DOT_RE.search(raw)
    ref = f"PR {pr} head {rev}" if pr else f"question {c['key']}"
    parts = [f"{name}. {sent}",
             "WHAT: the exact action is in the card; the choices are approve as asked, defer, or no change (keep the current state)",
             "TRADE-OFFS: approving moves the work on now; deferring or no change keeps it blocked, nothing is lost; waiting only costs time and a stuck lane",
             f"FACTORY RECOMMENDATION: {_safe(rec[1], 160) if rec else 'none recorded, the owner decides'}",
             f"DOT RECOMMENDATION: {_safe(dot[1], 160) if dot else 'Dot adds its own when it reviews this'}",
             "ANSWER ROUTE: " + _route_line(c, rev, pid, private),
             f"SCOPE: {ref}, revision {rev}"]
    return " | ".join(parts)[:TEXT_MAX]

def push_tick(cards, st, now, post, alarm, close=None, route=None, private=False, names=()):
    """cards = open owner questions [{key, window, en, text, at}]. State st persists {sent, cards}. post(text)->bool, alarm(key, msg), close(key), route(card, rev, pid)."""
    sent, known = st.setdefault("sent", {}), st.setdefault("cards", {})
    opened = {c["key"] for c in cards}
    if not DA.CARDS_TO_DOT:      # #4467 no card goes to the Dot (no new push, no retry of a failed one, no fresh registration): only close what was pushed before, once
        for k in known.values():
            if k.get("pid") and close: close(k.pop("pid"))
        return st
    for c in cards:
        key = c["key"]
        if str(key).startswith("7e57") or str(c.get("window", "")).startswith("test-"): continue      # a test card never reaches Roy
        k = known.setdefault(key, {"seen": now})
        dedupe, rev, pr = ident(c); k.update(dedupe=dedupe, rev=rev); k.pop("closed", None)
        stale = bool(private and route and k.get("routed") and route_op(c, rev, "x") and now - k.get("routed_at", now) > DA.APPROVE_S)      # #3553 the registration expired and the card is still open on the same head: ask again with a fresh pid
        if stale: k["gen"] = k.get("gen", 0) + 1
        elif sent.get(dedupe) == rev:
            k["pushed"] = True; continue                                  # already pushed (same head), or a duplicate card for it
        pid = f"oq-{key}-{hashlib.sha1((rev + (f".{k['gen']}" if k.get("gen") else "")).encode()).hexdigest()[:6]}"
        text = brief(c, rev, pr, private, pid)
        ok = False
        if not B.scan(text, names): ok = bool(post(f"FACTORY CONFIRM {pid} {text}"))
        if ok:
            sent[dedupe] = rev; k["pushed"] = True; k["alarmed"] = False
            if k.get("pid") and k["pid"] != pid and close: close(k["pid"])      # #3518 head moved or registration expired: the old push id (and its ack) is closed, whether or not it was registered
            k["pid"] = pid
            if private and route:
                try: route(c, rev, pid); k["routed"] = pid; k["routed_at"] = now
                except Exception: pass
        elif now - k["seen"] > ALARM_S and not k.get("alarmed"):
            k["alarmed"] = True; alarm(key, f"owner question {key} has been open over {ALARM_S // 60} min and was not pushed to Roy ({'blocked by the safety scan' if B.scan(text, names) else 'post failed'}). Next step: check the Slack bridge, then push by hand.")
    for key, k in known.items():
        if key not in opened and not k.get("closed"):
            k["closed"] = True
            if close and k.get("pid"): close(k.pop("pid"))                  # #3518 every pushed card is closed (its ack and its code), registered or not
    for k in known.values():      # #3518 a card already closed before this fix: clear its still-open ack once
        if k.get("closed") and k.get("pid") and close: close(k.pop("pid"))
    return st

# ---------- the real glue (watchdog) ----------
def _private():
    try: import slack_bridge as SB; c = SB.load_conf(); return bool(getattr(c, "dot_channel", ""))      # #3767 the owner is reached through the dot channel (the Dot route), not a private owner channel
    except Exception: return False

def load_state(path):
    """#2566: .runs/roy_push.json (what was pushed); {} when missing or torn."""
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def slack_post(run, text):
    """The owner-approval card to the Dot channel (not a report, #5270). Exit 3 = NOT VERIFIED: it may still arrive, so it counts as posted."""
    return run([sys.executable, str(Path(__file__).resolve().parent / "slack_io.py"), "post", "--topic", "dot", "--as", "inspector", "--text", text], timeout=30)[0] in (0, 3)

def tick(now=None):
    """Every watchdog tick: read the open owner cards and push the new ones. Never raises. -> number of cards seen, -1 when GitHub is unreadable
    (transient: the next tick reads again), or -2 when the tick itself failed (logged in roy_push.log)."""
    import runner as R, owner_q, slack_io
    now = now or time.time(); path = R.RUNS / "roy_push.json"
    st = load_state(path)
    try:
        if not DA.CARDS_TO_DOT:      # #4788 no card is pushed unasked: no GitHub read either; only a leftover push id is closed (the owner's own APPROVE in the Dot goes through dot_exec.approve, no registration)
            cs = []; tx = {}
        else:
            cs = owner_q.question_comments()
            if cs is None: return -1
            tx = owner_q._state().get("texts", {})      # #3553 the real text is only in the private local store (#877); GitHub holds the console pointer
        cards = [] if not DA.CARDS_TO_DOT else [{**q, **({"text": tx[q["key"]].get("text") or q["text"], "en": tx[q["key"]].get("en") or ""} if isinstance(tx.get(q["key"]), dict) else {})} for q in owner_q.open_questions(cs)]
        import dot_request
        post = lambda t: slack_post(R.run, t)
        def alarm(k, m):
            import alerts; alerts.raise_alarm("owner-card-not-pushed", k, m)
        def close(pid): slack_io.queue_as({"op": "approval_close", "key": pid[:40]}, "inspector")
        def route(c, rev, pid):      # #3553 register the pushed card so the owner's yes through the Dot can count
            op = route_op(c, rev, pid)
            if op: slack_io.queue_as(op, "inspector")
        push_tick(cards, st, now, post, alarm, close=close, route=route, private=_private(), names=dot_request._names())
        R.RUNS.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(st), encoding="utf-8")
        return len(cards)
    except Exception as e:
        R.log_to(R.RUNS / "roy_push.log", f"tick failed: {type(e).__name__}: {e}"); return -2

if __name__ == "__main__": print(tick())
