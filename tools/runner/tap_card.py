"""#6506: an owner script as ONE card of the one-tap approval service (`tapctl`, installed on the server, built outside this repo) in place of a pasted command.
offer(): the inspector's flow (`owner_run.py --cmd <id> --card <file>`, #5286). tick(): the watchdog reads the card back (`owner_run_tick`). The service decides which scripts it takes:
its rule is not copied here, every refusal gives the one command as before. The card's link is private: never printed, stored or sent. A script is offered ONCE; what happened
to its card is kept next to the other owner-run state (tap_cards.json: script id -> card id, title, offer time, state, closed). The record is written BEFORE the offer, so a card
from an offer with no clear answer (time-out, killed caller) is found in the list by kind, title and time."""
import contextlib, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
try: import fcntl
except ImportError: fcntl = None
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

TEXTS = ("title", "what", "risk", "undo", "review")
LIVE = ("testing", "open", "running")
QUIET = ("no", "old")      # declined or not answered on the phone: nothing ran
OFFER_S = 600      # an offer can take minutes: the service reads the script and runs its dry check itself
LATE_S = 300       # after OFFER_S, how much longer a card of an unclear offer may take to show in the list
CLOCK_S = 60       # the card's time may be this much before ours (whole seconds)
UNREAD_S = 3600    # the list unreadable this long with a card waiting -> ONE alarm

def inspector_now():
    """True only when the caller may speak for the inspector: the one check of his chat answers (qwin.chat_block), without their refusal message."""
    sys.path.insert(0, str(HERE)); import qwin
    return not qwin.chat_block()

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

@contextlib.contextmanager
def _records(home):
    """The records, read and written back under one lock: the inspector's process and the watchdog both change them."""
    Path(home).mkdir(parents=True, exist_ok=True)
    with open(Path(home) / "tap_cards.lock", "a+b") as fh:
        if fcntl: fcntl.flock(fh, fcntl.LOCK_EX)
        else:
            import msvcrt
            while True:
                try: fh.seek(0); msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1); break
                except OSError: time.sleep(0.05)
        d = read(home); before = json.dumps(d)
        yield d
        if json.dumps(d) != before:
            sys.path.insert(0, str(HERE)); import atomic_io
            atomic_io.write_text(_file(home), json.dumps(d, indent=1))

def _same(d, sid, rec):
    """The record of THIS offer, still open, or None."""
    cur = d.get(sid)
    return cur if cur and not cur.get("closed") and cur.get("at") == rec.get("at") else None

def unclosed(home, sid):
    """-> the line that stands instead of the command while a card of this script may be live, else ''."""
    r = read(home).get(sid)
    if not r or r.get("closed"): return ""
    return f"The card for {sid} was already offered ({r.get('card') or 'no id yet'}): the watchdog reads it back. No command, no second card."

def offer(sid, card_file, home, tapctl=None):
    """-> (exit code, handled, line). handled True: do NOT hand out the command (a card is on the phone, may be, or the card file must be fixed). False: the one command, as today."""
    if line := unclosed(home, sid): return 0, True, line      # first: a short service fault must not give the command while a card may be live
    old = read(home).get(sid)
    if old: return 0, False, f"The card for {sid} ended '{old.get('state')}': it is not offered again. The one command."
    exe = tapctl or shutil.which("tapctl")
    listed = _list(exe) if exe else None
    if not listed or listed.get("off"): return 0, False, "The one-tap service is off or not here: the one command."
    try:
        d = json.loads(Path(card_file).read_text(encoding="utf-8")); card = dict({k: d[k] for k in TEXTS}, kind="factory", script=sid)
    except (OSError, ValueError, KeyError, TypeError) as e:
        return 1, True, f"The card file needs JSON with {', '.join(TEXTS)} (plain Hebrew): {type(e).__name__}. Nothing offered."
    rec = {"card": "", "title": str(card["title"]).strip(), "at": time.time(), "state": "offering", "closed": False}
    with _records(home) as recs:
        if sid in recs: return 0, True, f"Script {sid} was offered just now by another run. No command, no second card."
        recs[sid] = dict(rec)
    def drop():      # a clear "no card": forget the offer, a later try may offer
        with _records(home) as recs:
            if _same(recs, sid, rec): del recs[sid]
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "card.json"; f.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
        try: p = _run(exe, ["offer", str(f)], OFFER_S)
        except OSError: drop(); return 0, False, "tapctl did not start: the one command."
        except subprocess.TimeoutExpired: p = None
    if p is not None and p.returncode:
        drop()
        why = next((l for l in p.stderr.splitlines() if l.startswith("NOT DONE:")), "the service did not answer")
        return 0, False, f"No card ({why}): the one command."
    m = p and re.search(r"^card (\S+) (\S+) ", p.stdout, re.M)
    with _records(home) as recs:
        if cur := _same(recs, sid, rec): cur.update(card=m[1] if m else "", state=m[2] if m else "unknown")
    if m: return 0, True, f"Card {m[1]} for script {sid} is on the owner's phone ({m[2]}). No command for him."
    return 0, True, f"The service gave no clear answer for script {sid}: a card may exist. No command; the watchdog reads it back."

def _close(sid):
    import owner_run as OR
    OR.close_todos([sid], OR.load_registry())

def _find(cards, rec, taken):
    """The card of an offer that gave no id: kind factory, the same title, not older than the offer, not another script's. The oldest such one."""
    hit = [c for c in cards if c.get("kind") == "factory" and str(c.get("title", "")).strip() == rec.get("title")
           and isinstance(c.get("at"), (int, float)) and c["at"] >= rec.get("at", 0) - CLOCK_S and c.get("id") not in taken]
    return min(hit, key=lambda c: c["at"]) if hit else None

def _unreadable(alarm, home, waiting, now, log):
    log(f"one-tap cards: `tapctl list` cannot be read; waiting: {', '.join(waiting)}")
    for sid, rec in waiting.items():
        with _records(home) as recs:
            cur = _same(recs, sid, rec)
            if not cur: continue
            since = cur.setdefault("unread", now)
            tell = now - since >= UNREAD_S and not cur.get("told")
            if tell: cur["told"] = True
        if tell:
            alarm("OWNER-TAP-FAILED", sid, f"The one-tap card of owner script {sid} cannot be read back for over {UNREAD_S // 60} min (`tapctl list` fails). The script may have run: "
                  f"check first. No command is given while the card is open. Orchestrator: find why the service does not answer.")

def tick(alarm, home, tapctl=None, close=_close, now=None, log=print):
    """Read back every card not yet ended: done closes the to-do item; no / old: nothing ran; any other end raises ONE alarm (orchestrator)."""
    now = now or time.time()
    records = read(home)
    waiting = {s: r for s, r in records.items() if not r.get("closed")}
    if not waiting: return
    exe = tapctl or shutil.which("tapctl")
    listed = _list(exe) if exe else None
    if not listed: return _unreadable(alarm, home, waiting, now, log)
    cards = [c for c in listed["cards"] if isinstance(c, dict)]
    by = {c.get("id"): c for c in cards}
    taken = {r.get("card") for r in records.values() if r.get("card")}
    import owner_run as OR
    for sid, rec in waiting.items():
        c = by.get(rec["card"]) if rec.get("card") else _find(cards, rec, taken)
        if c: state, cid = str(c.get("state")), c.get("id"); taken.add(cid)
        elif not rec.get("card") and now - rec.get("at", 0) < OFFER_S + LATE_S: continue      # the offer may still be on its way
        else: state, cid = "unknown", rec.get("card", "")
        with _records(home) as recs:
            cur = _same(recs, sid, rec)
            if not cur: continue
            cur.pop("unread", None); cur.pop("told", None)
            cur.update(card=cid, state=state, closed=state not in LIVE)
        if state in LIVE: continue
        if state == "done": OR.mark_done(home, sid); close(sid)
        elif state not in QUIET:
            ran = "Nothing ran." if state == "refused" else "The script may have run: check first."
            alarm("OWNER-TAP-FAILED", sid, f"The one-tap card of owner script {sid} ended '{state}'. {ran} It is not offered again by itself. Orchestrator: find why; "
                  f"only then the one command is the other way: python3 tools/owner_run.py --cmd {sid}")
