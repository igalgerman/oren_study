"""#3425 An open owner card (question or merge card) is pushed by a SCRIPT route, no idle Claude session needed:
after PUSH_AFTER_S unseen -> one console notice (owner_push.console_notice, the existing push endpoint; keys stay in ~/.oren/console.json, nothing printed);
after ALARM_AFTER_S still open -> ONE alarm naming the card in plain words, with the action. Each once per card. Never raises.
"Unseen" = still open (the console has no seen state). Test cards (key 7e57..., window test-...) are skipped, like roy_push.
Called from console_mirror.tick with the open cards of every console project."""
import time
import qwin as QW
import scrub as SC

PUSH_AFTER_S = 600          # 10 min
ALARM_AFTER_S = 1800        # 30 min

def card_name(q):
    """The card headline, scrubbed (#971: nothing reaches D1 notices or an alarm unscrubbed)."""
    text, _, _ = QW.headline(q)
    return SC.scrub((text or q.get("text") or "").strip())[:120]

def head_declined(q):
    """#3935: True for a merge card whose head the owner answered 'not now' (or 'no'): no push and no 'still open' alarm until the head changes (a new head is another card). Never raises."""
    try:
        import merge_ok as MO
        mk = MO.mark_of(q.get("text")) or (tuple(q["mark"]) if q.get("mark") else None)
        return bool(mk and f"{mk[0]}:{mk[1]}" in MO.noted_refusals())
    except Exception: return False

def tick(qs, st, now=None, notify=None, alarm=None):
    """qs = open cards (notes are not cards); st = the persistent dict. -> list of ('push'|'alarm', key) done this pass."""
    now = time.time() if now is None else now
    notify = notify or (lambda t: __import__("owner_push").console_notice(t))
    if alarm is None:
        import alerts
        alarm = lambda rule, subject, text: alerts.raise_alarm(rule, subject, text)
    cards = st.setdefault("cards", {})
    live = {q["key"] for q in qs}
    for k in [k for k in cards if k not in live]: cards.pop(k)
    done = []
    for q in qs:
        if QW.is_note(q) or str(q["key"]).startswith("7e57") or str(q.get("window", "")).startswith("test-") or head_declined(q): continue
        c = cards.setdefault(q["key"], {"first": now})
        age, name = now - c["first"], card_name(q)
        if age >= PUSH_AFTER_S and not c.get("pushed"):
            try:
                if notify(f"כרטיס מחכה לך: {name}"): c["pushed"] = now; done.append(("push", q["key"]))
            except Exception: pass
        if age >= ALARM_AFTER_S and not c.get("alarmed"):
            try:
                alarm("owner-card-unseen", q["key"], f"Owner card still open after 30 min: \"{name}\". Action: check it was seen; tell the inspector to ring the owner.")
                c["alarmed"] = now; done.append(("alarm", q["key"]))
            except Exception: pass
    return done
