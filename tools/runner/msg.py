#!/usr/bin/env python3
"""#3344 One send command between roles: `python3 tools/runner/msg.py send <to> <KIND> <text> [--re <id>] [--from <role>]`.
KIND = ASK, ANSWER, TASK, RESULT, ALARM. The text goes through runner.hc and starts with the header `[from>to KIND id YYYY-MM-DD HH:MM IL]` (a reply: `[from>to KIND id re=<id> YYYY-MM-DD HH:MM IL]`; the Israel time, #4825),
so the receiver tells an agent's text from the owner's typing (the owner-ask recorder of #3310 skips a head that starts with `[`).
- Journal (journal_events, source `messages`, event `msg_sent`): from, to, kind, id, re, rc. Never the text.
- An ASK or TASK that was delivered stays open in .runs/msg_open.json until an ANSWER or RESULT carrying `--re <id>` is sent. Still open after
  ALARM_S (30 min) -> tick() raises ONE alarm to the sender for all its overdue ids (#5286; each id once; the watchdog step `msg_tick`; a failed alarm send is retried at the next tick; an id is dropped a day after its alarm, or after a day of failed alarms). This replaces the first-line check of role_answer.py (#3205).
- #5283: the CLI queues the send (jobq.py) and prints `queued <id> <header>` while the watchdog drains the queue; `--wait` sends at once. Only a send to a fixed control role (recover.CONTROL) is queued.
- Under OREN_TEST nothing is sent (#2802) unless a fake `hc` is passed. Unknown kind or flag, or no sender (`--from` or OREN_ROLE, set at role start by recover.control_argv): exit 2. Never edit an id by hand.
- #4679: a reply (ANSWER/RESULT) without `--re` closes the ONE open ask/task of that pair (receiver -> sender); with two or more open it closes none and prints their ids. tick() raises no alarm for an ask the journal shows as answered by the receiver after it; the alarm text says to run `--re <id>`.
- #5203: an ANSWER/RESULT to "watchdog" is not sent (it has no window): it closes the ask and is journaled.
- #4549: an ASK/TASK whose text starts with NEEDS OWNER or NEEDS YOU waits on the owner: no alarm (one `msg_waits_owner` journal line instead; the open ones are listed in the owner round via owner_cards.py list, kept 7 days); an ask with a done_at is never alarmed.
- #5322: a receiver that lives on another machine (link.where: the `sessions` lists of [machines] in the settings): the message is stored for that machine and shows as waiting
  (`jobq.py list`) until it has stored it (link.py). Its ask is open on both machines: here with `machine`, there with `origin`; only the sender's machine alarms.
State: .runs/msg_open.json = {"open": {id: {"from", "to", "kind", "at", "alarmed", "waits_owner"?, "done_at"?, "machine"?, "origin"?}}}. Only ids, role and machine names, times and that flag, never text."""
import atomic_io as AW
import json, os, sys, time, secrets
import re as re_mod
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); import utf8run      # #1111: the one UTF-8 subprocess helper

KINDS = ("ASK", "ANSWER", "TASK", "RESULT", "ALARM")
OPENS, CLOSES = ("ASK", "TASK"), ("ANSWER", "RESULT")
NAME_RE = re_mod.compile(r"\w[\w.:#/-]{0,63}")      # #5925 a role name or message id in the header: nothing that can close it early
ALARM_S = 30 * 60
OWNER_WAIT = ("NEEDS OWNER", "NEEDS YOU")      # #4549: an ASK that starts so waits on the owner, not on the receiver
DROP_S = 24 * 3600
DROP_OWNER_S = 7 * 24 * 3600      # #4549: an ask that waits on the owner stays on the owner round list this long (a day was too short for a weekend)
STATE = "msg_open.json"
HERE = Path(__file__).resolve().parent

def shared_runs(here):
    """#4026: the run folder of the MAIN checkout. A worker in a git worktree runs its own copy of this file; its .runs would be a second, empty one,
    so a reply never closed the ask. The git common dir sits in the main checkout; no git or any error -> next to the script."""
    try:
        def g(*a): return utf8run.run(["git", *a], cwd=here, capture_output=True, timeout=10, check=True).stdout.strip()
        top = Path(g("rev-parse", "--show-toplevel")).resolve(); common = Path(g("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
        return common.parent / Path(here).resolve().relative_to(top) / ".runs"
    except Exception: return Path(here) / ".runs"

def _runs(runs=None): return Path(runs or os.environ.get("RUNNER_RUNS") or shared_runs(HERE))
# #4909 (4788 A): another role does not open an ASK/TASK/ALARM with the inspector unless it waits on the owner (or is P0); status/FYI is a journal note, a task goes to its owning role.
NOT_TO_INSPECTOR = ("orchestrator", "executor", "inbox")
INSPECTOR_OK = OWNER_WAIT + ("P0",)
def inspector_refused(frm, to, kind, text):
    """-> hint text when this send should go to the owning role / the journal instead of the inspector, else ''."""
    if to != "inspector" or frm not in NOT_TO_INSPECTOR or str(kind).upper() not in ("ASK", "TASK", "ALARM"): return ""
    if str(text).lstrip().upper().startswith(INSPECTOR_OK): return ""
    return ("msg.py: refused (#4909): the inspector gets only NEEDS OWNER / NEEDS YOU / P0 items. Status or FYI: python3 tools/runner/journal_events.py note <role> <text>; "
            "a task: send it to the role that owns it (orchestrator, executor, inbox).")
def new_id(): return "m" + secrets.token_hex(3)
def header(frm, to, kind, mid, re=None, now=None):
    """#4825: the header ends with the Israel time `YYYY-MM-DD HH:MM IL` (israel_time.fmt), so the receiver needs no israel_time.py call; it counts as a fresh reading for that turn."""
    try:
        sys.path.insert(0, str(HERE)); import israel_time; stamp = f" {israel_time.fmt(now)} IL"
    except Exception: stamp = ""
    return f"[{frm}>{to} {kind} {mid}" + (f" re={re}" if re else "") + stamp + "]"

def load(runs=None):
    try: d = json.loads((_runs(runs) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    o = d.get("open") if isinstance(d, dict) else None
    return {"open": o if isinstance(o, dict) else {}}

def save(st, runs=None):
    p = _runs(runs) / STATE; p.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(p, json.dumps(st))

def _real_hc(*a, timeout=30):
    """runner.hc without the runner module (#5283: its import took 2.5 s): the same seam (spam gate, factory marker, journal line) over the herdr backend of the config."""
    sys.path.insert(0, str(HERE)); import subprocess, localcfg, term_adapter as TA, testguard
    cfg = localcfg.load(HERE); runs = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
    def run(argv, timeout=None):
        testguard.run("hc " + " ".join(map(str, argv[1:3])))      # #2802
        env = dict(os.environ)
        env["PATH"] = localcfg.native_path(cfg.get("extra_path", "")) + os.pathsep + env.get("PATH", "")
        try: p = utf8run.run(list(map(str, argv)), env=env, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired: return 124, f"timed out after {timeout:.0f} s"
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    back = TA.Herdr(lambda: cfg.get("hc", ""), run)
    return TA.gated(a, lambda *x, timeout=300: TA.raw(x, back, runs, timeout=timeout), runs, timeout=timeout)

def _pair(o, frm, to): return sorted((m for m, a in o.items() if a.get("from") == to and a.get("to") == frm and not a.get("done_at")), key=lambda m: o[m].get("at", 0))

def send(frm, to, kind, text, re=None, runs=None, hc=None, now=None, mid=None, cfg=None, origin=None):
    """-> {"id", "rc", "header", "skipped"?, "waiting"? (#5322: the other machine it is stored for)}. origin: the machine a message that is delivered here came from. Delivered (rc 0) ASK/TASK opens an ask; ANSWER/RESULT with re closes that ask. Never raises on bookkeeping."""
    kind = str(kind).upper()
    if kind not in KINDS: raise ValueError(f"unknown kind {kind}")
    if not all(NAME_RE.fullmatch(str(x)) for x in (frm, to, re) if x is not None): raise ValueError("bad role name or message id")
    now = time.time() if now is None else now
    import inspector_off as IO
    off = to == "inspector" and IO.on(); kept = off and frm == "orchestrator"; tail = ""; asker = to      # #6835: a trial without the inspector
    if off and not kept: to, tail = "orchestrator", IO.note(frm, str(text))      # before the bookkeeping: the open ask names the role that answers
    away = "" if origin or (hc is None and os.environ.get("OREN_TEST") == "1") else _away(to, frm, re, runs, cfg)
    pair = _pair(load(runs)["open"], frm, asker) if away and kind in CLOSES and not re else []
    if len(pair) == 1: re = pair[0]      # the id travels along, so the ask closes on the asker's machine too
    mid = mid or (new_id() if not away else "m" + secrets.token_hex(6)); head = header(frm, to, kind, mid, re, now); out = {"id": mid, "header": head}      # longer: unique over all machines
    if hc is None and os.environ.get("OREN_TEST") == "1": return {**out, "rc": 0, "skipped": True}      # #2802
    if off: IO.keep(f"{head} {text}", not kept, runs, now)
    if kept: res = (0, ""); out["kept"] = True      # its own message never comes back to it
    elif away:
        import link
        try: link.put({"id": mid, "origin": link.machines(link.load_cfg() if cfg is None else cfg)[0], "dest": away, "at": now, "from": frm, "to": to, "kind": kind, "text": str(text) + tail, "re": re}, runs, own=True); out["waiting"] = away; res = (0, "")
        except OSError as e: res = (1, str(e))
    elif to == "watchdog" and kind in CLOSES: res = (0, "")      # #5203: a script, no window: the reply only closes the ask; nobody is woken
    else: res = (hc or _real_hc)("send", to, f"{head} {text}{tail}", timeout=30)
    rc = res[0]; out["rc"] = rc
    if rc == 0 and len(pair) == 1: out["closed"] = pair
    if rc == 124 and len(res) > 1 and str(res[1]).startswith("skipped:"): return {**out, "not_sent": True}      # #5283: herdr was not called (term_adapter.raw)
    try:
        import journal_events
        journal_events.note(_runs(runs), "messages", "msg_sent", "info" if rc == 0 else "warn", detail={"from": frm, "to": to, "kind": kind, "id": mid, "re": re, "rc": rc, "machine": away or origin or None}, ts=now)
    except Exception: pass
    try:
        st = load(runs); o = st["open"]; ch = False
        if rc == 0 and kind in OPENS and not kept:
            o[mid] = {"from": frm, "to": to, "kind": kind, "at": now, "alarmed": False}; ch = True
            if away: o[mid]["machine"] = away
            if origin: o[mid]["origin"] = origin
            if str(text).lstrip().upper().startswith(OWNER_WAIT): o[mid]["waits_owner"] = True      # #4549: only the flag is kept, never the text
        if rc == 0 and kind in CLOSES and re and re in o: o.pop(re); ch = True
        elif rc == 0 and kind in CLOSES and not re:      # #4679: a reply without --re closes the ONE open ask/task of the pair (receiver -> sender); two open: none, the ids go back to the caller
            pair = _pair(o, frm, asker)      # the role it was written to, also when #6835 sent it to the orchestrator
            if len(pair) == 1: o.pop(pair[0]); ch = True; out["closed"] = pair
            elif len(pair) > 1: out["open"] = pair
        if ch: save(st, runs)
    except Exception: pass
    if rc == 0 and kind in OPENS + ("ALARM",) and not origin and str(text).lstrip().upper().startswith(OWNER_WAIT): _count_chat(mid, str(text), runs, now)      # #5723
    return out

def _count_chat(mid, text, runs, now):
    """#5723: a chat line that needs the owner is one of his asks (owner_count.py). Only the id, the owner-only kind and reference numbers are kept, never the text."""
    try:
        import re, owner_count
        refs = [
            ({"pr": "pr", "issue": "issue"}.get((label or "").lower(), "ref"), int(number or bare))
            for label, number, bare in re.findall(r"\b(issue|card|pr)\s+#?(\d+)\b|#(\d+)\b", text, re.I)
        ]
        owner_count.note("chat", mid, now, path=Path(_runs(runs)) / "owner_count.json",
                         keep=owner_count.keep_of_text(text), refs=refs)
    except Exception: pass

def _away(to, frm, re, runs, cfg=None):
    """#5322: the other machine `to` lives on, "" = this one (also when the settings cannot be read: as before)."""
    try:
        sys.path.insert(0, str(HERE)); import link
        return link.where(to, frm, re, load(runs)["open"], cfg, runs)
    except Exception: return ""

def reply_hint(r):
    """#4679: the line msg.py prints when a reply without --re left two or more asks open: which ids, and what to run. '' when nothing is ambiguous."""
    ids = (r or {}).get("open") or []
    return f"{len(ids)} asks are still open between you and this role ({', '.join(ids)}): none was closed. Send again with --re <id>." if len(ids) > 1 else ""

def _answered(runs, a, mid, pair_open):
    """#4679: True when the journal holds an ANSWER/RESULT from the receiver to the sender sent after the ask, naming this id (--re) or, with no --re, the only open ask of the pair.
    A stale open record (a reply that was sent but never closed it) must not raise a false alarm."""
    try:
        import factory_journal as J
        for e in J.read(source="messages", event="msg_sent", since=a.get("at", 0), runs=_runs(runs)):
            d = e.get("detail") or {}
            if d.get("from") != a.get("to") or d.get("to") != a.get("from") or d.get("kind") not in CLOSES or d.get("rc") != 0 or e.get("ts", 0) < a.get("at", 0): continue
            if d.get("re") == mid or (not d.get("re") and pair_open == 1): return True
    except Exception: pass
    return False

def _not_arrived(runs, a, mid):
    if not a.get("machine"): return ""
    try:
        import link
        return f" It has not arrived on machine {a['machine']} yet." if mid in [w["id"] for w in link.waiting(runs)] else ""
    except Exception: return ""

def _note_waits(runs, a, mid, now):
    try:
        import journal_events
        journal_events.note(_runs(runs), "messages", "msg_waits_owner", "info", detail={"from": a.get("from"), "to": a.get("to"), "id": mid, "min": int((now - a.get("at", now)) // 60)}, ts=now)
    except Exception: pass

def waiting_owner(runs=None, now=None):
    """#4549: one line per open ask that waits on the owner (the owner round list reads this through owner_cards.py list): roles, id and minutes only, never text."""
    now = time.time() if now is None else now; out = []
    for mid, a in sorted(load(runs)["open"].items(), key=lambda kv: kv[1].get("at", 0)):
        if a.get("waits_owner"): out.append(f"{a.get('from')}>{a.get('to')} {a.get('kind')} {mid} - waits on the owner for {int((now - a.get('at', now)) // 60)} min")
    return out

def tick(runs, alarm, now=None):
    """One pass: an ask open for ALARM_S or more -> alarm(sender, id, text) ONCE (marked), -> the ids alarmed. Never raises. Text holds ids and roles only."""
    got = []
    try:
        now = time.time() if now is None else now; st = load(runs); ch = False
        for mid in [m for m, a in st["open"].items() if now - a.get("done_at", a.get("at", now)) > (DROP_OWNER_S if a.get("waits_owner") else DROP_S)]: st["open"].pop(mid); ch = True     # forget an alarmed id after a day, and an alarm that could not be delivered for a day
        due = {}
        for mid, a in sorted(st["open"].items(), key=lambda kv: kv[1].get("at", 0)):
            if a.get("origin"): continue      # #5322: the asker's machine alarms
            if a.get("alarmed") or a.get("done_at") or now - a.get("at", now) < ALARM_S: continue      # #4549: done_at = already handled
            if a.get("waits_owner"):      # #4549: waits on the owner's answer, the receiver is alive: no alarm, one journal line instead; the open ones are listed by waiting_owner() in the owner round list
                a["alarmed"] = True; ch = True; _note_waits(runs, a, mid, now); continue
            pair_open = sum(1 for x in st["open"].values() if x.get("from") == a.get("from") and x.get("to") == a.get("to") and not x.get("done_at"))
            if _answered(runs, a, mid, pair_open): a["done_at"] = now; ch = True; continue      # #4679: answered per the journal, the record was stale: no alarm
            due.setdefault(a.get("from", ""), []).append((mid, a))
        for sender, asks in due.items():      # #5286: one overdue batch = ONE alarm per sender, naming every id
            parts = []
            for mid, a in asks:
                mins = int((now - a["at"]) // 60); want = "ANSWER" if a.get("kind") == "ASK" else "RESULT"
                parts.append(f"{a.get('kind')} {mid} to the {a.get('to')} has no {want} with --re {mid} after {mins} min. "
                             f"If it was answered, the answer must name it: python3 tools/runner/msg.py send {sender} {want} <text> --re {mid} (run by the {a.get('to')})." + _not_arrived(runs, a, mid))
            try: r = alarm(sender, asks[0][0], " ".join(parts) + " Else ask again or check its window.")
            except Exception: r = False
            if r is False or (isinstance(r, dict) and r.get("rc") != 0): continue          # not delivered: the next tick tries again (still ONE alarm per id)
            for mid, a in asks: a["alarmed"] = True; ch = True; got.append(mid); a["done_at"] = now
        if ch: save(st, runs)
    except Exception: pass
    return got

def main(argv):
    usage = "usage: msg.py send <to> <ASK|ANSWER|TASK|RESULT|ALARM> <text> [--re <id>] [--from <role>] [--wait]"
    wait = "--wait" in argv[4:]; argv = argv[:4] + [x for x in argv[4:] if x != "--wait"]
    if len(argv) < 4 or argv[0] != "send":
        print(usage, file=sys.stderr); return 2
    to, kind, rest = argv[1], argv[2].upper(), argv[3:]
    if kind not in KINDS or not rest or rest[0].startswith("--"): print(usage, file=sys.stderr); return 2
    text, opts, i = rest[0], {"--re": None, "--from": os.environ.get("OREN_ROLE") or ""}, 1
    while i < len(rest):
        if rest[i] not in opts or i + 1 >= len(rest): print(usage, file=sys.stderr); return 2
        opts[rest[i]] = rest[i + 1]; i += 2
    if not opts["--from"].strip():      # #3344: no sender = no way to alarm it; OREN_ROLE is set at role start (recover.control_argv)
        print("msg.py: no sender: OREN_ROLE is not set; pass --from <role>", file=sys.stderr); return 2
    if not all(NAME_RE.fullmatch(x) for x in (to, opts["--from"], opts["--re"]) if x is not None): print("msg.py: bad role name or message id", file=sys.stderr); return 2
    why = inspector_refused(opts["--from"], to, kind, text)
    import inspector_off
    if not why and to == "inspector" and opts["--from"] == "orchestrator" and kind not in CLOSES and inspector_off.on():
        why = "msg.py: refused (#6835): the inspector is off and you act for it. What needs the owner: put his card up yourself (the command: ORCHESTRATOR.md, 'Owner questions')."
    if why: print(why, file=sys.stderr); return 2
    import jobq      # #5283: queued while the watchdog drains, sent at once with --wait or without a watchdog
    import recover
    if not wait and to in recover.CONTROL and jobq.alive() and not _away(to, opts["--from"], opts["--re"], None):      # only the fixed roles: an unknown receiver is told at once (exit 1)
        mid = new_id(); frm = opts["--from"]
        jobq.enqueue("msg", {"from": frm, "to": to, "kind": kind, "text": text, "re": opts["--re"]}, jid=mid)
        print(f"queued {mid} {header(frm, to, kind, mid, opts['--re'])}")
        if kind in CLOSES and not opts["--re"]:
            print(reply_hint({"open": [i for i, a in load()["open"].items() if a.get("from") == to and a.get("to") == frm and not a.get("done_at")]}), end="")
        return 0
    r = send(opts["--from"], to, kind, text, re=opts["--re"])
    print(r["header"] + (" (OREN_TEST: not sent)" if r.get("skipped") else ""))
    if r.get("waiting"): print(f"waiting: stored for machine {r['waiting']}, delivered once it has it (python3 tools/runner/jobq.py list)")      # #5322
    if r.get("closed"): print(f"closed the open ask {r['closed'][0]}")      # #4679
    if reply_hint(r): print(reply_hint(r))
    return 0 if r["rc"] == 0 else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
