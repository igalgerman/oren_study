"""#2649 Owner worker: the owner tells the inspector ANY task; a worker (not the inspector) does it, in addition to the lanes.
One code path for the inspector command, the /task skill and the Dot relay: `owner_task.py start --where local|cloud --quote '<owner words>' '<task>'`.
Local (default) = a Herdr tab `owner-task-<issue>` in the main space (control_space), an interactive Claude session the owner can chat in; cloud = a link.
No fixed cap on the count; the governor only WARNS (once per crossing) when the week projection goes over the line; hard stops stay (paid API, week 99 %).
Scope and revert rules are the fast path's (fast_path.py, docs/agents/flow-runner.md 'Owner worker'): game files only through the normal PR.
Pure functions with injected effects (test_owner_task.py); log: .runs/owner_task.log (one line per run, usage unknown = 'unknown', never 0)."""
import localcfg, no_lane as NL
import model_pins
import lean_start   # #5717
import term_adapter as TA
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
LOG = "owner_task.log"
LABELS = ("owner-now", "owner-worker")
WHERES = ("local", "cloud")
DEFAULT_WHERE = "local"
WARN_LINE = 100.0            # warn when the projected week use goes over this percent, or the burn doubles
TAB_SECONDS = 10             # the tab must be visible in herdr within this
HARD_STOPS = "never settings/permissions, paid API, secrets, force push, merging on red CI, a used-up week"

def term_name(issue): return f"owner-task-{issue}"

PROGRESS_DIR = localcfg.load(HERE)["reports_dir"]      # #5315
def progress_path(issue): return f"{PROGRESS_DIR}/owner-task-{issue}-progress.md"

def progress_note(issue):
    """#4830: appended to the worker's first message: the one progress file a restarted worker reads first."""
    return (f" Progress file {progress_path(issue)}: if it exists, read it FIRST and resume from it. Keep it (done, in progress, next, owner decisions) and update it after every step, "
            "and when your context reaches about 120k tokens (the watchdog notice, same as the control roles; after you update the file the watchdog restarts you fresh in this same tab and you resume from it, #4964). "
            "When your work is merged and done, say RESULT: DONE; the watchdog then closes this tab after 10 quiet minutes (never within 30 minutes of the owner's last message), unless the owner says keep it open: then run python3 tools/runner/owner_task.py keep-open <issue>.")

KEEP_GOING = (" Keep going until every Acceptance line is done and the PR is merged or handed to the merge gate (review PASS, CI green, card_now.py run). "
              "A summary is not a stopping point (nor a Next list): do the next item at once. Stop only for a real owner question (QUESTION: on the issue), RESULT: DONE, or the fresh restart at a context notice (update the progress file, then end the turn).")      # #5069; review of 5116: the ~120k restart needs the turn to end (handoff.py)

def first_line(task):
    """The tab's first line: the whole task in plain words (one line, #2796: never cut)."""
    return "Owner task: " + " ".join(str(task or "").split())

def refuse(task, quote, src, owner_id, where=DEFAULT_WHERE):
    """'' when a worker may start, else why not. A request without the owner's own quote is refused (#608); the Dot relay rules are fast_path.owner_order_ok."""
    import fast_path as F
    if not (task or "").strip(): return "no task text"
    if where not in WHERES:
        import worker_place
        if not worker_place.known(where): return f"where must be local or cloud (or a machine of [machines] in the settings), not {where!r}"
    s = dict(src or {}); s["task"] = task; s.setdefault("via", "chat"); s["quote"] = quote or s.get("quote") or ""
    return F.owner_order_ok(s, owner_id)

def issue_body(task, quote, where, requested=""):
    return (f"{task.strip()}\n\nOwner order (quote): \"{' '.join(quote.split())}\"\n" + (f"Requested: {requested}\n" if requested else "") + f"Where: {where}. Owner worker (#2649): extra to the lanes, tab {{term}}. {HARD_STOPS}.\n\n"
            "## Acceptance\n1. The task above is done and the owner can see the result.\n2. Tests for what changed pass; the PR gets the normal review and CI.\n\nOut of scope: anything outside the task.\n")

def label_pick(issue):
    """#5108: (model, effort) of a start whose owner named none: the issue's labels (what the inbox chose), else the default (Sonnet medium)."""
    import runner as R
    return R.label_pick(issue)

def note_who(issue, model, effort, logpath=None):
    """#5061: the board's running row says who runs it (provider, model, effort). Never raises."""
    try: import providers; providers.note_record(issue, "worker", {"provider": "claude", "mode": "local", "model": model, "effort": effort}, runs=Path(logpath).parent if logpath else RUNS)
    except Exception: pass

def spawn_cmd(hc, issue, task, where, cwd, space="", model="sonnet", effort="medium", lean=None):
    """The herdr command: a named terminal running an interactive Claude whose first message is the task. Cloud: no terminal (a link instead).
    space = Herdr space id: without the herdr.space label the terminal is only in `hc ls`, not in the owner's window (#2791).
    lean = the #5717 launch flags (lean_start.flags), None = read them now.
    Only flags of `hc run` (hc_run_help.txt, test_owner_task.py)."""
    if where != "local": return None
    first = first_line(task) + f" (issue #{issue}; branch lane/{issue}; commit with 'Fast-path: #{issue}' only for runner/tooling; open a PR, never merge; once its review PASS and CI are green run 'python3 tools/runner/card_now.py <pr>' once: merge card or approver now, #4865)" + KEEP_GOING + progress_note(issue)
    return model_pins.pin([hc, "run", "--bg", "--outlive-parent", "--no-parent", "--name", term_name(issue), "--cwd", str(cwd), "--label", "role=owner-worker",
            *(["--label", f"herdr.space={space}"] if space else []), "claude", "--model", model, *(["--effort", effort] if effort else []), *(lean_start.flags("owner-task") if lean is None else lean), first])      # #4513: the exact model + effort of the request; #5108: always named

def _run(cmd, timeout=30):
    """#4996: the default command runner: a seam argv (term_adapter.CMD) goes to runner.hc, anything else (herdr-app) to runner.run. -> (rc, out)."""
    import runner as R
    return R.hc(*cmd[1:], timeout=timeout) if cmd[:1] == [TA.CMD] else R.run(cmd, timeout=timeout)

def deliver(cmd, timeout=30):
    """#5325: _run for a `send` to a worker: one that runs on another machine gets the text over the link. -> (rc, why)."""
    import worker_place as WP
    n = cmd[2].rpartition("-")[2]; there = WP.place(n)
    if not there: return _run(cmd, timeout)
    a = WP.order(there, "send", issue=int(n), text=cmd[3])
    return (0, "") if a and a["ok"] else (1, a.get("why") if a else f"machine {there} does not answer; it is not known whether the worker got it")

def find_tab(ls_json, issue):
    """The tab ({id, name, ...}) of `herdr-app ls` that holds the worker's terminal, or None. ValueError when the text is not that list."""
    for s in json.loads(ls_json)["spaces"]:
        for t in s.get("tabs") or []:
            if any(x.get("name") == term_name(issue) for x in t.get("terminals") or []): return t
    return None

def show_tab(issue, app, run, clock=time.time, sleep=time.sleep):
    """#2791: name the worker's Herdr tab owner-task-<issue> (a new tab is only called by its number). app = herdr-app; run(cmd)->(rc, out).
    -> '' once Herdr itself lists the named tab within TAB_SECONDS, else why not. The shown tab is not switched."""
    t0, why = clock(), ""
    while clock() - t0 <= TAB_SECONDS:
        rc, out = run([app, "ls"])
        try:
            if rc != 0: raise ValueError(out)
            tab = find_tab(out, issue)
        except (ValueError, KeyError, TypeError, AttributeError):
            why = f"cannot read the Herdr window: {_one(out)}"
        else:
            if tab is None: why = f"no tab holds the terminal {term_name(issue)}"
            elif tab.get("name") == term_name(issue): return ""
            else:
                rc, out = run([app, "do", "tab.rename", "--id", tab.get("id"), "--name", term_name(issue)])
                why = "the tab was not renamed" + (f": {_one(out)}" if rc != 0 else "")
        sleep(1)
    return why or "Herdr did not answer in time"

def _one(text): return " ".join(str(text or "").split())[-200:]

def log_line(start, end, task, where, issue, pr, outcome, tok_in=None, tok_out=None, week_pct=None, rule=None):
    """ONE line per worker run. Unknown usage says 'unknown', never zero. rule (#4821) = the rule that closed the tab."""
    u = lambda v: "unknown" if v is None else (f"{v:g}" if isinstance(v, float) else str(v))
    return (f"{start} | {end or '-'} | task={' '.join(str(task).split())[:80]} | where={where} | issue=#{issue} | pr={pr or '-'} | outcome={outcome} | "
            f"tokens_in={u(tok_in)} tokens_out={u(tok_out)} week_pct={u(week_pct)}" + (f" | rule={rule}" if rule else ""))

def write_log(line, path=None):
    p = Path(path or RUNS / LOG)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f: f.write(line + "\n")
    except OSError: pass
    return line

_F = re.compile(r"(\w+)=(\S+)")
def parse_log(text):
    rows = []
    for ln in text.splitlines():
        parts = [x.strip() for x in ln.split("|")]
        if len(parts) < 8: continue
        d = dict(_F.findall(" ".join(parts[2:])))
        d["start"], d["end"] = parts[0], parts[1]
        d["task"] = parts[2][5:]
        rows.append(d)
    return rows

def _num(v):
    try: return float(v)
    except (TypeError, ValueError): return None

def _hours(a, b):
    from datetime import datetime
    try: return max(0.0, (datetime.strptime(b, "%Y-%m-%d %H:%M") - datetime.strptime(a, "%Y-%m-%d %H:%M")).total_seconds() / 3600)
    except ValueError: return None

def usage(rows, since=None, lane_week_pct=None):
    """Sums for the health report and the panel. since = 'YYYY-MM-DD HH:MM' lower bound (day or week start). week_pct sums only known values;
    `unknown_runs` counts runs without usage so a missing number is never shown as zero. share_vs_lanes = owner pct vs lanes pct when both known."""
    rs = [r for r in rows if not since or r["start"] >= since]
    known = [_num(r.get("week_pct")) for r in rs]; known = [x for x in known if x is not None]
    hrs = [h for h in (_hours(r["start"], r["end"]) for r in rs if r["end"] != "-") if h is not None]
    tk = [_num(r.get("tokens")) for r in rs]; tk = [x for x in tk if x is not None]       # #2654: the tracker's real tokens (filled by fill_usage), never a guess
    out = {"started": len(rs), "hours": round(sum(hrs), 2), "hours_known": len(hrs), "week_pct": round(sum(known), 2) if known else None, "unknown_runs": len(rs) - len(known),
           "tokens": round(sum(tk)) if tk else None}
    if known and lane_week_pct is not None: out["lanes_week_pct"] = lane_week_pct
    return out

def usage_text(u, prefix=True):
    """#2849: `owner workers:` once per line (prefix=False for the second part); hours only from runs that have ended, else 'no hours data' (never 0.0 h)."""
    wp = "unknown" if u["week_pct"] is None else f"{u['week_pct']} %"
    hrs = f"{u['hours']} h" if u.get("hours_known") else "no hours data"
    s = f"{'owner workers: ' if prefix else ''}{u['started']} started, {hrs}, {wp} of the week"
    if u.get("tokens") is not None: s += f", {u['tokens']} tokens"
    if u["unknown_runs"]: s += f" ({u['unknown_runs']} run(s) without usage numbers)"
    if u.get("lanes_week_pct") is not None: s += f"; normal lanes {u['lanes_week_pct']} %"
    return s

def projection(week_pct_now, burn_per_h, hours_left, workers_burn_per_h):
    """The one projection of 2645 plus the owner workers: projected week % at reset. Basis in words is returned too."""
    p = week_pct_now + (burn_per_h + workers_burn_per_h) * hours_left
    return p, f"now {week_pct_now:g} %, lanes {burn_per_h:g} %/h + workers {workers_burn_per_h:g} %/h x {hours_left:g} h left"

def warn(proj, base_proj, state, line=WARN_LINE):
    """The governor warning (never a refusal). Returns (text or '', new state). Fires once per crossing: when the projection goes over `line`
    (or the burn doubles vs. without workers) and no warning is active; re-arms when it falls back."""
    over = proj > line or (base_proj > 0 and proj >= 2 * base_proj)
    state = dict(state or {})
    if over and not state.get("warned"):
        state["warned"] = True
        add = proj - base_proj
        return (f"WARNING owner workers: projected week use {proj:.0f} % (+{add:.0f} % from workers; line {line:g} %). It only warns; "
                f"if the week stop (99 %) comes first, the newest normal lanes park first, the workers keep their hard stops."), state
    if not over: state["warned"] = False
    return "", state

_STATE_TXT = {"waiting-owner": "waiting for the owner (PR merged, owner step left)", "finished": "finished (PR merged, no owner step)", "gone": "not running (its tab is gone, the issue is open)", "resumed": "finished (a later RESUME task ended it)"}
def mark_away(workers, looks, now):
    """#5325: a worker on another machine: `at` = its tab was last seen there; no answer from that machine = `unreachable` (seconds). Its state stays: nothing says it stopped."""
    out = []
    for w in workers:
        d = (looks or {}).get(w.get("where"))
        w = {k: v for k, v in w.items() if k not in ("unreachable", "at")}
        if d and d["tabs"] is None: w = {**w, "at": int(now - d["down_s"]), "unreachable": int(d["down_s"]), "why": d["why"]}
        elif d and term_name(w["issue"]) in d["tabs"]: w["at"] = int(now)
        out.append(w)
    return out

def _away(w): return w.get("where") not in (None, *WHERES)
def _where_note(w):
    """What a screen adds to the title of a worker that is on another machine."""
    return "" if not _away(w) else f" [{w['where']}: unreachable]" if w.get("unreachable") is not None else f" [{w['where']}]"

def state_line(workers):
    """The orchestrator's state line: worker, where, issue, PR. workers = [{issue, where, pr, state}]."""
    if not workers: return "owner workers: none"
    return "owner workers: " + "; ".join(f"{term_name(w['issue'])} ({w.get('where','local')}, #{w['issue']}, PR {w.get('pr') or '-'}, {_STATE_TXT.get(w.get('state'), w.get('state', 'running'))}{': ' + w['step'] if w.get('step') and w.get('state') == 'waiting-owner' else ''}{f", unreachable: {w['where']} gave no answer for {w['unreachable'] // 60} min, it keeps running there" if w.get('unreachable') is not None else ''})" for w in workers)

def panel_rows(workers):
    """Separate panel rows (not lanes): one per owner worker."""
    return [{"kind": "owner-worker", "name": term_name(w["issue"]), "issue": w["issue"], "where": w.get("where", "local"), "pr": w.get("pr"), "state": w.get("state", "running"), "title": str(w.get("title") or "") + _where_note(w), **({"at": w.get("at"), "unreachable": w.get("unreachable") is not None} if _away(w) else {}), "blocked": bool(w.get("blocked")), "reported_done": bool(w.get("reported_done")), **({"step": w["step"]} if w.get("step") else {})} for w in workers]

# ---- #2654 part 2: the wiring. Pure functions on data the watchdog already reads (gh cache, usage.json, usage_hist, usage_by_entity, herdr terminals).
def _names(i): return {l.get("name") if isinstance(l, dict) else l for l in (i.get("labels") or [])}

def _reported(issue):
    """#2887: the last RESULT:/QUESTION: line in the cached comments is 'RESULT: DONE' (the final report is posted before it, so the tab may close)."""
    import trust      # only the owner login and the App bot may write a control line (#800): anyone can comment on the public repo
    last = None
    for c in trust.only(issue.get("comments") or []):
        for ln in str((c or {}).get("body") or "").splitlines():
            if re.match(r"\s*(RESULT|QUESTION):", ln): last = ln.strip()
    return bool(last and re.match(r"RESULT:\s*DONE\b", last))

def _remote(runs, n):
    """#2978: the run's own record .runs/<n>/where == remote (the runner never puts a `cloud` label on it)."""
    try: return (Path(runs) / str(n) / "where").read_text(encoding="utf-8").strip() == "remote"
    except (OSError, TypeError): return False

def _epoch(t):
    """#2978: ISO 'YYYY-MM-DDTHH:MM:SSZ' -> epoch seconds (UTC); None when missing or unreadable."""
    import calendar
    try: return calendar.timegm(time.strptime(str(t)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return None

def _owner_step(issue, labels):
    """#4176: the recorded owner step of an open issue: its `OWNER-ACTION:` line (trusted author, body or comments) or the label owner-action / ready-for-human / owner-merge. None = no step."""
    import trust
    texts = ([issue.get("body") or ""] if trust.ok(issue) else []) + [str((c or {}).get("body") or "") for c in trust.only(issue.get("comments") or [])]
    m = next((x.group(1) for t in texts for x in [re.search(r"^\s*OWNER-ACTION:\s*(.+?)\s*$", t, re.M)] if x), None)
    if m: return m
    if labels & {"owner-action", "ready-for-human", "owner-merge"}: return str(issue.get("title") or "owner step")
    return None

KEEP_LABEL = "keep-open"      # #4910: the owner said keep this worker's tab open (until he says close)
def keep_cmd(gh, issue, on):
    """#4910: the one command that marks (on) or unmarks the owner's keep-open on an owner worker."""
    return [gh, "issue", "edit", str(issue), "--add-label" if on else "--remove-label", KEEP_LABEL]

def parents(body, self_n=None):
    """#4910: the parent issues an owner task names in its body: 'Parent: #n', 'Part of #n', 'on issue n', 'of issue n' (a resume task names its parent this way)."""
    ns = [int(m) for m in re.findall(r"(?i)\b(?:parent:?|part of|on issue|of issue)\s*#?(\d+)", str(body or ""))]
    return [n for i, n in enumerate(ns) if n != self_n and n not in ns[:i]]

def open_items(text):
    """#4910: the open items of a progress file: unchecked '- [ ]' lines and the bullets under a 'Next' / 'In progress' / 'Open' heading ('none' does not count)."""
    out, sec = [], False
    for ln in str(text or "").splitlines():
        h = re.match(r"\s*#+\s*(.+?)\s*$", ln)
        if h: sec = bool(re.match(r"(?i)(next|in progress|open|todo|to do)\b", h.group(1))); continue
        m = re.match(r"\s*[-*]\s+\[ \]\s+(.+?)\s*$", ln)
        if m: out.append(m.group(1)); continue
        b = re.match(r"\s*[-*]\s+(?!\[[xX]\])(.+?)\s*$", ln)
        if sec and b and not re.fullmatch(r"(?i)(none|nothing|-|n/a)\.?", b.group(1)): out.append(b.group(1))
    return out

def _progress_text(issue):
    try: return Path(progress_path(issue)).read_text(encoding="utf-8")
    except OSError: return None

def resumes(issue):
    """#5068: the older owner workers an owner task takes over: a title that starts 'RESUME' (after 'Owner task:') and names 'owner-task-<n>' or 'worker <n>'. [] for any other task."""
    title, body = str(issue.get("title") or ""), str(issue.get("body") or "")
    if not re.match(r"\s*(Owner task:\s*)?RESUME\b", title): return []
    ns = [int(a or b) for a, b in re.findall(r"(?i)\bowner-task-(\d+)|\bworker\s+#?(\d+)", title + "\n" + body)]
    return [n for i, n in enumerate(ns) if n != issue.get("number") and n not in ns[:i]]

ENDED = ("merged", "closed", "reported", "finished", "waiting-owner", "resumed")      # nothing of the worker's own runs any more
WORKING = ("running", "waiting")      # #5068: the only states a screen may show as work going on

def mark_resumed(workers):
    """#5068: a worker whose RESUME task has ended is finished too, even with its own issue still open (4909 -> 4822 -> 4789). Newest first, so a chain ends in one pass."""
    by = {w["issue"]: dict(w) for w in workers}
    for n in sorted(by, key=lambda n: n or 0, reverse=True):
        if by[n]["state"] in ENDED:
            for old in by[n].get("resumes") or []:
                if old in by and old < n and by[old]["state"] not in ENDED: by[old]["state"] = "resumed"
    return [by[w["issue"]] for w in workers]

def tabs_for(w, terminals, looks=None):
    """#5325: the tabs of the machine this worker is on: here `terminals`, else that machine's last look. None = not known (also: cloud, no tabs; a worker that look did not ask about)."""
    if not _away(w): return terminals if w.get("where") != "cloud" else None
    d = (looks or {}).get(w["where"]) or {}
    return d.get("tabs") if w["issue"] in (d.get("asked") or ()) else None

def mark_gone(workers, terminals, before=(), looks=None):
    """#5068: a local worker with no herdr tab is not running, whatever its issue says. terminals None (herdr unknown) = the last known answer stays (`before` = the saved workers); a tab that is back = running."""
    was = {w.get("issue") for w in before or [] if w.get("state") == "gone"}
    out = []
    for w in workers:
        if w.get("where") != "cloud" and w["state"] in (*WORKING, "gone"):
            tabs = tabs_for(w, terminals, looks)
            gone = w["issue"] in was if tabs is None else term_name(w["issue"]) not in tabs
            w = {**w, "state": "gone" if gone else "running" if w["state"] == "gone" else w["state"]}
        out.append(w)
    return out

def _due(body):
    """Epoch of the issue's 'Due:' line (due.due_of), 0 when it has none."""
    import due
    d = due.due_of(body)
    return d[1] if d else 0

def workers_of(gh, runs=None):
    """Owner workers from the gh cache: every issue (open or closed) labelled owner-worker -> [{issue, where, pr, state}].
    state: running | waiting-owner (PR merged, issue open, owner step recorded) | finished (PR merged, issue open, no owner step) | reported (no PR, RESULT: DONE) | parked (waits for the owner / blocked) | merged | closed. pr = '#n' of the PR whose branch is lane/<issue> (or, while open, lane/<issue>-*) or that says Fixes #<issue>."""
    import worker_place      # #5325
    gh = gh or {}; out = []
    open_nums = {i.get("number") for i in gh.get("open") or []}
    for i in [*(gh.get("open") or []), *(gh.get("closed") or [])]:
        ls = _names(i)
        if "owner-worker" not in ls: continue
        n = i.get("number")
        prs = [p for p in gh.get("prs") or [] if p.get("headRefName") == f"lane/{n}" or re.search(rf"(?i)\bfixes\s+(\S*#)?{n}\b", str(p.get("body") or ""))
               or str(p.get("headRefName")).startswith(f"lane/{n}-") and str(p.get("state", "")).upper() == "OPEN"]      # #5198: a later PR on lane/<n>-suffix is still open work
        prs = [p for p in prs if str(p.get("state", "")).upper() == "OPEN" or not re.search(rf"(?i)\bpart of\s+(\S*#)?{n}\b", str(p.get("body") or ""))]      # #5068: a job in several PRs: a merged "Part of" PR does not finish the worker, its last PR says Fixes
        pr = next((p for p in prs if str(p.get("state", "")).upper() == "OPEN"), prs[0] if prs else None)
        done = str(i.get("state", "OPEN")).upper() == "CLOSED"
        merged = pr is not None and (str(pr.get("state", "")).upper() == "MERGED" or bool(pr.get("mergedAt")))
        st = ("merged" if merged else "closed") if done else "parked" if ls & {"blocked", "ready-for-human"} else "running"
        step = None
        if st == "running" and merged:      # #3504: PR merged, issue open: finished, not running. #4176: it waits for the owner ONLY when a concrete owner step is recorded
            step = _owner_step(i, ls)
            st = "waiting-owner" if step else "finished"
        said_done = _reported(i)
        if st == "running" and pr is None and said_done: st = "reported"      # #2887: no PR and the worker's last RESULT line is DONE: it is finished
        rec = _remote(runs or os.environ.get("RUNNER_RUNS"), n)
        po = [p for p in parents(i.get("body"), n) if p in open_nums]      # #4910: the parent issue still has open work
        out.append({"issue": n, "where": "cloud" if "cloud" in ls or rec else worker_place.place(n, runs) or "local", "record": rec, "created": _epoch(i.get("createdAt")), "pr": f"#{pr['number']}" if pr else None, "state": st, "title": str(i.get("title") or ""), "blocked": "blocked" in ls, "resumes": resumes(i),
                    "keep": KEEP_LABEL in ls, "due": _due(i.get("body")), "reported_done": said_done,"parents_open": po, **({"step": step} if step else {})})   # #4105: the title is what the panel and the console show
    return sorted(out, key=lambda w: w["issue"] or 0)

IDLE_S = 900         # a worker tab idle this long (and its issue still open) = one idle alarm
def mark_waiting(workers, asked):
    """#3022: a running worker whose issue (or its PR's issue) has an open owner question (asked = issue numbers) is 'waiting' (for the owner), not idle."""
    return [{**w, "state": "waiting"} if w["state"] == "running" and w["issue"] in set(asked or ()) else w for w in workers]

def reconcile(workers, terminals, now, idle_s=IDLE_S, looks=None):
    """Alarms for the workers that are not moving: parked (issue waits), stale (local, the herdr tab is gone), idle (tab idle over idle_s).
    terminals = {name: {status, idle_s}} from herdr; None = herdr unknown (no stale/idle claims). -> [{issue, kind, text}]. Never for merged/closed/reported."""
    import worker_place
    out = []
    for w in workers:
        if w["state"] in ENDED: continue
        n, name = w["issue"], term_name(w["issue"])
        if w["state"] == "parked" and (w.get("due") or 0) > now: continue      # #6546: held until its Due: no parked reminder
        if w["state"] == "parked": out.append({"issue": n, "kind": "parked", "text": f"owner worker #{n} is parked (blocked or waiting for the owner)"}); continue
        if w.get("where") == "cloud":      # #2978: no herdr tab for it, so never 'tab gone'; no run record 15 min after start = one 'never started' alarm
            if w["state"] == "running" and not w.get("record") and w.get("created") and now - w["created"] >= IDLE_S:
                out.append({"issue": n, "kind": "never-started", "text": f"owner worker #{n} runs in the cloud but has no run record {int((now - w['created']) // 60)} min after its start (never started)"})
            continue
        if (w.get("unreachable") or 0) >= worker_place.ALARM_S:      # #5325
            out.append({"issue": n, "kind": "unreachable", "text": f"owner worker #{n} runs on machine {w['where']}, which gives no usable answer for {w['unreachable'] // 60} min ({w.get('why')}). It keeps running there; nothing was started in its place. Check the link or that machine"})
        tabs = tabs_for(w, terminals, looks)
        if "where" not in w or tabs is None: continue
        t = tabs.get(name)
        if t is None: out.append({"issue": n, "kind": "stale", "text": f"owner worker #{n} is still open but its herdr tab {name} is gone" + (f" on machine {w['where']} (stale: close the issue, or start it fresh: owner_task.py move-to {n} {w['where']})" if _away(w) else " (stale: close the issue or restart the worker)")})
        elif w["state"] == "waiting": continue      # #3022: an open owner question on its issue/PR: it waits for the owner, not idle (a gone tab above still alarms)
        elif tab_idle(t, idle_s):
            out.append({"issue": n, "kind": "idle", "text": f"owner worker #{n} has been idle for {int(float(t.get('idle_s') or 0) // 60)} min with its issue open"})
    return out

def fill_usage(table, path=None):
    """Put the usage tracker's real numbers (usage_by_entity rows named owner-task-<issue>, UE.classify) into the log line of that run: tokens and week_pct,
    only where the table knows them (unknown stays 'unknown'); week_pct keeps the larger value (the table is a rolling 24 h). -> how many lines changed."""
    p = Path(path or RUNS / LOG)
    try: lines = p.read_text(encoding="utf-8").splitlines()
    except OSError: return 0
    by = {}
    for r in (table or {}).get("rows") or []:
        m = re.fullmatch(r"owner-task-(\d+)", str(r.get("entity") or ""))
        if m:
            a = by.setdefault(int(m.group(1)), {"tokens": 0.0, "week_pct": None})
            a["tokens"] += float(r.get("tokens") or 0)
            if r.get("week_pct") is not None: a["week_pct"] = (a["week_pct"] or 0.0) + float(r["week_pct"])
    n, out = 0, []
    for ln in lines:
        m = re.search(r"\| issue=#(\d+) \|", ln); a = by.get(int(m.group(1))) if m else None
        if a:
            new = ln
            tk = re.search(r" tokens=(\d+)", new)
            if a["tokens"] > 0 and (not tk or int(tk.group(1)) != round(a["tokens"])):
                new = re.sub(r" tokens=\d+", "", new) + f" tokens={round(a['tokens'])}"
            wp = re.search(r"week_pct=(\S+)", new)
            if a["week_pct"] is not None and (wp is None or _num(wp.group(1)) is None or a["week_pct"] > _num(wp.group(1))):
                new = re.sub(r"week_pct=\S+", f"week_pct={a['week_pct']:g}", new)
            if new != ln: ln = new; n += 1
        out.append(ln)
    if n:
        try: p.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
        except OSError: return 0
    return n

def _save(runs, d):
    try:
        Path(runs).mkdir(parents=True, exist_ok=True); (Path(runs) / "owner_task.json").write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass

def _load(runs):
    try: d = json.loads((Path(runs) / "owner_task.json").read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def governor_tick(now, usage_json, hist, runs=None, alarm=None, today=None, workers=None, alarms=()):
    """The governor's view of the owner workers (watchdog, every minute). The week meter already includes what the workers burn; this splits it:
    workers_burn = their week % since `today` 00:00 (default: 24 h back) / 24 h from the log (known values only, never more than the whole burn),
    lanes_burn = the rest. projection() puts them together, warn() gives ONE warning per crossing: alarm('OWNER-WORKER-BURN', 'owner_task', text)
    (alerts.py: panel, inspector, Slack). Only warns, changes no lane. Keeps .runs/owner_task.json for the panel, the orchestrator state and the health report:
    warn, basis, day/week usage sums, the workers, their panel rows, state line and alarms. -> the saved dict."""
    runs = Path(runs or RUNS)
    import pace
    wk, reset = pace.week_of(usage_json)
    st = _load(runs); d = {"at": now, "warn": "", "basis": st.get("basis", ""), "state": st.get("state") or {}}
    try: rows = parse_log((runs / LOG).read_text(encoding="utf-8")) if (runs / LOG).exists() else []
    except OSError: rows = []
    day0 = (today or time.strftime("%Y-%m-%d", time.localtime(now - 86400))) + " 00:00"
    d["usage_day"] = usage(rows, time.strftime("%Y-%m-%d 00:00", time.localtime(now)) if today is None else day0)
    d["usage_week"] = usage(rows, time.strftime("%Y-%m-%d 00:00", time.localtime(now - 6 * 86400)) if today is None else "0000")
    ws = list(workers or [])
    d["usage_line"] = usage_text(d["usage_day"]) + " (today); " + usage_text(d["usage_week"], False) + " (7 days)"   # #2849: the prefix once
    d["workers"], d["state_line"], d["panel_rows"] = ws, state_line(ws), panel_rows(ws)
    d["alarms"] = list(alarms)
    pts = sorted((h["at"], h["week"]) for h in hist or [] if isinstance(h.get("week"), (int, float)) and h.get("at") is not None)
    known = [x for x in (_num(r.get("week_pct")) for r in rows if r["start"] >= day0) if x is not None]
    if wk is not None and reset and reset > now and len(pts) >= 2 and pts[-1][0] > pts[0][0] and known:
        hours = (pts[-1][0] - pts[0][0]) / 3600
        total = max(0.0, (pts[-1][1] - pts[0][1]) / hours)           # the whole week burn per hour (workers included)
        wb = min(total, sum(known) / 24.0)
        left = (reset - now) / 3600
        proj, basis = projection(wk, total - wb, left, wb)
        base, _ = projection(wk, total - wb, left, 0.0)
        text, ws_state = warn(proj, base, st.get("warn_state"))
        d["warn_state"], d["basis"], d["projected"] = ws_state, basis, round(proj, 1)
        if text:
            d["warn"] = text
            if alarm:
                try: alarm("OWNER-WORKER-BURN", "owner_task", text + " Basis: " + basis)
                except Exception: pass
        elif ws_state.get("warned"): d["warn"] = st.get("warn", "")      # still over: the panel keeps showing the one warning
    else: d["warn_state"] = st.get("warn_state") or {}
    _save(runs, d)
    return d

def close_cmds(hc, issue):
    """#2796: the hc commands that end the worker and remove its terminal (`hc` has no `close`: kill, then rm, by name like the runner does)."""
    return [[hc, "kill", term_name(issue)], [hc, "rm", term_name(issue)]]

def idle_terms(live, runs, now):
    """{name: {status, idle_s}} of the live tabs {name: row}. #5200: {tab: idle since} is on disk (owner_task_idle.json), so a watchdog restart does not start the clock again."""
    f = Path(runs) / "owner_task_idle.json"
    try: saved = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): saved = {}
    if not isinstance(saved, dict): saved = {}
    idle = {n: saved.get(n, now) for n, t in live.items() if t.get("status") in ("idle", "done")}
    if idle != saved: f.write_text(json.dumps(idle), encoding="utf-8")
    return {n: {"status": t.get("status"), "idle_s": now - idle[n] if n in idle else 0} for n, t in live.items()}

def _transcript(name, now, **k):
    import handoff, runner as R, usage_entities as UE
    return handoff.find_transcript(name, {}, UE.projects_root(), R.CFG.get("main_checkout", str(R.ROOT)), now, UE.known_prompts(), UE.classify, **k)

def window(issue, now):
    """#5200: the worker's transcript on this machine: the owner talking, RESULT: DONE (handoff.owner_window)."""
    import handoff
    return handoff.owner_window(_transcript(term_name(issue), now, window_s=86400), now, KEEP_S)

def context_pass(ts, now, send, log, alarm):
    """The context check of the owner workers among the terminals `ts` of this machine: #4839 ONE progress-file notice at ~120k; #4964 then the restart fresh from the progress file."""
    import handoff, runner as R
    def restart(name, addr, issue):
        row = R.hc_json("get", addr, "--json") or {}
        row = row.get("terminal") if isinstance(row.get("terminal"), dict) else row
        return restart_tab(TA.CMD, issue, row, lambda c: R.hc(*c[1:], timeout=60)[0])
    def saved(issue):
        try: return os.path.getmtime(progress_path(issue))
        except OSError: return None
    status = {t.get("name"): t.get("status") for t in ts if t.get("state") == "live"}
    return handoff.owner_task_tick(dict(tabs=handoff.owner_task_tabs(ts), cfg=R.CFG, now=now, send=send, log=log, state_file=R.RUNS / "handoff.json",
        find=lambda name: _transcript(name, now), restart=restart, saved=saved, status=lambda name: status.get(name), alarm=alarm))

def tab_idle(t, limit):
    """#4870: the one 'idle/done tab, idle for at least `limit` s' check (reconcile's idle alarm and close_finished's keep rule)."""
    return str((t or {}).get("status")) in ("idle", "done") and float((t or {}).get("idle_s") or 0) >= limit

CONTINUE = "You are idle and your progress file has open items. Go on with them now; stop only when the work is merged, or ask a real owner question through owner_q."      # sent by stuck_wire (the stuck ladder)
KEEP_S = 1800       # #4821, #5200: a finished tab is never closed within 30 min of the owner's last message; without RESULT: DONE (or a readable transcript) it also needs 30 min idle (#4964: was 60)
DONE_S = 600        # #5200: a finished worker that said RESULT: DONE waits only this long, so the tab closes within 30 min of its last merge (the owner's last message still holds it KEEP_S)
_OUTCOME = {"reported": "done-no-pr", "closed": "closed", "merged": "merged", "waiting-owner": "merged", "finished": "merged"}
def close_finished(workers, terminals, close, hc, now, logpath=None, progress=_progress_text, window=lambda n: None, looks=None, close_away=None):
    """#2887 (watchdog, every minute): a LOCAL worker that is finished (PR merged, issue closed, or no PR and its report says RESULT: DONE) and whose tab is still live
    gets its tab closed + ONE end log line. Needs no runner `end` (a no-PR task never reaches it; `manual` issues are skipped by the runner). Working, parked and
    PR-open workers keep the tab; terminals None (herdr unknown) = nothing. #4821: a tab idle under KEEP_S (or idle time unknown) is kept, so the owner's open
    conversation is never cut; the log line names the rule. #4910: never closed while work remains (a parent issue still open, or the progress file
    lists open items: progress(issue)->text or None) or the owner marked it keep-open (label, `owner_task.py keep-open <n> [--off]`). close(cmd)->rc. -> the issues closed.
    #5200: window(issue) -> handoff.owner_window of the tab's transcript, or None (unreadable). The owner wrote under KEEP_S ago = kept; else, when the worker said
    RESULT: DONE (in the window or on the issue), DONE_S quiet is enough. Without a readable window the wait stays KEEP_S.
    #5325: a worker on another machine: the same rules on what that machine said (looks); close_away(machine, issue) -> True when it is closed there."""
    out = []
    for w in workers:
        n = w["issue"]
        tabs, away = tabs_for(w, terminals, looks), _away(w)
        if w["state"] not in _OUTCOME or tabs is None: continue
        if term_name(n) not in tabs:
            if away: import worker_place; worker_place.forget(n, RUNS)      # ended and its tab is gone there: that machine needs no more looks for it
            continue
        t = tabs[term_name(n)] or {}
        if not tab_idle(t, DONE_S) or w.get("keep") or w.get("parents_open") or (t.get("open") if away else open_items(progress(n))): continue
        win = window(n) if not away else t.get("window") and {**t["window"], "owner_s": float("inf") if t["window"].get("owner_s") is None else t["window"]["owner_s"]}
        wait = DONE_S if win and (win["done"] or w.get("reported_done")) else KEEP_S
        if (win and win["owner_s"] < KEEP_S) or not tab_idle(t, wait): continue
        if away:
            if not close_away(w["where"], n): continue
        else:
            for c in close_cmds(hc, n): close(c)
        write_log(log_line("-", now, "owner worker", w.get("where") or "local", n, w.get("pr"), _OUTCOME[w["state"]], rule=f"close_finished:idle>={wait // 60}min"), logpath)
        out.append(n)
    return out

def orphan_tabs(workers, terminals, seen):
    """#4031: a finished (idle/done for KEEP_S) owner-task-<n> tab whose issue is not in the owner worker registry (no owner-worker label): close_finished never sees it,
    and its claude process counts as PC load. -> (texts to report now, new seen). Each tab is named ONCE (seen = tab names already reported; a gone tab is forgotten).
    Reported, not closed: an unknown task may still be the owner's open conversation. terminals None (herdr unknown) = nothing, seen kept. Pure."""
    if terminals is None: return [], list(seen or [])
    known = {term_name(w["issue"]) for w in workers or []}
    keep = [n for n in seen or [] if n in terminals]
    out = []
    for name in sorted(filter(None, terminals)):      # #5200: a live terminal may have no name
        m = re.fullmatch(r"owner-task-(\d+)", name)
        if not m or name in known or name in keep or not tab_idle(terminals[name], KEEP_S): continue
        keep.append(name)
        out.append(f"owner-task tab {name} is finished (idle {int(float(terminals[name].get('idle_s') or 0) // 60)} min) but #{m.group(1)} is not an owner worker "
                   f"(no owner-worker label), so the watchdog does not close it and it counts as PC load: close it (hc kill {name}; hc rm {name}) or label the issue owner-worker")
    return out, keep

def _flag(argv, name):
    """The value after `--name` in an argv list, '' when there is none."""
    return next((argv[i + 1] for i, x in enumerate(argv[:-1]) if x == name), "")

def resume_task(issue, why=""): return f"resume of issue #{issue} in a fresh context{why}: your progress file is the hand-over, read it first and go on from it"

def resume_cmd(hc, issue, row, cwd):
    """#4964: the herdr command of the fresh worker that replaces the tab of `issue` at ~120k context: the same tab name, space, model and effort as the old terminal `row` (hc get),
    first message = resume from the progress file. An old tab that was started with no --model gets the model of the issue's labels (#5108: no start on the PC default).
    None when the old argv is missing or holds no claude start (a restart never changes a named model or effort)."""
    import recover
    argv = recover._argv(row or {})
    if not any(re.split(r"[\\/]", w)[-1].lower() in ("claude", "claude.exe", "claude.cmd") for w in argv): return None      # #5200: the foreground argv names claude by its full path
    model, effort = model_pins.short(_flag(argv, "--model")), _flag(argv, "--effort")      # #5110: a pinned id back to its name, so an unpin holds
    if not model: model, effort = label_pick(issue)
    return spawn_cmd(hc, issue, resume_task(issue, " (restarted at about 120k tokens)"), "local", cwd, recover._labels(row).get("herdr.space", ""), model, effort)

def not_here(issue=None):
    """#5323: '' = this machine holds the owner-task workers, else why not. A cloud worker is on no machine.
    #5325: also '' for the worker of `issue` that the holder ordered to run on this machine."""
    import placement, worker_place as WP
    why = placement.why_not("owner_tasks", RUNS)
    return WP.refused(h) if why and issue and (h := WP.home(issue, RUNS)) else why

def restart_tab(hc, issue, row, run, cwd=None, now=None, logpath=None):
    """#4964: close the worker's tab and start the fresh one under the same name (run(cmd)->rc). -> (ok, why). Not started when the new command cannot be built
    (the old window stays). The log line says `restarted`."""
    if why := not_here(issue): return False, why      # #5323: before the old tab is closed
    cmd = resume_cmd(hc, issue, row, cwd or HERE.parent.parent)
    if not cmd: return False, "model of the old terminal unknown"
    import worker_place; cmd[-1] += worker_place.tell_line(issue, RUNS)      # #5325
    for c in close_cmds(hc, issue): run(c)
    rc = run(cmd)
    if rc == 0: note_who(issue, model_pins.short(_flag(cmd, "--model")), _flag(cmd, "--effort"), logpath)
    write_log(log_line("-", now or time.strftime("%Y-%m-%d %H:%M"), "owner worker", "local", issue, None, "restarted" if rc == 0 else f"restart-failed rc={rc}", rule="restart:120k"), logpath)
    return rc == 0, "" if rc == 0 else f"start rc={rc}"

def follow_up_cmd(hc, issue, text):
    """A follow-up message for the running worker (the same hc send the orchestrator uses for lanes)."""
    return [hc, "send", term_name(issue), str(text).rstrip() + KEEP_GOING]      # #5069: every follow-up repeats the keep-going rule

def move(running, new, hc, run, comment):
    """#2916: a part of the running worker's task moved to a new issue: tell the worker to drop it, link both issues.
    run(cmd)->rc, comment(issue, text). The worker must be told first; if hc send fails nothing is linked. -> (rc, one line)"""
    if running == new: return 2, "refused: the two issues are the same"
    msg = f"Drop the part that moved to #{new}: do not build it here (#{new} does it). Keep only the rest of #{running}."
    rc = run(follow_up_cmd(hc, running, msg))
    if rc != 0: return 2, f"hc send failed rc={rc}: the worker of #{running} was not told, nothing linked"
    comment(running, f"Moved a part of this task (#{running}) to #{new}; the worker was told to drop it.")
    comment(new, f"This issue (#{new}) got a part moved here from the running owner worker of #{running}; that worker was told to drop this part.")
    return 0, f"#{running} worker told to drop; #{running} and #{new} linked"

def wait_visible(issue, ls, clock=time.time, sleep=time.sleep):
    """True when `ls()` (the text of `hc ls`) lists the worker's tab within TAB_SECONDS."""
    t0 = clock()
    while clock() - t0 <= TAB_SECONDS:
        if term_name(issue) in (ls() or ""): return True
        sleep(1)
    return False

def end(issue, result, pr, where, task, start_time, labels, checkout, close=None, finish=None, now=None, logpath=None, hc=None):
    """#2655 The end of an owner worker run; `result` is the string the runner got (DONE ... / BLOCKED ... / STUCK ... / PARKED ...).
    DONE (the PR merged) -> outcome 'merged'; BLOCKED/STUCK (review or CI failed) -> fast_path.finish reverts the live local commits -> 'reverted'
    (or 'revert-failed', said loudly). Either way the tab is closed (cloud has none) and ONE end log line (outcome, PR) is written.
    Anything else (PARKED, ...) is still waiting: nothing closed, nothing logged. close(cmd)->rc and finish(n, result, labels, checkout) are injected.
    #4870: a worker the owner marked keep-open keeps its tab (close_finished closes it once he unmarks it)."""
    import fast_path as F
    out = (finish or F.finish)(issue, result, labels, checkout)
    if out in (None, "waiting"): return "waiting"
    now = now or time.strftime("%Y-%m-%d %H:%M")
    import worker_place as WP
    if where == "local" and (there := WP.place(issue)):      # #5325: its tab is on another machine; no answer = close_finished tries again
        if KEEP_LABEL not in (labels or []): WP.close(there, issue)
        where = there
    if where == "local" and KEEP_LABEL not in (labels or []):
        import runner as R
        for c in close_cmds(hc or TA.CMD, issue): (close or (lambda c: (R.hc(*c[1:], timeout=30) if c[:1] == [TA.CMD] else R.run(c, timeout=30))[0]))(c)
    write_log(log_line(start_time, now, task, where, issue, pr, out), logpath)
    return out

MODELS = ("opus", "sonnet", "haiku")       # #4513: what a task start can really run; anything else is a blocker, never a silent other model
URGENCIES = ("normal", "express")
DEFAULT_EFFORT = "high"

def request_from_args(model, effort, urgency, task):
    """#4513: the owner's own flags -> the exact request (task_request.make), or None when he named no model (the plain start). The order is verified (refuse) before this is used, so the source is the owner."""
    if not (model or effort or urgency): return None
    import task_request as TR
    return TR.make("owner", model or "sonnet", effort or DEFAULT_EFFORT, urgency or "normal", " ".join(str(task).split())[:80])

def start(task, quote, where=DEFAULT_WHERE, src=None, owner_id="", make_issue=None, spawn=None, now=None, logpath=None, cloud_link=None, ls=None, clock=time.time, sleep=time.sleep, space="", show=None, tab=True, label=None,
          request=None, substitute=None, consent=None):
    """#4513 (wires task_request.py, #2755): with a `request` (task_request.make) the start keeps the exact request: model / urgency not available -> the blocker is reported and NOTHING starts
    (no issue, no terminal) unless `consent` ({'by': ...}, who may consent is task_request's rule) allows the `substitute`. Requested vs actual is logged (task_requests.jsonl) and its
    line (task_request.result_line) ends the answer. Without a request: the plain start. Never starts anything for a refused order. -> (ok, one line)."""
    if not request: return _start(task, quote, where, src, owner_id, make_issue, spawn, now=now, logpath=logpath, cloud_link=cloud_link, ls=ls, clock=clock, sleep=sleep, space=space, show=show, tab=tab, label=label)
    import task_request as TR
    why = refuse(task, quote, src, owner_id, where)
    if why: return False, f"refused: {why}"
    res = TR.resolve(request, set(MODELS), set(URGENCIES), substitute, consent)
    try: TR.log(request, res)
    except Exception: pass      # the log is a record, not a gate
    line = TR.result_line(request, res)
    if res["actual"] is None: return False, f"refused: nothing started, nothing substituted. {line}"
    ok, said = _start(task, quote, where, src, owner_id, make_issue, spawn, model=res["actual"]["model"], effort=res["actual"]["effort"], requested=line, now=now, logpath=logpath, cloud_link=cloud_link, ls=ls, clock=clock, sleep=sleep, space=space, show=show, tab=tab, label=label)
    return ok, f"{said} | {line}"

def _start(task, quote, where=DEFAULT_WHERE, src=None, owner_id="", make_issue=None, spawn=None, now=None, logpath=None, cloud_link=None, ls=None, clock=time.time, sleep=time.sleep, space="", show=None, tab=True, label=None, model="", effort="", requested=""):
    """Start an owner worker. make_issue(title, body, labels)->issue number; spawn(cmd)->rc or (rc, output); show(issue)->'' or why no Herdr tab (show_tab).
    label(issue, [names]) adds labels once the terminal runs (#2796: `manual`, so no normal lane takes the same issue; a failed start keeps it startable).
    tab=False (--no-tab): no Herdr tab, the worker runs only as the hc terminal. Returns (ok, one-line answer). The one line names the terminal or the link."""
    if not tab: space, show = "", None
    why = refuse(task, quote, src, owner_id, where)
    if why: return False, f"refused: {why}"
    now = now or time.strftime("%Y-%m-%d %H:%M")
    title = "Owner task: " + " ".join(task.split())[:70]
    away = where not in WHERES
    if away:      # #5325: asked before the issue is made
        import worker_place as WP
        if why := WP.cannot(where): return False, f"refused: {why}"
    named = [f"model:{model}", f"effort:{effort}"] if where == "cloud" and model else []      # #5130: the runner starts a cloud order from the labels
    n = make_issue(title, issue_body(task, quote, where, requested.replace("REQUESTED ", "", 1) if requested else "").replace("{term}", "owner-task-<issue>"), [*LABELS, *named])
    if where == "cloud":
        if label: label(n, ["cloud"])      # #2978: listed as cloud from the first second, before any run record exists
        link = (cloud_link or (lambda i: f"cloud run of #{i} (runner picks it in the fast slot)"))(n)
        write_log(log_line(now, None, task, where, n, None, "started"), logpath)
        return True, f"owner worker #{n} started in the cloud: {link}"
    if not model: model, effort = label_pick(n)      # #5108: no model named by the owner = the inbox's choice, never the PC default
    if away: return _start_away(where, n, task, model, effort, now, logpath, label)
    cmd = spawn_cmd(TA.CMD, n, task, where, HERE.parent.parent, space, model, effort)
    res = spawn(cmd) if spawn else 1
    rc, said = res if isinstance(res, tuple) else (res, "")
    if rc != 0:
        out = f"spawn-failed rc={rc}"
        write_log(log_line(now, now, task, where, n, None, out), logpath)
        return False, f"issue #{n} made but the herdr tab did not open ({out}{': ' + _one(said) if _one(said) else ''}); the runner picks it up as a normal fast task"
    if ls and not wait_visible(n, ls, clock, sleep):      # #2655: the terminal must show in `hc ls` within TAB_SECONDS
        write_log(log_line(now, None, task, where, n, None, "started"), logpath)
        write_log(log_line(now, now, task, where, n, None, "tab not visible"), logpath)
        return False, f"issue #{n} made but the herdr tab {term_name(n)} is not visible after {TAB_SECONDS} s (tab not visible)"
    if label: label(n, [NL.HAND])
    note_who(n, model, effort, logpath)
    why = show(n) if show else ""
    write_log(log_line(now, None, task, where, n, None, "started-no-tab" if why else "started"), logpath)
    if why: return False, f"owner worker #{n} is running (terminal {term_name(n)}) but no Herdr tab of that name shows it: {why}"
    if not tab: return True, f"owner worker #{n} started without a Herdr tab: hc attach {term_name(n)} ({model} {effort})"
    return True, f"owner worker #{n} started: herdr tab {term_name(n)} ({model} {effort})"

def _start_away(where, n, task, model, effort, now, logpath, label):
    """#5325: the start of issue n on another machine. No answer = it may run there: the issue is marked like a started one, so no lane builds it a second time."""
    import worker_place as WP
    ok, why = WP.start(where, n, task=task, model=model, effort=effort, asker=os.environ.get("OREN_ROLE") or "inspector")
    if ok is not False and label: label(n, [NL.HAND])
    if ok: note_who(n, model, effort, logpath)
    write_log(log_line(now, now if ok is False else None, task, where, n, None, "started" if ok else "start-unknown" if ok is None else "spawn-failed"), logpath)
    if ok: return True, f"owner worker #{n} started on machine {where}: terminal {term_name(n)} there ({model} {effort})"
    if ok is None: return False, f"issue #{n} made, but {why} to the start: not known whether the worker runs on {where}. Nothing was started elsewhere; the watchdog says it as soon as {where} answers"
    return False, f"issue #{n} made but the worker did not start on {where} ({_one(why)}); the runner picks it up as a normal fast task"

def main(argv=None):
    """owner_task.py start [--where local|cloud|<machine>] [--no-tab] --quote Q [--via chat|slack|dot --user U --thread TS --order-thread TS --from-owner --unsure --confirmed --relay-switch] TASK
    owner_task.py follow-up <issue> --same-task <text> [--dry]   (#2881: only a clarification of the SAME task; new work = its own issue)
    owner_task.py move <running-issue> <new-issue>   (#2916: the running worker drops that part; both issues linked)
    owner_task.py move-to <issue> local|<machine>   (#5325: stop the worker where it is and start it fresh there from its progress file; its own place = only a fresh start)
    owner_task.py usage [--day|--week]   (no flag = today)
    owner_task.py keep-open <issue> [--off]   (#4910: the owner says keep this worker's tab open; --off = he says close, the watchdog may close it when done)"""
    import argparse
    a = list(sys.argv[1:] if argv is None else argv)
    if a and a[0] == "usage":  # no flag = today
        rows = parse_log((RUNS / LOG).read_text(encoding="utf-8") if (RUNS / LOG).exists() else "")
        since = time.strftime("%Y-%m-%d 00:00") if "--week" not in a else time.strftime("%Y-%m-%d 00:00", time.localtime(time.time() - 6 * 86400))
        print(usage_text(usage(rows, since))); return 0
    if a and a[0] == "follow-up" and len(a) >= 3:
        if "--same-task" not in a:   # #2881: new work piled on a running worker led to two builds; new work gets its own issue
            print("refused: a follow-up must clarify the SAME task (add --same-task). New work = a new issue (owner_task.py start)."); return 2
        dry = "--dry" in a
        text = " ".join(x for x in a[2:] if x not in ("--same-task", "--dry"))
        if dry: print("would send:", follow_up_cmd("hc", a[1], text)[-1]); return 0      # follow_up_cmd adds the keep-going rule (once)
        rc, why = deliver(follow_up_cmd(TA.CMD, a[1], text))
        print("sent" if rc == 0 else f"hc send failed rc={rc}: {_one(why)}"); return 0 if rc == 0 else 2
    if a and a[0] == "keep-open":      # #4910
        if len(a) not in (2, 3) or not a[1].isdigit() or (len(a) == 3 and a[2] != "--off"): print("usage: owner_task.py keep-open <issue> [--off]"); return 2
        import runner as R
        on = len(a) == 2
        if on: R.gh("label", "create", KEEP_LABEL, "--force", "--description", "owner: keep this owner worker tab open until he says close (#4910)")
        rc, out = R.gh(*keep_cmd("gh", a[1], on)[1:])
        print((f"#{a[1]} kept open until the owner says close" if on else f"#{a[1]} may close when done") if rc == 0 else f"gh failed rc={rc}: {_one(out)}"); return 0 if rc == 0 else 2
    if a and a[0] == "move":      # #2916
        if len(a) != 3 or not all(x.isdigit() for x in a[1:]): print("usage: owner_task.py move <running-issue> <new-issue>"); return 2
        import runner as R
        rc, line = move(int(a[1]), int(a[2]), TA.CMD, lambda c: deliver(c)[0],
                        lambda n, t: R.gh("issue", "comment", str(n), "--body", t))
        print(line); return rc
    if a and a[0] == "move-to":      # #5325
        import link, worker_place as WP
        if len(a) != 3 or not a[1].isdigit() or a[2] == "cloud": print("usage: owner_task.py move-to <issue> local|<machine>"); return 2
        if why := not_here(): print(f"refused: {why}"); return 2
        frm = WP.place(a[1]); to = "" if a[2] in ("local", link.load_cfg().get("this_machine")) else a[2]
        ok, line = WP.move(int(a[1]), to)
        if ok: write_log(log_line(time.strftime("%Y-%m-%d %H:%M"), None, "owner worker", to or "local", a[1], None, f"moved-from-{frm or 'local'}"))
        print(line); return 0 if ok else 2
    if a and a[0] == "start":
        ap = argparse.ArgumentParser(prog="owner_task.py start"); ap.add_argument("task"); ap.add_argument("--where", default=DEFAULT_WHERE)
        for k in ("via", "quote", "user", "thread", "order-thread", "model", "effort", "urgency"): ap.add_argument("--" + k, default="")      # #4513: --model/--effort/--urgency = a request that is kept exactly
        for k in ("from-owner", "unsure", "confirmed", "no-tab", "relay-switch"): ap.add_argument("--" + k, action="store_true")
        try: o = ap.parse_args(a[1:])
        except SystemExit: return 2
        import link
        if o.where not in WHERES and o.where == link.load_cfg().get("this_machine"): o.where = "local"      # #5325: this machine's own name
        if o.where != "cloud" and (why := not_here()): print(f"refused: {why}"); return 2      # #5323: before the issue is made
        import runner as R, fast_path as F
        def mk(title, body, labels):
            rc, out = R.run([sys.executable, str(HERE.parent / "file.py"), "issue", "--title", title, "--body", body, "--project", "infra", "--creator", "owner", "--wait",
                             *[x for l in labels if l.startswith(("model:", "effort:")) for x in ("--label", l)]], timeout=120)      # #5130: at filing, so no default is added
            m = re.search(r"/issues/(\d+)", out or "")
            if rc != 0 or not m: raise SystemExit(f"issue not created ({rc}): {(out or '')[-200:]}")
            R.gh("issue", "edit", m.group(1), "--add-label", ",".join(["ready-for-agent", "pack", *labels]))
            return int(m.group(1))
        src = {"via": o.via or "chat", "quote": o.quote, "user": o.user, "thread": o.thread, "order_thread": o.order_thread,
               "from_owner": o.from_owner, "unsure": o.unsure, "confirmed": o.confirmed, "relay_switch": o.relay_switch}      # #3715
        import recover
        run = _run
        space = recover.pick_space(recover.spaces(R), recover.control_space(R))     # #2791: the main space, where the owner is
        ok, line = start(o.task, o.quote, o.where, src, F._owner_id(), mk, run, request=request_from_args(o.model, o.effort, o.urgency, o.task),
                      ls=lambda: run([TA.CMD, "ls"])[1], space=space, show=lambda n: show_tab(n, R.HERDR_APP, run), tab=not o.no_tab and Path(R.HERDR_APP).exists(),      # #5660: a server has no herdr app, so no tab to name
                      label=lambda n, add: R.gh("issue", "edit", str(n), "--add-label", ",".join(add)))
        print(line); return 0 if ok else 2
    print(main.__doc__); return 2

if __name__ == "__main__": sys.exit(main())
