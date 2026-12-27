"""#896 The owner push, replacing Telegram (removed): ONE short line to the owner by the channels that already exist.
send(text, silent=False) -> 1 when delivered, else 0 (same shape as the old telegram.send: truthy = sent).
  1. the console notice (console_mirror.conf, POST /api/console/notice): the card in the Claude chat;
  2. no console (not set up / refused) and not silent -> the phone push line (qwin.py #390: one `hc send` to an idle inbox/orchestrator
     session that sends the PushNotification). A silent (info) line never falls back to the phone push: no console = dropped.
Nothing here records an answer or opens a gate (owner_q.py counts only its own answer records)."""
import runner as R

def console_notice(text, ring=False):
    """POST one notice to the console; False when it is not set up or refuses. ring=True: the owner's phone rings too (a plain notice is only listed there)."""
    import console_mirror as CM
    c = CM.conf()
    if not c: return False
    code, _ = CM.http("POST", c["url"].rstrip("/") + "/api/console/notice", c["push_key"],
                      {"repo": R.REPO, "project": R.CFG.get("console_project", "oren"), "text_he": text, **({"ring": True} if ring else {})})
    return code == 200

NO_TOOL = "push_no_tool.json"   # #1419: sessions that said they have no PushNotification tool: never chosen again for a push
HAS_TOOL = "push_has_tool.json" # #1419: sessions that confirmed a sent PushNotification: only a hand-off to one of these counts as pushed

def _read(name):
    import json
    try: return set(json.loads((R.RUNS / name).read_text()))
    except Exception: return set()

def _write(name, names):
    """Atomic via the shared helper (#3379): a reader never sees half a file, a failed rename leaves no temp file."""
    import json, atomic_io as AW
    AW.write_text(R.RUNS / name, json.dumps(sorted(names)))

def no_tool_sessions(): return _read(NO_TOOL)
def has_tool_sessions(): return _read(HAS_TOOL)

def mark_no_tool(name):
    """A session reports it has no PushNotification tool (`python3 tools/runner/owner_push.py --no-tool <name>`)."""
    _write(NO_TOOL, no_tool_sessions() | {name}); _write(HAS_TOOL, has_tool_sessions() - {name})

def mark_has_tool(name):
    """A session confirms it sent the PushNotification (`python3 tools/runner/owner_push.py --has-tool <name>`)."""
    _write(HAS_TOOL, has_tool_sessions() | {name}); _write(NO_TOOL, no_tool_sessions() - {name})

def _default_alarm(text):
    import alerts
    alerts.raise_alarm("PHONE-PUSH", "no session", text)

def phone_push(text, hc=None, alarm=None, log=None):
    """The phone push path (qwin.py, #390): one hc line to an idle inbox/orchestrator session that sends the PushNotification.
    #1419: True only when the receiving session is KNOWN to have the tool (push_has_tool.json); an unmarked receiver gets the
    line (it marks itself) but the result is False, so send() returns 0 and the callers use their other channels (the question
    page, the console card). A session that reported the tool missing is skipped; none left: one log line + an alarm, False."""
    hc = hc or R.hc; log = log or R.log_line
    skip, known = no_tool_sessions(), has_tool_sessions()
    for n in ("inbox", "orchestrator"):
        if n in skip: continue
        msg = R.one_line(f"PHONE PUSH (watchdog alarm, #1067): send ONE PushNotification with exactly this text: {R.one_line(text)} "
                         f"If you sent it, run `python3 tools/runner/owner_push.py --has-tool {n}`. "
                         f"If you have NO PushNotification tool, do NOT answer yes: run `python3 tools/runner/owner_push.py --no-tool {n}` and say PUSH-RESULT failed. Then go on with your own work.")
        if hc("send", n, msg, timeout=30)[0] != 0: continue
        if n in known: return True
        try: log(f"phone push handed to {n}, not known to have PushNotification (#1419): counted as not pushed")
        except Exception: pass
        return False
    why = "no session with a PushNotification tool is left (no tool: " + (", ".join(sorted(skip)) or "none") + "); the owner line was not pushed to the phone"
    try: log("phone push failed (#1419): " + why)
    except Exception: pass
    try: (alarm or _default_alarm)("Phone push failed: " + why)
    except Exception: pass
    return False

def ring(text):
    """One line that needs the owner now: the console notice AND his phone."""
    return send(text, console=lambda t: console_notice(t, ring=True))

def send(text, silent=False, console=None, phone=None):
    """-> 1 when the console card or (not silent) the phone push took it, else 0. Never raises."""
    if console is None and phone is None and console_notice.__module__ == __name__ == phone_push.__module__: import testguard; testguard.owner_reach("owner_push.send")   # #4343: outside the try: a test that forgot its fake fails
    try:
        if (console or console_notice)(text): return 1
    except Exception: pass
    if silent: return 0
    try: return 1 if (phone or phone_push)(text) else 0
    except Exception: return 0

if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--no-tool": mark_no_tool(sys.argv[2]); print("marked no tool:", sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "--has-tool": mark_has_tool(sys.argv[2]); print("marked has tool:", sys.argv[2])
    else: print("usage: owner_push.py --no-tool|--has-tool <session>"); sys.exit(2)
