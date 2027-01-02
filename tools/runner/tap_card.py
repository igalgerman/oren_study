"""#6506: an owner script as ONE card of the one-tap approval service (`tapctl`, installed on the server, built outside this repo) in place of a pasted command.
offer(): the inspector's flow (`owner_run.py --cmd <id> --card <file>`, #5286). tick(): the watchdog reads the card back (`owner_run_tick`). The service decides which scripts it takes:
its rule is not copied here, every refusal gives the one command as before. The card's link is private: never printed, stored or sent. A script is offered ONCE; what happened
to its card is kept next to the other owner-run state (tap_cards.json: script id -> card id, state, closed)."""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

TEXTS = ("title", "what", "risk", "undo", "review")
LIVE = ("testing", "open", "running")
ALARM = ("failed", "refused", "unknown")      # 'failed' also means the outcome is unsure; 'unknown' = the card is not listed any more
OFFER_S = 600      # an offer can take minutes: the service reads the script and runs its dry check itself

def inspector_now():
    """True only when the caller is the live inspector (the same check as his chat answers, without their refusal message)."""
    sys.path.insert(0, str(HERE)); import qwin
    return qwin.is_inspector(qwin._chain(), qwin.live_terminals(), qwin._inspector_dir())

def _run(exe, args, timeout):
    return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=0x08000000 if os.name == "nt" else 0)

def _list(exe):
    """-> the service's list, or None when it cannot be read (down, missing, unreadable)."""
    try:
        p = _run(exe, ["list"], 60); d = json.loads(p.stdout) if p.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError): return None
    return d if isinstance(d, dict) and isinstance(d.get("cards"), list) else None

def _file(home): return Path(home) / "tap_cards.json"

def read(home):
    try: d = json.loads(_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _record(home, sid, rec):
    d = read(home); d[sid] = rec; Path(home).mkdir(parents=True, exist_ok=True)
    tmp = _file(home).with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=1), encoding="utf-8"); os.replace(tmp, _file(home))

def offer(sid, card_file, home, tapctl=None):
    """-> (exit code, handled, line). handled True: do NOT hand out the command (a card is on the phone, may be, or the card file must be fixed). False: the one command, as today."""
    exe = tapctl or shutil.which("tapctl")
    listed = _list(exe) if exe else None
    if not listed or listed.get("off"): return 0, False, "The one-tap service is off or not here: the one command."
    old = read(home).get(sid)
    if old:
        if not old.get("closed"): return 0, True, f"The card for {sid} was already offered ({old.get('card') or 'no id'}): the watchdog reads it back. No command, no second card."
        return 0, False, f"The card for {sid} ended '{old.get('state')}': it is not offered again. The one command."
    try:
        d = json.loads(Path(card_file).read_text(encoding="utf-8")); card = dict({k: d[k] for k in TEXTS}, kind="factory", script=sid)
    except (OSError, ValueError, KeyError, TypeError) as e:
        return 1, True, f"The card file needs JSON with {', '.join(TEXTS)} (plain Hebrew): {type(e).__name__}. Nothing offered."
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "card.json"; f.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
        try: p = _run(exe, ["offer", str(f)], OFFER_S)
        except OSError: return 0, False, "tapctl did not start: the one command."
        except subprocess.TimeoutExpired: p = None
    if p is not None and p.returncode:
        why = next((l for l in p.stderr.splitlines() if l.startswith("NOT DONE:")), "the service did not answer")
        return 0, False, f"No card ({why}): the one command."
    m = p and re.search(r"^card (\S+) (\S+) ", p.stdout, re.M)
    _record(home, sid, {"card": m[1] if m else "", "state": m[2] if m else "unknown", "closed": False})
    if m: return 0, True, f"Card {m[1]} for script {sid} is on the owner's phone ({m[2]}). No command for him."
    return 0, True, f"The service gave no clear answer for script {sid}: a card may exist. No command; the watchdog reads it back."

def _close(sid):
    import owner_run as OR
    OR.close_todos([sid], OR.load_registry())

def tick(alarm, home, tapctl=None, close=_close):
    """Read back every card not yet ended: done closes the to-do item; failed / refused / unknown raises ONE alarm (orchestrator); no / old: nothing ran."""
    waiting = {s: r for s, r in read(home).items() if not r.get("closed")}
    exe = tapctl or shutil.which("tapctl")
    listed = _list(exe) if waiting and exe else None
    if not listed: return
    by = {c.get("id"): c for c in listed["cards"] if isinstance(c, dict)}
    import owner_run as OR
    for sid, rec in waiting.items():
        state = by[rec["card"]].get("state") if rec.get("card") in by else "unknown"
        if state in LIVE: continue
        _record(home, sid, dict(rec, state=state, closed=True))
        if state == "done": OR.mark_done(home, sid); close(sid)
        elif state in ALARM:
            alarm("OWNER-TAP-FAILED", sid, f"The one-tap card of owner script {sid} ended '{state}' (not done). It is not offered again by itself. Orchestrator: find why; "
                  f"the one command is the other way: python3 tools/owner_run.py --cmd {sid}")
