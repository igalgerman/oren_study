"""#3425 An open owner card (question or merge card) is pushed by a SCRIPT route, no idle Claude session needed:
after PUSH_AFTER_S unseen -> one console notice (owner_push.console_notice, the existing push endpoint; keys stay in ~/.oren/console.json, nothing printed);
#3619: a merge-OK card of the merge system that is no KEEP kind (quiet) gets neither; a held card never arrives (console_mirror.shown).
after ALARM_AFTER_S still open -> ONE alarm naming the card in plain words, with the action. Each once per card. Never raises.
"Unseen" = still open (the console has no seen state). Test cards (key 7e57..., window test-...) are skipped, like roy_push.
#5654: while the owner's self-managed rules are on, the phone rings when the card is made (the console, conPushNew), so only a card asked with --urgent gets the 10-minute notice too; the alarm to the agents stays.
Called from console_mirror.tick with the open cards of every console project."""
import time
import qwin as QW
import scrub as SC
import merge_ok as MOK
import owner_auto

PUSH_AFTER_S = 600          # 10 min
ALARM_AFTER_S = 1800        # 30 min

def card_name(q):
    """The card headline, scrubbed (#971: nothing reaches D1 notices or an alarm unscrubbed)."""
    text, _, _ = QW.headline(q)
    return SC.scrub((text or q.get("text") or "").strip())[:120]

QUIET_AREAS_HE = ("חוקי האישור והמיזוג עצמם", "הוראות, הרשאות או הגדרות", "סקריפט שהבעלים מריץ בעצמו")      # #3619: the merge system's own areas (owner_areas.HE): no money, key, login, privacy or delete

def quiet(q):
    """#3619: True for a merge-OK card whose stated reason ('אצלך כי: <area>.') is a merge-system area that is no KEEP kind: no phone push, no alarm (the card stays on the console list
    and in the weekly round). A KEEP kind, an unknown or missing reason, and every other card (questions) keep both: when unsure, ring."""
    text = q.get("text") or ""
    if not MOK.is_merge_ok(text) or " אצלך כי: " not in text: return False
    why = text.split(" אצלך כי: ", 1)[1].split("\n", 1)[0]
    return any(why.startswith(a) for a in QUIET_AREAS_HE)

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
    done, managed = [], owner_auto.self_managed()
    for q in qs:
        if QW.is_note(q) or str(q["key"]).startswith("7e57") or str(q.get("window", "")).startswith("test-") or quiet(q): continue
        c = cards.setdefault(q["key"], {"first": now})
        age, name = now - c["first"], card_name(q)
        if age >= PUSH_AFTER_S and not c.get("pushed") and (not managed or q.get("urgent")):      # #5654: self-managed = the second, 10-minute notice is for an --urgent card only
            try:
                if notify(f"כרטיס מחכה לך: {name}"): c["pushed"] = now; done.append(("push", q["key"]))
            except Exception: pass
        if age >= ALARM_AFTER_S and not c.get("alarmed"):
            try:
                alarm("owner-card-unseen", q["key"], f"Owner card still open after 30 min: \"{name}\". Action: the orchestrator checks the card is on the console list (no ring tool exists).")
                c["alarmed"] = now; done.append(("alarm", q["key"]))
            except Exception: pass
    return done
