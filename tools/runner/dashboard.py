"""Factory numbers as plain text (#142, #169), on demand, always fresh; `gather()` is also the model the journal's forecast reads (console_now.build_model).
The HTML page is gone (#5696): the owner reads the console and the panel.
Usage: python3 tools/runner/dashboard.py --text   the numbers as plain text (for a terminal / the orchestrator)
Every number is measured from GitHub (issues, PRs) or the runner's own records (.runs/stats.jsonl, runner.log);
estimates are marked with ≈ and show a range and what they are based on."""
import calendar, json, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import runner as R          # gh(), blockers(), CFG
import stats as S           # pipeline timings from stats.jsonl
import trends as T          # stuck reasons from runner.log
import causes as CA       # #2526: sent-back split
import remote as RM         # cloud lanes (#136)
import parked as PK         # #282: batch members, manual, later
import no_lane as NL        # #5344: what is a task
import stuck as SK          # #280: leftovers = open issues with no live state
import usage_monitor as UM
import usage_entities as UE   # #708: usage per entity
import tester as TS         # #618: bugs found by the tester vs by the owner
import doublework as DW     # #843: double work count
import prio_ladder as PL     # #5720: the one ladder
import runner_rungs as RR

STATES = [("running", "Running"), ("ready", "Can start now"), ("waiting", "Waits for another task"), ("needs_you", "Waits for you"), ("later", "Later")]   # #5344: the only five; they add up to the task total
STEP = {"start": "building", "worker_done": "in review", "review_fix": "fixing review notes", "fix_done": "in review",
        "review_pass": "merging (CI)", "resolve": "resolving a conflict", "merged": "deploying"}

def epoch(iso):
    try: return calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError): return None

def state_of(i, open_nums, bm=None, left=None):
    """One of the five groups of STATES."""
    l = set(i["labels"])
    if "in-progress" in l: return "running"
    if "ready-for-human" in l: return "needs_you"
    if {"blocked", "verifying", "stuck", "waiting-owner", "auto-wait"} & set(l) or any(b != i["number"] and b in open_nums for b in R.blockers(i.get("body"))): return "waiting"
    if "ready-for-agent" in l and not NL.no_lane(l) and not l & {"later", "needs-info"}: return "ready"
    if PK.batch_holds((bm or {}).get(i["number"]), open_nums): return "waiting"
    return "later"

def why_of(i, state, open_nums, bm, left):
    """#5344: one plain line for a task that does not run and cannot start: why and for what."""
    l, n = set(i["labels"]), i["number"]
    if state == "needs_you": return "waits for you"
    if state == "waiting":
        bl = [b for b in R.blockers(i.get("body")) if b != n and b in open_nums]
        if bl: return "after #" + ", #".join(map(str, bl))
        return f"waits inside batch #{bm[n]['number']}" if PK.batch_holds(bm.get(n), open_nums) else "marked blocked, no open blocker named"
    if state == "later":
        if NL.is_owner_step(l): return "your manual step, no card yet"
        if NL.is_hand_work(l): return "hand work outside the lanes"
        if "later" in l: return "put off on purpose"
        if "needs-info" in l: return "waits for more information"   # #5414: as on the board, not "waits for you"
        return "not triaged yet" if left is None or n in left else "put aside with a reason"
    return ""

def prio_of(i):
    return next((p for p in ("P0", "P1", "P2", "P3") if p in i["labels"]), "-")

def dur(sec):
    if sec is None: return "-"
    m = sec / 60
    return f"{m:.0f} min" if m < 90 else (f"{m / 60:.1f} h" if m < 48 * 60 else f"{m / 1440:.1f} days")

def forecast(open_n, closed_ts, opened_ts, now, history_h):
    """Pure: how long until `open_n` issues are done, as a range from the measured rates (per hour) over 6 h and 24 h.
    Net rate = closed minus newly opened. -> rates, 'net' [fast, slow] hours (None = not shrinking), 'gross' = if nothing new came in."""
    def rate(ts, h): return sum(1 for t in ts if t and t > now - h * 3600) / min(h, max(history_h, 1))
    c6, c24, o6, o24 = rate(closed_ts, 6), rate(closed_ts, 24), rate(opened_ts, 6), rate(opened_ts, 24)
    nets = [x for x in (c6 - o6, c24 - o24) if x > 0]
    gross = [x for x in (c6, c24) if x > 0]
    return {"c6": c6, "c24": c24, "o6": o6, "o24": o24,
            "net": [open_n / x for x in sorted(nets, reverse=True)] if nets else None,
            "gross": [open_n / x for x in sorted(gross, reverse=True)] if gross else None}

def model(issues, prs, events, now, log_text="", cloud=(), qnums=frozenset(), owner_state=None, usage_hist=()):
    """Pure: everything the text and the forecast show. issues/prs as gh JSON (labels as names), events from stats.jsonl,
    cloud = rows of remote.cloud() (#136), qnums = issue numbers with an open owner question (#280)."""
    every = [i for i in issues if i["state"] == "OPEN"]
    open_nums = {i["number"] for i in every}
    pend = R.pending_nums(every)   # #465: same rule as select(): an open 'later' blocker counts as done
    issues = [i for i in issues if NL.is_task(i)]      # #5344: every number below counts tasks only
    op = [i for i in issues if i["state"] == "OPEN"]
    closed_at = {i["number"]: epoch(i.get("closedAt")) for i in issues if i["state"] == "CLOSED"}
    created = {i["number"]: epoch(i.get("createdAt")) for i in issues}
    bm = PK.batch_map(issues)
    eff, marks = RR.raised_of(every), PL.project_marks()      # #5720
    rung = RR.ladder(every, eff, marks)
    left = [i["number"] for i in SK.leftovers(issues, [p for p in prs if p.get("state") == "OPEN"], set(qnums), now)]
    rows = sorted(({"n": i["number"], "title": i["title"], "state": state_of(i, pend, bm, set(left)), "prio": prio_of(i), "rung": PL.rung_name(i["labels"], rung[i["number"]]),
                    "batch": bm[i["number"]]["number"] if i["number"] in bm else None,
                    "age_h": (now - (created[i["number"]] or now)) / 3600,
                    "blockers": [b for b in R.blockers(i.get("body")) if b in pend and b != i["number"]]} for i in op),
                  key=lambda r: (rung[r["n"]], r["prio"], r["n"]))
    for r in rows:
        if rung[r["n"]] == 5 and r["state"] == "ready": r["state"] = "later"
    by_issue = {i["number"]: i for i in op}
    for r in rows: r["why"] = "nice to have: no worker starts it" if rung[r["n"]] == 5 and r["state"] == "later" else why_of(by_issue[r["n"]], r["state"], pend, bm, set(left))
    by_rung = {w: sum(r["rung"] == w for r in rows) for w in (*PL.RUNGS.values(), PL.FAST_LANE)}
    by_state = {k: [r for r in rows if r["state"] == k] for k, _ in STATES}
    by_prio = {p: sum(r["prio"] == p for r in rows) for p in ("P0", "P1", "P2", "P3", "-")}
    within = lambda t, h: t is not None and t > now - h * 3600
    can = {i["number"] for i in issues if "canary" in i["labels"]}      # #538: canary runs are counted on their own
    is_can = lambda p: any(p.get("headRefName") == f"lane/{n}" or RM.fixes(p.get("body"), n) for n in can)
    can_merged = [epoch(p.get("mergedAt")) for p in prs if p.get("mergedAt") and is_can(p)]
    merged = [epoch(p.get("mergedAt")) for p in prs if p.get("mergedAt") and not is_can(p)]
    first = min([c for c in created.values() if c] + [now])
    history_h = (now - first) / 3600
    # how the work really gets done (24 h, the runner's own records)
    ev24 = [e for e in events if e.get("ts", 0) > now - 86400]
    ev_nc = [e for e in events if e.get("issue") not in can]   # #538: canaries apart
    fn = S.finish_numbers(ev_nc, now, prs, owner_state or {})  # #2829: the same function as the watchdog alarm
    finished, started, by_alone, waiting_owner = fn["finished"], fn["started"], fn["alone"], fn["waiting_owner"]
    fixes = sum(e.get("event") == "review_fix" for e in ev24); passes = sum(e.get("event") == "review_pass" for e in ev24)
    red_esc = sum(e.get("event") == "red_escalated" for e in ev24)      # #303: still RED after the Opus fix round -> orchestrator
    deploys = [e for e in events if e.get("event") == "deploy"]
    stuck = {}
    for n, k in T.blocked_lines(log_text, now - 86400):
        if n not in stuck.setdefault(k, []): stuck[k].append(n)
    # running now: step from the last runner event of the current run
    last = {}
    for e in sorted(events, key=lambda e: e.get("ts", 0)):
        n = e.get("issue")
        if e.get("event") == "start": last[n] = {"start": e["ts"], "event": "start"}
        elif n in last and e.get("event") in STEP: last[n]["event"] = e["event"]
    running = [{**r, "step": STEP.get(last.get(r["n"], {}).get("event"), "started by hand"),
                "for_s": now - last[r["n"]]["start"] if r["n"] in last else None} for r in by_state["running"]]
    cloud_done = [c for c in cloud if not RM.active(c)]                  # #263: finished sessions are no lane and not counted
    cloud = [c for c in cloud if RM.active(c)]
    done_n = {c["n"] for c in cloud_done}
    wait_n = {c["n"] for c in cloud if not RM.busy(c)}                 # #277: waiting for a core slot: listed, no busy lane
    cloud_n = {i["number"] for i in op if "cloud" in i["labels"] and i["number"] not in done_n | wait_n} | {c["n"] for c in cloud if c["n"] in open_nums and RM.busy(c)}   # #236: + remote runs
    running = [r for r in running if r["n"] not in cloud_n | wait_n]  # #136: cloud lanes have their own table
    t = S.compute(events, now)["totals"]
    p0_closed = [closed_at[i["number"]] for i in issues if i["state"] == "CLOSED" and "P0" in i["labels"]]
    fc = forecast(len(op), list(closed_at.values()), list(created.values()), now, history_h)
    return {
        "plan": eta_plan(rows, running, t, fc, now),
        "now": now, "open": len(op), "leftovers": left, "cloud": list(cloud), "cloud_done": cloud_done, "cloud_n": len(cloud_n),
        "lanes": " · ".join(x for x in (f"local {len(running)}/{R.CFG.get('local_lanes', 3)} · cloud {len(cloud_n)}/{R.CFG.get('remote_lanes', 0)}", R.canary_slot_text(op)) if x), "by_state": by_state, "by_prio": by_prio, "by_rung": by_rung, "rows": rows, "running": running,
        "closed_24h": sum(within(c, 24) for c in closed_at.values()), "closed_7d": sum(within(c, 168) for c in closed_at.values()),
        "closed_total": len(closed_at), "opened_24h": sum(within(c, 24) for c in created.values()),
        "merged_24h": sum(within(m, 24) for m in merged), "merged_7d": sum(within(m, 168) for m in merged),
        "open_prs": sum(1 for p in prs if p.get("state") == "OPEN"), "history_h": history_h,
        "avg_build": t["avg_build"], "avg_review": t["avg_review"], "avg_merge": t["avg_merge"],
        "last_deploy": max(deploys, key=lambda e: e["ts"]) if deploys else None,
        "fc": fc,
        "fc_p0": forecast(by_prio["P0"], p0_closed, [], now, history_h) if by_prio["P0"] else None, "p0_open": by_prio["P0"],
        "truth": {"started": started, "finished": finished, "by_alone": by_alone, "waiting_owner": waiting_owner, "merged_by": S.merged_by([e for e in events if e.get("issue") not in can], now),   # #851
                  "fixes": fixes, "passes": passes, "sent": CA.sent_split(ev24), "skips": CA.skip_split(ev24), "esc": CA.escapes_now(events, now), "red_escalated": red_esc,
                  "canary": sum(within(m, 24) for m in can_merged),
                  "deploys_ok": sum(1 for d in deploys if d["ts"] > now - 86400 and d.get("ok")),
                  "deploys_fail": sum(1 for d in deploys if d["ts"] > now - 86400 and d.get("ok") is False),
                  "stuck": sorted(stuck.items(), key=lambda x: -len(x[1]))[:6]},
        "kpi": UM.kpi_line(UM.kpi([e for e in events if e.get("issue") not in can], list(usage_hist), now)),      # #4337: week points per merged PR
        "bug_sources": TS.bug_sources(issues),
        "double": DW.count_24h(R.RUNS, now),     # #843
    }

def eta_plan(rows, running, t, fc, now, lanes=None):
    """Pure estimate (#173): when each open issue should be merged -> {n: (earliest, latest) epoch, or a reason string}.
    Running: time left for its current step (runner averages; latest = 1.5x). Queue = ready issues, then waiting ones,
    in priority order; a waiting issue goes after its blockers (their merge + one full cycle). Queue position k ->
    k / close rate, earliest with the faster rate (6 h or 24 h), latest with the slower. Needs you / blocked / not triaged: no estimate."""
    b, rv, mg = t.get("avg_build") or 1200, t.get("avg_review") or 300, t.get("avg_merge") or 3600
    wait = max(300, mg - b - rv)
    left = {"in review": rv + wait, "fixing review notes": b / 2 + rv + wait, "merging (CI)": wait / 2,
            "resolving a conflict": 900 + wait / 2, "deploying": 300}
    out = {}
    for r in running:
        sec = max(600, b - (r["for_s"] or 0)) + rv + wait if r["step"] == "building" else left.get(r["step"], mg / 2)
        out[r["n"]] = (now + sec, now + sec * 1.5)
    for r in rows:
        if r["state"] in ("needs_you", "later") or (r["state"] == "waiting" and not r.get("blockers")):
            out[r["n"]] = r.get("why") or dict(STATES)[r["state"]].lower()
    fast, slow = max(fc["c6"], fc["c24"]), min(fc["c6"], fc["c24"]) or max(fc["c6"], fc["c24"])
    lanes = lanes or int(R.CFG.get("max_parallel", 3))
    busy = [v[0] - now for v in out.values() if isinstance(v, tuple)]
    free0 = min(busy) if busy and len(running) >= lanes else 0          # all lanes busy: the first one frees when its issue merges
    queue = [r for r in rows if r["state"] in ("ready", "waiting") and r["n"] not in out]         # rows are in priority order, as the runner picks
    k = 0
    while queue:
        pending = {q["n"] for q in queue}
        r = next((q for q in queue if not any(x in pending for x in q.get("blockers", []))), None)   # first whose blockers are placed
        if r is None: break
        queue.remove(r)
        bl = r.get("blockers", [])
        hard = [x for x in bl if isinstance(out.get(x), str) or x not in out]
        if hard: out[r["n"]] = "after #" + ", #".join(map(str, hard)); continue
        if fast <= 0: out[r["n"]] = "no speed measured yet"; continue
        k += 1
        rnd = -(-k // lanes)                                                 # lane round of the k-th queued issue
        lo = now + max(k / fast * 3600, free0 + rnd * mg)                    # not started: its lane frees, then full cycles
        hi = now + max(k / slow * 3600, free0 + rnd * mg * 1.5)
        for x in bl:
            lo, hi = max(lo, out[x][0] + mg), max(hi, out[x][1] + mg * 1.5)
        out[r["n"]] = (lo, hi)
    for r in queue: out.setdefault(r["n"], "circular Blocked-by")
    return out

def eta_str(v, now):
    """(lo, hi) -> '10:40 – 11:30' today, else with the day; a reason string stays as it is."""
    if not isinstance(v, tuple): return v or "-"
    r10 = lambda x: x - x % 600 + (600 if x % 600 else 0)
    lo, hi = r10(v[0]), r10(v[1])
    f = lambda x: time.strftime("%H:%M" if time.strftime("%d", time.localtime(x)) == time.strftime("%d", time.localtime(now)) else "%a %H:%M", time.localtime(x))
    return f(lo) if hi - lo < 900 else f"{f(lo)} – {f(hi)}"

def last_eta(m, rs):
    """-> ((earliest, latest) when the last estimated issue of `rs` merges, or None; the rows that have no estimate)."""
    plan = m["plan"]
    ts = [plan[r["n"]] for r in rs if isinstance(plan.get(r["n"]), tuple)]
    return ((max(x[0] for x in ts), max(x[1] for x in ts)) if ts else None), [r for r in rs if not isinstance(plan.get(r["n"]), tuple)]

def bottom_line(m):
    """-> list of (label, eta text) for the P0s and the whole estimated queue."""
    rows, now = m["rows"], m["now"]
    (p0, a), (allq, b) = last_eta(m, [r for r in rows if r["prio"] == "P0"]), last_eta(m, rows)
    p0_none, all_none = len(a), len(b)
    out = []
    if p0: out.append((f"all {sum(r['prio'] == 'P0' for r in rows)} P0", eta_str(p0, now) + (f" ({p0_none} without an estimate)" if p0_none else "")))
    if allq: out.append(("everything open now", eta_str(allq, now) + (f" ({all_none} without an estimate: wait for you, for another task, or later)" if all_none else "")))
    return out

def hhmm(ts): return time.strftime("%H:%M", time.localtime(ts))
def when(now, hours): return time.strftime("%a %d %b %H:%M", time.localtime(now + hours * 3600))
def pct(a, b): return f"{100 * a / b:.0f}%" if b else "-"

def fc_text(fc, now, what):
    if not fc: return f"{what}: nothing open"
    if fc["net"]:
        a, b = fc["net"][0], fc["net"][-1]; rng = len(fc["net"]) > 1 and b - a > 0.5
        return f"{what}: ≈ {dur(a * 3600)}" + (f" to {dur(b * 3600)}" if rng else "") + f" (around {when(now, a)}" + (f" – {when(now, b)}" if rng else "") + ")"
    if fc["gross"]:
        return f"{what}: not shrinking (new issues arrive as fast as old ones close); with no new issues ≈ {dur(fc['gross'][0] * 3600)}"
    return f"{what}: no closed issues yet to measure"

def conflicts_line(prs):
    """#262: open PRs GitHub reports as conflicting with main (written by the watchdog each tick)."""
    return f"PRs with conflicts: {len(prs)}" + (" (" + ", ".join(f"#{n}" for n in prs) + ")" if prs else "")

def ctx_line(st):
    """#1213: 'Control context: orchestrator 90k/150k · inbox 160k/150k NEEDS-ATTENTION'; '' when the watchdog has written no numbers."""
    c, lim = (st or {}).get("_ctx") or {}, (st or {}).get("_ctx_limit")
    if not c or not lim: return ""
    parts = [f"{r} {int(t / 1000)}k/{int(lim / 1000)}k" + (" NEEDS-ATTENTION" if t >= lim else "") for r, t in sorted(c.items())]
    return "Control context: " + " · ".join(parts)

def pc_line(d, now):
    """#293: .runs/pc.json (pcload.py, written by the watchdog) -> 'PC: CPU x% · RAM y% free' (+ ' · ALARM'; '(stale)' when old)."""
    import pcload
    if not d.get("text"): return ""
    if now - float(d.get("at", 0)) >= pcload.FRESH_S: return d["text"] + " (stale)"
    return d["text"] + (" · ALARM" if d.get("alarm") else "")

def text(m):
    s, tr, fc = m["by_state"], m["truth"], m["fc"]
    lines = [f"Open issues: {m['open']}  (P0 {m['by_prio']['P0']}, P1 {m['by_prio']['P1']}, P2 {m['by_prio']['P2']}, P3 {m['by_prio']['P3']}, no priority {m['by_prio']['-']})",
             "  " + " · ".join(f"{name.lower()} {len(s[k])}" for k, name in STATES),
             "Ladder: " + " · ".join(f"{w} {c}" for w, c in m["by_rung"].items()),
             f"Last 24 h: closed {m['closed_24h']}, new {m['opened_24h']}; PRs merged {m['merged_24h']} ({m['merged_7d']} in 7 days); open PRs {m['open_prs']}",
             m["kpi"],
             f"Speed: closing {fc['c6']:.1f}/h (last 6 h), {fc['c24']:.1f}/h (24 h); new issues {fc['o6']:.1f}/h, {fc['o24']:.1f}/h",
             f"Forecast (estimate, {m['history_h']:.0f} h of history): " + fc_text(fc, m["now"], "all open issues"),
             "  " + (fc_text(m["fc_p0"], m["now"], f"the {m['p0_open']} open P0") if m["fc_p0"] else "no open P0"),
             f"Runner (24 h): started {tr['started']}, merged {tr['finished']} ({pct(tr['finished'], tr['started'])}; by the runner alone {tr['by_alone']}); waiting only on the owner {tr['waiting_owner']} (not counted as misses); "
             f"(recorded: auto-merge {tr['merged_by'].get('auto', 0)}, by hand {tr['merged_by'].get('hand', 0)}); reviews {CA.sent_text(tr['fixes'], tr['fixes'] + tr['passes'], tr['sent'], skips=tr.get('skips'), esc=tr.get('esc'))}; "
             f"to the orchestrator after 3 RED reviews: {tr.get('red_escalated', 0)}; canary PRs merged {tr.get('canary', 0)} (not counted above)",
             f"Average: build {S.fmt(m['avg_build'])}, review {S.fmt(m['avg_review'])}, start to merge {S.fmt(m['avg_merge'])}",
             f"double work: {m.get('double', 0)} (24 h)",
             f"Bugs found by the tester: {m['bug_sources']['tester']} · reported by the owner from the live game: {m['bug_sources']['owner']}"]
    d = m["last_deploy"]
    if m.get("privacy"): lines.append(m["privacy"])                     # #783: privacy scrub: on (N names) | no names file · ALARM
    if m.get("github"): lines.append(m["github"])                     # #329: calls/min, graphql/core left, alarm < 20%
    if m.get("progress"): lines.append(m["progress"])                  # #891: NEEDS-ATTENTION: no progress Nh
    if m.get("canary"): lines.append("Canary: " + m["canary"])          # #330: flow ok HH:MM | NEEDS-ATTENTION ...
    if m.get("ctx"): lines.append(m["ctx"])                           # #1213: control session context vs the refresh limit
    if m.get("control"): lines.append(m["control"])                    # #890: NEEDS-ATTENTION: control session <role> <state> since HH:MM
    if m.get("usage"): lines.append(m["usage"])                         # #708: usage per entity (top rows, NEEDS-ATTENTION)
    import alerts; lines += alerts.lines()                            # #844: alarms the orchestrator could not get
    import backoff; lines += backoff.lines()                           # #842: backoff: <job> next try HH:MM
    if m.get("pc"): lines.append(m["pc"])                               # #293: PC: CPU x% · RAM y% free (· ALARM)
    v = m.get("voice")                                                  # #400: kid sentences with no recording (after the last pregen)
    if v and v["n"]: lines.append(f"Voice: {v['text']} (first 20 in the deploy log)")
    lines.append("Last deploy: " + (f"{hhmm(d['ts'])} {'ok' if d.get('ok') else 'FAILED'}" if d else "no record yet") + f" · deploys 24 h: {tr['deploys_ok']} ok, {tr['deploys_fail']} failed")
    if tr["stuck"]: lines.append("Top stuck reasons (24 h): " + "; ".join(f"{k} ({len(v)})" for k, v in tr["stuck"][:3]))
    sl = m.get("stuck_lanes") or []     # #248: runs unchanged past stuck_hours and still stuck 30 min after the alarm
    if sl: lines.append(f"STUCK LANES: {len(sl)} (" + ", ".join(f"run-{n}" for n in sl) + ")")
    lines.append(conflicts_line(m.get("pr_conflicts") or []))
    if m.get("desks"): lines.append(m["desks"])                       # #306: cloud inbox / ask ok|down
    lines.append("Lanes: " + m["lanes"] + (" · " + m["governor"] if m.get("governor") else ""))
    for c in m["cloud"]:
        lines.append(f"  cloud #{c['n']} {c['title'][:40]} — {c['state']}{' · manual' if c.get('manual') else ''} · last {hhmm(epoch(c['last'])) if epoch(c['last']) else '-'}"
                     + (" · STALE" if c["stale"] else "") + (f" · {c['pr']}" if c["pr"] else "") + (f" · {c['session']}" if c["session"] else ""))
    if m.get("cloud_done"): lines.append("Cloud done: " + "; ".join(f"#{c['n']} {c['title'][:40]}" for c in m["cloud_done"]))   # #263
    members = [r for r in s["waiting"] if r.get("batch")]
    if members:                          # #282: members under their batch
        by_b = {}
        for r in members: by_b.setdefault(r["batch"], []).append(r["n"])
        lines.append("In batches: " + "; ".join(f"#{b} (" + " ".join(f"#{n}" for n in ns) + ")" for b, ns in sorted(by_b.items())))
    if m["running"]: lines.append("Running: " + "; ".join(f"#{r['n']} {r['step']} {dur(r['for_s'])}" for r in m["running"]))
    lines.append("Bottom line (estimate): " + "; ".join(f"{a} merged by {b}" for a, b in bottom_line(m)))
    nxt = sorted(((v, n) for n, v in m["plan"].items() if isinstance(v, tuple)))[:8]
    title = {r["n"]: r["title"] for r in m["rows"]}
    if nxt: lines.append("Next merges (estimate): " + "; ".join(f"#{n} {title.get(n, '')[:35]} ≈ {eta_str(v, m['now'])}" for v, n in nxt))
    lf = m.get("leftovers") or []
    if lf: lines.append(f"Not triaged (no live state, #280): {len(lf)} (" + " ".join(f"#{n}" for n in lf) + ")")
    if s["needs_you"]: lines.append("Needs you: " + ", ".join(f"#{r['n']} {r['title'][:50]}" for r in s["needs_you"]))
    for q in m.get("questions", []):
        h = int((m["now"] - (epoch(q.get("at")) or m["now"])) // 3600)
        lines.append(f"Needs you (question): {q['window']} {q['text'][:120]} {q['url']}" + (f" · waiting for owner {h}h" if h >= SK.AUTO_H else ""))   # #193, #280
    return "\n".join(lines)

def fetch():
    rc, out = R.gh("issue", "list", "--state", "all", "--limit", "1000", "--json", "number,title,state,labels,createdAt,closedAt,body")
    rc2, out2 = R.gh("pr", "list", "--state", "all", "--limit", "500", "--json", "number,state,mergedAt,headRefName,headRefOid,title,body")
    if rc or rc2: raise SystemExit("could not read GitHub (gh): " + (out if rc else out2)[:300])
    return [{**i, "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)], json.loads(out2)

def deploy_events(statuses):
    """Pure (#192): latest status of each GitHub deployment (environment production, made by the deploy workflow) -> deploy events
    like the runner's stats.jsonl ones. Only finished ones: success = ok, failure/error = failed."""
    out = []
    for s in statuses:
        if not s or s.get("state") not in ("success", "failure", "error"): continue
        out.append({"ts": epoch(s.get("created_at")), "issue": 0, "event": "deploy", "ok": s["state"] == "success", "url": s.get("environment_url") or ""})
    return out

def merge_deploys(events, ci_events, ci=True):
    """deploy_in_ci: the runner no longer deploys, so its old deploy records are replaced by the workflow's deploys."""
    return [e for e in events if e.get("event") != "deploy"] + ci_events if ci else events

def deployments(n=8):
    """One gh call (#2942): the last `n` production deployments as [{"sha", "statuses_url"}]; None if gh fails.
    gather() passes it to ci_deploys and ci_voice so the list is read once per dashboard gather."""
    rc, out = R.run(["gh", "api", f"repos/{R.repos.deploy_repo()}/deployments?environment=production&per_page={n}", "--jq", "[.[]|{sha,statuses_url}]"])
    return None if rc else json.loads(out or "[]")

def ci_deploys(n=8, deps=None):
    """The last `n` deploys of the deploy workflow, read from GitHub; [] if gh fails. `deps` = deployments() result (no extra list call)."""
    if deps is None:
        rc, out = R.run(["gh", "api", f"repos/{R.repos.deploy_repo()}/deployments?environment=production&per_page={n}", "--jq", "[.[].statuses_url]"])
        if rc: return []
        urls = json.loads(out or "[]")
    else: urls = [d["statuses_url"] for d in deps]
    st = []
    for u in urls:
        rc, o = R.run(["gh", "api", u + "?per_page=1", "--jq", ".[0]"])
        st.append(None if rc or not o.strip() or o.strip() == "null" else json.loads(o))
    return deploy_events(st)

def voice_missing(statuses):
    """Pure (#400): the 'voice-missing' commit status the deploy workflow's pregen job posts -> {"n", "text"}; None if absent."""
    for st in statuses or []:
        if st and st.get("context") == "voice-missing":
            d = st.get("description") or ""; n = re.match(r"\s*(\d+)", d)
            return {"n": int(n.group(1)), "text": d} if n else None
    return None

def ci_voice(n=3, deps=None):
    """#400: the voice-missing status of the newest production deploy that has one (pregen runs after the deploy); None if gh fails.
    `deps` = deployments() result: the newest `n` are used, no extra list call (#2942)."""
    if deps is None:
        rc, out = R.run(["gh", "api", f"repos/{R.repos.deploy_repo()}/deployments?environment=production&per_page={n}", "--jq", "[.[].sha]"])
        if rc: return None
        shas = json.loads(out or "[]")
    else: shas = [d["sha"] for d in deps[:n]]
    for sha in shas:
        rc, o = R.run(["gh", "api", f"repos/{R.repos.deploy_repo()}/commits/{sha}/statuses?per_page=100"])
        v = None if rc else voice_missing(json.loads(o or "[]"))
        if v: return v
    return None

def runner_log():
    f = R.RUNS / "runner.log"
    return f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""

# ---------- oversight (#171): who watches what, measured from the watchers' own logs ----------
def _file(name):
    f = R.RUNS / name
    return (f.read_text(encoding="utf-8", errors="replace"), f.stat().st_mtime) if f.exists() else ("", None)

def oversight(wlog, wlog_mt, rlog_mt, obs_last, obs_mt, now):
    """Pure: watcher health + what they sent in the last 24 h. Log lines start with 'YYYY-mm-dd HH:MM:SS '."""
    rows = []
    for l in wlog.splitlines():
        try: t = time.mktime(time.strptime(l[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError: continue
        if t > now - 86400: rows.append((t, l[20:]))
    told = [(t, x.split("told orchestrator: ", 1)[1]) for t, x in rows if x.startswith("told orchestrator: ")]
    trends = [x for _, x in rows if x.startswith("trends: ")]
    age = lambda mt: None if mt is None else now - mt
    return {
        "watchdog_age": age(wlog_mt), "runner_age": age(rlog_mt), "observer_age": age(obs_mt), "observer_last": obs_last.strip()[:300],
        "told": len(told), "idle": sum("IDLE ALARM" in x for _, x in told), "trend": sum("TREND" in x for _, x in told),
        "last_told": told[-5:][::-1], "closed_windows": sum(x.startswith("closed window") for _, x in rows),
        "errors": sum(x.startswith("error") or " error" in x[:20] for _, x in rows), "trends_last": trends[-1] if trends else "",
    }

def ov_text(o):
    a = lambda s: "never" if s is None else f"{dur(s)} ago"
    return (f"Oversight: watchdog last active {a(o['watchdog_age'])}" + (" (STOPPED?)" if o["watchdog_age"] is None or o["watchdog_age"] > 300 else "") +
            f"; observer last ran {a(o['observer_age'])}; runner log {a(o['runner_age'])}. 24 h: {o['told']} notes to the orchestrator "
            f"({o['idle']} idle alarms, {o['trend']} trend alarms), {o['closed_windows']} windows cleaned up, {o['errors']} watchdog errors."
            + (f" {o['trends_last']}" if o["trends_last"] else ""))

def governor_line():
    """#239: the runner's last governor line (.runs/governor.json), '' when missing."""
    try: return json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8")).get("text", "")
    except Exception: return ""

def gather():
    issues, prs = fetch()
    now = time.time()
    ci = R.CFG.get("deploy_in_ci", True)
    deps = deployments() if ci else None                   # #2942: one list call for deploys and voice
    ev = merge_deploys(S.read_events(R.RUNS / "stats.jsonl"), ci_deploys(deps=deps) if ci and deps is not None else [], ci)
    import owner_q
    qs = owner_q.open_list() or []                        # #193
    m = model(issues, prs, ev, now, runner_log(), RM.cloud(), {int(r[1:]) for r in map(PK.owner_q_ref, qs) if r}, S.mergegap_state(), usage_hist=UM.jsonl("usage_hist.jsonl", now - 8 * 86400))      # #4337
    w, wmt = _file("watchdog.log"); _, rmt = _file("runner.log"); ol, omt = _file("observer.last")
    _, bmt = _file("watchdog.beat"); wmt = bmt or wmt          # heartbeat every pass; the log is written only on events
    m["ov"] = oversight(w, wmt, rmt, ol, omt, now)
    m["questions"] = qs
    try: m["stuck_lanes"] = json.loads((R.RUNS / "stuck_lanes.json").read_text(encoding="utf-8"))   # #248 (written by the watchdog)
    except Exception: m["stuck_lanes"] = []
    try: m["pr_conflicts"] = json.loads((R.RUNS / "pr_conflicts.json").read_text(encoding="utf-8"))   # #262 (written by the watchdog)
    except Exception: m["pr_conflicts"] = []
    m["governor"] = governor_line()                         # #239
    import ghcache; m["github"] = ghcache.dashboard_line()  # #329
    import scrub; m["privacy"] = scrub.status_line()        # #783
    try: m["desks"] = json.loads((R.RUNS / "desks.json").read_text(encoding="utf-8")).get("text", "")   # #306 (written by desks.py)
    except Exception: m["desks"] = ""
    try: m["usage"] = UE.text(UE.load())                                     # #708 (written by the watchdog's usage_tick)
    except Exception: m["usage"] = ""
    try: m["canary"] = json.loads((R.RUNS / "canary.json").read_text(encoding="utf-8")).get("text", "")   # #330 (written by canary.py)
    except Exception: m["canary"] = ""
    try: m["progress"] = json.loads((R.RUNS / "progress_alarm.json").read_text(encoding="utf-8")).get("text", "")   # #891
    except Exception: m["progress"] = ""
    import control_health; m["control"] = control_health.line()   # #890
    try: m["ctx"] = ctx_line(json.loads((R.RUNS / "handoff.json").read_text(encoding="utf-8")))   # #1213 (written by the watchdog's handoff tick)
    except Exception: m["ctx"] = ""
    import pcload; m["pc"] = pc_line(pcload.load(), now)    # #293 (written by the watchdog)
    m["voice"] = ci_voice(deps=deps) if ci and deps is not None else None                # #400
    return m

def main():
    sys.stdout.reconfigure(encoding="utf-8")
    m = gather()
    print(text(m)); print(ov_text(m["ov"]))

if __name__ == "__main__":
    main()
