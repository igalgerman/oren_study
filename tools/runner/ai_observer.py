"""#203 AI observer: every ai_observer_minutes (config.toml, default 60, 0 = off) the watchdog starts ONE short headless
`claude -p --model sonnet` in a background thread (never two at once, hard timeout 10 min) with read-only tools.
It reads issues/PRs/cloud lanes/logs/the merge lock and reports at most 5 lines `OBSERVER: <what is wrong, #n> -> <fix, who>`
(or 'no problems'). Python then: writes .runs/ai_observer.last, sends NEW findings to the orchestrator (the same item, first #n, not again within 6 h), and never posts to the owner questions (#899): findings go to the orchestrator only.
The AI observer never edits, merges, labels or comments by itself.
#289: `ai_observer_where = "cloud"` (default): the check runs as a CLOUD scheduled task every 3 h (docs/agents/cloud-tasks.md, the
subscription, no claude on the PC). It posts its lines as a comment on the open issue labelled `ai-observer` ('AI observer (cloud)');
the watchdog only relays the newest comment (REST `gh api .../comments?since=`) when unseen, through the same path (.last file, 6 h repeat filter, orchestrator, #193).
Silent for SILENT_H h -> one note to the orchestrator.
#525: no trigger-made comment for 3 h -> one owner to-do item (owner push notice once per 24 h until the list exists, #899) unless a known reason explains it; until one is seen the watchdog
starts the observer prompt itself as a cloud job (at most once per ai_observer_period_h, #1331) (remote.launch, window cloud-observer; its comment starts FALLBACK_MARK). "local" = the old headless run on the PC.
Usage: python tools/runner/ai_observer.py   (one local run now, prints the findings)
"""
import json, re, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import runner as R
import trust

LAST, STATE = R.RUNS / "ai_observer.last", R.RUNS / "ai_observer.state.json"
MAX_FINDINGS, REPEAT_H, TIMEOUT_S = 5, 6, 600
MODEL = "sonnet"
TOOLS = ["Read", "Grep", "Glob", "Bash(gh:*)", "Bash(git log:*)", "Bash(git show:*)", "Bash(hc:*)",
         "Bash(python tools/runner/remote.py status:*)"]
DENY = ["Bash(gh issue edit:*)", "Bash(gh issue comment:*)", "Bash(gh issue close:*)", "Bash(gh issue create:*)",
        "Bash(gh pr merge:*)", "Bash(gh pr comment:*)", "Bash(gh pr review:*)", "Bash(gh pr close:*)", "Bash(gh api:*)",
        "Bash(hc send:*)", "Bash(hc kill:*)", "Bash(hc rm:*)", "Bash(hc run:*)"]
RUN = subprocess.run        # tests swap in a fake claude
_running = globals().get("_running") or {"v": False}   # #345: kept across a reload (a thread may be running)

PROMPT = """You are the AI OBSERVER of the Oren study automatic flow: a fresh, read-only auditor. You change NOTHING (no labels, comments, edits, merges, sends). Be quick: a few commands only.
Repo: {repo} (always `gh ... --repo {repo}`). Rules: FLOW.md, ORCHESTRATOR.md, docs/agents/triage-labels.md.
Labels: `ready-for-human` = the owner must answer/do it. `needs-triage`/`needs-info` = owner grilling. `blocked` + `needs-orchestrator` = the orchestrator (an agent) handles it. `ready-for-agent` = agents can build it. `in-progress` = a lane runs it. `cloud` = its worker runs in a cloud session: it has NO local window or worktree by design, never flag that.
Check:
1. Open issues: `gh issue list --state open --limit 100 --json number,title,labels,body,updatedAt`. Labels that contradict each other or the `Blocked by: #n` lines (e.g. ready-for-agent or ready-for-human while its blocker is still open; in-progress with no lane; an owner-lane issue an agent could do).
2. Open PRs: `gh pr list --state open --json number,title,headRefName,updatedAt,isDraft,autoMergeRequest,statusCheckRollup,reviewDecision` and their review comments (VERDICT: PASS/FIX). Red checks nobody fixes, PASS but not merging, PRs not moving.
3. Cloud issues (label cloud): `python tools/runner/remote.py status <n>`: stuck, a QUESTION nobody relays, DONE with no PR.
4. The log tails and the merge lock below: errors repeating, a lock held long, the runner not starting work.
Output, nothing else: at most {max} lines, each exactly
OBSERVER: <what is wrong, with #n> -> <the fix, who does it (orchestrator / worker / owner)>
Only real problems, most important first; "owner" only when it is truly his decision. If nothing is wrong, the single line: no problems

--- runner.log (tail) ---
{runner}
--- watchdog.log (tail) ---
{watchdog}
--- merge lock (watchdog.py --lock) ---
{lock}
"""

def tail(path, n=40):
    try: return "\n".join(Path(path).read_text(encoding="utf-8", errors="replace").splitlines()[-n:]) or "(empty)"
    except OSError: return "(missing)"

def lock_text():
    try:
        p = subprocess.run([sys.executable, str(HERE / "watchdog.py"), "--lock"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL, creationflags=R.no_window())
        return (p.stdout or p.stderr or "").strip() or "(no output)"
    except (OSError, subprocess.TimeoutExpired) as e: return f"(could not read: {e!r})"

def build_prompt():
    return PROMPT.format(repo=R.REPO, max=MAX_FINDINGS, runner=tail(R.RUNS / "runner.log"), watchdog=tail(R.RUNS / "watchdog.log"), lock=lock_text())

def command(model=None):
    """The claude command line. The prompt goes on stdin (--allowedTools takes a list and would swallow it)."""
    m, eff = R.floors("observer", model or MODEL)    # #714
    return [shutil.which("claude") or "claude", "-p", "--model", m, "--effort", eff, "--no-session-persistence", "--output-format", "json",
            "--tools", "Read,Grep,Glob,Bash", "--allowedTools", *TOOLS, "--disallowedTools", *DENY]

def ask_claude(prompt):
    """-> (ok, stdout or error text)."""
    import usage_entities as UE; UE.log_start("observer", MODEL)   # #1482
    try:
        p = RUN(command(), input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S, cwd=str(R.ROOT), creationflags=R.no_window())
    except subprocess.TimeoutExpired: return False, f"timeout after {TIMEOUT_S // 60} min"
    except OSError as e: return False, f"could not start claude: {e!r}"
    if p.returncode: return False, f"claude exit {p.returncode}: {((p.stderr or '') + (p.stdout or '')).strip()[:200]}"
    import usage_entities as UE
    return True, UE.unwrap(p.stdout or "", "observer", MODEL)

LINE = re.compile(r"^\s*[-*]?\s*`?OBSERVER:\s*(.+?)`?\s*$")

def parse(out):
    """Pure: -> list of 'OBSERVER: ...' lines (max 5), [] = no problems, None = unreadable output."""
    found = [f"OBSERVER: {m[1].strip()}" for m in map(LINE.match, (out or "").splitlines()) if m]
    if found: return found[:MAX_FINDINGS]
    return [] if re.search(r"no problems", out or "", re.I) else None

def key(finding):
    """#1454: the same item = the same finding, however it is worded: the key is the first #n of the text. A finding with no #n
    falls back to the normalised start of its problem part (before ->)."""
    t = re.sub(r"^OBSERVER:\s*", "", finding).lower()
    m = re.search(r"#(\d+)", t)
    return f"#{m[1]}" if m else f"-|{re.sub(r'[^a-z0-9א-ת]+', ' ', t.split('->')[0]).strip()[:40]}"   # no #n: the problem part (before ->)

def fresh(findings, sent, now):
    """Pure: -> (findings not sent within REPEAT_H, updated sent map key -> time)."""
    sent = {k: v for k, v in sent.items() if now - v < REPEAT_H * 3600}
    new = []
    for f in findings:
        k = key(f)
        if k in sent: continue
        sent[k] = now; new.append(f)
    return new, sent

OWNER_DOER = re.compile(r"^\s*(?:the\s+)?(?:owner|הבעלים)\b", re.I)   # #3009: anchored at the start of a part, so 'orchestrator: ask the owner: X' is no owner doer

def for_owner(finding):
    """#603: the fix part (after ->) names the owner as the DOER: some part of it (split at ';' or a new line) starts with 'owner'. A fix for the
    orchestrator that only mentions the owner ('orchestrator: ... or ask the owner') is no owner question."""
    return "->" in finding and any(OWNER_DOER.match(part) for part in re.split(r"[;\n]", finding.split("->", 1)[1]))

def owner_merge(finding):
    """#899: a finding that asks the owner to merge a PR. The watchdog shows an owner-only PR once (#542); never the observer."""
    return for_owner(finding) and bool(re.search(r"\bmerge\b.*#\d+", finding.split("->", 1)[1], re.I))

def owner_issue():
    """Number of the open 'Questions for the owner' issue, 0 when it does not exist (never created here)."""
    import owner_q as OQ
    rc, out = OQ.GH("issue", "list", "--state", "open", "--search", f'"{OQ.TITLE}" in:title', "--json", "number,title")
    if rc: return 0
    try: return next((i["number"] for i in json.loads(out or "[]") if i["title"] == OQ.TITLE), 0)
    except ValueError: return 0

def load_state():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception: return {}

def save_state(st):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st), encoding="utf-8", newline="\n")

def run_once(tell=print, log=print, now=None):
    """One observer run. -> findings list ([] = no problems) or None when claude failed."""
    ok, out = ask_claude(build_prompt())
    return report(ok, out, tell, log, now or time.time())

def report(ok, out, tell, log, now, head="AI OBSERVER (hourly, read-only):"):
    """The findings in out -> .last file, repeat filter, orchestrator, owner (#193). -> findings or None (unreadable)."""
    found = parse(out) if ok else None
    stamp = time.strftime("%Y-%m-%d %H:%M ", time.localtime(now))
    R.RUNS.mkdir(parents=True, exist_ok=True)
    if found is None:
        why = out if not ok else "no OBSERVER lines in the output: " + (out or "").strip()[:200]
        LAST.write_text(stamp + "failed: " + why + "\n", encoding="utf-8", newline="\n"); log("ai observer failed: " + why[:200])
        return None
    LAST.write_text(stamp + ("\n".join(found) or "no problems") + "\n", encoding="utf-8", newline="\n")
    st = load_state()
    new, st["sent"] = fresh(found, st.get("sent", {}), now)
    save_state(st)
    log(f"ai observer: {len(found)} finding(s), {len(new)} new")
    new = [f for f in new if not owner_merge(f)]                    # #899: 'owner: merge #n' is the watchdog's job (#542)
    if new: tell(head + "\n" + "\n".join(new))                    # #899: findings go to the orchestrator ONLY, never owner_q
    return found

CLOUD_TITLE, CLOUD_LABEL = "AI observer (cloud)", "ai-observer"
RELAY_MIN = 5
PERIOD_H = float(R.CFG.get("ai_observer_period_h", 3))   # #1265: the cloud task runs every PERIOD_H h (ONE config value); every silence limit below follows it
LIMIT_H = PERIOD_H * 1.5                                  # more than one missed run: after one normal gap nothing fires, after two missed runs it does
SILENT_H = LIMIT_H

def _epoch(iso):
    import calendar
    try: return calendar.timegm(time.strptime((iso or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

STREAK_IO = None   # #3759: observer_streak io (create/tell/issue_state/find_open); None = the live gh + msg.py; tests swap in a fake

def streak_rounds(readable, seen):
    """#3759: each trusted comment newer than `seen` is one round; the same finding 3 rounds in a row opens one issue (observer_streak.py)."""
    import observer_streak as S
    new = [c for c in readable if (c.get("created_at") or "") > seen]
    if not new: return
    st = load_state(); sk = st.setdefault("streak", {})
    io = STREAK_IO or S.LiveIO()
    for c in new:
        S.process_round(parse(c.get("body")), sk, io, c.get("html_url") or c.get("url") or f"{R.REPO} {CLOUD_TITLE} {c.get('created_at')}", (c.get("created_at") or "")[:10])
    save_state(st)

def relay(tell, log, now, gh=None, api=None):
    """#289: the cloud task's newest unseen comment on the ai-observer issue -> report(). Every RELAY_MIN; a gh error does nothing.
    Round 2 of #485: GraphQL `--json comments` stops at the first 100 and gh has no `lastComment` field, so the comments come from
    REST: `gh api .../issues/<n>/comments?since=<cloud_seen>` (R.gh adds --repo, which `gh api` has no flag for -> R.run)."""
    st = load_state()
    if now - st.get("relay_at", 0) < RELAY_MIN * 60: return None
    st["relay_at"] = now; save_state(st)
    rc, out = (gh or R.gh)("issue", "list", "--state", "open", "--label", CLOUD_LABEL, "--limit", "5", "--json", "number")
    try: issues = json.loads(out) if rc == 0 else None
    except ValueError: issues = None
    if issues is None: owner_note(now); fallback(now, log); return None     # #2954: a failing gh read must not stop them
    seen = st.get("cloud_seen", "") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 24 * 3600))  # first run: the last day
    comments = []
    for i in issues:
        rc, out = (api or R.run)(["gh", "api", f"repos/{R.REPO}/issues/{i['number']}/comments?since={seen}&per_page=100"])
        try: page = json.loads(out) if rc == 0 else None
        except ValueError: page = None
        if not isinstance(page, list): owner_note(now); fallback(now, log); return None   # #2954
        comments += [c for c in page if isinstance(c, dict) and trust.ok(c)]    # #800: REST user.login; only trusted authors
    comments.sort(key=lambda c: c.get("created_at") or "")
    readable = [c for c in comments if parse(c.get("body")) is not None]
    last = readable[-1] if readable else None
    st = load_state()
    streak_rounds(readable, st.get("cloud_seen", ""))                   # #3759: every unseen round counts, not only the newest
    st = load_state()
    if last and (last.get("created_at") or "") > st.get("cloud_seen", ""):
        st["cloud_seen"] = last["created_at"]; save_state(st)
        found = report(True, last.get("body"), tell, log, now, head="AI OBSERVER (cloud task every 3 h, read-only):")
        st = load_state()
    newest = max(_epoch(last.get("created_at")) if last else 0, _epoch(st.get("cloud_seen")))
    st.setdefault("relay_since", now)                               # the first relay is no 'silent' alarm
    trig = [c.get("created_at") or "" for c in readable if FALLBACK_MARK not in (c.get("body") or "")]   # #525: made by the trigger
    fb = [c.get("created_at") or "" for c in readable if FALLBACK_MARK in (c.get("body") or "")]
    if fb: st["fallback_seen"] = max([st.get("fallback_seen", "")] + fb)
    if trig:
        st["proven"] = True; st["trigger_seen"] = max([st.get("trigger_seen", "")] + trig)
    save_state(st)
    if now - max(newest, st.get("silent_told", 0), st["relay_since"]) >= SILENT_H * 3600:
        st["silent_told"] = now; save_state(st)
        tell(f"AI OBSERVER: the cloud scheduled task has been silent for {SILENT_H}+ h (no comment on the '{CLOUD_TITLE}' issue). "
             "Check the scheduled task (docs/agents/cloud-tasks.md).")
        log("ai observer (cloud): silent")
    owner_note(now); fallback(now, log)                             # #525 (after the state writes above)
    return last

# ---------- #525: the triggers never ran (no ai-observer issue at all on 27 Nov) ----------
FALLBACK_MARK = "<!-- fallback #525 -->"   # the first line of a comment made by the runner's own fallback run (not the trigger)
OWNER_SILENT_H = LIMIT_H
FALLBACK_MIN = PERIOD_H * 60   # #1331: the PC backup starts at most once per period (was 60 = hourly: a silent claude.ai task cost 3 starts per period)
FALLBACK_SILENT_H = LIMIT_H   # #857: the PC fallback runs only when no observer line (trigger or Actions clock) was posted on #528 for LIMIT_H h (#1265: 1.5 x ai_observer_period_h)
FALLBACK_PROMPT = ("Follow docs/agents/cloud-tasks.md, section AI observer, in {repo}. This is the runner's fallback "
                   f"run (#525: the scheduled task does not run): make the first line of your comment exactly {FALLBACK_MARK}")
PUSH = None     # text -> owner push; tests swap in a fake (None = owner_push.send)
TODO_ADD = None     # (**item) -> owner to-do list (#895); None until the list exists
WEEK_STOP = None    # () -> governor week stop is on; tests swap in a fake
LAUNCH = None       # remote.launch; tests swap in a fake
NOTICE_H = 24

def week_stop():
    if WEEK_STOP: return bool(WEEK_STOP())
    try:
        gv = R.governor_now(); wk = gv.get("week_pct")
        return bool(gv.get("stop") and wk is not None and wk >= R.GOV["week_stop"])
    except Exception: return False

def known_reason(st, now):
    """#899: why the cloud observer is quiet without anything being broken: the governor week stop, or the #525 fallback ran lately."""
    if week_stop(): return "week stop"
    if now - _epoch(st.get("fallback_seen")) < OWNER_SILENT_H * 3600: return "fallback ran"
    return ""

def owner_note(now):
    """#899: no trigger-made comment for OWNER_SILENT_H h (or none since the watchdog started relaying) AND no known reason (week stop,
    the #525 fallback ran) -> ONE owner to-do item (kind step, check trigger-seen); until the to-do list exists, one owner push notice,
    at most every NOTICE_H h. Never owner_q (#205), never a new key per tick."""
    st = load_state()
    since = _epoch(st.get("trigger_seen")) or st.get("relay_since", now)
    if now - since < OWNER_SILENT_H * 3600 or known_reason(st, now): return False
    text = (f"cloud AI observer silent since {time.strftime('%H:%M', time.localtime(since))} - "
            "log in again (/login) or check claude.ai/code -> Scheduled")
    if TODO_ADD:
        if st.get("todo_for") == st.get("trigger_seen", ""): return False   # one item per silence; a new trigger comment re-arms it
        if not TODO_ADD(kind="step", check="trigger-seen", key="ai-observer-silent", text=text): return False
        st = load_state(); st["todo_for"] = st.get("trigger_seen", "")
    else:
        if now - st.get("owner_told", 0) < NOTICE_H * 3600: return False
        send = PUSH
        if not send:
            import owner_push; send = owner_push.send
        if not send(text): return False                             # not sent: the next tick tries again
        st = load_state(); st["owner_told"] = now
    save_state(st)
    return True

def fallback(now, log):
    """While the last trigger-made comment (state 'trigger_seen') is missing or older than FALLBACK_SILENT_H h (#857, was 3; #689: not a sticky
    'proven' flag), start the observer prompt as a cloud job at most once per FALLBACK_MIN (= PERIOD_H h, #1331) (remote.launch from the watchdog: returns at
    once, takes no runner lane). A failed start is retried at the next relay."""
    import freeze
    if freeze.is_frozen(R.RUNS): return False                       # #1265: frozen runner: no replacement run
    st = load_state()
    seen = _epoch(st.get("trigger_seen"))
    if (seen and now - seen < FALLBACK_SILENT_H * 3600) or now - st.get("fallback_at", 0) < FALLBACK_MIN * 60: return False
    if LAUNCH: launch = LAUNCH
    else:
        import remote; launch = remote.launch
    r = launch(0, FALLBACK_PROMPT.format(repo=R.REPO), R.CFG.get("main_checkout", str(R.ROOT)), name="cloud-observer", model=MODEL, desk=True)
    ok = bool((r or {}).get("ok"))
    if ok: st = load_state(); st["fallback_at"] = now; save_state(st)
    log("ai observer (cloud): fallback cloud run " + ("started" if ok else "could not start: " + str((r or {}).get("error", ""))[:150]))
    return ok

def run_if_due(tell, log, minutes=None, now=None, where=None, gh=None, api=None):
    """Watchdog hook, every tick. Starts a background run when due; never two at once; ai_observer_minutes = 0 = off. -> started?
    #289: where = cloud (config ai_observer_where): no local run, only relay() of the cloud task's comment."""
    minutes = int(R.CFG.get("ai_observer_minutes", 60)) if minutes is None else minutes
    now = now or time.time()
    if (where or R.CFG.get("ai_observer_where", "cloud")) == "cloud":
        if minutes > 0: relay(tell, log, now, gh, api)
        return False
    if minutes <= 0 or _running["v"]: return False
    st = load_state()
    if now - st.get("last_run", 0) < minutes * 60: return False
    _running["v"] = True; st["last_run"] = now; save_state(st)
    def work():
        try: run_once(tell, log)
        except Exception as e: log(f"ai observer error: {e!r}")
        finally: _running["v"] = False
    threading.Thread(target=work, daemon=True).start()
    return True

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = run_once(tell=lambda t: None)
    print(LAST.read_text(encoding="utf-8").strip())
