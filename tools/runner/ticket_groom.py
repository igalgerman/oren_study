"""#2783 daily ticket cleanup: once a day (watchdog `ticket_groom_tick`, no model, no manual start) every open ticket is checked and the reversible
problems are fixed. It reuses the grooming rules of the parked tick (#1708 unblock, #282 night report) and the Due reminders (#241); no new service.
Checks: duplicates, outdated text (a Blocked-by line naming a closed issue, 30+ days untouched), blocked label with no Blocked-by line (not on a needs-orchestrator / parked-final one, #5703), blocked label whose
blockers are all closed, missing Acceptance / lane label, an overdue live proof (a Due line a day past on a live-proof issue), and a failed
run (last stats event `blocked` / `red_escalated`) with no open ticket naming it.
Fixes are only a label change + ONE short comment (marker `(#2783)`); the same issue + kind is not commented again for 7 days. Nothing is merged, closed, deleted
or granted. What needs a decision (duplicates to close, stale or overdue tickets) is only LISTED in the report line. The one report line goes to the orchestrator,
never to the owner. State .runs/ticket_groom.json {day, at, tried_at, report, told}. Since #5068 (b) a daily run that did not happen or failed is groom_health's GROOM-FAILED (one re-run first, then ONE alarm); a failed run writes {error: {at, why}} to the state.
Pure: analyze(). Side effects: tick() through the injected gh / file_issue / tell."""
import no_lane as NL
import calendar, difflib, json, os, re, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = "ticket_groom.json"
HOUR = 5                    # local hour of the daily run (config `ticket_groom_hour`, 0 = off)
RETRY_S = 3600              # GitHub unreadable: try again after this
STALE_DAYS = 30
OVERDUE_S = 86400           # a live proof 1 day past its Due
TOLD_S = 7 * 86400          # the same issue + kind gets a comment at most once per 7 days
FAIL_S = 86400              # a failed run counts for 24 h
FAIL_EVENTS = ("blocked", "red_escalated")
LANES = ("core", "pack", "review")
EXEMPT = NL.NO_LANE | {"ready-for-human", "later", "in-progress", "retro", "ai-observer", "owner-order", "owner-now", "canary", "question", "wontfix", "duplicate", "invalid"}
BOOKKEEPING = ("Batch:", "Daily retro", "Polish backlog (", "Find work", "Health regression", "Owner questions", "Failure with no ticket")
MARK = "(#2783)"
OPEN_LIMIT, CLOSED_LIMIT = 5000, 1000   # #4897: every open issue; closed ones only for the recent window
FIELDS = "number,title,state,labels,body,createdAt,updatedAt,closedAt"
ACCEPT_RE = re.compile(r"^#{2,3}\s*Acceptance\b", re.I | re.M)
DUE_RE = re.compile(r"(?im)^[\s*_>-]*Due:?[*_]*:?\s+(\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2})\b")      # same line as due.py (#241)
LIVE_RE = re.compile(r"live[ -]?(?:proof|check)", re.I)

def _epoch(s):
    try: return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError): return None

def blockers(body):
    """Issue numbers of the 'Blocked by: #1, #2' lines (the same rule as runner.blockers)."""
    out = []
    for line in (body or "").splitlines():
        if line.lstrip(" \t-*>").lower().startswith("blocked by"): out += [int(x) for x in re.findall(r"#(\d+)", line)]
    return out

def _norm(title): return " ".join(re.findall(r"[a-z0-9]+", (title or "").lower()))
def _nums(s): return re.findall(r"\d+", s)

def _fix(n, kind, comment, add=(), remove=()): return {"number": n, "kind": kind, "comment": f"{comment} {MARK}", "add": list(add), "remove": list(remove)}

def failed_runs(events, now):
    """{issue number: its last event} for issues whose last run event is a failure in the last FAIL_S."""
    last = {}
    for e in sorted(events or [], key=lambda e: e.get("ts", 0)): last[e.get("issue")] = e
    return {n: e for n, e in sorted(last.items(), key=lambda kv: str(kv[0]))
            if isinstance(n, int) and e.get("event") in FAIL_EVENTS and now - e.get("ts", 0) <= FAIL_S}

def analyze(issues, events, now):
    """pure -> {'fixes': [{number, kind, comment, add, remove}], 'left': [(n, text)], 'file': [(title, body)]}. issues: gh JSON with label NAMES, state OPEN/CLOSED."""
    state = {i["number"]: i["state"] for i in issues}
    opened = [i for i in issues if i["state"] == "OPEN" and not i.get("lookup")]   # #4897: a state-only lookup row is never groomed
    fixes, left, file_ = [], [], []
    live = [i for i in opened if not (set(i["labels"]) & EXEMPT) and i.get("title") != NL.OWNER_Q_TITLE]   # #5160: the owner-questions issue is never a task
    for i in live:
        n, L, body = i["number"], set(i["labels"]), i.get("body") or ""
        bl = [b for b in blockers(body) if b != n]
        # blocked label: no line / every blocker closed. #5703: with needs-orchestrator or parked-final, no line is the runner's own stuck / held state (auto-resume needs `blocked`)
        if "blocked" in L and "auto-wait" not in L:      # #5830: auto_wait sets and removes its own mark
            if not bl and not L & {"needs-orchestrator", "parked-final"}: fixes.append(_fix(n, "blocked-no-line", "Labelled blocked but no 'Blocked by: #n' line names a blocker: blocked removed (put the label back with the line if it really waits).", remove=["blocked"]))
            elif bl and all(state.get(b) == "CLOSED" for b in bl):
                fixes.append(_fix(n, "blocker-closed", f"Blocked by {', '.join(f'#{b}' for b in bl)}: all closed, so blocked is removed and ready-for-agent set.", add=["ready-for-agent"], remove=["blocked"]))
        elif bl and all(state.get(b) == "CLOSED" for b in bl):
            fixes.append(_fix(n, "outdated-line", f"The 'Blocked by' line names {', '.join(f'#{b}' for b in bl)}, all closed: that line is outdated, nothing blocks this issue."))
        # incomplete
        missing = []   # #4231: a followup waits on purpose for budget, never incomplete
        if not ACCEPT_RE.search(body): missing.append("an '## Acceptance' list in the body")
        if not set(LANES) & L: missing.append("a lane label (core / pack / review)")
        # #3845: no model / effort check: the runner defaults both (model:sonnet, effort:medium)
        if "ready-for-agent" in L and ACCEPT_RE.search(body): missing = []   # #1474: already ready with its Acceptance: lane / model / effort are the runner's to fill, never needs-triage
        if missing and "followup" not in L and not NL.system_item(L) and not ("later" in L and (i.get("title") or "").startswith("Polish backlog (")):   # #5162: a system item is never flagged; #3649: nor a collecting polish list
            if L & {"needs-triage", "needs-info"}: left.append((n, "incomplete, already waiting for triage: " + ", ".join(missing)))
            else:
                drop = ["ready-for-agent"] if "ready-for-agent" in L and not ACCEPT_RE.search(body) else []
                fixes.append(_fix(n, "incomplete", "Missing " + ", ".join(missing) + ": needs-triage set" + (" and ready-for-agent removed (the runner refuses an issue without Acceptance)." if drop else "."), add=["needs-triage"], remove=drop))
        # stale
        up = _epoch(i.get("updatedAt"))
        if up and (now - up) / 86400 >= STALE_DAYS: left.append((n, f"untouched {int((now - up) / 86400)} days: still needed?"))
        # overdue live proof
        m = DUE_RE.search(body)
        if m and LIVE_RE.search((i.get("title") or "") + "\n" + body):
            try: due = time.mktime(time.strptime(" ".join(m[1].split()), "%Y-%m-%d %H:%M"))
            except (ValueError, OverflowError): due = None
            if due and now - due >= OVERDUE_S:
                fixes.append(_fix(n, "live-proof-overdue", f"The live proof was due {' '.join(m[1].split())} and is overdue: run it and post the result."))
                left.append((n, "live proof overdue"))
    # duplicates (the newer number gets the comment; nothing is closed)
    cand = sorted((i for i in live if not (i.get("title") or "").startswith(BOOKKEEPING)), key=lambda i: i["number"])
    for k, b in enumerate(cand):
        nb = _norm(b["title"])
        for a in cand[:k]:
            na = _norm(a["title"])
            if na and _nums(na) == _nums(nb) and difflib.SequenceMatcher(None, na, nb).ratio() >= 0.92:
                fixes.append(_fix(b["number"], "duplicate", f"Looks like a duplicate of #{a['number']} (same title). Not closed: the orchestrator decides which one stays."))
                left.append((b["number"], f"duplicate of #{a['number']}"))
                break
    # failed runs with no open ticket
    closed_at = {i["number"]: _epoch(i.get("closedAt")) for i in issues if i["state"] != "OPEN"}
    texts = "\n".join((i.get("title") or "") + "\n" + (i.get("body") or "") for i in opened)
    for n, e in failed_runs(events, now).items():
        # #4897: only a KNOWN closed issue: an unknown state (not in the lists, lookup failed) is never filed
        if state.get(n) == "CLOSED" and not ((closed_at.get(n) or 0) >= e.get("ts", 0)) and not re.search(rf"#{n}\b", texts):
            file_.append((f"Failure with no ticket: the run of #{n} ended {e['event']}",
                          f"Filed by the daily ticket cleanup {MARK}: the last run of #{n} ended `{e['event']}` and no open ticket names it.\n\n"
                          f"Do: find why (runner log, the issue comments), fix it or file the right ticket, and say so here.\n\n## Acceptance\n- The cause of the failed run of #{n} is named in a comment.\n"
                          "- It is fixed, or an open ticket owns the fix.\n\nPrivacy: no play data, never the kid's name."))
    return {"fixes": fixes, "left": left, "file": file_}

def hygiene_facts(issues, review=None):
    """#5068 (b): the blocker facts for the daily list, from blocker_hygiene.review (its logic is not copied here; the every-pass checks and alarms are stuck.py's / blocker_hygiene's). `review` = None -> import it;
    a module that cannot be imported = no facts. -> [(n, text)]: held root blockers, partly stale 'Blocked by' lines (some blockers closed, some still open), holds with no written reason, chains."""
    try:
        if review is None: import blocker_hygiene; review = blocker_hygiene.review
        rows = [i for i in issues if i["state"] == "OPEN" and not i.get("lookup")]
        r = review(rows, closed={i["number"] for i in issues if i["state"] == "CLOSED"})
    except Exception: return []
    body = {i["number"]: i.get("body") for i in rows}
    out = [(x["n"], f"held root blocker ({x['why']}) holds {len(x['blocks'])}: " + ", ".join(f"#{b}" for b in x["blocks"][:5])) for x in r.get("roots", [])]
    out += [(n, f"partly stale 'Blocked by' line: closed {', '.join(f'#{b}' for b in bs)} still named next to open ones") for n, bs in sorted((r.get("stale") or {}).items()) if set(blockers(body.get(n))) - set(bs)]
    out += [(n, "held with no written reason") for n in r.get("no_reason", [])] + [(n, "a blocker that is itself blocked (chain)") for n in r.get("chains", [])]
    return out

def report_line(r):
    """One plain-words line a day: what was fixed, what was filed, what is left."""
    if not r.get("ok"): return "TICKET CLEANUP (#2783): could not read GitHub, tried again later"
    fixed = r.get("fixed") or {}; total = sum(fixed.values()); left = r.get("left") or []
    how = " (" + ", ".join(f"{k} {v}" for k, v in sorted(fixed.items())) + ")" if fixed else ""
    nums = " (" + ", ".join(f"#{n}" for n, _ in left[:8]) + (", ..." if len(left) > 8 else "") + ")" if left else ""
    hy = r.get("hygiene") or []
    def cls(w, label):      # #5068: the count and the issue numbers of one class (the numbers can fall past the 8 shown in `left`)
        ns = [n for n, t in hy if w in t]
        return f"{len(ns)} {label}" + (" (" + ", ".join(f"#{n}" for n in ns[:5]) + (", ..." if len(ns) > 5 else "") + ")" if ns else "")
    hyl = "; blockers: " + ", ".join(cls(w, label) for w, label in (("held root", "held roots"), ("partly stale", "partly stale lines"), ("no written reason", "holds with no reason"), ("chain", "chained"))) if hy else ""
    return f"TICKET CLEANUP (#2783): fixed {total}{how}, filed {r.get('filed', 0)}, left {len(left)}{nums}{hyl}"

def _load(runs):
    try: d = json.loads((Path(runs or RUNS) / STATE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(runs, st):
    try: p = Path(runs or RUNS); p.mkdir(parents=True, exist_ok=True); (p / STATE).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def last_day(runs=None): return _load(runs).get("day")
def last_report(runs=None): return _load(runs).get("report") or ""

def _day(t): return time.strftime("%Y-%m-%d", time.localtime(t))

def _fail(runs, st, now, why, log):
    """#5068 (b): a run that did not finish is written to the state, so groom_health can re-run it once and then alarm (it used to be only a log line)."""
    log(f"ticket_groom: {why}"[:200]); st["error"] = {"at": now, "why": str(why)[:160]}; _save(runs, st)

def tick(now, runs, gh, file_issue, tell, hour=HOUR, events=None, log=print, force=False):
    """Watchdog hook, every pass: once a day at/after `hour` (local). gh(*args) -> (rc, out); file_issue(title, body) -> (rc, out); tell(text) -> report line to the orchestrator.
    -> the result dict {ok, fixed, filed, left} after a run, else None (too early, done today, retry wait, GitHub unreadable). Never raises. force: skip the retry wait (groom_health's one re-run)."""
    if not hour or time.localtime(now).tm_hour < hour: return None
    st = _load(runs)
    if st.get("day") == _day(now) or (now - float(st.get("tried_at", 0)) < RETRY_S and not force): return None
    st["tried_at"] = now; _save(runs, st)
    try:
        # #4897: every OPEN issue (its own call, the watchdog's 5000) + the newest CLOSED ones; one list call of `all` saw only the newest 1000
        rows = {}
        for st_, lim in (("open", OPEN_LIMIT), ("closed", CLOSED_LIMIT)):
            rc, out = gh("issue", "list", "--state", st_, "--limit", str(lim), "--json", FIELDS)
            if rc: _fail(runs, st, now, f"GitHub unreadable (rc {rc})", log); return None
            got = json.loads(out or "[]")
            if st_ == "open" and len(got) >= OPEN_LIMIT: log(f"ticket_groom: the open list hit OPEN_LIMIT ({OPEN_LIMIT} rows): older open issues may be left out (#4870)")
            for i in got: rows.setdefault(i["number"], i)
        if events is None:
            import stats; events = stats.read_events(Path(runs or RUNS) / "stats.jsonl")
        # a failed issue in neither list: look it up (state + closedAt); unreadable = left unknown, never filed
        for n in failed_runs([e for e in events if now - e.get("ts", 0) <= FAIL_S], now):
            if n in rows: continue
            rc, out = gh("issue", "view", str(n), "--json", "number,state,closedAt")
            try: v = json.loads(out) if not rc else None
            except ValueError: v = None
            if isinstance(v, dict) and v.get("state") in ("OPEN", "CLOSED"): rows[n] = {"title": "", "body": "", "labels": [], **v, "number": n, "lookup": True}
        issues = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []]} for i in rows.values()]
        res = analyze(issues, [e for e in events if now - e.get("ts", 0) <= FAIL_S], now)
        told = {k: v for k, v in (st.get("told") or {}).items() if now - v < TOLD_S}
        fixed, filed = {}, 0
        for f in res["fixes"]:
            key = f"{f['number']}:{f['kind']}"
            if key in told: continue
            n = str(f["number"])
            if f["add"] or f["remove"]:
                argv = ["issue", "edit", n]
                if f["add"]: argv += ["--add-label", ",".join(f["add"])]
                if f["remove"]: argv += ["--remove-label", ",".join(f["remove"])]
                if gh(*argv)[0]: log(f"ticket_groom: label edit of #{n} failed"); continue
            if gh("issue", "comment", n, "--body", f["comment"])[0]: log(f"ticket_groom: comment on #{n} failed"); continue
            told[key] = now; fixed[f["kind"]] = fixed.get(f["kind"], 0) + 1
        for title, body in res["file"]:
            key = "file:" + title
            if key in told: continue
            if file_issue(title, body)[0] == 0: told[key] = now; filed += 1
        hy = hygiene_facts(issues)
        r = {"ok": True, "fixed": fixed, "filed": filed, "left": res["left"] + [h for h in hy if h[0] not in {n for n, _ in res["left"]}], "hygiene": hy}
        line = report_line(r)
        st.pop("error", None); st.update(day=_day(now), at=now, report=line, told=told, nothing=not fixed and not filed and not r["left"]); _save(runs, st)   # #4314: nothing = a run that found nothing (find-work groom is skipped 24 h)
        tell(line); log(line)
        return r
    except Exception as e:
        _fail(runs, st, now, f"failed {e!r}", log); return None
