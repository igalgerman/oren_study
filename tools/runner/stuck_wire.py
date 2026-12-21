"""#5068 area (f): the glue of stuck_ladder.py to the live factory: the sources (shared gh cache, state files, `hc ls`; no new GitHub read) and the real actions. Every action calls an EXISTING function
with its own gates (card_now, red_stale's resume, owner_task.restart_tab, a runner pass, msg.py, owner_push); nothing here merges, reviews, bypasses a cap or kills a process.
W = the watchdog module (its R, log, alarm, windows helpers). Not pure: it is checked by test_stuck_ladder.py's contract tests and by the watchdog step guard in CI."""
import json, os, re, time
from pathlib import Path

import stuck_ladder as SL

def _tail(R, name, n=14):
    rc, out = R.hc("read", name, "--lines", "40", timeout=30)
    if rc: return None
    lines = [l.rstrip() for l in out.splitlines() if l.strip()]
    return "\n".join(lines[-n:])

def terminals(R):
    """hc ls -> [terminal rows] or None (herdr unreadable)."""
    rc, out = R.hc("ls", "--json", timeout=30)
    if rc: return None
    try: return json.loads(out.strip().splitlines()[-1]).get("terminals", [])
    except Exception: return None

def idle_for(mem, terms, now):
    """First-seen idle clock per tab (herdr gives no idle time here): {name: seconds idle}; a tab that works again starts a new stretch."""
    live = {t.get("name"): t for t in terms or [] if t.get("state") == "live"}
    for n, t in live.items():
        if t.get("status") in ("idle", "done"): mem.setdefault(n, now)
        else: mem.pop(n, None)
    for n in [k for k in mem if k not in live]: mem.pop(n)
    return {n: now - v for n, v in mem.items()}

def pr_rows(W, gh, now):
    """The PR rows the rules read: green and reviewed (stall_alarm.waiting + its reason) and red (red_stale.red_of), from the cache only."""
    import stall_alarm as SA, red_stale, merge_ok, owner_q, conflicts
    try: cards = [merge_ok.mark_of(q.get("text")) or merge_ok.mark_of(q.get("en")) for q in owner_q.open_list() or [] if isinstance(q, dict)]
    except Exception: cards = []
    owner_prs, held = [m[0] for m in cards if m], set()
    for p in gh.get("prs") or []:
        try:
            if p.get("state") == "OPEN" and (n := merge_ok.noted(p.get("number"), p.get("headRefOid") or "")) and owner_q.refusal(n.get("answer")): held.add(p["number"])
        except Exception: pass
    def labels(p): return [l.get("name") if isinstance(l, dict) else l for l in p.get("labels") or []]
    def last(p): return max([SA.iso(p.get("createdAt"))] + [SA.iso(c.get("committedDate")) for c in p.get("commits") or []])
    rows = []
    for p in SA.waiting(gh.get("prs")):
        rows.append({"n": p["number"], "kind": "green", "reason": SA.reason(p, owner_prs), "since": last(p), "labels": labels(p), "issue": conflicts.issue_of(p), "head": p.get("headRefOid"), "owner_no": p["number"] in held})
    for p in gh.get("prs") or []:
        r = red_stale.red_of(p)
        if r: rows.append({"n": p["number"], "kind": "red", "since": r[3] or None, "labels": labels(p), "issue": r[0], "head": r[2], "red": r[1], "owner_no": p["number"] in held,
                           "fix_busy": W.R.FileLock(f"issue-{r[0]}").held_by_other()})
    return rows

def sources(W, now, mem):
    R = W.R
    import startup, freeze, owner_task as OT, owner_q, recover, stuck as SK
    gh = startup._cache()
    try: working = json.loads((R.RUNS / "working.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): working = None
    terms = terminals(R); idle = idle_for(mem, terms, now)
    for t in terms or []: t["idle_s"] = idle.get(t.get("name"), 0)
    gv = R.governor_now(now)
    try: qs = owner_q.open_list()
    except Exception: qs = None
    try: st = json.loads((R.RUNS / SK.STATE.name).read_text(encoding="utf-8")).get("repushed") or []
    except (OSError, ValueError): st = []
    cards = None if qs is None else [{"ref": q.get("window") or q.get("source") or q.get("key"), "key": q.get("key"), "age_s": SK._age_h(q, now) * 3600, "reminded": q.get("key") in st} for q in qs]
    def progress(n):
        p = OT.progress_path(n)
        try: return OT._progress_text(n), os.path.getmtime(p)
        except OSError: return None, None
    roles = None
    if terms is not None:
        roles = []
        for t in terms:
            role = recover.control_role(t) if t.get("state") == "live" else None
            if role and (t.get("status") == "blocked" or (t.get("status") in ("idle", "done") and t.get("idle_s", 0) >= 600)):
                tail = _tail(R, t.get("address") or role)
                if tail is not None: roles.append({"name": role, "status": t.get("status"), "idle_s": t.get("idle_s", 0), "tail": tail, "addr": t.get("address") or role})
    prs = pr_rows(W, gh, now) if gh else []
    hooks = {}
    for k, mods in (("groom", ("groom", "groom_events")), ("labels", ("label_lint", "task_hygiene"))):      # areas b and c publish stuck_state(gh_cache, now) -> dict | None; none yet = not known = no claim
        hooks[k] = None
        for m in mods:
            try:
                mod = __import__(m); fn = getattr(mod, "stuck_state", None)
                if fn: hooks[k] = fn(gh, now); break
            except Exception: pass
    return {"gh": gh, "working": working, "terms": terms, "workers": (OT._load(R.RUNS).get("workers") or []) if gh else [], "progress": progress,
            "asked": W.asked_issues(qs) if qs is not None else None, "allowed": gv["lanes"], "waiting": "budget zero" if gv.get("budget_zero") else "governor stop" if gv.get("stop") or gv.get("limit_hit") else "",
            "cards": cards, "roles": roles, "frozen": freeze.is_frozen(R.RUNS), **hooks,
            "prs_green": [r for r in prs if r["kind"] == "green"], "prs_red": [r for r in prs if r["kind"] == "red"]}

def acts(W, now):
    """rung name -> fn(finding) -> (ok, one line). ok None = could not act safely."""
    R = W.R; hc = os.environ.get("HC", "hc")
    def say(f, text):
        import owner_task as OT
        rc = R.hc(*OT.follow_up_cmd("hc", f["issue"], text)[1:], timeout=30)[0]; return rc == 0, f"hc send to the tab rc={rc}"      # the terminal seam, like every other send
    def cont(f):
        import owner_task as OT
        return say(f, OT.CONTINUE)
    def status(f):
        return say(f, "Status check from the watchdog: no commit, PR or progress-file change for a while. Update your progress file now (done, in progress, next) and go on; if you wait for the owner, ask through owner_q.")
    def restart(f):
        import owner_task as OT, recover
        row = R.hc_json("get", f["tab"], "--json") or {}; row = row.get("terminal") if isinstance(row.get("terminal"), dict) else row
        busy = recover.busy_reason(f["item"], str(row.get("status") or ""), "", _tail(R, f["tab"], 40) or "", R.CFG.get("handoff_busy_patterns", recover.DEFAULT_BUSY_PATTERNS))
        if busy: return None, f"not restarted: {busy}"      # never a tab with background work or one that is working
        ok, why = OT.restart_tab(hc, f["issue"], row, lambda c: R.run(c, timeout=60)[0])
        return ok, "restarted from its progress file" if ok else f"restart failed: {why}"
    def merge_gate(f):
        import card_now
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = card_now.main([str(f["pr"])])
        return rc == 0, " ".join(buf.getvalue().split())[:180] or f"card_now rc={rc}"
    def fix_round(f):
        import red_stale
        io_ = red_stale.real_io(R.gh, W.log, W.tell)
        if not f.get("issue") or not io_.resume(f["issue"], "fix", f.get("red") or "", f.get("head") or ""): return False, "the fix round could not be queued (issue held / manual / unreadable)"
        try:      # red_stale's own 6 h rule counts from this pickup, not from nothing (one actor)
            p = R.RUNS / "red_stale.json"; d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
            d.setdefault("prs", {})[str(f["pr"])] = {"head": f.get("head"), "at": now}; p.write_text(json.dumps(d), encoding="utf-8")
        except (OSError, ValueError): pass
        return True, "fix round queued from the red review"
    def run_pass(f):
        if R.FileLock("pass").held_by_other(): return None, "a pass is already running"
        rc, out = R.spawn_out([]); return rc == 0, f"runner pass started (rc {rc}); {f['why'][:120]}"
    def unpark(f):
        if f.get("bare") and f.get("issue"):
            rc = R.gh("issue", "edit", str(f["issue"]), "--remove-label", "blocked")[0]
            return rc == 0, "removed the bare `blocked` label (no written reason: it holds nothing by the daily rule)"
        return line(f)
    def line(f):
        import msg
        t = f"STUCK {f['item']} ({f['rule']}): {f['why']}. Next: {f['next']}. (watchdog ladder #5068; it will not ask again)"
        r = msg.send("watchdog", "orchestrator", "ALARM", t); return r.get("rc") == 0, f"line sent to the orchestrator (msg {r.get('id')})"
    def remind(f):
        if f.get("reminded"): return True, "already reminded by the 4 h reminder of stuck.py: no second push"
        import owner_push
        ok = owner_push.send(f"⏰ תזכורת (#5068): כרטיס {f['item']} ממתין לתשובה מעל 24 שעות. לא חוסם דבר.", silent=True)
        return bool(ok), "reminder through owner_push (console notice)"
    def rerun(f):
        try:
            import groom; fn = getattr(groom, "rerun_once", None)
            if fn: return fn(now)
        except Exception as e: return False, f"{type(e).__name__}: {e}"[:150]
        return None, "no re-run action published by the groomer yet (area b)"
    def reply(f):
        import msg
        r = msg.send("watchdog", f["item"], "ALARM", SL.reply_text(f, R.CFG.get("stuck", {}).get("allow") or SL.DEFAULTS["allow"]))
        return r.get("rc") == 0, f"one message to {f['item']} ({'allow list: ' + f['action'] if f.get('action') else 'nothing approved'})"
    return {"continue": cont, "status": status, "restart": restart, "merge_gate": merge_gate, "fix_round": fix_round, "pass": run_pass, "unpark": unpark, "line": line, "remind": remind, "rerun": rerun, "reply": reply}

def note_on_item(W):
    """The one line ON the item: a comment on its issue / PR (gh write, at most 2 per item)."""
    def note(f, line):
        n = f.get("pr") or f.get("issue")
        if n: W.R.gh("issue" if not f.get("pr") else "pr", "comment", str(n), "--body", "Runner (#5068 stuck ladder): " + line.split(" stuck ladder ", 1)[-1])
    return note
