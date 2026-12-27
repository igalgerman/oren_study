"""#219 nightly jobs, run by the watchdog (everything automatic, nothing for the owner to type).
1. Retro + handoff: once a day at retro_hour (config.toml, default 23, 0 = off) ONE background headless
   `claude -p --model sonnet --no-session-persistence` (read-only tools, 15 min timeout, never two at once) follows
   docs/agents/skills/retro.md over the DAY (runner/watchdog logs, stats.jsonl, trends summary, ai_observer.last, tails of the
   orchestrator/inspector transcripts) and docs/agents/skills/handoff.md. Python then:
   - posts ONE comment 'Daily retro <date>' on the standing issue 'Daily retro' (#4313; labels retro, P2, never closed) with at most 3 ranked proposals (#3761),
     each tied to evidence (proposals without evidence are dropped; one an issue already covers is not posted again). Nothing is applied; the orchestrator turns accepted ones into tickets.
   - refreshes the UPDATE section of INSPECTOR_HANDOFF.md (config inspector_handoff, outside the repo)
   - refreshes the '## Handoff (nightly)' section of ORCHESTRATOR.md through a PR on branch nightly/handoff-<date> (never a direct push).
2. Batch trigger: tells the inbox to run /batch once a day, and early when >= BATCH_MIN P2/P3 ready, unbatched, groupable issues share a lane and one of them is new since the last request (#1507).
3. Night report (#282): once a day at retro_hour, every open issue that is not ready-for-agent with its reason (parked.py); none = ALARM.
4. Prune (#304): once a day removes .runs/<n> of issues closed > PRUNE_HOURS (stats.jsonl and other root files stay).
#289: `retro_where = "cloud"` (default): step 1's Claude part runs as a nightly CLOUD scheduled task (docs/agents/cloud-tasks.md,
the subscription, no claude on the PC); it opens 'Daily retro <date>' itself with the RETRO lines and both HANDOFF sections.
From retro_hour on the watchdog looks for that issue (every RELAY_MIN) and only writes the two handoffs; none MISSING_H h
after retro_hour -> one note to the orchestrator. "local" = the old headless run here.
Usage: python tools/runner/nightly.py retro   (one local retro run now)
       python tools/runner/nightly.py post-retro <YYYY-MM-DD> <file>   (#4313: post the day's report as a comment on the standing 'Daily retro' issue; REST only)
       python tools/runner/nightly.py dirty-prs   (#4817: dirty PRs with no resolve run = symptom; held on purpose = #5430's two skip reasons / issue parked, own line)
"""
import atomic_io as AW
import base64, calendar, json, re, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import no_lane as NL
import runner as R
import model_pins
import creator   # #4315
import private_jobs   # #5516

STATE = R.RUNS / "nightly.state.json"
MAX_PROPOSALS, TIMEOUT_S, MODEL = 3, 900, "sonnet"
TOOLS = ["Read", "Grep", "Glob", "Bash(gh issue list:*)", "Bash(gh issue view:*)", "Bash(gh pr list:*)", "Bash(gh pr view:*)", "Bash(git log:*)"]
RUN = subprocess.run         # tests swap in a fake claude
GH = R.run                   # tests swap in a fake gh (argv list -> (rc, out))
_running = globals().get("_running") or {"v": False}   # #345: kept across a reload (a thread may be running)
_batch_chk = {"at": 0.0}  # the issue list is read at most every BATCH_CHECK_MIN
BATCH_CHECK_MIN = 30
ORCH_HEADING, INSPECTOR_HEADING = "## Handoff (nightly)", "## UPDATE"
BATCH_MIN, BATCH_EARLY_H = 8, 6
PRUNE_HOURS = 24
LANES = ("core", "pack", "review")

PROMPT = """You are the NIGHTLY RETRO of the Oren study automatic flow ({date}). Read-only: you change NOTHING.
Follow docs/agents/skills/retro.md for the DAY below, then docs/agents/skills/handoff.md for the two handoffs. Repo: {repo}.
Play data never goes to GitHub (#786): RETRO lines are conclusions about the game only, no play numbers, answers, minutes or kid words; detail goes only to the private data folder (never to GitHub).
Every proposal must point to a concrete moment (a log line, an issue #n, a time HH:MM). No evidence -> leave it out.
Output exactly this, nothing else:
RETRO: <proposal, one line> | EVIDENCE: <log line / #n / HH:MM>
(at most {max} RETRO lines, most valuable first; fewer or none is fine, none when there is nothing real)
HANDOFF-INSPECTOR:
<short handoff for the next inspector session: state, open threads, what to watch>
HANDOFF-ORCHESTRATOR:
<short handoff for the next orchestrator session: state, open threads, what to do first>

--- runner.log (today) ---
{runner}
--- watchdog.log (today) ---
{watchdog}
--- stats.jsonl (today) ---
{stats}
--- trends (24 h) ---
{trends}
--- ETA hit/miss (#951) ---
{eta}
--- console topics refresh (#949) ---
{topics}
--- ai_observer.last ---
{observer}
--- orchestrator / inspector transcripts (tails) ---
{transcripts}
"""

# ---------- pure logic (test_nightly.py) ----------
def today_lines(text, date, n=150):
    """Lines of a log that start with this date (YYYY-MM-DD), last n."""
    return "\n".join([l for l in (text or "").splitlines() if l.startswith(date)][-n:]) or "(nothing today)"

def stats_today(text, since, n=150):
    out = []
    for l in (text or "").splitlines():
        try:
            if json.loads(l).get("ts", 0) >= since: out.append(l)
        except ValueError: pass
    return "\n".join(out[-n:]) or "(nothing today)"

def transcript_tail(text, n=30, width=300):
    """Pure: the last n user/assistant text messages of a Claude session .jsonl, one line each."""
    out = []
    for l in (text or "").splitlines():
        try: e = json.loads(l)
        except ValueError: continue
        if e.get("type") not in ("user", "assistant"): continue
        c = (e.get("message") or {}).get("content")
        t = c if isinstance(c, str) else " ".join(x.get("text", "") for x in (c or []) if isinstance(x, dict) and x.get("type") == "text")
        t = " ".join(t.split())
        if t: out.append(f"{e['type']}: {t[:width]}")
    return "\n".join(out[-n:])

def project_dir(path):
    """Claude's ~/.claude/projects folder name for a cwd (every non-alphanumeric character -> '-')."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))

RETRO_RE = re.compile(r"^\s*[-*\d.]*\s*`?RETRO:\s*(.+?)\s*\|\s*EVIDENCE:\s*(.*?)`?\s*$", re.I)

def parse(out):
    """Pure -> (proposals [(text, evidence)] max 3, without-evidence dropped; inspector handoff; orchestrator handoff) or None (no markers)."""
    out = out or ""
    props = [(m[1].strip(), m[2].strip()) for m in map(RETRO_RE.match, out.splitlines()) if m and m[2].strip() and m[2].strip() not in ("-", "none", "n/a")]
    hi, ho = out.find("HANDOFF-INSPECTOR:"), out.find("HANDOFF-ORCHESTRATOR:")
    if hi < 0 and ho < 0 and not props: return None
    insp = out[hi + 18:ho if ho > hi else len(out)].strip() if hi >= 0 else ""
    orch = out[ho + 21:hi if hi > ho else len(out)].strip() if ho >= 0 else ""
    return props[:MAX_PROPOSALS], insp, orch

def models_line_now(now=None):
    """#717: the nightly MODELS: line (stats.jsonl + labels only, no Claude)."""
    try:
        import stats
        f = R.RUNS / "models_seen.json"   # #3068: a finding goes to the inbox once, not every night
        try: seen = set(json.loads(f.read_text()))
        except Exception: seen = set()
        old = set(seen)
        line = stats.models_line(stats.models_data(stats.read_events(R.RUNS / "stats.jsonl"), stats.issue_labels(), now), now, seen)
        if seen != old: f.write_text(json.dumps(sorted(seen)))
        return line
    except Exception as e: return f"MODELS: unavailable ({e!r})"

def topics_line():
    """#949: how many times the console topics view was rebuilt, and the model tokens it used (always 0)."""
    try:
        import topics; return topics.summary_line()
    except Exception as e: return f"TOPICS: unavailable ({e!r})"

def eta_line():
    """#951: hit/miss of the ETAs eta.py gave."""
    try:
        import eta; return eta.summary_line()
    except Exception as e: return f"ETA: unavailable ({e!r})"

def owner_order_line(cache=None, now=None):
    """#1860: the nightly OWNER-ORDER line (owner-order issue open -> done, from the gh cache; no Claude)."""
    try:
        import owner_order, ghcache
        return owner_order.metric_line(owner_order.orders(cache if cache is not None else ghcache.load() or {}), time.time() if now is None else now)
    except Exception as e: return f"OWNER-ORDER: unavailable ({e!r})"

def retro_body(props, date):
    lines = [f"Nightly retro (#219) of {date}, following docs/agents/skills/retro.md. Ranked proposals, each with its evidence. "
             "Nothing was applied: the orchestrator turns the accepted ones into tickets.", ""]
    lines += [f"{i}. {p}\n   Evidence: {e}" for i, (p, e) in enumerate(props, 1)]
    return "\n".join(lines)

def replace_section(text, heading, body):
    """Pure: replace the section under `heading` (up to the next '## ' heading) with body; append it when missing."""
    new = f"{heading}\n{body.strip()}\n"
    lines = (text or "").splitlines(keepends=True)
    start = next((i for i, l in enumerate(lines) if l.rstrip() == heading), None)
    if start is None:
        return (text or "").rstrip("\n") + ("\n\n" if text and text.strip() else "") + new
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "".join(lines[:start]) + new + ("\n" + "".join(lines[end:]) if end < len(lines) else "")

STANDING = "Do first:"   # #3800: the section's standing duties; a line starting so is never replaced or cut by the nightly handoff

def fit_section(text, heading, body, cap):
    """#3800 pure -> (new text, left_out). Keeps the standing lines ('Do first:') of the old section; only the day's items
    (the body, without any 'Do first:' line) are added after them. Too long for `cap`: they are left out whole and returned
    as left_out (the caller names them in the retro issue). A standing line is never cut, a day's item never half-cut."""
    lines = (text or "").splitlines()
    start = next((i for i, l in enumerate(lines) if l.rstrip() == heading), None)
    sec = []
    if start is not None:
        for l in lines[start + 1:]:
            if l.startswith("## "): break
            sec.append(l)
    standing = "\n".join(l for l in sec if l.startswith(STANDING)).strip()
    day = "\n".join(l for l in (body or "").strip().splitlines() if not l.startswith(STANDING)).strip()
    new = replace_section(text, heading, "\n".join(x for x in (standing, day) if x))
    if len(new) <= cap: return new, ""
    return replace_section(text, heading, standing), day

def retro_due(now_struct, hour, last_day):
    """Pure: once per day, at or after retro_hour; hour 0 = off."""
    return hour > 0 and now_struct.tm_hour >= hour and time.strftime("%Y-%m-%d", now_struct) != last_day

def batchable(issues):
    """Pure: ready, unbatched P2/P3 issues by lane that the batch skill can actually group (#1507). issues: labels as names, body optional.
    Left out: bugs/P0/P1/cloud/in-progress/blocked/manual, 'Batch:' and rolling 'Polish backlog (' issues, issues with an open 'Blocked by'
    (a blocker counts as open when it is in this open list), issues another one is blocked by, owner-merge / no-automerge / express ones."""
    open_n = {i["number"] for i in issues}
    blocked_by = {i["number"]: [b for b in R.blockers(i.get("body")) if b in open_n and b != i["number"]] for i in issues}
    blocking = {b for bs in blocked_by.values() for b in bs}
    by = {}
    for i in issues:
        L = set(i["labels"])
        if "ready-for-agent" not in L or L & {"P0", "P1", "cloud", "in-progress", "blocked", *NL.NO_LANE, "bug", "owner-merge", "no-automerge", "express", "owner-order"}: continue   # #1860: an owner order never waits for a batch
        t = i.get("title") or ""
        if t.startswith("Batch:") or t.startswith(R.POLISH_TITLE): continue
        if blocked_by[i["number"]] or i["number"] in blocking: continue
        lane = next((l for l in LANES if l in L), None)
        if lane: by.setdefault(lane, []).append(i["number"])
    return by

def batch_due(by_lane, now, st):
    """Pure -> the message for the inbox, or None. Once a day; early (after BATCH_EARLY_H) when one lane holds >= BATCH_MIN
    AND a countable issue is new since the last request (#1507: st['batch_seen'])."""
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    full = {l: ns for l, ns in by_lane.items() if len(ns) >= BATCH_MIN}
    new = {n for ns in full.values() for n in ns} - set(st.get("batch_seen") or [])
    if st.get("batch_day") == day and not (full and new and now - st.get("batch_at", 0) >= BATCH_EARLY_H * 3600): return None
    why = ("; ".join(f"{len(ns)} ready P2/P3 issues in lane {l}" for l, ns in full.items()) if full else "daily batch check")
    return f"WATCHDOG: run /batch ({why}). Follow .claude/skills/batch and docs/agents/skills/to-tickets.md."

def prunable(names, closed, now, hours=None):
    """Pure (#304): numbers of the .runs/<n> dir names whose issue closed more than `hours` ago. closed: n -> closedAt epoch."""
    hours = PRUNE_HOURS if hours is None else hours
    return sorted(int(d) for d in names if d.isdigit() and int(d) in closed and now - closed[int(d)] > hours * 3600)

# ---------- side effects ----------
def load_state():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception: return {}

def save_state(st):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    # #2135: write a temp file and swap it in, so a reader in the retro thread never sees a half-written (empty) file and wipes the other keys
    AW.write_text(STATE, json.dumps(st), newline="\n")

def _read(p):
    try: return Path(p).read_text(encoding="utf-8", errors="replace")
    except OSError: return ""

def transcripts(now):
    """Tails of today's newest orchestrator/inbox (main checkout) and inspector (its parent folder) sessions."""
    root, mc = Path.home() / ".claude" / "projects", Path(R.CFG.get("main_checkout", str(R.ROOT)))
    out = []
    for cwd in (mc, mc.parent):
        files = sorted((root / project_dir(cwd)).glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in [f for f in files if now - f.stat().st_mtime < 86400][:2]:
            out.append(f"[{cwd} {p.name}]\n" + transcript_tail(_read(p)))
    return "\n".join(out) or "(none today)"

def trends_summary(now):
    try:
        import trends
        f, _ = trends.gather(now)
        return f["summary"] if f else "(unavailable)"
    except Exception as e: return f"(unavailable: {e!r})"

def build_prompt(now):
    date = time.strftime("%Y-%m-%d", time.localtime(now))
    return PROMPT.format(date=date, repo=R.REPO, max=MAX_PROPOSALS, runner=today_lines(_read(R.RUNS / "runner.log"), date),
                         watchdog=today_lines(_read(R.RUNS / "watchdog.log"), date), stats=stats_today(_read(R.RUNS / "stats.jsonl"), now - 86400),
                         trends=trends_summary(now), eta=eta_line(), topics=topics_line(), observer=_read(R.RUNS / "ai_observer.last").strip() or "(none)", transcripts=transcripts(now))

def command():
    m, eff = R.floors("retro", MODEL)    # #714
    return model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", m, "--effort", eff, "--no-session-persistence", "--output-format", "json",
            "--tools", "Read,Grep,Glob,Bash", "--allowedTools", *TOOLS])

def ask_claude(prompt):
    import usage_entities as UE; UE.log_start("retro", MODEL)   # #1482
    try:
        p = RUN(command(), input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S, cwd=str(R.ROOT), creationflags=R.no_window())
    except subprocess.TimeoutExpired: return False, f"timeout after {TIMEOUT_S // 60} min"
    except OSError as e: return False, f"could not start claude: {e!r}"
    if p.returncode: return False, f"claude exit {p.returncode}: {((p.stderr or '') + (p.stdout or '')).strip()[:200]}"
    import usage_entities as UE
    return True, UE.unwrap(p.stdout or "", "retro", MODEL)

def gh(*args):
    return GH(["gh", *args, "--repo", R.REPO]) if args[0] != "api" else GH(["gh", *args])

RETRO_TITLE = "Daily retro"   # #4313: the ONE standing issue; each day's report is a comment on it, and it never closes

def day_mark(date): return f"<!-- retro-day {date} -->"

def _json_list(out):
    try: v = json.loads((out or "").replace("][", ",") or "[]")
    except ValueError: return []
    return v if isinstance(v, list) else []

def list_retro_items(rest=False):
    """-> [{number,title,body,url,state}] of the issues with 'Daily retro' in the title, or None when GitHub is unreadable. rest=True: REST only (a cloud session has no GraphQL)."""
    if not rest:
        rc, out = gh("issue", "list", "--state", "all", "--search", f'"{RETRO_TITLE}" in:title', "--limit", "100", "--json", "number,title,body,url,state")
        return _json_list(out) if rc == 0 else None
    rc, out = gh("api", f"repos/{R.REPO}/issues?state=all&labels=retro&per_page=100")
    if rc: return None
    return [{"number": i["number"], "title": i.get("title"), "body": i.get("body"), "url": i.get("html_url"), "state": str(i.get("state", "")).upper()}
            for i in _json_list(out) if "pull_request" not in i]

def list_all_issues(rest=False):
    """-> [{number,title,state}] of the newest 200 issues (open and closed), [] when unreadable."""
    if not rest:
        rc, out = gh("issue", "list", "--state", "all", "--limit", "200", "--json", "number,title,state")
        return _json_list(out) if rc == 0 else []
    res = []
    for page in (1, 2):
        rc, out = gh("api", f"repos/{R.REPO}/issues?state=all&per_page=100&page={page}")
        if rc: break
        res += [{"number": i["number"], "title": i.get("title"), "state": str(i.get("state", "")).upper()} for i in _json_list(out) if "pull_request" not in i]
    return res

def standing_in(items):
    """Pure: the standing 'Daily retro' issue (exact title; the lowest number when there are two), or None."""
    c = [i for i in items or [] if i.get("title") == RETRO_TITLE]
    return min(c, key=lambda i: i["number"]) if c else None

def issue_comments(number):
    rc, out = gh("api", f"repos/{R.REPO}/issues/{number}/comments?per_page=100", "--paginate")
    return [c for c in _json_list(out) if isinstance(c, dict)] if rc == 0 else []

def day_report(date, items=None):
    """#4313 -> {number, url, title, body} of the retro of `date`: the day's comment on the standing issue (newest first), else an old
    dated issue 'Daily retro <date>' (history); None when there is none or GitHub is unreadable."""
    if items is None: items = list_retro_items()
    if not items: return None
    st = standing_in(items)
    if st:
        for c in reversed(issue_comments(st["number"])):
            b = c.get("body") or ""
            if day_mark(date) in b or b.lstrip().startswith(f"{RETRO_TITLE} {date}"):
                return {"number": st["number"], "url": c.get("html_url") or st.get("url"), "title": st["title"], "body": b}
    return next((i for i in items if i.get("title") == f"{RETRO_TITLE} {date}"), None)

def drop_covered(props, issues):
    """#4313 pure: (kept, covered) - a proposal that an open or closed issue already covers (>= 60% of its words in a title) is not posted again. covered = [(proposal, 'filed #n' | 'merged #n')]."""
    kept, covered = [], []
    for prop, ev in props:
        w = _words(prop); best = None
        for i in issues or []:
            if str(i.get("title", "")).startswith(RETRO_TITLE): continue
            t = _words(i.get("title"))
            if w and len(w & t) / len(w) >= 0.6: best = i; break
        if best: covered.append(((prop, ev), ("merged" if str(best.get("state", "")).upper() == "CLOSED" else "filed") + f" #{best['number']}"))
        else: kept.append((prop, ev))
    return kept, covered

def close_old_retros(keep_title, log):
    """#2483: at most ONE open dated 'Daily retro <date>' issue (history): close every older one (with a short comment), keep `keep_title`. The standing issue (#4313) is never closed."""
    rc, out = gh("issue", "list", "--state", "open", "--label", "retro", "--limit", "100", "--json", "number,title")
    if rc: log("retro: could not list open retro issues"); return 0
    try: old = [i for i in json.loads(out or "[]") if str(i.get("title", "")).startswith("Daily retro ") and i.get("title") not in (keep_title, RETRO_TITLE)]
    except ValueError: return 0
    for i in old:
        gh("issue", "close", str(i["number"]), "--comment", f"Closed by the next retro ('{keep_title}', #2483): one open retro issue at a time.")
    if old: log(f"retro: closed {len(old)} older retro issue(s)")
    return len(old)

_STOP = {"the", "a", "an", "to", "of", "and", "in", "on", "for", "at", "is", "it", "with", "by", "be"}
def _words(t): return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if w not in _STOP}

def ensure_standing(items, log):
    """#4313: the standing 'Daily retro' issue (created once, labels retro,P2, never closed). -> {number,url} or None."""
    st = standing_in(items)
    if st: return st
    gh("label", "create", "retro", "--color", "c5def5", "--description", "Nightly retro proposals (#219)", "--force")
    rc, out = gh("api", "-X", "POST", f"repos/{R.REPO}/issues", "-f", f"title={RETRO_TITLE}", "-f", "labels[]=retro", "-f", "labels[]=P2", "-f", "labels[]=" + creator.label("retro"),
                 "-f", "body=Standing issue (#4313). Each night's retro report is a new comment here (first line: Daily retro <date>). Never close this issue.")
    try: i = json.loads(out); st = {"number": i["number"], "url": i.get("html_url"), "title": RETRO_TITLE}
    except (ValueError, KeyError, TypeError): st = None
    log(f"retro: standing issue '{RETRO_TITLE}' " + (f"created #{st['number']}" if st else f"not created (rc {rc})"))
    return st

def post_day_comment(text, date, log, rest=False, items=None):
    """#4313: post `text` (the day's RETRO lines + handoffs) as the comment of `date` on the standing issue, after the already-covered check:
    a RETRO line an open or closed issue already covers is dropped first. Never two comments for one day. -> the comment/issue url or None."""
    items = list_retro_items(rest) if items is None else items
    if items is None: log("retro: GitHub unreadable, not posted"); return None
    if day_report(date, items): log(f"retro: report of {date} exists"); return None
    st = ensure_standing(items, log)
    if not st: return None
    lines = text.splitlines(); keep = []; props = [(m[1].strip(), m[2].strip()) for m in map(RETRO_RE.match, lines) if m]
    _, covered = drop_covered(props, list_all_issues(rest))
    cov = {p[0] for p, _ in covered}
    n = 0
    for l in lines:
        m = RETRO_RE.match(l)
        if m and m[1].strip() in cov: continue
        if m:    # #3761: only the first MAX_PROPOSALS RETRO lines are posted to be answered or filed
            n += 1
            if n > MAX_PROPOSALS: continue
        keep.append(l)
    note = [f"RETRO-DEDUP: {len(covered)} proposal(s) not posted again, already covered: " + ", ".join(s.split()[-1] for _, s in covered)] if covered else []
    body = "\n".join([day_mark(date), f"{RETRO_TITLE} {date}", *note, *keep])
    try: body += __import__("loops").retro_section()      # #4347 4C: the fix-loop causes and the lessons are ONE section of this comment, never a new issue
    except Exception: pass
    rc, out = gh("api", "-X", "POST", f"repos/{R.REPO}/issues/{st['number']}/comments", "-f", f"body={body}")
    log(f"retro: comment for {date} on #{st['number']} rc {rc}, {len(covered)} covered proposal(s) dropped")
    if rc: return None
    try: return json.loads(out).get("html_url") or st.get("url")
    except (ValueError, AttributeError): return st.get("url")

def open_retro_issue(props, date, log):
    """Local mode (#4313): the day's report is a comment on the standing issue; old dated issues are closed (#2483)."""
    kept, covered = drop_covered(props, list_all_issues())
    if not kept and props: log(f"retro: all {len(props)} proposal(s) already covered by an issue, nothing posted"); return None
    url = post_day_comment(retro_body(kept, date), date, log)
    if url: close_old_retros(RETRO_TITLE, log)
    return url

def write_inspector_handoff(text, log):
    p = Path(R.CFG["inspector_handoff"])
    try:
        import recover; tpl = Path(R.CFG.get("main_checkout", str(R.ROOT))) / "docs" / "roles" / "INSPECTOR_HANDOFF.template.md"
        try:
            if tpl.exists() and recover.sync_handoff(p, tpl): log(f"handoff: {p} stable parts rewritten from the template (#3360)")
        except (OSError, ValueError) as e: log(f"handoff: template sync failed: {e!r}")
        p.write_text(replace_section(_read(p), INSPECTOR_HEADING, text), encoding="utf-8", newline="\n"); log(f"handoff: {p} UPDATE refreshed")
    except OSError as e: log(f"handoff: could not write {p}: {e!r}")

ORCH_HEADROOM = 300   # #3516: a PR merged beside the handoff must not push the file over the cap (main was red for hours, the canary merge was late)
def ORCH_CAP():
    import startup; return dict(startup.CAPS["orchestrator"])["ORCHESTRATOR.md"] - ORCH_HEADROOM      # #2884: the cap lives only in startup.py

def orchestrator_handoff_pr(text, date, log, retro_url=None, tell=None):
    """ORCHESTRATOR.md handoff section through a PR (GitHub REST, no local checkout touched, never a direct push to main)."""
    api, branch = f"repos/{R.REPO}", f"nightly/handoff-{date}"
    rc, out = gh("api", f"{api}/contents/ORCHESTRATOR.md?ref={R.BRANCH}")
    if rc: log(f"handoff: could not read ORCHESTRATOR.md: {out[:120]}"); return None
    f = json.loads(out); old = base64.b64decode(f["content"]).decode("utf-8")
    new, left = fit_section(old, ORCH_HEADING, text, ORCH_CAP())
    if left:    # #3800: name what did not fit in the retro issue
        log("handoff: day's items left out (over cap)")
        msg = "Handoff: these items did not fit ORCHESTRATOR.md and were left out:\n\n" + left
        n = re.search(r"/issues/(\d+)", retro_url or "")
        num = n.group(1) if n else None
        if not num:      # #4021: no new retro issue today (no proposals, or it already exists): the existing standing issue, else the tell() message
            sd = standing_in(list_retro_items()); num = str(sd["number"]) if sd else None
        if num: gh("issue", "comment", num, "--repo", R.REPO, "--body", msg)
        elif tell: tell("NIGHTLY HANDOFF: " + msg)
    if new == old: log("handoff: ORCHESTRATOR.md unchanged"); return None
    rc, out = gh("api", f"{api}/git/ref/heads/{R.BRANCH}")
    if rc: log(f"handoff: no {R.BRANCH} sha: {out[:120]}"); return None
    sha = json.loads(out)["object"]["sha"]
    gh("api", "-X", "POST", f"{api}/git/refs", "-f", f"ref=refs/heads/{branch}", "-f", f"sha={sha}")
    rc, out = gh("api", "-X", "PUT", f"{api}/contents/ORCHESTRATOR.md", "-f", f"message=Nightly orchestrator handoff {date} (#219)",
                 "-f", "content=" + base64.b64encode(new.encode("utf-8")).decode(), "-f", f"sha={f['sha']}", "-f", f"branch={branch}")
    if rc: log(f"handoff: commit failed: {out[:120]}"); return None
    rc, out = gh("api", "-X", "POST", f"{api}/pulls", "-f", f"title=Nightly orchestrator handoff {date}", "-f", f"head={branch}",
                 "-f", f"base={R.BRANCH}", "-f", "body=Nightly handoff (#219, docs/agents/skills/handoff.md): refreshes the '## Handoff (nightly)' section of ORCHESTRATOR.md.")
    url = (json.loads(out).get("html_url") if rc == 0 else None)
    log(f"handoff: PR {url or 'failed: ' + out[:120]}")
    return url

def usage_tell(tell):
    """#708: one `USAGE:` line, the top 5 entities of the day (from .runs/usage_by_entity.json)."""
    try:
        import usage_entities as UE
        t = UE.load()
        if t: tell(UE.usage_line(t["rows"]))
    except Exception: pass
    try:        # #1353: the refresh line (refreshes of the last 24 h and the work they delayed)
        import handoff as HO, time as _t
        ev = UE._jsonl("refreshes.jsonl", _t.time() - 86400)
        if ev: tell(HO.refresh_line(ev, _t.time()))
    except Exception: pass

DOT_SUMMARY = None   # tests swap in a fake; default = dot_ops.daily_summary (#2126)

def dot_summary_once(now=None, log=print):
    """#2126 the dot ops daily one-line summary, once per local day (state key dot_summary_day), counts only, silent when the day had no dot activity."""
    now = now or time.time(); day = time.strftime("%Y-%m-%d", time.localtime(now)); st = load_state()
    if st.get("dot_summary_day") == day: return ""
    if DOT_SUMMARY: fn = DOT_SUMMARY
    else:
        import dot_ops; fn = dot_ops.daily_summary
    try: line = fn(day)
    except Exception as e: log(f"dot summary failed: {type(e).__name__}"); return ""
    save_state({**load_state(), "dot_summary_day": day}); return line

def run_once(tell=print, log=print, now=None):
    """One nightly retro + handoff. -> parsed result or None when claude failed."""
    now = now or time.time(); date = time.strftime("%Y-%m-%d", time.localtime(now))
    dot_summary_once(now, log)      # #2126: independent of the retro result
    ok, out = ask_claude(build_prompt(now))
    res = parse(out) if ok else None
    if res is None:
        log("nightly retro failed: " + (out if not ok else "no RETRO/HANDOFF markers: " + (out or "").strip()[:200])[:200]); return None
    props, insp, orch = res
    url = open_retro_issue(props, date, log) if props else None
    if not props: log("retro: no proposals with evidence today")
    if insp: write_inspector_handoff(insp, log)
    pr = orchestrator_handoff_pr(orch, date, log, url, tell) if orch else None
    tell(f"NIGHTLY RETRO {date}: {len(props)} proposal(s)" + (f" in {url}" if url else "") + (f"; handoff PR {pr}" if pr else "")
         + ". Turn the accepted ones into tickets.")
    usage_tell(tell)
    return res

RELAY_MIN, MISSING_H = 10, 2

FALLBACK_MARK = "<!-- fallback #525 -->"   # #525: the first line of a retro issue made by the runner's fallback run (not the trigger)
FALLBACK_PROMPT = ("Follow docs/agents/cloud-tasks.md, section Nightly retro, in {repo}, for the date {date} (use this "
                   "date, not today's, for the title and the day). This is the runner's fallback run (#525: the scheduled task does "
                   f"not run): make the first line of the issue body exactly {FALLBACK_MARK}")
LAUNCH = None   # remote.launch; tests swap in a fake

def retro_start(hour, now):
    """Pure-ish: epoch of the latest retro_hour:00 (local) at or before now. #525: retro_hour 23 + MISSING_H = 01:00 the next day."""
    lt = time.localtime(now)
    t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, 0, 0, 0, 0, -1))
    if t > now: t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - 1, hour, 0, 0, 0, 0, -1))
    return t

def retro_fallback(date, log):
    """#525: start the retro prompt for `date` as a cloud job (remote.launch: returns at once, takes no runner lane). -> started?"""
    if LAUNCH: launch = LAUNCH
    else:
        import remote; launch = remote.launch
    r = launch(0, FALLBACK_PROMPT.format(date=date, repo=R.REPO), R.CFG.get("main_checkout", str(R.ROOT)), name="cloud-retro", model=MODEL, desk=True)
    ok = bool((r or {}).get("ok"))
    log(f"nightly retro (cloud): fallback cloud run for {date} " + ("started" if ok else "could not start: " + str((r or {}).get("error", ""))[:150]))
    return ok

def cloud_retro(tell, log, hour, now):
    """#289: the cloud task's 'Daily retro <date>' issue -> the inspector + orchestrator handoffs, once a day. -> handled?
    #525: the retro day is the one of the latest retro_hour (so 01:00 still looks for yesterday's issue); none MISSING_H h after
    retro_hour -> note + (until a trigger-made retro issue is seen, state 'proven') the retro prompt as a cloud job, once a day."""
    if hour <= 0: return False
    start = retro_start(hour, now); date = time.strftime("%Y-%m-%d", time.localtime(start))
    st = load_state()
    if st.get("retro_day") == date or now - st.get("relay_at", 0) < RELAY_MIN * 60: return False
    st["relay_at"] = now; save_state(st)
    title = f"{RETRO_TITLE} {date}"
    found = day_report(date)      # #4313: the day's comment on the standing issue
    res = parse(found.get("body")) if found else None
    if res is None:
        if now - start >= MISSING_H * 3600 and st.get("missing_day") != date:
            st["missing_day"] = date; save_state(st)
            tell(f"NIGHTLY RETRO: no '{title}' issue from the cloud scheduled task by {(hour + MISSING_H) % 24}:00. Check the scheduled task (docs/agents/cloud-tasks.md).")
        if now - start >= MISSING_H * 3600 and not st.get("proven") and st.get("fallback_day") != date and retro_fallback(date, log):
            st = load_state(); st["fallback_day"] = date; save_state(st)
        return False
    props, insp, orch = res
    st = load_state(); st["retro_day"] = date
    if FALLBACK_MARK not in (found.get("body") or ""): st["proven"] = True
    save_state(st)
    close_old_retros(RETRO_TITLE, log)      # #2483 / #4313
    try: import close_by_symptom; log(f"close by symptom: reopened {close_by_symptom.step(close_by_symptom.real_io())}")      # #3338: the PC step (this runs on the PC watchdog, the cloud retro stays read-only)
    except Exception as e: log(f"close by symptom: skipped ({e!r})")
    if insp: write_inspector_handoff(insp, log)
    pr = orchestrator_handoff_pr(orch, date, log, found.get("url"), tell) if orch else None
    tell(f"NIGHTLY RETRO {date} (cloud task): {len(props)} proposal(s) in {found.get('url') or '#' + str(found.get('number'))}"
         + (f"; handoff PR {pr}" if pr else "") + ". Turn the accepted ones into tickets.")
    usage_tell(tell)
    return True

def retro_if_due(tell, log, hour=None, now=None, where=None):
    """Watchdog hook, every tick. Background run once a day at retro_hour; never two at once; 0 = off. -> started?
    #289: where = cloud (config retro_where): no local run; cloud_retro() writes the handoffs from the cloud task's issue."""
    hour = int(R.CFG.get("retro_hour", 23)) if hour is None else hour
    now = now or time.time()
    if hour > 0 and time.localtime(now).tm_hour >= hour: dot_summary_once(now, log)      # #2126: once a day (state key), also in cloud mode, which returns below
    if (where or R.CFG.get("retro_where", "cloud")) == "cloud": return cloud_retro(tell, log, hour, now)
    if _running["v"]: return False
    st = load_state()
    if not retro_due(time.localtime(now), hour, st.get("retro_day")): return False
    _running["v"] = True; st["retro_day"] = time.strftime("%Y-%m-%d", time.localtime(now)); save_state(st)
    def work():
        try: run_once(tell, log, now)
        except Exception as e: log(f"nightly retro error: {e!r}")
        finally: _running["v"] = False
    threading.Thread(target=work, daemon=True).start()
    return True

def parked_data():
    """(all issues, open PRs, issues with an open owner question) for the night report, or None when GitHub is unreadable."""
    import parked
    got, qs = parked.fetch(R.gh), parked.owner_q_issues()
    return None if got is None or qs is None else (*got, qs)

def voice_line(get=None):
    """#994: the day's voice counts (made / missing / bad) from the 'voice-missing' status of the newest deploy; '' when unreadable."""
    try:
        if get is None:
            import dashboard; get = dashboard.ci_voice
        v = get()
        return ("Voice recordings: " + v["text"]) if v and "made" in v["text"] else ""
    except Exception: return ""

# ---------- #849: game vs system share of the merged PRs ----------
GAME_ALARM_PCT = 50

def is_game_pr(files, in_game_repo=False):
    """#849: a PR is game when it changes a file in the game tree except the test budget file and docs (docs/ dirs, *.md);
    a PR in the GAME repo (after the split, #792) is game whatever it touches."""
    if in_game_repo: return True
    for f in files or []:
        f = f.replace("\\", "/")
        if not f.startswith("oren2/") or f == "oren2/tests/budget.txt": continue   # game-tree-ok: path prefixes of PR files, no read
        if f.endswith(".md") or "/docs/" in f: continue
        return True
    return False

def game_share(prs, now):
    """prs: [{ts (merged, epoch), files [path], game_repo bool}] -> (game24, total24, game7, total7)."""
    def part(h):
        win = [p for p in prs if now - h * 3600 < p["ts"] <= now]
        return sum(is_game_pr(p.get("files"), p.get("game_repo")) for p in win), len(win)
    (g1, t1), (g7, t7) = part(24), part(24 * 7)
    return g1, t1, g7, t7

def game_line(prs, now):
    """#849: `GAME: x of y merged PRs in 24 h were game (z%) · 7d: w%`; ALARM when z < 50%. No merged PR in 24 h: no percentage, no alarm."""
    g1, t1, g7, t7 = game_share(prs, now)
    pct = lambda g, t: f"{round(100 * g / t)}%" if t else "-"
    alarm = bool(t1) and 100 * g1 < GAME_ALARM_PCT * t1
    return f"GAME: {g1} of {t1} merged PRs in 24 h were game ({pct(g1, t1)}) \u00b7 7d: {pct(g7, t7)}" + (" ALARM" if alarm else "")

def starts_line(events, now, limit=None):
    """#3766 (owner 12 Dec): `STARTS 7d (#3766): game g, factory f (p% factory, limit 40%)`, ALARM when factory is over the limit (the runner's hard cap keeps it under;
    an ALARM means the cap leaks). Same count as runner.side_counts (first starts, owner orders / express / P0 not counted). Pure."""
    c = R.side_counts(events, now)
    g, f = c["game"], c["infra"]
    limit = R.FACTORY_MAX if limit is None else limit
    if not g + f: return "STARTS 7d (#3766): no counted starts yet"
    pct = round(100 * f / (g + f))
    return f"STARTS 7d (#3766): game {g}, factory {f} ({pct}% factory, limit {limit:g}%)" + (" ALARM" if 100 * f > limit * (g + f) else "")

def merged_prs(now=None):
    """Merged PRs of the last 7 days from every repo of the registry (GAME and INFRA, one query per distinct repo); None when GitHub is unreadable."""
    import projects
    now, out = now or time.time(), []
    game, infra = projects.repo_for("game"), projects.repo_for("infra")
    for repo in dict.fromkeys((infra, game)):
        rc, txt = R.run(["gh", "pr", "list", "--repo", repo, "--state", "merged", "--limit", "300", "--json", "number,title,mergedAt,files"], timeout=120)
        if rc: return None
        try: rows = json.loads(txt or "[]")
        except ValueError: return None
        for r in rows:
            try: ts = calendar.timegm(time.strptime(r["mergedAt"], "%Y-%m-%dT%H:%M:%SZ"))
            except (KeyError, ValueError, TypeError): continue
            out.append({"ts": ts, "number": r.get("number"), "title": r.get("title") or "", "files": [f.get("path", "") for f in r.get("files") or []], "game_repo": repo == game and game != infra})
    return out

def merged_list(prs, now):
    """#1910: the daily merged list: ONE line per PR merged in the last 24 h (`#n title`), so a merge without an owner card is always visible.
    No PR: `MERGED in 24 h: none`. Pure."""
    win = sorted((p for p in prs if now - 86400 < p["ts"] <= now), key=lambda p: p["ts"])
    if not win: return "MERGED in 24 h: none"
    return f"MERGED in 24 h ({len(win)}):\n" + "\n".join(f"- PR #{p.get('number', '?')} {(p.get('title') or '').strip()[:100]}".rstrip() for p in win)

def merged_list_now(now=None, prs=merged_prs):
    """-> the merged list, or '' when GitHub is unreadable."""
    try:
        got = prs(now)
        return "" if got is None else merged_list(got, now or time.time())
    except Exception: return ""

def game_line_now(now=None, prs=merged_prs):
    """-> the GAME line, or '' when GitHub is unreadable."""
    try:
        got = prs(now)
        return "" if got is None else game_line(got, now or time.time())
    except Exception: return ""

HELD_PARKED = "issue parked"   # #4817: conflicts.py never writes it (#4870): dirty_split's parked-label check is what finds a parked issue
PARKED_LABELS = NL.NO_LANE | {"later"}   # #282/#1028: an issue put aside on purpose

def dirty_split(prs, skips, parked=()):
    """#4817, pure: dirty PRs -> (symptom PR numbers, [(PR number, reason)] held on purpose). skips = .runs/conflict_skips.json {key: reason} or None
    (the cloud retro has no file); parked = issue numbers put aside (an infra issue as n, another repo's as (repo, n); a PR with a "repo" key is that repo's).
    #5431: held only while the skip reason is one of #5430's two (waiting out the 3 hours, the owner said no / not now) or the issue is parked;
    an owner label alone holds nothing."""
    import conflicts as C
    sym, held = [], []
    for p in prs:
        if not C.is_dirty(p): continue
        why = (skips or {}).get(C.key_of(p))
        if why not in (C.SKIP_HELD_WAIT, C.SKIP_DECLINED, HELD_PARKED):
            ik = (p["repo"], C.issue_of(p)) if p.get("repo") else C.issue_of(p)      # #4870: parked is per repo: n = infra issue, (repo, n) = another repo's
            why = HELD_PARKED if ik in set(parked) else None
        (held.append((p["number"], why)) if why else sym.append(p["number"]))
    return sym, held

def dirty_lines(sym, held):
    """#4817: the two retro lines: the symptom count, and the held-on-purpose PRs with their reason (not counted)."""
    return (f"DIRTY PRs with no resolve run (symptom, #4817): {len(sym)}" + (f" ({', '.join(f'#{n}' for n in sym)})" if sym else "") + "\n"
            + "DIRTY PRs held on purpose (not counted): " + ("; ".join(f"#{n} {w}" for n, w in held) or "none"))

def _rest(path):
    rc, out = R.run(["gh", "api", path], timeout=60)
    if rc: raise RuntimeError(path)
    return json.loads(out or "null")

def dirty_lines_now(api=_rest):
    """-> the two lines from the open PRs (REST only: the cloud retro has no GraphQL), .runs/conflict_skips.json (when this machine has it)
    and the parked issues; '' when GitHub is unreadable. api(path) -> parsed JSON."""
    import projects
    try:
        repo, prs = projects.repo_for("infra"), []
        game = projects.repo_for("game")
        for rp in dict.fromkeys([repo, game]):      # #4870: the GAME repo's PRs too (their skips are keyed game:<n>, conflicts.key_of); one repo for both = read once
            for q in api(f"repos/{rp}/pulls?state=open&per_page=100"):
                full = api(f"repos/{rp}/pulls/{q['number']}")      # the conflict state is only on the single-PR read
                prs.append({"number": q["number"], "headRefName": (q.get("head") or {}).get("ref"), "body": q.get("body") or "", "labels": q.get("labels") or [],
                            "autoMergeRequest": q.get("auto_merge"), "mergeStateStatus": (full.get("mergeable_state") or "").upper(), **({"repo": rp} if rp != repo else {})})
        parked = {i["number"] if rp == repo else (rp, i["number"]) for rp in dict.fromkeys([repo, game])      # #4870: each repo's own parked issues
                  for l in sorted(PARKED_LABELS) for i in api(f"repos/{rp}/issues?state=open&labels={l}&per_page=100")}
        sp = R.RUNS / "conflict_skips.json"
        skips = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else None
        return dirty_lines(*dirty_split(prs, skips, parked))
    except Exception: return ""

PRECHECK_LOG_S = 3 * 86400      # #5282: the size and proof rules run in log mode this long, then the count is posted on the issue

def precheck_log_report(st, events, now, mode, post):
    """Post the new three-day sample after the proof matcher changes (#5282)."""
    import precheck
    rules = [rule for rule in precheck.NEW_RULES if (mode if isinstance(mode, str) else mode[rule]) == "log"]
    if not rules or st.get("precheck_log_v2_posted"): return
    since = st.setdefault("precheck_log_v2_since", now)
    if now - since < PRECHECK_LOG_S: return
    n, by = precheck.would_counts(events, since, rules)
    labels = {"files": "over 10 files", "proof": "missing proof line"}
    counts = ", ".join(f"{labels[rule]}: {by[rule]}" for rule in rules)
    switches = ", ".join(f'`precheck_{rule} = "on"`' for rule in rules)
    try: post(f"Pre-check log mode, {int((now - since) // 86400)} days: would have refused {n} PRs ({counts}). "
              f'After reviewing the sample, use {switches} in tools/runner/config.toml to enable enforcement.')
    except Exception: return       # not posted: tried again the next night
    st["precheck_log_v2_posted"] = True


def _post_5282(text):
    rc, out = R.gh("issue", "comment", "5282", "--body", text)
    if rc: raise RuntimeError(out)

def weak_log_report(st, events, now, mode, post):
    """#5904: once, 3 days after the first night in log mode, `post` every PR the tests-weakened rule would have refused, to be judged. st keeps the start and the done mark."""
    if mode != "log" or st.get("precheck_weak_posted"): return
    since = st.setdefault("precheck_weak_since", now)
    if now - since < PRECHECK_LOG_S: return
    found = {e.get("pr"): e.get("found", "") for e in events if e.get("event") == "precheck_weak" and e.get("ts", 0) >= since}
    try: post("\n".join([f"Tests-weakened check, log mode, {int((now - since) // 86400)} days: would have refused {len(found)} PRs. Nothing was refused.",
                         *[f"- #{p}: {w[:200]}" for p, w in list(found.items())[:50]],
                         'Orchestrator: judge each line; if false alarms are under 1 in 10, set `precheck_tests = "on"` in tools/runner/config.toml, else file the fix.']))
    except Exception: return       # not posted: tried again the next night
    st["precheck_weak_posted"] = True

def _post_5904(text):
    rc, out = R.gh("issue", "comment", "5904", "--body", text)
    if rc: raise RuntimeError(out)

def night_report_if_due(tell, log, hour=None, now=None, data=parked_data, prs=None):
    """#282, every watchdog tick: once a day at retro_hour (0 = off) tell the orchestrator every open issue that is not
    ready-for-agent with its reason (batch #N / later until X / waiting for owner question / ...); no reason = ALARM."""
    import parked
    hour = int(R.CFG.get("retro_hour", 23)) if hour is None else hour
    now = now or time.time()
    st = load_state()
    if not retro_due(time.localtime(now), hour, st.get("parked_day")): return None
    d = data()
    if d is None: log("night report: GitHub unreadable"); return None
    st["parked_day"] = time.strftime("%Y-%m-%d", time.localtime(now)); save_state(st)
    try:
        import precheck, stats; precheck_log_report(st, stats.read_events(R.RUNS / "stats.jsonl"), now, precheck.cfg_new_mode(R.CFG), _post_5282); save_state(st)      # #5282
    except Exception as e: log(f"night report: #5282 pre-check log report failed: {e!r}")
    try:
        import stats; weak_log_report(st, stats.read_events(R.RUNS / "stats.jsonl"), now, R.CFG.get("precheck_tests", "log"), _post_5904); save_state(st)      # #5904
    except Exception as e: log(f"night report: #5904 tests-weakened log report failed: {e!r}")
    import alerts
    text = parked.night_report(*d, now) + "\n" + models_line_now(now) + "\n" + owner_order_line(None, now) + "\n" + R.silence_line(now) + "\n" + alerts.night_line()      # #844: alarm count per rule
    try:
        import ghcache; text += "\n" + ghcache.pr_list_line(now)      # #2289: the real `gh pr list` calls per hour against the 90% drop goal
    except Exception as e: text += f"\nPR-LIST: unavailable ({e!r})"
    try:
        import churn; text += "\n" + churn.line_now(now)      # #2052: top causes of conflict-resolve runs
    except Exception as e: text += f"\nCONFLICTS: unavailable ({e!r})"
    dl = dirty_lines_now()      # #4817: held-on-purpose dirty PRs are not in the symptom count
    if dl: text += "\n" + dl
    try:
        import health; fx = health.flaky_line_now()      # #2246: flaky commits by failed job + step
        if fx: text += "\n" + fx
    except Exception as e: text += f"\nQ6 flaky causes: unavailable ({e!r})"
    try:
        import precheck, stats; text += "\n" + precheck.fix_share_line([e for e in stats.read_events(R.RUNS / "stats.jsonl") if e.get("ts", 0) > now - 86400])      # #2061
    except Exception as e: text += f"\nFIX-SHARE: unavailable ({e!r})"
    try:
        import causes, stats; ev = [e for e in stats.read_events(R.RUNS / "stats.jsonl") if e.get("ts", 0) > now - 86400]      # #2526: the split of sent-back reviews
        ev7 = [e for e in stats.read_events(R.RUNS / "stats.jsonl") if e.get("ts", 0) > now - 8 * 86400]      # #4958: 7 d of merges + their 24 h
        try: import health; rv = health._commits(health._git(["log", "-n", "400", "--since=8.days.ago", "--format=%ct%x09%s", "main"]))
        except Exception: rv = []      # no git here (cloud retro): the escape count then counts the stat events only
        text += "\nREVIEWS: " + causes.sent_text(sum(e.get("event") == "review_fix" for e in ev), sum(e.get("event") in ("review_fix", "review_pass") for e in ev), causes.sent_split(ev), skips=causes.skip_split(ev), esc=causes.escapes_now(ev7, now, rv))
    except Exception as e: text += f"\nREVIEWS: unavailable ({e!r})"
    try:
        import efficiency, stats, json; hist = [json.loads(l) for l in (R.RUNS / "usage_hist.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()] if (R.RUNS / "usage_hist.jsonl").exists() else []
        text += "\n" + efficiency.line(stats.read_events(R.RUNS / "stats.jsonl"), now - 86400, hist, now)      # #2054
    except Exception as e: text += f"\nEFFICIENCY: unavailable ({e!r})"
    try:
        import causes, stats; text += "\n" + causes.line(stats.read_events(R.RUNS / "stats.jsonl"), now - 86400)      # #2472
    except Exception as e: text += f"\nCAUSES: unavailable ({e!r})"
    try:
        import review_log, stats; text += "\n" + review_log.daily_line(stats.read_events(R.RUNS / "stats.jsonl"), now - 86400) + "\n" + review_log.cost_line(R.RUNS, now - 86400)      # #2644
    except Exception as e: text += f"\nAUTO-MERGE: unavailable ({e!r})"
    try:
        import world_map; text += "\n" + world_map.hygiene_line_now(now)      # #4343: the HYGIENE line: board numbers + the nine waste numbers W1..W9
    except Exception as e: text += f"\nHYGIENE: unavailable ({e!r})"
    try:
        import stage_times, stats, ghcache; text += "\n" + stage_times.line(stats.read_events(R.RUNS / "stats.jsonl"), stage_times.created_times(ghcache.load() or {}), now)      # #2474
    except Exception as e: text += f"\nSTAGE-TIMES: unavailable ({e!r})"
    vl = voice_line()
    if vl: text += "\n" + vl
    gl = game_line_now(now) if prs is None else game_line_now(now, prs)
    if gl:
        text += "\n" + gl
        if gl.endswith("ALARM") and st.get("game_alarm_day") != st["parked_day"]:      # #849: one owner message per day (the report itself is the tell to the orchestrator)
            st["game_alarm_day"] = st["parked_day"]; save_state(st)
            try: import owner_push; owner_push.send(gl + " (#849)", silent=True)
            except Exception: pass
    try:
        import stats; text += "\n" + starts_line(stats.read_events(R.RUNS / "stats.jsonl"), now)      # #3766: game vs factory starts, the weekly check of the 40% cap
    except Exception as e: text += f"\nSTARTS: unavailable ({e!r})"
    try:
        import providers; gr = providers.weekly(runs=R.RUNS, now=now); text += "\n" + gr if gr else ""      # #5061: once a week, the proposed model grades
    except Exception as e: text += f"\nMODEL GRADES: unavailable ({e!r})"
    try:
        import scoreboard; text += "\n" + scoreboard.line_now(now)      # #3334: the one SCOREBOARD line
    except Exception as e: text += "\nSCOREBOARD: unknown"
    try:
        import value_gate; text += "\n" + value_gate.weekly_line(now)      # #5716: accepted / parked / dropped, the last 7 days
    except Exception as e: text += f"\nVALUE GATE: unavailable ({e!r})"
    try:
        import inspector_notes; text += "\n" + inspector_notes.night_now(now)      # #3357: tagged / untagged notes to the inspector (counts only); more than 5 untagged = ONE alarm
    except Exception as e: text += f"\ninspector notes: unavailable ({e!r})"
    try:
        import msg_line; text += "\n" + msg_line.night_line(None, now)      # #3347: messages by kind, replies missing, raw sends, 7-day check (counts only)
    except Exception as e: text += f"\nMSG: unavailable ({e!r})"
    ml = merged_list_now(now) if prs is None else merged_list_now(now, prs)      # #1910
    if ml: text += "\n" + ml
    try:
        import cutover_watch; text += "\n" + cutover_watch.night_line()      # #1380: the 24 hour watch after the cutover (#797)
    except Exception as e: text += f"\n24h watch: unavailable ({e!r})"
    try:
        import credit_pace; text += "\n" + credit_pace.night_line(R.CFG, R.RUNS, now)      # #1868: the credit pace line
    except Exception as e: text += f"\nCredit pace: unavailable ({e!r})"
    try:
        import credit_jobs; text += "\n" + credit_jobs.night_line(R.CFG, R.RUNS, now)      # #1870: which credit jobs ran (its own try: never costs the pace line)
    except Exception as e: text += f"\nCredit jobs: unavailable ({e!r})"
    try:
        import progress_alarm; k = progress_alarm.count(now=now)
        if k: text += f"\nNo-progress alarms in 24 h: {k} (#891)"
    except Exception: pass
    tell(text); log(text[:300])
    return text

def batch_tick(send, log, issues=None, now=None):
    """Watchdog hook: tell the inbox to run /batch when batch_due says so. send(text) -> rc. -> message sent or None."""
    now = now or time.time()
    if issues is None:
        if now - _batch_chk["at"] < BATCH_CHECK_MIN * 60: return None
        _batch_chk["at"] = now
        rc, out = gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,title,labels,body")
        if rc: return None
        issues = [{**i, "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)]
    st = load_state()
    by = batchable(issues)
    msg = batch_due(by, now, st)
    if not msg: return None
    rc = send(msg)
    if rc == 0:
        st.update(batch_day=time.strftime("%Y-%m-%d", time.localtime(now)), batch_at=now, batch_seen=sorted(n for ns in by.values() for n in ns)); save_state(st)
    log(f"batch trigger -> inbox (rc {rc}): {msg[:150]}")
    return msg if rc == 0 else None

PLAYLOG_RUN = None   # #641: tests swap in a fake (argv -> rc)
PLAYLOG_RETRY_MIN = 60

def playlog_if_due(log, now=None, run=None):
    """#641, every watchdog tick: once a day archive yesterday's play events on this PC (tools/playlog.py day <yesterday>
    -> ~/.oren/playlog/<day>.json, private, never in the repo). A failed run is tried again at most once an hour. -> rc or None."""
    if private_jobs.skip(R.CFG, log): return None   # #5516
    now = now or time.time()
    lt = time.localtime(now); day = time.strftime("%Y-%m-%d", time.localtime(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - 1, 12, 0, 0, 0, 0, -1))))
    st = load_state()
    if st.get("playlog_day") == day or now - st.get("playlog_at", 0) < PLAYLOG_RETRY_MIN * 60: return None
    st["playlog_at"] = now; save_state(st)
    run = run or PLAYLOG_RUN
    argv = [sys.executable, str(Path(R.MAIN_CHECKOUT) / "tools" / "playlog.py"), "day", day]
    if run: rc = run(argv)
    else:
        try: rc = R.run(argv, timeout=120)[0]
        except (OSError, subprocess.TimeoutExpired) as e: log(f"playlog {day}: {e!r}"[:200]); return 1
    if rc == 0:
        st = load_state(); st["playlog_day"] = day; save_state(st)
    log(f"playlog {day}: " + ("archived" if rc == 0 else f"failed (rc {rc}), again in {PLAYLOG_RETRY_MIN} min"))
    return rc

def prune_if_due(log, now=None):
    """Watchdog hook (#304): once a day remove .runs/<n> of issues closed > PRUNE_HOURS. -> numbers pruned, or None."""
    now = now or time.time(); day = time.strftime("%Y-%m-%d", time.localtime(now))
    st = load_state()
    if st.get("prune_day") == day or not R.RUNS.is_dir(): return None
    rc, out = gh("issue", "list", "--state", "closed", "--limit", "1000", "--json", "number,closedAt")
    if rc: return None                      # GitHub unreadable: try again next tick
    closed = {}
    for i in json.loads(out):
        try: closed[i["number"]] = calendar.timegm(time.strptime(i["closedAt"][:19], "%Y-%m-%dT%H:%M:%S"))
        except (KeyError, TypeError, ValueError): pass
    gone = prunable([d.name for d in R.RUNS.iterdir() if d.is_dir()], closed, now)
    for n in gone: shutil.rmtree(R.RUNS / str(n), ignore_errors=True)
    st["prune_day"] = day; save_state(st)
    if gone: log(f"pruned .runs of {len(gone)} closed issue(s): " + " ".join(f"#{n}" for n in gone))
    return gone

def followup_prune_if_due(log, now=None):
    """#4312, daily: finding lines older than FOLLOWUP_DAYS in the rolling follow-up issues (never one an issue worker started: in-progress) are dropped with a one-line note. -> issues edited, or None."""
    import severity
    now = now or time.time(); day = time.strftime("%Y-%m-%d", time.localtime(now))
    st = load_state()
    if st.get("followup_prune_day") == day: return None
    rc, out = gh("issue", "list", "--state", "open", "--label", severity.FOLLOWUP_LABEL, "--limit", "1000", "--json", "number,title,body,labels")
    if rc: return None
    edited = []
    for i in json.loads(out):
        if not (i.get("title") or "").startswith(severity.FOLLOWUP_ROLL) or any((l.get("name") if isinstance(l, dict) else l) == "in-progress" for l in i.get("labels") or []): continue
        body, n = severity.prune_body(i.get("body") or "", day)
        if not n: continue
        with R.body_file(body) as path: rc = gh("issue", "edit", str(i["number"]), "--body-file", path)[0]     # #5340: too long for a command line
        if rc == 0:
            edited.append(i["number"]); log(f"follow-up #{i['number']}: dropped {n} finding(s) older than {severity.FOLLOWUP_DAYS} days, never started")
    st["followup_prune_day"] = day; save_state(st)
    return edited

# ---------- #326: helper worktrees (.claude/worktrees/*, the inspector's sub-agents) ----------
def stale_worktrees(rows, prs):
    """Pure (#326): paths of clean worktrees whose branch is pushed (a PR of it is at the same head, or origin has the head)
    and whose PRs are all merged/closed. rows: {path, branch, head, dirty, remote_has_head}; prs: {headRefName, headRefOid, state}."""
    out = []
    for w in rows:
        mine = [p for p in prs if p.get("headRefName") == w["branch"]]
        if w["dirty"] or w["branch"] in ("", "HEAD") or not mine: continue
        if any(p.get("state") == "OPEN" for p in mine): continue
        if w["remote_has_head"] or any(p.get("headRefOid") == w["head"] for p in mine): out.append(w["path"])
    return out

def worktree_rows():
    """The git worktrees under <main checkout>/.claude/worktrees: branch, head, dirty (any change, untracked too), pushed head."""
    root, rows = Path(R.MAIN_CHECKOUT) / ".claude" / "worktrees", []
    if not root.is_dir(): return rows
    for d in sorted(p for p in root.iterdir() if p.is_dir() and (p / ".git").exists()):
        g = lambda *a: R.run(["git", "-C", str(d), *a], timeout=60)
        rc, head = g("rev-parse", "HEAD")
        if rc: continue
        branch = g("rev-parse", "--abbrev-ref", "HEAD")[1].strip()
        rc_st, st = g("status", "--porcelain")
        rc_r, n = g("rev-list", "--count", f"HEAD", f"^{R.REMOTE}/{branch}") if branch != "HEAD" else (1, "")
        rows.append({"path": str(d), "branch": branch, "head": head.strip(), "dirty": rc_st != 0 or bool(st.strip()),
                     "remote_has_head": rc_r == 0 and n.strip() == "0"})
    return rows

def worktrees_if_due(log, now=None):
    """Watchdog hook (#326), once a day with the #304 prune: remove stale helper worktrees. -> paths removed, or None."""
    now = now or time.time(); day = time.strftime("%Y-%m-%d", time.localtime(now))
    st = load_state()
    if st.get("worktrees_day") == day: return None
    rows = worktree_rows()
    if rows:
        rc, out = gh("pr", "list", "--state", "all", "--limit", "500", "--json", "headRefName,headRefOid,state")
        if rc: return None                  # GitHub unreadable: try again next tick
        gone = stale_worktrees(rows, json.loads(out))
    else: gone = []
    for p in gone: R.remove_worktree(p)
    try:                                      # #1863: wt-* lane worktrees of merged/closed PRs older than a day (+ their local branch)
        rc, out = gh("pr", "list", "--state", "all", "--limit", "500", "--json", "headRefName,state")
        if not rc:
            import diskwatch
            diskwatch.sweep(lambda a, cwd=None: R.run(["git", *a], cwd=cwd or R.ROOT), json.loads(out), R.remove_worktree, log, now)
    except Exception as e: log(f"disk sweep failed: {e!r}")
    st["worktrees_day"] = day; save_state(st)
    if gone: log(f"removed {len(gone)} stale helper worktree(s): " + " ".join(gone))
    return gone

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["retro"]: print(run_once(tell=print))
    elif sys.argv[1:2] == ["post-retro"] and len(sys.argv) == 4:      # #4313: the cloud retro posts its report through this (REST only, already-covered check first)
        print(post_day_comment(Path(sys.argv[3]).read_text(encoding="utf-8"), sys.argv[2], print, rest=True) or "not posted")
    elif sys.argv[1:2] == ["dirty-prs"]: print(dirty_lines_now() or "DIRTY PRs: GitHub unreadable")      # #4817: the retro's 'no resolve run' count without held-on-purpose PRs
    else: print(__doc__)
