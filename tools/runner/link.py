#!/usr/bin/env python3
"""#5322 Messages between the machines of the factory (msg.py; the machines are a named list in the settings, config.toml `this_machine` and [machines.<name>]).
- msg.py looks up where the receiver lives (where()). Another machine: the message is stored in .runs/link/out and shows as waiting (`jobq.py list`) until that machine has stored it.
- The watchdog's fast pass (tick, every 20 s) talks to every machine this one can open (`open`, a command that runs `link.py serve` there): it hands over what waits here and
  collects what waits there, so one side that can connect is enough. A machine without `open` waits to be called. No line for another machine = nothing happens.
- A copy is deleted only after the other side confirmed it; the receiver knows every id it took (.runs/link/seen, 30 days), so a repeat is typed once.
  tick() hands stored messages to the local queue (jobq.py), which types them; the queue's own rules and alarm hold from there.
- `via`: two machines that cannot open each other name a third one that carries. The end machine then answers with an `ack`; a message without one is sent again after RESEND_S.
- Text exists only in these local files and on the link, and is deleted once handed over. Journals hold ids, roles and machine names. Nothing here uses GitHub.
Not tried with a real second machine yet (there is none): test_link_5322.py uses a fake link.
  python3 tools/runner/link.py serve      (the other side's command: one JSON request on stdin, one JSON line back)"""
import fnmatch, json, re, sys, threading, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import atomic_io as AW, freeze as F, localcfg, msg as M

RESEND_S = 3600          # handed to a carrying machine and no ack for this long: sent again (the receiver drops a repeat)
KEEP_S = 30 * 86400      # how long a received id is remembered
CALL_S = 30              # one call of the link
WAIT_S = 60              # after a failed call this machine is left alone for this long
ID = re.compile(r"(ack-)?m[0-9a-f]{6,32}")      # an id is a file name here
_lock = globals().get("_lock") or threading.Lock()      # one tick at a time, kept across a reload (as in jobq.py)
_down = globals().get("_down") or {}      # {machine: when its last call failed}

# ---------- settings ----------
def load_cfg():
    """The settings of this machine. A git worktree has no config.local.toml: then the main checkout's are read (as its run folder is, #4026)."""
    if (HERE / localcfg.LOCAL).exists(): return localcfg.load(HERE)
    main = M.shared_runs(HERE).parent
    return localcfg.load(main if (main / localcfg.LOCAL).exists() else HERE)

def machines(cfg):
    """-> (this machine, {name: settings}); ("", {}) with fewer than two machines or an unknown `this_machine`: everything is local, as before."""
    all_, me = cfg.get("machines"), cfg.get("this_machine")
    if not isinstance(all_, dict) or len(all_) < 2 or me not in all_: return "", {}
    return me, {n: s if isinstance(s, dict) else {} for n, s in all_.items()}

def where(to, frm, re_, asks, cfg=None, runs=None):
    """-> the other machine the session `to` lives on, or "" = here. The `sessions` lists decide (an exact name before a pattern); a session in no list is answered
    on the machine its open ask came from. A control role in no list lives where the factory is: after a move (switch.py) that is the machine of this
    machine's moved mark (#5510), or the holder of the control block; what a worker that another machine ordered (#5325) sends goes to that machine. asks: the open asks of msg_open.json."""
    me, all_ = machines(load_cfg() if cfg is None else cfg)
    if not me: return ""
    import recover, worker_place as WP
    of = lambda name: name[11:] if re.fullmatch(r"owner-task-\d+", str(name)) else ""
    if of(to) and WP.home(of(to), runs, cfg): return ""      # #5325: one worker's own record decides before the lists
    if of(to) and (there := WP.place(of(to), runs, cfg)): return there
    for hit in (lambda pat: pat == to, lambda pat: fnmatch.fnmatchcase(to, pat)):
        for n, s in all_.items():
            if any(hit(p) for p in s.get("sessions", [])): return "" if n == me else n
    gone = F.moved(M._runs(runs)) if to in recover.CONTROL else ""
    if gone in all_ and gone != me: return gone
    held = ((load_cfg() if cfg is None else cfg).get("groups") or {}).get("control") if to in recover.CONTROL else ""      # #5325: a control role is where the control block is
    if held in all_: return "" if held == me else held
    if of(frm) and (asked := WP.home(of(frm), runs, cfg)): return asked      # the worker answers the machine that ordered it
    ask = asks.get(re_) or max((a for a in asks.values() if a.get("from") == to and a.get("to") == frm), key=lambda a: a.get("at", 0), default={})
    got = ask.get("origin", "") if ask.get("from") == to else ""
    return got if got in all_ and got != me else ""

# ---------- files ----------
def _dir(runs, sub): return M._runs(runs) / "link" / sub
def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True); AW.write_text(path, json.dumps(data, ensure_ascii=False))
def _records(folder):
    out = []
    for p in folder.glob("*.json"):
        try: out.append((p, json.loads(p.read_text(encoding="utf-8"))))
        except (OSError, ValueError): pass
    return sorted(out, key=lambda x: x[1].get("at", 0))
def _note(runs, event, env):
    import journal_events
    journal_events.note(M._runs(runs), "messages", event, "info", detail={k: env.get(k) for k in ("id", "from", "to", "kind", "origin", "dest")})

def put(env, runs=None, own=False):
    """Store one message for another machine. own = written here (else: carried for others, or an ack)."""
    _write(_dir(runs, "out") / f"{env['id']}.json", {**env, "own": own})

def waiting(runs=None):
    """The messages written here that their machine has not stored yet, oldest first."""
    return [r for _, r in _records(_dir(runs, "out")) if r.get("own")]

def lines(runs=None, now=None):
    now = time.time() if now is None else now
    return [f"{r['id']} {r['from']}>{r['to']} {r['kind']} waiting for machine {r['dest']} for {int((now - r['at']) // 60)} min" for r in waiting(runs)]

# ---------- one side of an exchange ----------
def _hop(env, peer, all_): return env.get("dest") == peer or all_.get(env.get("dest"), {}).get("via") == peer

def _outgoing(peer, runs, all_, now):
    return [{k: v for k, v in r.items() if k not in ("own", "passed")} for _, r in _records(_dir(runs, "out"))
            if _hop(r, peer, all_) and now - r.get("passed", 0) >= RESEND_S]

def _confirmed(ids, peer, runs, all_, now):
    """The peer has stored these. At the end machine: done. At a carrying one: a message of ours waits for the ack, anything else is off our hands."""
    for i in ids:
        if not (isinstance(i, str) and ID.fullmatch(i)): continue
        p = _dir(runs, "out") / f"{i}.json"
        try: r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): continue
        if not _hop(r, peer, all_): continue
        if r.get("own") and r["dest"] != peer: _write(p, {**r, "passed": now}); continue
        p.unlink(missing_ok=True)
        if r.get("own"): _note(runs, "msg_delivered", r)

def _valid(env, me, all_):
    if not isinstance(env, dict) or not isinstance(env.get("at"), (int, float)): return False
    if not all(isinstance(env.get(k), str) for k in ("id", "origin", "dest")) or not ID.fullmatch(env["id"]): return False
    if env["origin"] not in all_ or env["dest"] not in all_ or env["origin"] == me: return False
    if env["id"].startswith("ack-"): return True
    return all(isinstance(env.get(k), str) for k in ("from", "to", "kind", "text")) and env["kind"] in M.KINDS and isinstance(env.get("re"), (str, type(None)))

def store(envs, peer, runs=None, cfg=None, now=None):
    """Take messages from `peer` -> the ids now safe here (a repeat counts). What cannot be taken stays with the peer."""
    me, all_ = machines(load_cfg() if cfg is None else cfg); now = time.time() if now is None else now; got = []
    for env in envs if isinstance(envs, list) else []:
        if not _valid(env, me, all_): continue
        i = env["id"]
        if env["dest"] != me:      # carried for another machine
            if all_[env["dest"]].get("via") == peer: continue      # it would go straight back
            put(env, runs)
        elif i.startswith("ack-"):
            p = _dir(runs, "out") / f"{i[4:]}.json"
            try: r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError): r = None
            if r and r.get("dest") == env["origin"]: p.unlink(missing_ok=True); _note(runs, "msg_delivered", r)
        else:
            if not (_dir(runs, "in") / f"{i}.json").exists() and not (_dir(runs, "seen") / i).exists(): _write(_dir(runs, "in") / f"{i}.json", env)
            if env["origin"] != peer: put({"id": f"ack-{i}", "origin": me, "dest": env["origin"], "at": now}, runs)
        got.append(i)
    return got

def serve(request, runs=None, cfg=None, now=None):
    """The called side: note what the caller confirms, store what it gives, hand over what waits here for it."""
    cfg = load_cfg() if cfg is None else cfg; me, all_ = machines(cfg); now = time.time() if now is None else now
    peer = request.get("from") if isinstance(request, dict) else None
    if not me or request.get("to") != me or not isinstance(peer, str) or peer not in all_ or peer == me:
        return {"error": f"this is machine {cfg.get('this_machine')}; check this_machine and [machines] on both sides"}
    if "order" in request: import worker_place; return worker_place.serve(request, runs, cfg)      # #5325: about an owner-task worker, no message
    _confirmed(request.get("got") or [], peer, runs, all_, now)
    return {"stored": store(request.get("give"), peer, runs, cfg, now), "give": _outgoing(peer, runs, all_, now)}

def _call(argv, request, timeout=CALL_S):
    """The real link: run the settings' command, the request on its stdin -> its answer, or None."""
    import subprocess, term_adapter, testguard, utf8run
    testguard.run("link " + str(argv[0]))      # #2802
    try: p = utf8run.run(list(map(str, argv)), input=json.dumps(request), capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired): return None
    got = term_adapter.parse_json(p.stdout) if p.returncode == 0 else None
    return got if isinstance(got, dict) else None

def exchange(peer, argv, runs, cfg, call, now):
    """The calling side -> "" or why it failed. What was collected is confirmed in the next call; if that one is lost, the peer gives it again."""
    me, all_ = machines(cfg); give, got = _outgoing(peer, runs, all_, now), []
    for _ in range(5):
        a = call(argv, {"from": me, "to": peer, "give": give, "got": got})
        if not isinstance(a, dict): return "no answer"
        if "stored" not in a: return str(a.get("error") or "no answer")
        _confirmed(a["stored"], peer, runs, all_, now)
        give, got = [], store(a.get("give"), peer, runs, cfg, now)
        if not got: break
    return ""

# ---------- the watchdog ----------
def _deliver(runs, now, deliver=None):
    """Stored messages go to the local queue, oldest first. The queue is asked first: a restart between the two writes never types one twice.
    deliver(env) -> bool: used instead of the queue where no watchdog drains it (the PC while the factory is away, #5510); False = tried again."""
    import jobq as Q
    todo = _records(_dir(runs, "in"))
    if not todo: return
    try: known = {l.split()[1] for l in (Q._dir(runs) / "done.log").read_text(encoding="utf-8").splitlines() if len(l.split()) > 1}
    except OSError: known = set()
    known |= {j["id"] for _, j in Q.jobs(runs)}
    seen = _dir(runs, "seen"); seen.mkdir(parents=True, exist_ok=True)
    for f in seen.iterdir():
        if now - f.stat().st_mtime > KEEP_S: f.unlink(missing_ok=True)
    for p, env in todo:
        if env["id"] not in known and not (seen / env["id"]).exists():
            if deliver:
                if not deliver(env): continue
            else: Q.enqueue("msg", {k: env.get(k) for k in ("from", "to", "kind", "text", "re", "origin")}, runs=runs, jid=env["id"], now=env["at"])
        (seen / env["id"]).touch(); p.unlink(missing_ok=True)

def tick(runs=None, cfg=None, call=None, now=None, wait=WAIT_S, deliver=None):
    """One pass over the machines this one can open, then the local hand-over -> log lines (a machine that stopped or started to answer)."""
    cfg = load_cfg() if cfg is None else cfg; me, all_ = machines(cfg)
    if not me or not _lock.acquire(blocking=False): return []
    try:
        now = time.time() if now is None else now; out = []
        for n, s in all_.items():
            if n == me or not s.get("open") or now - _down.get(n, 0) < wait: continue
            why = exchange(n, s["open"], runs, cfg, call or _call, now)
            if why and n not in _down: out.append(f"machine {n}: {why}; its messages wait")
            if not why and n in _down: out.append(f"machine {n} answers again")
            if why: _down[n] = now
            else: _down.pop(n, None)
        _deliver(runs, now, deliver)
        return out
    finally: _lock.release()

def main(argv):
    if argv != ["serve"]: print("usage: link.py serve  (one JSON request on stdin)", file=sys.stderr); return 2
    try: request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError: request = None
    print(json.dumps(serve(request))); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
