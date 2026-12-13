"""Control-session overlap hand-over (#1382). Instead of waiting for a quiet moment, a role over its context limit is replaced by a fresh copy:
  saving   the old copy is asked to save its state (it keeps the role name and finishes what it does)
  spawning the saved handoff exists -> a fresh copy starts under the temporary name <role>-next
  ready    the fresh copy is up; promote when the owner is quiet (an owner chat is never cut)
  retiring names swap (old -> <role>-old, new -> <role>), the old copy is told to take no new work, save final notes and finish;
           the new copy re-reads the handoff; the old copy is closed once idle with no background work; past the deadline: an alarm, never a silent twin
Exactly one terminal holds the role name at any moment (messages go by name). Config: handoff_overlap (false = today's refresh, handoff.py).
step() is pure: step(state, obs, cfg, now) -> (state, actions); tick() is the glue the watchdog calls. Actions: send_old, spawn_new, rename, retire_old,
tell_new, close, alarm, record."""
SAVE_MIN_DEFAULT, SPAWN_MIN_DEFAULT, CLOSE_MIN_DEFAULT = 10, 10, 30      # config: handoff_overlap_save_min / _spawn_min / _close_min
RETRY_H, ALARM_EVERY_H = 1, 1
TWIN_SUFFIXES = ("-next", "-old")

def enabled(cfg): return bool((cfg or {}).get("handoff_overlap", False))

def save_text(role, hpy, sd=None):
    where = f"`{sd}/{role}-state.md`" if sd else "your state file"
    return (f"HANDOVER: your context is too big, a fresh {role} starts from your handoff. Update {where} now (open work, background tasks and watchers, anything the new copy must know), "
            f"run `python {hpy} save {role}`, reply HANDOFF SAVED. Keep working on what you are doing; you will be told when to stop.")

def retire_text(role, hpy, sd=None):
    where = f"`{sd}/{role}-state.md`" if sd else "your state file"
    return (f"RETIRE: the fresh {role} now receives all messages. Take NO new work. Do not dispatch, merge or ask the owner anything. Finish what you are doing, let background tasks and watchers "
            f"finish or write them into {where}, run `python {hpy} save {role}`, reply HANDOFF SAVED, then stop. You are closed once idle.")

def tell_new_text(role, hpy, act=""):
    """The fresh copy started passive (waiting prompt, temporary RC name); this is when it becomes the role."""
    return (f"You are the {role} now, the only one. The old copy saved its final notes: run `python {hpy} show {role}` again and continue from it. " + (f"Start instruction: {act}" if act else ""))

def step(st, obs, cfg, now):
    """-> (new state, [actions]). st = {phase, since, sent_at, promoted_at, reread, alarm_at, retry_at, new_sid}; {} = idle. Never raises."""
    st = dict(st or {})
    if not enabled(cfg): return st, []
    ph = st.get("phase", "idle"); acts = []
    save_s, spawn_s, close_s = (float(cfg.get(k, d)) * 60 for k, d in (("handoff_overlap_save_min", SAVE_MIN_DEFAULT), ("handoff_overlap_spawn_min", SPAWN_MIN_DEFAULT), ("handoff_overlap_close_min", CLOSE_MIN_DEFAULT)))
    quiet = float(cfg.get("handoff_request_quiet_min", 2))
    oa = obs.get("owner_age_min")
    if ph == "idle":
        tokens = obs.get("tokens")
        if tokens is None or tokens < obs.get("limit", 0) or obs.get("locked") or now < st.get("retry_at", 0): return st, []
        return {"phase": "saving", "since": now, "sent_at": now}, [("send_old", None)]
    if ph == "saving":
        mt = obs.get("handoff_mtime")
        if mt is not None and mt > st["sent_at"]: return {**st, "phase": "spawning", "since": now}, [("spawn_new",)]
        if now - st["since"] >= save_s:
            return {"phase": "idle", "retry_at": now + RETRY_H * 3600}, [("alarm", "the old copy wrote no handoff in time; nothing started, nothing closed")]
        return st, []
    if ph == "spawning":
        if obs.get("new_status") in ("done", "idle") and obs.get("new_addr"): return {**st, "phase": "ready", "since": now}, []
        if now - st["since"] >= spawn_s:
            a = [("close", obs["new_addr"])] if obs.get("new_addr") else []
            return {"phase": "idle", "retry_at": now + RETRY_H * 3600}, a + [("alarm", "the fresh copy did not come up in time; closed it, the old copy keeps the role")]
        return st, []
    if ph == "ready":
        if oa is not None and oa < quiet: return st, []      # the owner is typing to the old copy: never cut a chat
        acts = [("rename", obs["old_addr"], "old"), ("rename", obs["new_addr"], "role"), ("retire_old",)]
        return {**st, "phase": "retiring", "promoted_at": now}, acts
    if ph == "retiring":
        saved = obs.get("handoff_mtime") is not None and obs["handoff_mtime"] > st["promoted_at"]
        if saved and not st.get("reread"): st["reread"] = True; acts.append(("tell_new",))
        if saved and obs.get("old_status") in ("done", "idle") and not obs.get("old_busy"):
            acts.append(("close", obs["old_addr"]))
            return {"phase": "idle", "done_at": now}, acts
        if now - st["promoted_at"] >= close_s and now - st.get("alarm_at", 0) >= ALARM_EVERY_H * 3600:
            st["alarm_at"] = now; acts.append(("alarm", "the old copy did not close in time and is still running next to the new one (no silent twins)"))
        return st, acts
    return {}, []

def tick(d):
    """Watchdog glue. d: roles, live{role: addr}, cfg, now, state_file, io = dict(get_status(addr)->str, busy(role, addr)->bool, mtime(role)->float|None, owner_age(role)->min|None, tokens(role)->int|None,
    limit(role), find(name)->addr|None, locked, send(addr, text), spawn(role)->session id|None, rename(addr, name), close(addr), alarm(role, text), record(role, sid), act(role)->str, log(msg), hpy, sd). -> list of log lines."""
    import json
    from pathlib import Path
    cfg = d["cfg"]
    if not enabled(cfg): return []
    io, now, out = d["io"], d["now"], []
    sf = Path(d["state_file"])
    try: allst = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): allst = {}
    ov = allst.setdefault("_overlap", {})
    for role in d["roles"]:
        st = ov.get(role) or {}
        old = io["find"](role) or d["live"].get(role)
        if not old: continue
        new = io["find"](role + "-next") if st.get("phase") in ("spawning", "ready") else (io["find"](role) if st.get("phase") == "retiring" else None)
        if st.get("phase") == "retiring": old, new = io["find"](role + "-old") or old, io["find"](role)
        obs = dict(tokens=io["tokens"](role), limit=io["limit"](role), old_addr=old, old_status=io["status"](old), old_busy=io["busy"](role, old), handoff_mtime=io["mtime"](role),
                   new_addr=new, new_status=io["status"](new) if new else None, owner_age_min=io["owner_age"](role), locked=io.get("locked", False))
        st2, acts = step(st, obs, cfg, now)
        for a in acts:
            k = a[0]
            try:
                if k == "send_old": io["send"](old, save_text(role, io["hpy"], io["sd"]))
                elif k == "spawn_new": st2["new_sid"] = io["spawn"](role)      # spawn returns the new session id: kept in this role's state, never in a global
                elif k == "rename": io["rename"](a[1], role + "-old" if a[2] == "old" else role)
                elif k == "retire_old":
                    if io.get("outgoing"): st2["outgoing"] = io["outgoing"](role, old)      # #3572: the session to archive later, read before the new copy is recorded
                    io["send"](old, retire_text(role, io["hpy"], io["sd"])); io["record"](role, st2.get("new_sid"))
                elif k == "tell_new": io["send"](new, tell_new_text(role, io["hpy"], io["act"](role) if io.get("act") else ""))
                elif k == "close":
                    io["close"](a[1])
                    if st.get("phase") == "retiring" and st.get("outgoing") and io.get("archive_old"): io["archive_old"](role, {**st["outgoing"], "addr": a[1]})      # #3572: the old copy is closed: archive it
                elif k == "alarm": io["alarm"](role, a[1])
            except Exception as e: out.append(f"overlap: {role} action {k} failed ({e!r})")
            out.append(f"overlap: {role} {k}" + (f" ({a[1]})" if k == "alarm" else ""))
        if st2: ov[role] = st2
        else: ov.pop(role, None)
    allst["_overlap"] = ov
    try: sf.parent.mkdir(parents=True, exist_ok=True); sf.write_text(json.dumps(allst), encoding="utf-8")
    except OSError: pass
    for l in out: d["log"](l)
    return out
