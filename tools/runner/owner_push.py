"""#896 The owner push, replacing Telegram (removed): ONE short line to the owner by the channels that already exist.
send(text, silent=False) -> 1 when delivered, else 0 (same shape as the old telegram.send: truthy = sent).
  1. the console notice (console_mirror.conf, POST /api/console/notice): the card in the Claude chat;
  2. no console (not set up / refused) and not silent -> the phone push line (qwin.py #390: one `hc send` to an idle inbox/orchestrator
     session that sends the PushNotification). A silent (info) line never falls back to the phone push: no console = dropped.
Nothing here records an answer or opens a gate (owner_q.py counts only its own answer records)."""
import hashlib, json, re, time
import atomic_io as AW
import runner as R

def console_notice(text, ring=False):
    """POST one notice to the console; False when it is not set up or refuses. ring=True: the owner's phone rings too (a plain notice is only listed there)."""
    import console_mirror as CM
    c = CM.conf()
    if not c: return False
    code, _ = CM.http("POST", c["url"].rstrip("/") + "/api/console/notice", c["push_key"],
                      {"repo": R.REPO, "project": R.CFG.get("console_project"), "text_he": text, **({"ring": True} if ring else {})})
    return code == 200

NO_TOOL = "push_no_tool.json"   # #1419: sessions that said they have no PushNotification tool: never chosen again for a push
STATE = "push_state.json"       # #5661: {"<alert id> <session>": {"state": pending|sent|skipped, "at": ts}}: what each session was asked and what it reported
HOLD_S = {"pending": 3600, "sent": 3600, "skipped": 86400}      # after this the entry is dropped and the alert may be handed over again
# the parts of a line that change between two tries of one alert: date, clock time, "x3", amounts with a unit
_VOLATILE = re.compile(r"\d{4}-\d\d-\d\d|\d?\d:\d\d|\bx\d+\b|\$\d+(?:\.\d+)?|\d+(?:\.\d+)?(?=\s?(?:min\b|h\b|%|\$|GB\b))")

def _read(name, empty):
    try: return type(empty)(json.loads((R.RUNS / name).read_text()))
    except Exception: return empty

def _write(name, data):
    """Atomic via the shared helper (#3379): a reader never sees half a file, a failed rename leaves no temp file."""
    AW.write_text(R.RUNS / name, json.dumps(data))

def no_tool_sessions(): return _read(NO_TOOL, set())

def mark_no_tool(name):
    """A session reports it has no PushNotification tool (`python3 tools/runner/owner_push.py --no-tool <name>`)."""
    _write(NO_TOOL, sorted(no_tool_sessions() | {name}))

def alert_id(text): return hashlib.sha256(_VOLATILE.sub("0", R.one_line(text)).encode()).hexdigest()[:10]

def _state(now):
    return {k: v for k, v in _read(STATE, {}).items() if isinstance(v, dict) and v.get("state") in HOLD_S and now - v.get("at", 0) < HOLD_S[v["state"]]}

def mark(name, aid, state, now=None):
    """What a session was asked or reports for one alert (`--sent` / `--skipped <name> <id>`); state None forgets it."""
    now = time.time() if now is None else now; d = _state(now)
    if state: d[f"{aid} {name}"] = {"state": state, "at": now}
    else: d.pop(f"{aid} {name}", None)
    _write(STATE, d)

def _default_alarm(text):
    import alerts
    alerts.raise_alarm("PHONE-PUSH", "no session", text)

def phone_push(text, hc=None, alarm=None, log=None, now=None):
    """The phone push path (qwin.py, #390): one hc line to an idle inbox/orchestrator session that sends the PushNotification.
    #5661: True only when a session REPORTED this alert as sent; a hand-off is not a delivery, so it gives False and send() returns 0:
    the callers use their other channels (the question page, the console card) or try again. While a session has not answered, or after
    it reported the push skipped (terminal active), the same alert is not handed to it again (HOLD_S). A session that reported the tool
    missing is never chosen (#1419); none left: one log line + an alarm, False."""
    hc = hc or R.hc; log = log or R.log_line; now = time.time() if now is None else now
    skip, state, aid = no_tool_sessions(), _state(now), alert_id(text)
    left = [n for n in ("inbox", "orchestrator") if n not in skip]
    got = {n: state.get(f"{aid} {n}", {}).get("state") for n in left}
    if "sent" in got.values(): return True
    if "pending" in got.values(): return False
    for n in left:
        if got[n] == "skipped": continue
        cmd = "python3 tools/runner/owner_push.py"
        msg = R.one_line(f"PHONE PUSH (watchdog alarm, #1067): send ONE PushNotification with exactly this text: {R.one_line(text)} "
                         f"Then report what the tool said. Sent: run `{cmd} --sent {n} {aid}`. "
                         f"Not sent because the terminal is active (skipped): run `{cmd} --skipped {n} {aid}`. "
                         f"If you have NO PushNotification tool, do NOT answer yes: run `{cmd} --no-tool {n}` and say PUSH-RESULT failed. Then go on with your own work.")
        mark(n, aid, "pending", now)      # before the send: a fast report must not be overwritten
        if hc("send", n, msg, timeout=30)[0] != 0: mark(n, aid, None, now); continue
        try: log(f"phone push handed to {n}: not counted as pushed until it reports it sent (#5661)")
        except Exception: pass
        return False
    if "skipped" in got.values(): return False      # every session that has the tool skipped it or cannot be reached: the card stays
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
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == "--no-tool": mark_no_tool(a[1]); print("marked no tool:", a[1])
    elif len(a) == 3 and a[0] in ("--sent", "--skipped"): mark(a[1], a[2], a[0][2:]); print("marked", a[0][2:] + ":", a[1], a[2])
    else: print("usage: owner_push.py --no-tool <session> | --sent|--skipped <session> <alert id>"); sys.exit(2)
