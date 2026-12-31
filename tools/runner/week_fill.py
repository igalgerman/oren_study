"""Inbox stock (#6445) and the existing week forecast alarm (#3121).
reading() + promote() (#6534): under the floor (value_gate.floor) a script files the tasks that were parked only by the daily cap, oldest first, no model.
stock_tick() asks the inbox to replenish work after 10 minutes below that floor.
The forecast tick retains its original fill interface for callers that supply a sender.
Deterministic (no model), one pure-ish step `tick()` called by the watchdog every few minutes:
  FILL  - forecast under target AND startable < allowed lanes, for FILL_AFTER_MIN minutes in a row -> ONE request to the orchestrator
          (repeated every FILL_EVERY_MIN while it holds): create startable work from the owner's preferences, the intake windows and the backlog.
          Quality gates are unchanged (Acceptance list, Opus reviewers); the owner is asked only about risk or real options.
  ALARM - forecast under target in 2 checks in a row (a check every CHECK_S) -> ONE alarm naming the reason (no startable work / the governor's
          rule / lanes busy), repeated every ALARM_EVERY_H h while it holds, then one short 'forecast back' line.
The reported line is always the same: forecast now, startable count, work created. 'startable' is the watchdog's ONE count (progress_alarm.startable_count,
#3044; #3118 makes governor, startup state and this alarm read the same function: this module only calls it, it never counts by itself).
State is a plain dict (.runs/week_fill.json) so a restart keeps the clocks."""
import json, os, re, sys, time
from pathlib import Path
from progress_alarm import startable_count     # the one count (#3044, #3118)
import intake_cap
import no_lane as NL
import trust
import utf8run
import value_gate as VG

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import projects as P
PER_PASS = 5               # filings of one pass (a pass every 5 min): the watchdog step stays short
HELD_LABELS = {"blocked", "verifying", "stuck", "waiting-owner", "hold", "later", "needs-info", "ready-for-human", "wontfix", "money", "privacy", "security", "secret"}
# #6534: never promoted: held / blocked / guard-refused work; money, privacy and secrets are value_gate's hands-off, permissions and deletes are added here
NEVER = re.compile(r"^[ \t>*-]*(?:hold|due|waits? for)\**\s*:|\bblocked by\b\s*:?\**\s*#\d|guard[^.\n]{0,40}(?:refus|block)|(?:refus|block)\w*[^.\n]{0,40}guard"
                   r"|\bpermissions?\b|\bdelet(?:e|es|ed|ing|ion|ions)\b|\berase|\bwipe|\bpurge|\bforce[- ]?push|\brm -r", re.I | re.M)
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = "week_fill.json"
CHECK_S = 15 * 60          # one check
FILL_AFTER_MIN = 30        # under target and starved this long -> ask for work
FILL_EVERY_MIN = 60        # ask again while it still holds
STOCK_AFTER_MIN = 10       # #6534: the inbox stock request
ALARM_AFTER_CHECKS = 2     # under target this many checks in a row -> alarm
ALARM_EVERY_H = 6

def line(fc, startable, allowed, created):
    """pure: the one reported line: forecast now, startable count, work created."""
    f = f"forecast {fc['recent']:.0f}% (target {fc['target']:.0f}%)" if fc else "forecast unknown"
    return f"{f}, startable {startable} of {allowed} allowed lanes, work created {created}"

def reason(startable, allowed, why=""):
    """pure: the one named reason the week is not filled."""
    if allowed > 0 and startable < allowed: return "no startable work" if startable == 0 else f"too little startable work ({startable} for {allowed} lanes)"
    return why or ("the governor allows 0 lanes" if allowed <= 0 else "all allowed lanes are busy at the governor's pace")

def fill_message(text):
    return (f"WEEK FILL (watchdog, #3121): {text}, for {FILL_AFTER_MIN}+ min. The week will end under its target and no work can start. Create startable work NOW: "
            "(1) from the owner's stated preferences and open asks, (2) from the intake windows (ideas, grill-me), (3) from the backlog (unblock, split, groom ready-for-human / blocked / "
            "needs-triage items into ready-for-agent issues with an Acceptance list and a lane). Duplicate check first (CLAUDE.md 'One backlog'), file through tools/file.py. "
            "Quality gates stay as they are (Acceptance, Opus reviewers). Ask the owner only about a KEEP item or a real option, with one recommended choice. "
            "Then report one line: 'WEEK FILL: forecast N%, startable N, created M'.")

def tick(now, fc, startable, allowed, st, send_fill, send_alarm, why="", running=0, log=print, held=False):
    """-> 'fill' | 'alarm' | 'recovered' | None. fc = forecast.view(...) dict (recent, target) or None (unknown: nothing counts, clocks restart).
    st is changed in place (plain json). send_fill(text) / send_alarm(text) deliver; a send that raises is retried at the next tick."""
    under = bool(fc) and fc["recent"] < fc["target"] and not held      # #3501 held = the governor's budget 0 keeps the workers away on purpose: the forecast under target is the plan, no fill request, no alarm
    starved = send_fill is not None and under and allowed > 0 and startable < allowed
    out = None
    created = max(0, startable - st["fill_startable"]) if "fill_startable" in st else 0
    if created != st.get("created", 0) and "fill_startable" in st:
        st["created"] = created; log("week fill: " + line(fc, startable, allowed, created))
    # --- fill: starved for FILL_AFTER_MIN minutes in a row
    if not starved: st.pop("starved_since", None)
    else:
        st.setdefault("starved_since", now)
        if now - st["starved_since"] >= FILL_AFTER_MIN * 60 and now - st.get("fill_at", 0) >= FILL_EVERY_MIN * 60:
            text = line(fc, startable, allowed, 0)
            try: send_fill(fill_message(text))
            except Exception as e: log(f"week fill: request not delivered: {e!r}")
            else:
                st.update(fill_at=now, fill_startable=startable, created=0); out = "fill"; log("week fill: asked the orchestrator: " + text)
    # --- alarm: under target in 2 checks in a row (a check = one tick CHECK_S after the last one)
    if now - st.get("check_at", 0) >= CHECK_S:
        st["check_at"] = now
        if not under:
            was = st.pop("alarm_at", None); st["under_n"] = 0
            if was and fc:
                try: send_alarm("week fill: forecast back at or over target. " + line(fc, startable, allowed, st.get("created", 0)))
                except Exception as e: log(f"week fill: recovery line not delivered: {e!r}")
                out = out or "recovered"
        else:
            st["under_n"] = st.get("under_n", 0) + 1
            if st["under_n"] >= ALARM_AFTER_CHECKS and now - st.get("alarm_at", 0) >= ALARM_EVERY_H * 3600:
                text = f"WEEK FILL ALARM: the week forecast stays under target ({st['under_n']} checks in a row). Reason: {reason(startable, allowed, why)}. " + line(fc, startable, allowed, st.get("created", 0))
                try: send_alarm(text)
                except Exception as e: log(f"week fill: alarm not delivered: {e!r}")
                else: st["alarm_at"] = now; out = "alarm"; log("week fill: " + text)
    return out

def load(runs=None):
    try: d = json.loads((Path(runs or RUNS) / STATE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save(st, runs=None):
    try: p = Path(runs or RUNS); p.mkdir(parents=True, exist_ok=True); (p / STATE).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass


def reading(state, ts, startable, allowed, held=False):
    """#6534: the count value_gate.short() reads in any filing; `ts` = the time of the data it was counted from, startable None = unknown."""
    state["stock"] = {"ts": ts, "startable": startable, "allowed": 0 if held else allowed}

def promotable(entry, now, blocked=lambda n: False):
    """Pure: may this cap-parked entry become a task by script? The value checks run again (a past check date = no)."""
    try:
        title, body, labels, creator = str(entry["title"]), str(entry["body"]), list(entry["labels"]), entry["creator"]
        if set(labels) & (NL.NO_LANE | NL.SYSTEM | VG.FREE_LABELS | HELD_LABELS): return False
        text = f"{title}\n{body}"
        if NEVER.search(text) or any(blocked(int(n)) for n in re.findall(r"#(\d+)", text)): return False
        v = VG.judge(title, body, [*labels, "creator:" + creator], creator, now=now)      # the tag file.py adds: without it the task reads as the owner's
        return bool(v) and v["verdict"] == "accepted" and v["tier"] == "gain"
    except (KeyError, TypeError, ValueError): return False

def _parked(run, repo):
    """(time, kind, id, text, creator) of every list line in `repo` that carries a cap marker. Only the owner's and the bot's text counts."""
    for creator in VG.GATED_CREATORS:
        query = f"repos/{repo}/issues?state=open&labels={intake_cap.LIST_LABEL},{intake_cap.PREFIX}{creator}"
        for i in intake_cap._pages(run, query):
            if i.get("title") != intake_cap.LIST_TITLE.format(creator) or "pull_request" in i: continue
            rows = [(i, "issues", i["number"])] + [(c, "issues/comments", c["id"]) for c in intake_cap._pages(run, f"repos/{repo}/issues/{i['number']}/comments?")]
            for item, kind, key in rows:
                if trust.ok(item) and (VG.cap_entry(item.get("body")) or {}).get("creator") == creator:
                    yield str(item.get("created_at") or ""), kind, key, item["body"], creator

def file_task(entry, call=utf8run.run):
    """File one entry through tools/file.py (duplicate check and every intake rule) -> (filed|duplicate|refused|wait, issue number)."""
    cmd = [sys.executable, str(HERE.parent / "file.py"), "issue", "--wait", "--creator", entry["creator"], "--project", entry["project"],
           f"--title={entry['title']}", f"--body={entry['body']}", *[f"--label={l}" for l in [*entry["labels"], "ready-for-agent"]], *[f"--path={p}" for p in entry.get("paths") or []]]
    r = call(cmd, capture_output=True, timeout=90)
    dup = re.search(r"duplicate of #(\d+)", r.stderr or "")
    if dup: return "duplicate", int(dup[1])
    if r.returncode == 2: return "refused", 0
    url = re.search(r"/issues/(\d+)", r.stdout or "")
    if r.returncode or not url or "parked, no task filed" in (r.stderr or "") or "over the intake cap" in (r.stderr or ""): return "wait", 0
    return "filed", int(url[1])

def promote(now, run, *, state, call=utf8run.run, repos=None, blocked=lambda n: False, runs=None, log=print):
    """#6534: while the reading is under the floor, file the cap-parked entries, oldest first, and mark their list lines taken -> the issue numbers filed.
    run = the gh call of tools/file.py. A refused entry is remembered in `state` and not tried again; any other failure ends the pass."""
    need = min(VG.short(now, runs), PER_PASS)
    if need <= 0: return []
    if repos is None:
        reg = P.load(); repos = sorted({P.issue_repo(n, reg) for n in reg["project"]})
    filed, refused = [], state.setdefault("cap_refused", [])
    for repo in repos:
        for _, kind, key, text, _creator in sorted(_parked(run, repo)):
            if len(filed) >= need: return filed
            entry = VG.cap_entry(text)
            if f"{kind}/{key}" in refused or not promotable(entry, now, blocked): continue
            what, n = file_task(entry, call)
            if what == "wait": return filed
            if what == "refused":
                refused.append(f"{kind}/{key}"); log(f"week fill: parked entry {kind}/{key} refused by file.py: stays on its list"); continue
            head, tail = text.rsplit("<!-- cap-parked:", 1)
            r = run(["api", "-X", "PATCH", f"repos/{repo}/{kind}/{key}", "-f", f"body={head}TAKEN #{n} <!-- cap-taken:{tail}"], capture_output=True, text=True)
            if r.returncode: log(f"week fill: #{n}: list line not marked (the duplicate check keeps it from a second filing)")
            if what == "filed": filed.append(n); log(f"week fill: promoted a cap-parked entry as #{n}")
    return filed

def stock_tick(now, startable, allowed, state, send, *, held=False, log=print):
    """The inbox stock floor applies independently of the week forecast."""
    floor = VG.floor(allowed)
    if held or floor <= 0 or startable is None or startable >= floor:
        state.pop("stock_low_since", None)
        return False
    since = state.setdefault("stock_low_since", now)
    if now - since < STOCK_AFTER_MIN * 60 or now - state.get("stock_sent_at", -float("inf")) < FILL_EVERY_MIN * 60:
        return False
    try:
        send(
            f"INBOX STOCK (#6445): {startable} startable, floor {floor} for {allowed} allowed workers, "
            f"below floor for {STOCK_AFTER_MIN}+ minutes. Make actual issues startable now. "
            "First triage the owner's open orders, then review and resolve waits. If still below the floor, "
            "take related actionable entries from the rolling lists and file a /batch task. "
            "Keep each member's Acceptance, check duplicates, and file via tools/file.py as agent-created work with "
            "--label ready-for-agent: while the count is under the floor the daily cap does not park a proven gain "
            "(the Problem, Gain, Measured, Repeated, Target and Check date lines are still needed). "
            "The gate reads only `Repeated: <how often it happened, 3 or more> times`; "
            "findings that did not happen again stay on their list. "
            "Keep all independent holds and the normal review gates. "
            "Recount startable work after each source and report the issue numbers made ready."
        )
    except Exception as exc:
        log(f"inbox stock: delivery failed: {exc!r}")
        return False
    state["stock_sent_at"] = now
    return True
