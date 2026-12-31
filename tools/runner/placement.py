#!/usr/bin/env python3
"""#5323 (part of #5303) Which machine holds each role group, so two machines never start or merge the same work.
- The groups: `control` (orchestrator, inbox, inspector, executor, the runner passes, merges and the watchdog's ticks; it moves only as a whole), `owner_tasks` and `codex`.
  Settings: config.toml [groups] = the machine of [machines] that holds each, the same on every machine. One machine = as before, nothing is read.
- The shared record (the file placement.json on the branch `factory-placement` of the infra repo, one place for every machine) holds the same names and nothing else.
- status(): `here` only when the settings and the record both name this machine; `away` when both name the same other one; everything else (no answer, torn, not the same) is
  `unknown`: this machine starts and merges nothing for that group. The record is read live at every check, never kept.
  A read that failed or was skipped (GitHub, not the settings) also holds, but alarms only after LASTS_S with no good read (#6665).
- Several machines and all names empty: the record decides too. Never written, or cleared (it names nobody) = not split, `here` as before; it still names a holder, or cannot be read = `unknown`.
  So while the record names a holder, only the machine whose settings also name it is `here`: never two. With no holder in the record, every machine with empty names is `here`:
  then only #5326's moved mark, or you, keeps the others off.
- why_not() is what the start points ask: runner.main, the lanes poller before every pick (#6061), the merge (runner.py, merge.py), the watchdog's loop and restarts, recover.py, owner_task.py, codex_task.py, codex_call.py. `unknown` = one alarm per fault.
- A watchdog on a machine without the control block only carries the messages (link.py, jobq.py): it looks at no role, so none can be missing there.
To move a group by hand (the switch command is a separate part): stop its work, change [groups] in config.local.toml on every machine (from then on nobody starts it), then
`record` on the new holder. Back to not split: the steps in docs/setup.md, ending with `clear`. #5326's whole move (tools/move/switch.py) is for a factory that is not split.
Not tried with a real second machine yet (there is none): test_placement_5323.py uses fakes.
  python3 tools/runner/placement.py             what this machine holds, and why not
  python3 tools/runner/placement.py record      write the groups of this machine's settings to the shared record
  python3 tools/runner/placement.py clear       the shared record names nobody any more (only with empty names here)"""
import base64, json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import atomic_io as AW, link, localcfg

CONTROL = ("orchestrator", "inbox", "inspector", "executor")
GROUPS = {"control": "the control block", "owner_tasks": "the owner-task workers", "codex": "Codex"}
BRANCH, FILE = "factory-placement", "placement.json"      # the shared record
STATE = "placement.json"                                  # .runs: {split, alarmed: {group: when}, unread: {group: {since, told}}}
LASTS_S = 15 * 60                                         # #6665: a failed or skipped read alarms only after this long with no good one
NAME = re.compile(r"[A-Za-z0-9_-]{1,30}")                  # the record is on GitHub: no address, no user name
REFUSED = "not this machine's work: "

class NeverWritten(OSError): """GitHub answered: there is no shared record."""
class Unread(str): """The line of a read of the record that failed or was skipped: GitHub's fault, not the settings'."""

# ---------- the settings ----------
def load_cfg(): return link.load_cfg()

def local_error():
    """'' or why config.local.toml is ignored (then the settings look like one machine)."""
    here = HERE if (HERE / localcfg.LOCAL).exists() else link.M.shared_runs(HERE).parent
    return localcfg.local_error(here)

def several(cfg): return isinstance(cfg.get("machines"), dict) and len(cfg["machines"]) > 1

def split(cfg):
    """True = several machines and at least one group has a named holder."""
    g = cfg.get("groups"); return several(cfg) and isinstance(g, dict) and any(g.values())

def fault(cfg):
    """'' or what is wrong with the groups in the settings (then no group is held here)."""
    all_, groups = cfg["machines"], cfg["groups"]
    if cfg.get("this_machine") not in all_: return f"this_machine {cfg.get('this_machine')!r} is not in [machines]"
    for g, m in groups.items():
        if g in CONTROL: return f"{g} moves only with the whole control block: [groups] has `control`, not single roles"
        if g not in GROUPS: return f"unknown group {g!r} in [groups]"
    for g in GROUPS:
        if groups.get(g) not in all_: return f"[groups] {g} = {groups.get(g, '')!r} is not a machine of [machines]"
    for n, s in all_.items():
        for r in CONTROL:
            if n != groups["control"] and r in ((s if isinstance(s, dict) else {}).get("sessions") or []): return f"{r} is in the sessions of {n}, but the control block is on {groups['control']}: it moves only as a whole"
    return ""

# ---------- the shared record ----------
def _gh(*args, body=None):
    import ghcache, runner as R
    old = getattr(ghcache._TICK, "nomemo", False); ghcache._TICK.nomemo = True      # live, also inside a pass or a tick
    try:
        with ghcache.merge_reads(): return R.run(["gh", "api", *args], input=None if body is None else json.dumps(body), timeout=30)
    finally: ghcache._TICK.nomemo = old

def _path(what):
    import runner as R
    return f"repos/{R.REPO}/{what}"

def _file(gh):
    """-> the file as GitHub gives it, {} when there is none yet. Raises when it cannot be read."""
    rc, out = gh(_path(f"contents/{FILE}?ref={BRANCH}"))
    if rc:
        if "HTTP 404" in (out or ""): return {}
        raise OSError((out or "no answer").strip()[-120:])
    return json.loads(out)

def read_record(gh=None):
    """-> the text of the shared record. Raises when it cannot be read or was never written."""
    got = _file(gh or _gh)
    if not got: raise NeverWritten("it was never written")
    return base64.b64decode(got["content"]).decode("utf-8")

def write_record(cfg, gh=None):
    """Write the groups of these settings to the record -> '' or why not. Two writers at once: GitHub takes only the first (the file's sha)."""
    gh = gh or _gh
    if not split(cfg): return "the settings name one machine, or no holder in [groups]: there is nothing to record"
    if why := fault(cfg): return why
    groups = {g: cfg["groups"][g] for g in GROUPS}
    if bad := [m for m in groups.values() if not NAME.fullmatch(m)]: return f"{bad[0]!r}: a machine name here has only letters, digits, - and _ (the record is on GitHub)"
    return _put(groups, gh)

def clear_record(cfg, gh=None):
    """The way back to 'not split': the record names nobody -> '' or why not. One that was never written stays so."""
    gh = gh or _gh
    if split(cfg): return "[groups] here still names a holder: empty the three names on every machine first"
    try:
        if not _file(gh): return ""
    except (OSError, ValueError) as e: return f"the record cannot be read: {e}"
    return _put({g: "" for g in GROUPS}, gh)

def _put(groups, gh):
    text, note = json.dumps({"groups": groups}, indent=1) + "\n", "Which machine holds each role group (#5323)"
    def call(*a, **k):
        rc, out = gh(*a, **k)
        if rc: raise OSError((out or "no answer").strip()[-160:])
        return json.loads(out)
    try:
        old = _file(gh)
        if old: call("-X", "PUT", _path(f"contents/{FILE}"), "--input", "-", body={"message": note, "branch": BRANCH, "sha": old["sha"], "content": base64.b64encode(text.encode()).decode()})
        else:      # the first time: a branch with this one file and no history of the code
            tree = call("-X", "POST", _path("git/trees"), "--input", "-", body={"tree": [{"path": FILE, "mode": "100644", "type": "blob", "content": text}]})["sha"]
            commit = call("-X", "POST", _path("git/commits"), "--input", "-", body={"message": note, "tree": tree, "parents": []})["sha"]
            call("-X", "POST", _path("git/refs"), "--input", "-", body={"ref": f"refs/heads/{BRANCH}", "sha": commit})
    except (OSError, ValueError, KeyError, TypeError) as e: return f"the record was not written: {e}"
    return ""

# ---------- the question ----------
def _unreadable(e): return f"the shared record of the machines cannot be read ({str(e)[:120] or type(e).__name__})"

def left_over(cfg, read=None):
    """No holder named in these settings: '' = the factory is not split, else why that is not sure (another machine may still hold a group)."""
    if not several(cfg): return ""
    try: text = (read or read_record)()
    except NeverWritten: return ""
    except Exception as e: return Unread(_unreadable(e))
    try: named = {g: m for g, m in json.loads(text)["groups"].items() if m}
    except Exception as e: return _unreadable(e)
    return f"[groups] names no holder here, but the shared record still does ({', '.join(f'{g} on {m}' for g, m in named.items())})" if named else ""

def status(group, cfg=None, read=None):
    """-> ('here' | 'away' | 'unknown', the line that says why not here)."""
    cfg = load_cfg() if cfg is None else cfg
    what = GROUPS[group]
    if not split(cfg): why = left_over(cfg, read); return ("unknown", type(why)(f"{what}: {why}")) if why else ("here", "")
    if why := fault(cfg): return "unknown", f"{what}: {why}"
    me, holder = cfg["this_machine"], cfg["groups"][group]
    try: text = (read or read_record)()
    except NeverWritten as e: return "unknown", f"{what}: {_unreadable(e)}"
    except Exception as e: return "unknown", Unread(f"{what}: {_unreadable(e)}")
    try: rec = json.loads(text)["groups"].get(group)
    except Exception as e: return "unknown", f"{what}: {_unreadable(e)}"
    if rec != holder: return "unknown", f"{what}: the settings of {me} say {holder}, the shared record says {rec or 'nothing'}"
    return ("here", "") if holder == me else ("away", f"{what} is on machine {holder}, not here ({me})")

def _alarm(cfg):
    def tell(group, text):
        """-> True when it went out. The orchestrator on another machine is reached over the link: from here it is not missing."""
        import alerts, msg
        if (cfg.get("groups") or {}).get("control") not in (None, "", cfg.get("this_machine")) and msg._away("orchestrator", "watchdog", None, None, cfg):
            if msg.send("watchdog", "orchestrator", "ALARM", text, cfg=cfg)["rc"] == 0: return True
        return alerts.raise_alarm("PLACEMENT", group, text) != "deferred"
    return tell

def _text(why, lasted):
    head = f"PLACEMENT (#5323): {why}. This machine starts and merges nothing for it. "
    if isinstance(why, Unread):
        return head + (f"No good read for {int(lasted // 60)} min: GitHub is not answering this read, the settings are not the fault: change no setting. "
                       "Check that this machine reaches GitHub (`python3 tools/runner/placement.py` shows the reads). Who must act: the orchestrator.")
    return head + ("Make [groups] in config.local.toml the same on every machine, then run `python3 tools/runner/placement.py record` on the holder "
                   "(back to one factory: `clear`, docs/setup.md). Who must act: the orchestrator.")

def why_not(group, runs, cfg=None, read=None, alarm=None, now=None):
    """'' = this machine holds the group and may start and merge its work, else why not. `unknown` raises ONE alarm until the group reads well again;
    a failed or skipped read (Unread) only once it has lasted LASTS_S."""
    cfg = load_cfg() if cfg is None else cfg; f = Path(runs) / STATE; now = time.time() if now is None else now
    try: st = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    old = json.dumps(st)
    state, why = status(group, cfg, read)
    if not split(cfg) and st.get("split") and (err := local_error()): state, why = "unknown", f"{GROUPS[group]}: {err}, and the groups were split over machines before"
    else: st["split"] = split(cfg) or state == "unknown"
    told, unread = st.setdefault("alarmed", {}), st.setdefault("unread", {})
    lasted, failing = 0, None
    if isinstance(why, Unread):
        failing = unread.setdefault(group, {"since": int(now)}); lasted = now - failing["since"]
    elif unread.pop(group, {}).get("told") and state == "unknown": told.pop(group, None)      # GitHub answers again and the record is wrong: that is news
    if state != "unknown": told.pop(group, None)
    elif group not in told and (failing is None or lasted >= LASTS_S):
        try: sent = (alarm or _alarm(cfg))(group, _text(why, lasted))
        except Exception: sent = False
        if sent:
            told[group] = int(now)
            if failing is not None: failing["told"] = True
    if json.dumps(st) != old and (st.get("split") or f.exists()):      # one machine: no file
        try: f.parent.mkdir(parents=True, exist_ok=True); AW.write_text(f, json.dumps(st))
        except OSError: pass
    return why

def refused(runs):
    """The runner's form of why_not("control"): the prefix marks it for runner.unreadable_gate (wait, never BLOCKED)."""
    why = why_not("control", runs); return REFUSED + why if why else ""

def main(argv):
    cfg = load_cfg()
    if argv == ["record"]:
        why = write_record(cfg); print(f"REFUSED: {why}" if why else "recorded: " + ", ".join(f"{g} on {cfg['groups'][g]}" for g in GROUPS)); return 1 if why else 0
    if argv == ["clear"]:
        why = clear_record(cfg); print(f"REFUSED: {why}" if why else "cleared: the shared record names no holder"); return 1 if why else 0
    if argv: print(__doc__); return 2
    for g in GROUPS:
        state, why = status(g, cfg); print(f"{g}: {state}" + (f" ({why})" if why else ""))
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
