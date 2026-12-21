"""#896 The owner push, replacing Telegram (removed): ONE short line to the owner by the channels that already exist.
send(text, silent=False) -> 1 when delivered, else 0 (same shape as the old telegram.send: truthy = sent).
  1. the console notice (console_mirror.conf, POST /api/console/notice): the card in the Claude chat;
  2. no console (not set up / refused) and not silent -> the phone push line (qwin.py #390: one `hc send` to an idle inbox/orchestrator
     session that sends the PushNotification). A silent (info) line never falls back to the phone push: no console = dropped.
Nothing here records an answer or opens a gate (owner_q.py counts only its own answer records)."""
import runner as R

def console_notice(text):
    """POST one notice to the console; False when it is not set up or refuses."""
    import console_mirror as CM
    c = CM.conf()
    if not c: return False
    code, _ = CM.http("POST", c["url"].rstrip("/") + "/api/console/notice", c["push_key"],
                      {"repo": R.REPO, "project": R.CFG.get("console_project", "oren"), "text_he": text})
    return code == 200

def phone_push(text):
    """The phone push path (qwin.py, #390): one hc line to an idle inbox/orchestrator session that sends the PushNotification."""
    msg = R.one_line(f"PHONE PUSH (watchdog alarm, #1067): send ONE PushNotification with exactly this text: {R.one_line(text)} Then go on with your own work.")
    for n in ("inbox", "orchestrator"):
        if R.hc("send", n, msg, timeout=30)[0] == 0: return True
    return False

def send(text, silent=False, console=None, phone=None):
    """-> 1 when the console card or (not silent) the phone push took it, else 0. Never raises."""
    if console is None and phone is None and console_notice.__module__ == __name__ == phone_push.__module__: import testguard; testguard.owner_reach("owner_push.send")   # #4343: outside the try: a test that forgot its fake fails
    try:
        if (console or console_notice)(text): return 1
    except Exception: pass
    if silent: return 0
    try: return 1 if (phone or phone_push)(text) else 0
    except Exception: return 0
