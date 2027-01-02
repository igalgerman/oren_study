"""#5068 area (f): the glue of stuck_ladder.py to the live factory: the sources (shared gh cache, state files, `hc ls`; no new GitHub read) and the real actions. Every action calls an EXISTING function
with its own gates (card_now, red_stale's resume, owner_task.restart_tab, a runner pass, msg.py, owner_push); nothing here reviews, bypasses a cap or kills a process, and the only merge is merge.merge_pr for a head the
merge approver approved (its own guard decides again).
W = the watchdog module (its R, log, alarm, windows helpers). Not pure: its actions are checked by test_stuck_wire.py (fake runner, fake tabs) and the step by the watchdog step guard in CI."""
import json, os, re, time
from pathlib import Path

import stuck_ladder as SL

def _tail(R, name, n=14):
    rc, out = R.hc("read", name, "--lines", "40", timeout=30)
    if rc: return None
    lines = [l.rstrip() for l in out.splitlines() if l.strip()]
    return "\n".join(lines[-n:])

def safe_tab(R, tab):
    """'' when text may be sent to this tab now, else why not: a permission dialog is open (the text could answer it), or the tab / its status cannot be read. Read live, right before the send."""
    row = R.hc_json("get", tab, "--json") or {}; row = row.get("terminal") if isinstance(row.get("terminal"), dict) else row
    if not row.get("status"): return "the tab's status could not be read"
    if row["status"] == "blocked": return "a permission dialog is open in the tab"
    tail = _tail(R, tab, 40)
    if tail is None: return "the tab could not be read"
    return "a permission dialog is open in the tab" if SL.ask_of(tail)[0] == "dialog" else ""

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

def gate_text(why, n, since):
    """review of 5082: the merge-gap text of PR n (mergegap_why.json {"pr-<n>": {text, at}}) only when it was written at or after `since` (the PR's head / verdict): never an older head's gate.
    An old plain-text entry has no time: not shown. Pure."""
    v = (why or {}).get(f"pr-{n}")
    return str(v.get("text") or "") if isinstance(v, dict) and float(v.get("at") or 0) >= float(since or 0) else ""

def stats_state(W):
    """mergegap's state file ({} when missing or torn)."""
    try: return json.loads((W.R.RUNS / "mergegap.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def pr_rows(W, gh, now, mem=None, terms=None):
    """The PR rows the rules read: green and reviewed (stall_alarm.waiting + its reason) and red (red_stale.red_of), from the cache only."""
    import stall_alarm as SA, red_stale, merge_ok, owner_q, conflicts, mergegap, stats
    try: cards = [merge_ok.mark_of(q.get("text")) or merge_ok.mark_of(q.get("en")) for q in owner_q.open_list() if isinstance(q, dict)]
    except Exception: cards = None      # not readable: no claim about a card
    owner_prs = [m[0] for m in cards or [] if m]
    held = stats.owner_no_prs(gh.get("prs") or [], stats_state(W))      # #3952: also a 'not now' carried over a merge of main
    def card(p): return None if cards is None else (p["number"], p.get("headRefOid")) in {tuple(m) for m in cards if m}
    def labels(p): return [l.get("name") if isinstance(l, dict) else l for l in p.get("labels") or []]
    R = W.R; rows, mem = [], mem if mem is not None else {}
    previous = mem.get("ready_since", {})
    current = {}

    def last(p):
        # Resume info can compare Git histories. Reuse only the derived age
        # input, and retry periodically even if the cached PR has not changed.
        n = p["number"]
        old = current.get(n) or previous.get(n)
        if old and 0 <= now - old[0] < 180 and p == old[1]:
            current[n] = old
            return old[2]
        t = max([SA.iso(p.get("createdAt"))] + [SA.iso(c.get("committedDate")) for c in p.get("commits") or []])
        try: t = max(t, mergegap._ready_since(p, R.pr_resume_info(p))[1])
        except Exception: return t
        if p.get("headRefOid") and p.get("updatedAt") and not p.get("comments_cut"):
            current[n] = now, p, t       # the shared snapshot is read-only
        return t
    try: why = json.loads((R.RUNS / "mergegap_why.json").read_text(encoding="utf-8"))      # the text MERGE-GAP used to alarm with (watchdog.merge_gap_note): which gate holds the PR
    except (OSError, ValueError): why = {}
    try: snap = {str(r["pr"]): r.get("reason") for r in json.loads((R.RUNS / "mergegap_prs.json").read_text(encoding="utf-8")).get("rows") or []}
    except (OSError, ValueError): snap = {}
    def approved(p):      # the merge approver approved exactly this head (one PR read at most every 10 min per head, only for a Tier R PR)
        n, h = p["number"], p.get("headRefOid") or ""
        tier_r = bool({"owner-merge", "no-automerge"} & set(labels(p))) or bool(R.tier_r_files(p.get("files")))
        if not tier_r or not h: return False
        old = mem.setdefault("appr", {}).get(n)
        if old and old[0] == h and now - old[1] < 600: return old[2]
        try: v = bool(R._approved_for(n, h, R.pr_issues(p.get("body"))))
        except Exception: v = False
        mem["appr"][n] = (h, now, v); return v
    for p in SA.waiting(gh.get("prs")):
        n = p["number"]; ap = approved(p); since = last(p)
        rows.append({"n": n, "kind": "green", "reason": SA.reason(p, owner_prs), "since": since, "labels": labels(p), "issue": conflicts.issue_of(p), "head": p.get("headRefOid"), "owner_no": n in held,
                     "approved": ap, "card": card(p), "gate": " ".join(str(gate_text(why, n, since) or snap.get(str(n)) or "").split())[:240]})
    try:      # a review start that was refused or failed (token ceiling, lane cap): the head was tried (review_gap.json), nothing logged, nothing pending, no review window
        import hand_review, review_log, merge_rules
        try: seen = json.loads((R.RUNS / "review_gap.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): seen = {}
        pend, gone = hand_review.live(R.RUNS, now), hand_review.dead(R.RUNS, now)      # #5927: by PR AND head; a start past the timeout is no longer pending
        judged = {(r.get("pr"), r.get("head")) for r in review_log.rows(R.RUNS) if r.get("kind") in ("gate", "carry") or r.get("verdict") in review_log.COVERED + ("fix",)}
        live = {t.get("name") for t in terms or [] if t.get("state") == "live"}
        for p in gh.get("prs") or []:
            n, h = p["number"], p.get("headRefOid") or ""
            timed_out = (n, h) in gone
            if p.get("state") != "OPEN" or p.get("isDraft") or not (timed_out or seen.get(str(n)) == h) or (n, h) in pend or not merge_rules.green(p) or set(labels(p)) & {"owner-merge", "no-automerge", "keep-owner"}: continue
            if ((n, h) in judged if timed_out else review_log.logged(n, h, R.RUNS)) or f"review-{conflicts.issue_of(p)}" in live: continue
            rows.append({"n": n, "kind": "refused", "since": None, "labels": labels(p), "issue": conflicts.issue_of(p), "head": h, "owner_no": n in held})
    except Exception: pass
    for p in gh.get("prs") or []:
        r = red_stale.red_of(p)
        if r: rows.append({"n": p["number"], "kind": "red", "since": last(p) if r[3] else None, "labels": labels(p), "issue": r[0], "head": r[2], "red": r[1], "owner_no": p["number"] in held,
                           "fix_busy": W.R.FileLock(f"issue-{r[0]}").held_by_other() or __import__("fixlock").running(r[0], r[2])})      # #6546: a fix round started by hand holds only its fix lock
    mem["ready_since"] = current
    return rows

def cards_now(now):
    """The issue numbers with an open owner card or owner question (label_rules.open_cards), None when either list is unknown. The labels rule and the tree check read the same set."""
    try:
        import label_rules, owner_todo, parked
        return label_rules.open_cards(owner_todo.open_snapshot(now), parked.owner_q_issues())
    except Exception: return None

def first_seen_since(runs):
    """label_rules' {(n, label): epoch} from .runs/label_first_seen.json (label_state keeps it)."""
    try: st = json.loads((Path(runs) / "label_first_seen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return {(int(k.split("|")[0]), k.split("|")[1]): v for k, v in st.items()} if isinstance(st, dict) else {}

def label_state(W, gh, now):
    """Area c's rule (label_rules.findings): `manual` with no open owner card, `later` over 7 days. The cards list unknown (to-do snapshot or owner questions unreadable) = no claim (None).
    The first time a label was seen is kept in .runs/label_first_seen.json (label_rules.first_seen). -> {manual_no_card: [{n}], later_old: [{n}]} or None."""
    try:
        import label_rules
        cards = cards_now(now)
        if cards is None or not gh: return None
        p = W.R.RUNS / "label_first_seen.json"
        try: st = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): st = {}
        st = label_rules.first_seen(st if isinstance(st, dict) else {}, gh.get("open") or [], now)
        try: p.write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass
        since = {(int(k.split("|")[0]), k.split("|")[1]): v for k, v in st.items()}
        out = label_rules.findings(gh.get("open") or [], cards, now, since)
        labs = {i["number"]: [l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []] for i in gh.get("open") or []}      # for the SAFETY labels (guard_of)
        rows = lambda rule: [{"n": x["n"], "since": None, "labels": labs.get(x["n"], [])} for x in out if x["rule"] == rule]
        return {"manual_no_card": rows(label_rules.RULE_MANUAL), "later_old": rows(label_rules.RULE_LATER)}
    except Exception: return None

def sources(W, now, mem, workers_only=False):
    """What build_facts reads. workers_only (#6061): only the sources of the worker rules; the others are None or empty (= no claim), so two machines never act on the same PR, label or role."""
    R = W.R
    import startup, freeze, owner_task as OT, owner_q, recover, stuck as SK
    gh = startup._cache()
    try: working = None if workers_only else json.loads((R.RUNS / "working.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): working = None
    terms = terminals(R); idle = idle_for(mem.setdefault("idle", {}), terms, now)
    for t in terms or []: t["idle_s"] = idle.get(t.get("name"), 0)
    gv = R.governor_now(now)
    try: qs = owner_q.open_list()
    except Exception: qs = None
    try: st = json.loads((R.RUNS / SK.STATE.name).read_text(encoding="utf-8")).get("repushed") or []
    except (OSError, ValueError): st = []
    cards = None if qs is None or workers_only else [{"ref": q.get("window") or q.get("source") or q.get("key"), "key": q.get("key"), "age_s": SK._age_h(q, now) * 3600, "reminded": q.get("key") in st} for q in qs]
    def progress(n):
        p = OT.progress_path(n)
        try: return OT._progress_text(n), os.path.getmtime(p)
        except OSError: return None, None
    roles = None
    wait = SL.limit_s("question", SL.rules_of(R.CFG))      # None = the rule is off: no tab is read
    if terms is not None and not workers_only:
        import inspector_off
        roles = []; away = inspector_off.away()      # #6835: a role that is silent on purpose asks nothing
        for t in terms if wait is not None else ():
            role = recover.control_role(t) if t.get("state") == "live" else None
            if role and role not in away and (t.get("status") == "blocked" or (t.get("status") in ("idle", "done") and t.get("idle_s", 0) >= wait)):
                tail = _tail(R, t.get("address") or role)
                if tail is not None: roles.append({"name": role, "status": t.get("status"), "idle_s": t.get("idle_s", 0), "tail": tail, "addr": t.get("address") or role})
    prs = pr_rows(W, gh, now, mem, terms) if gh and not workers_only else []
    labels = None if workers_only else label_state(W, gh, now)
    import tree_check as TC
    return {"only": ("idle", "stalled") if workers_only else None, "tree": None if workers_only else TC.load_state(R.RUNS, now), "gh": gh, "working": working, "terms": terms, "workers": (OT._load(R.RUNS).get("workers") or []) if gh else [], "progress": progress,
            "asked": W.asked_issues(qs) if qs is not None else None, "allowed": gv["lanes"], "waiting": "budget zero" if gv.get("budget_zero") else "governor stop" if gv.get("stop") or gv.get("limit_hit") else "",
            "cards": cards, "roles": roles, "frozen": freeze.is_frozen(R.RUNS), "labels": labels,
            "prs_green": [r for r in prs if r["kind"] == "green"], "prs_red": [r for r in prs if r["kind"] in ("red", "refused")]}

TREE_RETRY_S = 3600      # the second repair of one issue only after an hour
_TRIED = {}      # used only when the caller keeps no memory (W.mem): a test, or a hand run

def acts(W, now):
    """rung name -> fn(finding) -> (ok, one line). ok None = could not act safely."""
    R = W.R
    def say(f, text):
        import owner_task as OT
        if (why := safe_tab(R, f["tab"])): return None, f"nothing sent: {why}"
        rc = R.hc(*OT.follow_up_cmd("hc", f["issue"], text)[1:], timeout=30)[0]; return rc == 0, f"hc send to the tab rc={rc}"      # the terminal seam, like every other send
    def cont(f):
        import owner_task as OT
        return say(f, OT.CONTINUE)
    def status(f):
        return say(f, "Status check from the watchdog: no commit, PR or progress-file change for a while. Update your progress file now (done, in progress, next) and go on; if you wait for the owner, ask through owner_q.")
    def restart(f):
        import owner_task as OT, recover, term_adapter
        if (why := safe_tab(R, f["tab"])): return None, f"not restarted: {why}"
        row = R.hc_json("get", f["tab"], "--json") or {}; row = row.get("terminal") if isinstance(row.get("terminal"), dict) else row
        busy = recover.busy_reason(f["item"], str(row.get("status") or ""), "", _tail(R, f["tab"], 40) or "", R.CFG.get("handoff_busy_patterns", recover.DEFAULT_BUSY_PATTERNS))
        if busy: return None, f"not restarted: {busy}"      # never a tab with background work or one that is working
        ok, why = OT.restart_tab(term_adapter.CMD, f["issue"], row, lambda c: R.hc(*c[1:], timeout=60)[0])      # #5363: the terminal seam, like the watchdog (#4998)
        return ok, "restarted from its progress file" if ok else f"restart failed: {why}"
    def settle(f):      # the review log first: a PASS that is not logged yet is no review for the merge guard (PR 5071, 21 Dec); hand_review.settle_pending runs only inside review_gap_tick
        import hand_review
        rc, out = R.gh("pr", "view", str(f["pr"]), "--json", "comments,headRefOid")
        if rc: return "review log not read"
        d = json.loads(out); k = hand_review.settle(f["pr"], d.get("comments") or [], head_now=d.get("headRefOid") or "", runs=R.RUNS)
        return f"review log settled ({k} row(s))" if k else "review log: nothing to settle"
    def merge_gate(f):
        import card_now, io, contextlib
        try: first = settle(f)
        except Exception as e: first = f"settle failed: {type(e).__name__}"
        if f.get("approved"):      # the merge approver approved this head: the existing merge function; its own guard decides again (head pinned), nothing is loosened
            import merge
            code, line_ = merge.merge_pr(str(f["pr"]), sha=f["head"])      # exactly the head the approver approved: a newer push is refused
            return code == 0, f"{first}; merge.merge_pr: " + " ".join(str(line_).split())[:160]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = card_now.main([str(f["pr"])])
        return rc == 0, f"{first}; " + (" ".join(buf.getvalue().split())[:140] or f"card_now rc={rc}")
    def fix_round(f):
        if f.get("prkind") == "refused":      # the review start was refused or failed: clear the head's review-gap mark; review_gap_tick starts the review again through its own start (claim, cap, skip rules stay)
            p = R.RUNS / "review_gap.json"
            try:
                d = json.loads(p.read_text(encoding="utf-8")); had = d.pop(str(f["pr"]), None); p.write_text(json.dumps(d), encoding="utf-8")      # review_gap_tick re-reads the file before it saves (review of 5082): this clear is kept
            except (OSError, ValueError): return False, "review_gap.json not readable"
            return had is not None, "cleared its review-gap mark: the existing review start runs again on its next pass" if had else "no review-gap mark to clear"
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
        return None, "the inbox owns wait releases (#6445)"
    def line(f):
        import msg
        t = f"STUCK {f['item']} ({f['rule']}): {f['why']}. Next: {f['next']}. Run: `{f.get('cmd')}`. (watchdog ladder #5068; it will not ask again)"
        desk = "inbox" if f["rule"] in ("held", "chain") else "orchestrator"
        r = msg.send("watchdog", desk, "ALARM", t)
        return r.get("rc") == 0, f"line sent to {desk} (msg {r.get('id')})"
    def remind(f):
        if f.get("reminded"): return True, "already reminded by the 4 h reminder of stuck.py: no second push"
        import owner_push
        ok = owner_push.send(f"⏰ תזכורת (#5068): כרטיס {f['item']} ממתין לתשובה מעל 24 שעות. לא חוסם דבר.", silent=True)
        return bool(ok), "reminder through owner_push (console notice)"
    def reply(f):
        import msg
        if (why := safe_tab(R, f["tab"])): return None, f"nothing sent: {why}"
        r = msg.send("watchdog", f["item"], "ALARM", SL.reply_text(f))
        return r.get("rc") == 0, f"one message to {f['item']} (nothing approved)"
    def tree_fix(f):
        """The automatic part of the tree rule: a closed / missing blocker number off its line (blocker_hygiene.clean, its live read of every number), a missing lane or model label (the filing rule's defaults), `needs-triage` on an issue with no state."""
        import blocker_hygiene as BH, tree_check as TC
        fault = f.get("fault")
        tried = (getattr(W, "mem", None) if isinstance(getattr(W, "mem", None), dict) else _TRIED).setdefault("tree_tried", {})      # review of 5089: {"fault:n": [tries, last]}: at most 2 per issue, 1 h apart
        for k in [k for k, t in tried.items() if now - (t[1] if isinstance(t, list) and len(t) > 1 else 0) > 86400]: tried.pop(k)      # review of 5332: a fault back after a day gets its repairs again
        def may(e):
            t = tried.get(f"{fault}:{e['n']}") or [0, 0]
            return t[0] < 2 and (not t[0] or now - t[1] >= TREE_RETRY_S)
        fix = [e for e in f.get("fix") or [] if may(e)][:5]
        if not fix:
            if any((tried.get(f"{fault}:{e['n']}") or [0])[0] < 2 for e in f.get("fix") or []): return None, "every issue left was just tried: its second repair waits for its hour", "wait"      # review of 5332: no try of the item
            return None, "every issue of this fault had its repairs (2 each): nothing left to try"
        for e in fix: t = tried.setdefault(f"{fault}:{e['n']}", [0, 0]); t[0] += 1; t[1] = now
        def progress(res): return (*res, "progress") if res[0] else res      # a repair that changed something is no try of the class item: the rest of the class gets its turn
        def read(n):
            rc, out = R.gh("issue", "view", str(n), "--json", "state,body,labels")
            try: return json.loads(out) if rc == 0 else None
            except ValueError: return None
        def say(n, t): R.gh("issue", "comment", str(n), "--body", "Runner (#5068 task tree): " + t)
        if fault in ("blocker-closed", "blocker-missing"):
            import tempfile
            gone = {b for e in fix for b in e.get("blockers") or []} if fault == "blocker-missing" else set()
            def read2(n): return {"state": "CLOSED", "body": "", "labels": []} if n in gone else read(n)      # a number a live read already found missing counts as gone
            def write(n, body):
                with tempfile.TemporaryDirectory(prefix="tree-") as d:      # review of 5093: the folder goes with the edit
                    p = Path(d) / "body.md"; p.write_text(body, encoding="utf-8", newline="\n")
                    return R.gh("issue", "edit", str(n), "--body-file", str(p))[0] == 0
            def note(n, t):      # review of 5089: a number GitHub does not know is "no such issue", never "closed"
                say(n, t.replace(" closed, so removed", " is no such issue (GitHub: not found or deleted), so removed") if fault == "blocker-missing" else t)
            done = BH.clean({e["n"]: e.get("blockers") or [] for e in fix}, read2, write, note, W.log)
            return progress((bool(done), f"cleaned the 'Blocked by' line of {', '.join(f'#{n}' for n in done)}" if done else "nothing was cleaned (the live read says not closed, the issue is `blocked` (ticket_groom owns it), or the edit failed)"))
        add = {}
        for e in fix:
            if fault == "no-state": add[e["n"]] = [TC.TRIAGE]
            elif fault == "ready-unpickable" and e.get("need"):
                i = read(e["n"]) or {}
                if "area:game" in BH.names(i) or "game" in BH.names(i): continue      # a game issue: core or pack is a judgement (the core limit), the line decides
                import sys as _s; _s.path.insert(0, str(Path(__file__).resolve().parents[1])); import file as F
                have = sorted(BH.names(i)); new = [x for x in F.with_defaults(have, re.findall(r"[\w./-]+\.\w+", i.get("body") or "")) if x not in have and (x in F.LANES or x.startswith("model:"))]
                if new: add[e["n"]] = new
        if not add: return None, "no safe automatic edit for these issues"
        done = []
        for n, labs in sorted(add.items())[:5]:
            if R.gh("issue", "edit", str(n), "--add-label", ",".join(labs))[0] == 0: say(n, f"added {', '.join(labs)} (the tree check found it outside the tree; the labels are the filing rule's defaults, remove them if wrong)."); done.append(n)
        return progress((bool(done), f"labels added to {', '.join(f'#{n}' for n in done)}" if done else "gh edit failed"))
    def tree_fix_cut(f):      # review of 5351 round 2 (live 23 Dec 02:20): a repair cut with the watchdog step (its commands skipped) is no try of any issue
        store = (getattr(W, "mem", None) if isinstance(getattr(W, "mem", None), dict) else _TRIED).setdefault("tree_tried", {}); before = {k: list(v) for k, v in store.items()}
        res = tree_fix(f); after = {k: list(v) for k, v in store.items()}
        tried_now = [k for k, v in after.items() if not k.startswith("cut|") and before.get(k) != v]
        if not res[0] and getattr(R, "step_cancelled", lambda: False)():
            store.clear(); store.update(before)
            for k in tried_now:      # review of 5351 round 3: the first cut is no try of the issue; cut again in a row, that try stays (an issue always cut still runs out of tries)
                if "cut|" + k in before: store[k] = after[k]; store.pop("cut|" + k, None)
                else: store["cut|" + k] = [1, now]
            return None, "the watchdog step was cut while it ran: no try, it runs again on the next pass", "wait"
        for k in tried_now: store.pop("cut|" + k, None)
        return res
    return {"tree_fix": tree_fix_cut, "continue": cont, "status": status, "restart": restart, "merge_gate": merge_gate, "fix_round": fix_round, "pass": run_pass, "unpark": unpark, "line": line, "remind": remind, "reply": reply}

def note_on_item(W):
    """The one line ON the item: a comment on its issue / PR (gh write, at most 2 per item)."""
    def note(f, line):
        n = f.get("pr") or f.get("issue")
        if n: W.R.gh("issue" if not f.get("pr") else "pr", "comment", str(n), "--body", "Runner (#5068 stuck ladder): " + line.split(" stuck ladder ", 1)[-1])
    return note
