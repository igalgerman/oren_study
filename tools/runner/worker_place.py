#!/usr/bin/env python3
"""#5325 (part of #5303) Owner-task workers on the other machines of the settings ([machines], link.py). Default: none (`worker_machines = []`), everything as before.
- The machine that holds the owner-task workers (placement.py) decides everything: start, follow-up, close, move. The other machine only does what it is told: an ORDER over the link
  (its `open` command, `link.py serve`), and refuses one from a machine that does not hold the group.
- .runs/owner_task_places.json on the holder: {issue: machine} of the workers that are elsewhere. .runs/owner_task_homes.json on the other side: {issue: {from: the machine that ordered it,
  asker: the role that asked, move: the hand-over it was started from}}; link.where sends that worker's messages there.
- .runs/owner_task_moves.json on the holder: {issue: hand-over {id, progress, model, effort, asker}} of a move whose start is not confirmed yet. The machine it went to answers and never got it =
  the worker starts from this copy, never from an older progress file there.
- look_all() (watchdog, inside handoff_tick, off the main loop) asks each such machine once a minute for its worker tabs -> .runs/owner_task_looks.json; the same call does the ~120k context
  notice and restart there, with that machine's own transcripts and progress files. The watchdog's owner_task_tick reads only the file.
- No answer = nothing is known: the worker keeps running there, shows as unreachable, and nothing is closed, restarted or started for it. An order whose answer was lost is never
  repeated on another machine.
Not tried with a real second machine yet (there is none): test_workers_5325.py starts each machine as its own process with a fake terminal tool."""
import json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import atomic_io as AW, link, term_adapter as TA

PLACES, HOMES, LOOKS, MOVES = "owner_task_places.json", "owner_task_homes.json", "owner_task_looks.json", "owner_task_moves.json"
ORDER_S = 90                      # one order: the terminal tool may take 30 s and the tab 10 s to show
LOOK_EVERY_S, DOWN_WAIT_S, FRESH_S = 50, 120, 300      # look once a minute; a machine that gave no answer is asked again after 2 min; an older look is no knowledge
ALARM_S = 600                     # unreachable this long = one alarm

class Refused(Exception): """The order was not done; the text says why."""

# ---------- the records ----------
def _read(name, runs):
    try: d = json.loads((link.M._runs(runs) / name).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _put(name, issue, value, runs):
    """value None = forget the issue. Raises OSError: a place that cannot be written must stop the start."""
    d = _read(name, runs); key = str(issue)
    if d.get(key) == value: return
    if value is None: d.pop(key)
    else: d[key] = value
    p = link.M._runs(runs) / name; p.parent.mkdir(parents=True, exist_ok=True); AW.write_text(p, json.dumps(d))

def _entry(name, issue, runs):
    d = _read(name, runs).get(str(issue))
    return d if isinstance(d, dict) else {}

def _other(got, cfg):
    if not got: return ""
    me, all_ = link.machines(link.load_cfg() if cfg is None else cfg)
    return got if got in all_ and got != me else ""

def place(issue, runs=None, cfg=None):
    """The other machine the worker of `issue` runs on, '' = here (or in the cloud)."""
    return _other(_read(PLACES, runs).get(str(issue)), cfg)
def home(issue, runs=None, cfg=None):
    """The machine that ordered the worker of `issue` that runs here, '' = none."""
    return _other(_entry(HOMES, issue, runs).get("from"), cfg)
def forget(issue, runs=None):
    """The worker of `issue` has ended."""
    _put(PLACES, issue, None, runs); _put(MOVES, issue, None, runs)
def tell_line(issue, runs=None):
    """What every start of a worker that another machine ordered adds to its first message: which role to tell the result. '' = ordered here."""
    h = _entry(HOMES, issue, runs)
    return (f" You run on another machine than the role that asked. At RESULT: DONE also tell it in one line: "
            f"python3 tools/runner/msg.py send {h.get('asker') or 'inspector'} RESULT '<one line>' --from owner-task-{issue}") if h.get("from") else ""

# ---------- the holder's side ----------
def known(name, cfg=None): return name in link.machines(link.load_cfg() if cfg is None else cfg)[1]

def allowed(name, cfg=None):
    """'' = the settings let a worker go to this other machine, else why not."""
    cfg = link.load_cfg() if cfg is None else cfg; all_ = link.machines(cfg)[1]
    if name not in all_: return f"{name} is not a machine of [machines] in the settings"
    if name not in (cfg.get("worker_machines") or []): return f"worker_machines in the settings does not name {name}"
    return "" if all_[name].get("open") else f"this machine has no `open` command for {name}"

def order(name, do, cfg=None, **args):
    """One order to another machine -> its answer {"ok": bool, "why"?, ...}, or None = no answer: it may or may not have been done."""
    cfg = link.load_cfg() if cfg is None else cfg; me, all_ = link.machines(cfg)
    if not (all_.get(name) or {}).get("open"): return {"ok": False, "why": f"this machine has no `open` command for {name}"}
    a = link._call(all_[name]["open"], {"from": me, "to": name, "order": {"do": do, **args}}, ORDER_S)
    if not isinstance(a, dict): return None
    return a if "ok" in a else {"ok": False, "why": str(a.get("error") or f"the code on {name} does not know worker orders: update it")}

def ask(name, do, cfg=None, runs=None, **args):
    """order(), or the same done here when name is ''."""
    return order(name, do, cfg, **args) if name else do_order({"do": do, **args}, "", runs)

def cannot(name, cfg=None):
    """'' = a worker can start on this other machine now, else why not. Asked before anything is made or stopped."""
    if why := allowed(name, cfg): return why
    a = order(name, "look", cfg, issues=[])
    return f"machine {name} does not answer" if a is None else (a.get("refuses") or "") if a["ok"] else f"machine {name}: {a.get('why')}"

def start(name, issue, runs=None, cfg=None, **args):
    """Start the worker there -> (True | False | None, why). None = no answer: not known, so its place is kept and nobody may start it elsewhere."""
    _put(PLACES, issue, name, runs)      # first: a start whose answer is lost must not look like 'not started'
    a = order(name, "start", cfg, issue=int(issue), **args)
    if a is None: return None, f"machine {name} gave no answer"
    if not a["ok"]: _put(PLACES, issue, None, runs)
    return a["ok"], a.get("why", "")

def close(name, issue, runs=None, cfg=None):
    """End the worker there and remove its tab -> True when that is sure."""
    a = order(name, "close", cfg, issue=int(issue))
    if a and a["ok"]: forget(issue, runs)
    return bool(a and a["ok"])

def move(issue, to, runs=None, cfg=None):
    """Stop the worker where it is and start it fresh from its progress file on `to` ('' = here; the same place = a fresh start there) -> (ok, one line).
    Nothing is stopped before the new place answered; nothing is started before the old one said the worker is gone.
    What the old one handed over stays here (MOVES) until the start is confirmed; the next move uses it when that start never arrived."""
    frm, kept = place(issue, runs, cfg), _entry(MOVES, issue, runs); called = lambda n: n or "this machine"
    if to and (why := cannot(to, cfg)): return False, f"not moved: {why}"
    a = ask(frm, "leave", cfg, runs, issue=int(issue), **({"move": kept["id"]} if kept else {}))
    if a is None: return False, f"not moved: machine {frm} does not answer; the worker may still run there, so nothing was started"
    if not a["ok"]: return False, f"not moved: {a.get('why')}"
    import owner_task as OT
    if a.get("never_came"): a = kept
    model, effort = next(((d["model"], d["effort"]) for d in (a, kept) if d.get("model")), None) or OT.label_pick(issue)
    asker = a.get("asker") or kept.get("asker") or os.environ.get("OREN_ROLE") or "inspector"
    hand = {"id": f"{time.time():.6f}", "progress": a["progress"], "model": model, "effort": effort, "asker": asker}
    def begin(where):
        _put(MOVES, issue, hand, runs)
        args = dict(task=OT.resume_task(issue) + (f" You were moved here from {called(frm)}: fetch your branch first" if where != frm else ""), model=model, effort=effort, progress=hand["progress"], asker=asker, move=hand["id"])
        if where: ok, why = start(where, issue, runs, cfg, **args)
        else: _put(PLACES, issue, None, runs); got = do_order({"do": "start", "issue": int(issue), **args}, "", runs); ok, why = got["ok"], got.get("why", "")
        if ok: _put(MOVES, issue, None, runs)
        return ok, why
    ok, why = begin(to)
    if ok: return True, f"owner worker #{issue} runs on {called(to)} (before: {called(frm)}), fresh from its progress file"
    if ok is None: return False, f"stopped on {called(frm)}; {why} to the start, so it is not known whether it runs there. Its progress is kept here and nothing was started elsewhere; try `move-to` again when it answers"
    if to == frm: return False, f"stopped, but the fresh start failed: {why}"
    back, why2 = begin(frm)
    return False, f"not moved: {why}. " + (f"It runs on {called(frm)} again" if back else f"It was stopped; {why2} to the start there, so it is not known whether it runs. Try move-to again when it answers" if back is None else f"It was stopped and does NOT run now ({called(frm)}: {why2}): run move-to again")

def look_all(runs, now, cfg=None):
    """Ask every machine that has a worker of ours. No place recorded = no call, no file. Only the holder calls this, so no other machine orders its workers any more: old homes go."""
    homes = _read(HOMES, runs); own = {n: h for n, h in homes.items() if isinstance(h, dict) and not h.get("from")}      # own: who asked for a worker that was moved to here
    if own != homes: AW.write_text(link.M._runs(runs) / HOMES, json.dumps(own))
    by = {}
    for n in _read(PLACES, runs):
        if where := place(n, runs, cfg): by.setdefault(where, []).append(int(n))
    old, new, sent = _read(LOOKS, runs), {}, _read(MOVES, runs)
    if not by and not old: return
    for name, issues in by.items():
        was = old.get(name) if isinstance(old.get(name), dict) else {}
        if now - was.get("tried", 0) < (DOWN_WAIT_S if was.get("why") else LOOK_EVERY_S): new[name] = was; continue
        a = order(name, "look", cfg, issues=sorted(issues))
        if a and a["ok"]:
            new[name] = {"tried": now, "at": now, "why": "", "asked": sorted(issues), "tabs": a.get("tabs") or {}}
            for n in issues:      # its tab is there: the start of its move is confirmed (unless a newer move began meanwhile)
                if str(n) in sent and f"owner-task-{n}" in new[name]["tabs"] and _read(MOVES, runs).get(str(n)) == sent[str(n)]: _put(MOVES, n, None, runs)
        else: new[name] = {**was, "tried": now, "at": was.get("at") or now, "why": str(a.get("why")) if a else "no answer"}      # `at` = the last good look, or the first try
    AW.write_text(link.M._runs(runs) / LOOKS, json.dumps(new))

def looks(runs, now):
    """-> {machine: {"tabs": {name: row} | None = not known, "why": '' or why not, "down_s": seconds without an answer, "asked": the issues it was asked about}} from the last look_all."""
    out = {}
    for name, d in _read(LOOKS, runs).items():
        if not isinstance(d, dict): continue
        age = max(0, now - d.get("at", 0)); why = d.get("why") or ("" if age <= FRESH_S else "not asked lately")
        out[name] = {"tabs": None if why else d.get("tabs") or {}, "why": why, "down_s": age if why else 0, "asked": d.get("asked") or []}
    return out

# ---------- the machine the worker runs on ----------
def refused(peer, cfg=None):
    """'' = `peer` may give this machine orders for owner-task workers (it holds the group), else why not."""
    import placement as P
    cfg = P.load_cfg() if cfg is None else cfg; state, why = P.status("owner_tasks", cfg)
    if state == "here": return f"machine {cfg.get('this_machine')} holds the owner-task workers itself: start them there" if P.split(cfg) else ""
    return "" if state == "away" and cfg["groups"]["owner_tasks"] == peer else why

def serve(request, runs=None, cfg=None):
    """link.serve's answer to an order (the peer is a machine of the settings)."""
    o = request["order"]; peer = request["from"]
    if not isinstance(o, dict): return {"ok": False, "why": "not an order"}
    why = refused(peer, cfg)
    if o.get("do") == "look": return {**do_order(o, peer, runs), "refuses": why}      # looking is always answered, so the holder never takes it for a dead link
    return {"ok": False, "why": why} if why else do_order(o, peer, runs)

def do_order(o, peer, runs=None):
    """Do one order on this machine; peer = the machine that ordered it, '' = this one."""
    fn = OPS.get(o.get("do")); args = {k: v for k, v in o.items() if k != "do"}
    if not fn: return {"ok": False, "why": f"unknown order {o.get('do')!r}: update the code there"}
    try: return {"ok": True, **(fn(peer, runs, **args) or {})}
    except Refused as e: return {"ok": False, "why": str(e)}
    except Exception as e: return {"ok": False, "why": f"{type(e).__name__}: {str(e)[:200]}"}

def _tabs():
    """The live terminals here {name: row}. Raises when the terminal tool does not answer: then nothing may be started or called gone."""
    import runner as R
    rc, out = R.hc("ls", "--json", timeout=30); rows = TA.parse_json(out).get("terminals") if rc == 0 else None
    if not isinstance(rows, list): raise Refused("the terminal tool there does not answer")
    return {t["name"]: t for t in rows if isinstance(t, dict) and t.get("state") == "live" and t.get("name")}

def _start(peer, runs, issue, task, model, effort, progress=None, asker="", move=""):
    import owner_task as OT, recover, runner as R
    issue = int(issue)
    if OT.term_name(issue) in _tabs(): return      # the answer of an earlier start was lost: never a second one
    if progress is not None:
        p = Path(OT.progress_path(issue)); p.parent.mkdir(parents=True, exist_ok=True); AW.write_text(p, progress)
    _put(HOMES, issue, {"from": peer, "asker": asker, "move": move}, runs)      # after the progress file: a hand-over noted here is one that arrived
    cmd = OT.spawn_cmd(TA.CMD, issue, task, "local", HERE.parent.parent, recover.pick_space(recover.spaces(R), recover.control_space(R)), model, effort)
    cmd[-1] += tell_line(issue, runs)
    rc, out = R.hc(*cmd[1:], timeout=30)
    if rc == 0 and OT.wait_visible(issue, lambda: R.hc("ls", timeout=30)[1]): OT.note_who(issue, model, effort); return
    _close(peer, runs, issue)      # refused must mean: it does not run
    raise Refused(f"the terminal did not start (rc={rc}): {OT._one(out)}" if rc else f"the tab was not visible after {OT.TAB_SECONDS} s; closed again")

def _send(peer, runs, issue, text):
    import owner_task as OT, runner as R
    rc, out = R.hc("send", OT.term_name(int(issue)), str(text), timeout=30)
    if rc: raise Refused(f"hc send rc={rc}: {OT._one(out)}")

def _close(peer, runs, issue):
    import owner_task as OT, runner as R
    for c in OT.close_cmds(TA.CMD, int(issue)): R.hc(*c[1:], timeout=30)
    if OT.term_name(int(issue)) in _tabs(): raise Refused("its tab did not close")
    _put(HOMES, issue, None, runs)

def _leave(peer, runs, issue, move=""):
    """Before a move: end the worker here only when nothing of it would be lost. move = the hand-over the last start was sent with, when its answer was lost:
    no tab and that hand-over is not known here = it never came, and a progress file here is an older one."""
    import owner_task as OT, recover, runner as R
    issue = int(issue); t = _tabs().get(OT.term_name(issue)); text, h = OT._progress_text(issue), _entry(HOMES, issue, runs)
    if move and not t and move != h.get("move"): return {"never_came": True}
    how = f" Tell it (owner_task.py follow-up {issue} --same-task ...) to push its branch, save its progress file and end its turn, then try again."
    if t and t.get("status") not in ("idle", "done"): raise Refused("it is in the middle of a turn." + how)
    if text is None: raise Refused("it has no progress file, so a fresh worker would start from nothing." + how)
    if lost := unsaved(issue): raise Refused(lost + "." + how)
    model = effort = ""
    if t:
        import model_pins
        row = R.hc_json("get", t.get("address") or t["name"], "--json") or {}; row = row.get("terminal") if isinstance(row.get("terminal"), dict) else row
        argv = recover._argv(row); model, effort = model_pins.short(OT._flag(argv, "--model")), OT._flag(argv, "--effort")
    _close(peer, runs, issue)
    if move and h.get("move") == move: _put(HOMES, issue, {"move": move}, runs)      # if this answer is lost too, the file here still counts
    return {"progress": text, "model": model, "effort": effort, "asker": h.get("asker", "")}

def unsaved(issue, repo=None):
    """'' or what exists only on this machine: commits of the worker's branches (lane/<n>, lane/<n>-*) that are on no remote branch, or changes in a work folder of one."""
    import utf8run
    def git(*a, cwd=repo or HERE):
        p = utf8run.run(["git", *a], cwd=cwd, capture_output=True, timeout=30)
        if p.returncode: raise Refused(f"git cannot say whether its work is pushed ({(p.stderr or '').strip()[-120:]})")
        return p.stdout
    for b in git("for-each-ref", "--format=%(refname:short)", f"refs/heads/lane/{issue}", f"refs/heads/lane/{issue}-*").split():
        if int(git("rev-list", "--count", b, "--not", "--remotes")): return f"commits of {b} are not pushed"
    folder = ""
    for ln in git("worktree", "list", "--porcelain").splitlines():
        if ln.startswith("worktree "): folder = ln[9:]
        elif ln.startswith("branch refs/heads/lane/") and (ln[23:] == str(issue) or ln[23:].startswith(f"{issue}-")) and Path(folder).is_dir() and git("status", "--porcelain", cwd=folder).strip():
            return f"there are uncommitted changes on {ln[18:]}"
    return ""

def _look(peer, runs, issues):
    """The tabs of these workers, with what close_finished needs of each; and their context notice / restart (the watchdog's own pass, only for the workers asked about)."""
    if not issues: return {"tabs": {}}
    import handoff, owner_task as OT, runner as R
    now, live = time.time(), _tabs(); names = {OT.term_name(int(n)): int(n) for n in issues}
    terms, tabs = OT.idle_terms(live, link.M._runs(runs), now), {}
    for name, n in names.items():
        if name not in live: continue
        if peer: _put(HOMES, n, {**_entry(HOMES, n, runs), "from": peer}, runs)      # the one that asks is the one that holds it now
        w = OT.window(n, now)
        tabs[name] = {**terms[name], "open": len(OT.open_items(OT._progress_text(n))), "window": w and {**w, "owner_s": None if w["owner_s"] == float("inf") else w["owner_s"]}}
    def alarm(text):
        import msg
        n = next((n for name, n in names.items() if name in text), int(issues[0])); msg.send(OT.term_name(n), "orchestrator", "ALARM", text, runs=runs)
    def send(addr, text):
        if not str(R.hc("send", addr, text, timeout=30)[1]).startswith("queued"): R.hc("keys", addr, "enter", timeout=30)
    OT.context_pass([t for name, t in live.items() if name in names], now, send, lambda m: handoff._log(R.RUNS, m), alarm)
    return {"tabs": tabs}

OPS = {"start": _start, "send": _send, "close": _close, "leave": _leave, "look": _look}
