"""#880 owner console, screens 'עכשיו' (now), 'משימות' (tasks) and 'שליטה' (control). A plain script, NO model, run by the watchdog tick.
PUSH: ONE small json (about 10 KB at most) goes to the console API (the state endpoint of #888, project `now`, the push key) through the SAME writer as
#888 (`console_state.post`). #3397: it is a CUT of the ONE factory snapshot, board.json (written every minute by the panel's builder `board.build()`, local files only; built here only when that file is missing or old, #5696): the counts (working / allowed /
can start), the six tiles (value + why + source time) and the work breakdown (working, can start, waits for you, blocked, parked; they sum to the open issues);
this file builds no model of its own for them. Pushed when something changed (at most once a minute, MIN_GAP_S) and at least every PUSH_EVERY_S (5 min); a change of
only a source time is no change. The old dashboard model is still read every BUILD_EVERY_S, but ONLY for the journal's forecast (`plan`, journal_view.py), never for this payload.
COMMANDS: the owner's taps on 'שליטה' are queued in D1 (the answer key only). The watchdog PULLS them here (GET /api/console/cmds, read key; nothing
connects into the PC; `?queued=1` = the queued rows only), runs each ONCE (the ids run are kept on disk, so a lost ack never runs it twice) and acknowledges
(POST /cmd-done, push key; ok:false = looked at, nothing done, the page shows 'לא בוצעה'). An undo the orchestrator did not get stays queued and is tried
again on the next pull; a command older than MAX_AGE_S (the PC was off) does nothing. Pulls run about once a minute and can include queued messages in the same GET.
  mode fast|normal|save  -> .runs/override.json (the same record `runner.py --lanes-mode` writes, 3 h)
  freeze / unfreeze      -> `runner.py --freeze` (started windowless, once) / freeze.unfreeze
  undo                   -> ONE line to the orchestrator: the owner confirmed twice on the page, run /undo (newest game change) now
There is no release command: an unknown command does nothing. Only titles and counts, scrubbed (#783/#876); never play data (#786)."""
import hashlib, json, re, subprocess, sys, threading, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM
import console_state as CS
import runner as R
import scrub as SC
import prio_ladder as PL

PROJECT = "now"               # the console_state row of this push (like `health`)
PUSH_EVERY_S = 300            # #3397: at least every 5 min, even when nothing changed (the console says 'old' after that)
MIN_GAP_S = 60                # #3397: and on a change at most once a minute (the watchdog ticks every minute; a flapping number never pushes faster)
BOARD_FRESH_S = 120           # #5696: board.json (written every 60 s) is the snapshot while it is younger than this
PULL_MIN_GAP_S = 55           # #6244: let the 20 s fast pass pull if it lands up to 5 s before the minute
BUILD_EVERY_S = 3600          # #5696: the old dashboard model (~30 gh calls) at most once an hour; journal_view.FORECAST_STALE_S is longer than this
MAX_BYTES = CS.MAX_BYTES      # 10240: the API refuses more with 413
MAX_TASKS, MAX_RUNNING, MAX_BLOCKED = 30, 12, 10
NEW_PARTS = ("stuck", "verifying", "merging", "unsorted")      # #6596: the states of task_state.py the console did not have before
SHOWN = (("waits_for_you", "needs_you"), ("stuck", "stuck"), ("verifying", "verifying"), ("merging", "merging"), ("can_start", "ready"), ("unsorted", "unsorted"), ("parked", "waiting"))   # work part -> the console's task state; working and blocked have their own lists
MAX_REASONS = 3
AREA_KEYS = ("open", "working", "waits", "blocked", "done_24h", "done_7d")      # #5333 the six numbers of a status-table row (the panel's columns)
AREA_WORDS = {"panel": "הלוח הזה (herdr)", "factory": "המפעל (הרצה ומיזוג)", "none": "בלי תג"}      # the panel's row names (board.js AREA_WORDS; a test keeps them equal)
MAX_AREAS = 12
MAX_PRS, MAX_TOPICS = 10, 8           # #3735 the Projects screen: the open PRs and the owner's topic rows (cut after the task lists when the push is too big)
PACE_KEYS = ("status", "left", "per_day", "need_per_day", "days", "ends", "unused", "runs_out_days")
BD_HEALTH_SHOWN = ("main_tests", "deploy", "this_pc", "game_site", "usage")      # board.HEALTH_SHOWN (a test keeps them equal): the five rows the owner sees listed
MAX_RED_ROWS = 15      # #6749 rows of the factory's own red checks; the console takes 5 fixed + this many (console_part.js)
RED_HE = {"מתקן": "הסוכנים מתקנים", "נפתחה משימה": "נפתחה משימה לתיקון"}      # the panel's words (board.js)
STEP_HE = {"running": "רץ", "draft": "טיוטה", "blocked": "חסום", "conflict": "התנגשות", "ci-red": "CI אדום", "owner": "מחכה לך", "ci": "CI רץ", "review": "בביקורת", "merging": "מתמזג", "waiting": "מחכה לך"}   # the running row's word (board pr_why), kid-free parent text in Hebrew
STATE = R.RUNS / "console_now.json"
MODES = ("fast", "normal", "save")
CMDS = ("mode", "freeze", "unfreeze", "undo", "approve")
KEEP_DONE = 200
MAX_AGE_S = 600               # a command older than this (the PC was off) does nothing: an old 'undo' could revert another merge

def log(m): CM.log("now: " + m)
def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
_LOCK = globals().get("_LOCK") or threading.RLock()      # #5068: one lock for the state file; survives the per-pass module reload (as ghcache._TICK)
MODEL_KEYS = ("model", "built")      # written by the model build (a thread, #5068): _save never overwrites a newer one with the copy it loaded earlier
def _save(st):
    st["done"] = st.get("done", [])[-KEEP_DONE:]
    st["res"] = {k: v for k, v in (st.get("res") or {}).items() if k in st["done"]}
    with _LOCK:
        cur = _load()
        if cur.get("built", 0) > st.get("built", 0): st = {**st, **{k: cur[k] for k in MODEL_KEYS if k in cur}}
        try: STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass

BUILD_RETRY_S = 300      # #5068: no model yet / the last build failed: try again after this, not on every 20 s tick
_BUILDING = globals().get("_BUILDING") or threading.Lock()      # #5690: survives a reload (a build may hold it); #5068: one build at a time: a build that hangs past BUILD_RETRY_S is not joined by a second one
def build_model(now, model_fn=None):
    """#5068: the old dashboard model (only for the journal's forecast), built by dashboard.gather = ~25-35 gh calls, 58 s median, up to 120+ s: it ran INSIDE the 20 s console views step
    (915 runs with gh calls: median 58 s, 173 of 174 abandoned steps; 3513 runs without: median 8 s). Now it runs in its own thread; the step only starts it. Never raises."""
    if not _BUILDING.acquire(blocking=False): return
    try:
        import dashboard
        m = (model_fn or dashboard.gather)()
        with _LOCK:
            st = _load(); st["model"] = {k: m.get(k) for k in ("rows", "running", "lanes", "last_deploy", "plan")}; st["built"] = now      # #2760: `plan` (the scheduler's ETAs) is read by journal_view.py's forecast
            try: STATE.write_text(json.dumps(st), encoding="utf-8")
            except OSError: pass
    except BaseException as e:                                # gather() exits on a gh error: keep the last model, try again after BUILD_RETRY_S (#3397: only the journal's forecast needs it)
        log(f"model not built: {type(e).__name__}: {e}")
    finally: _BUILDING.release()

def build_due(st, now):
    """Pure (#5068): True when the model is to be built now: BUILD_EVERY_S (an hour) after the last good build, BUILD_RETRY_S after the last try when there is none or it failed."""
    last_try = st.get("tried", 0)
    return now - last_try >= BUILD_RETRY_S and (now - st.get("built", 0) >= BUILD_EVERY_S or "model" not in st)

# ---------- pure: the factory snapshot (board.build) -> the pushed json ----------
def by_project_of(names, parts, b, cn):
    """#3734 the numbers of each project, counted BEFORE any list is cut, so they add up to the numbers of 'all': working / can start / waits for you / blocked / parked
    (work parts, `by_project`), open PRs, merged today and the inspector's open cards (`needs_you`, the tile's own source: the work part `waits_for_you` counts issues, the tile counts cards). An unknown total (a stale lane line, no GitHub read) is unknown (None) for every project, never 0."""
    run = {nm: sum(1 for r in b.get("running") or [] if isinstance(r, dict) and r.get("project") == nm and not r.get("waits")) for nm in names}      # #5278 a row that only waits uses no worker
    done, nq = b.get("done_by_project") or {}, b.get("owner_q_by_project") or {}
    prs = b.get("prs")
    out = {}
    for nm in names:
        pn = lambda k: ((parts.get(k) or {}).get("by_project") or {}).get(nm) if parts else None
        out[nm] = {"working": run[nm] if cn.get("working") is not None else None, "can_start": pn("can_start") if cn.get("can_start") is not None else None, "waits_for_you": pn("waits_for_you"),
                   "blocked": pn("blocked"), "parked": pn("parked"), **{k: pn(k) for k in NEW_PARTS}, "prs": sum(1 for x in prs if isinstance(x, dict) and x.get("project") == nm) if prs is not None else None,
                   "done_today": done.get(nm) if done else None, "needs_you": nq.get(nm) if nq else None,
                   "idle": sum(1 for r in b.get("running") or [] if isinstance(r, dict) and r.get("project") == nm and r.get("waits")) if cn.get("working") is not None else None}      # #5260 rows that only wait
    return out

def who_of(w):
    """#5061 {provider, mode, model, effort} as providers.who gives it (the panel shows the same) -> the push's short keys {p, m, d, e}; None = nothing is known, nothing is shown."""
    return {k: w[f] for k, f in (("p", "provider"), ("m", "mode"), ("d", "model"), ("e", "effort"))} if w else None

def provider_rows(view):
    """#5061 -> one row per enabled provider as providers.view() says it (the panel reads the same): name, mode (local / online), week % (None = unknown, never 0), state word."""
    return [{"name": CS.cut(str(r["name"]), 20), "mode": CS.cut(str(r.get("mode") or ""), 20), "week": r.get("week") if isinstance(r.get("week"), (int, float)) and not isinstance(r.get("week"), bool) else None,
             "state": CS.cut(str(r.get("state") or ""), 20)} for r in (view or {}).get("rows") or [] if isinstance(r, dict) and r.get("name")]

HEALTH_PLAIN = (      # #3842.3: the Hebrew page says no commit sha and no CI run name (the panel keeps them)
    (r"הבדיקה .+? נכשלה בענף הראשי", "בדיקה נכשלה בענף הראשי"),
    (r" \((?=[a-f]*\d)[0-9a-f]{7,40}\)", ""),
    (r"השוותה את (?=[a-f]*\d)[0-9a-f]{7,40}", "השוותה גרסה קודמת"),
    (r"(הפריסה|לפריסה) (?:החדשה )?(?=[a-f]*\d)[0-9a-f]{7,40}", r"\1 האחרונה"))

def plain_health(text):
    for pat, to in HEALTH_PLAIN: text = re.sub(pat, to, text)
    return text

def red_rows(check, scrub):
    """#6749 the factory's own red checks as health rows: the health number counts each, so the list names each; over the cap the last row says how many it covers."""
    reds = (check or {}).get("reds") or []
    rows = [(x["name"], RED_HE.get(x.get("state"), "אין מטפל רשום")) for x in reds]
    if len(rows) > MAX_RED_ROWS: rows[MAX_RED_ROWS - 1:] = [("ועוד %d בדיקות אדומות" % (len(rows) - MAX_RED_ROWS + 1), "לא מפורטות כאן")]
    return [{"key": "red_" + chr(ord("a") + i), "label": CS.cut(scrub(name), 40), "state": "failing", "text": text, "since_local": "", "project": ""} for i, (name, text) in enumerate(rows)]      # letters only: the API's key rule

def area_table(a, scrub):
    """#5333 the snapshot's `areas` -> the status table: per row the name and the six numbers (no task lists, sub rows or goals). None = unknown, never zeros."""
    if not isinstance(a, dict) or not a.get("rows"): return None
    return {"rows": [{"name": CS.cut(scrub(AREA_WORDS.get(r["key"]) or r["name"]), 40), **{k: r[k] for k in AREA_KEYS}} for r in a["rows"][:MAX_AREAS]], "partial": bool(a.get("partial"))}

def payload(repo, b, gov, frozen, mode, scrub=None, mission="", ask_ai=False, prov=None, rec=None):
    """-> {"project", "repo", "state"}. `b` = board.build()'s result; the lists are cut (tasks first, then blocked, then running, then the reasons) until it fits MAX_BYTES."""
    scrub = scrub or SC.scrub
    b = b or {}
    parts = ((b.get("work") or {}).get("parts")) or {}
    cn = b.get("counts") or {}
    t = lambda x, n=100: CS.cut(scrub((x.get("title") if isinstance(x, dict) else x) or ""), n)
    n_of = lambda k: (parts.get(k) or {}).get("n", 0) if parts else None     # #3397: an unknown work breakdown is None, never 0
    running = [{"n": r["n"], "t": t(r), "step": CS.cut(("שלך · " if r.get("own") else "") + scrub(STEP_HE.get(str(r.get("state") or "running"), str(r.get("state")))), 40), "min": None,
                "lane": CS.cut(str(r["lane"]), 20) if r.get("lane") else None,      # the board row already holds only a lane label (board.LANES) or None
                "pr": r["pr"]["n"] if isinstance(r.get("pr"), dict) and isinstance(r["pr"].get("n"), int) else None,
                "project": CS.cut(str(r.get("project") or ""), 60), "who": who_of(rec(r["n"]) if rec else None), "waits": bool(r.get("waits"))} for r in (b.get("running") or []) if isinstance(r, dict) and isinstance(r.get("n"), int)]
    running.sort(key=lambda x: x["waits"])      # #5278 the cuts below drop waiting rows before working ones
    blocked = [{"n": x["n"], "t": t(x), "w": CS.cut(scrub(x.get("why") or ""), 100), "project": CS.cut(str(x.get("project") or ""), 60)} for x in (parts.get("blocked") or {}).get("items", [])]
    tasks = []
    for part, k in SHOWN: tasks += [{"n": x["n"], "t": t(x, 80), "s": k, "p": x.get("p") or "-", "w": CS.cut(" · ".join(w for w in (x.get("rung"), scrub(x.get("why") or "")) if w), 70), "project": CS.cut(str(x.get("project") or ""), 60)} for x in (parts.get(part) or {}).get("items", [])]   # #3410: each row says its own reason
    names = [x["name"] for x in b.get("projects") or [] if isinstance(x, dict) and x.get("name")]      # #3734 the switcher's buttons: the registry's names (a private project's name comes from the data at run time, never from this repo)
    by_project = by_project_of(names, parts, b, cn) if names else None
    num = lambda v: "?" if v is None else v
    tiles = [{"key": x["key"], "value": x["value"] if x["value"] is None or isinstance(x["value"], int) else CS.cut(scrub(str(x["value"])), 20), "why": CS.cut(scrub(x["why"]), 200),
              "unknown": bool(x["unknown"]), "at": x.get("at")} for x in b.get("tiles") or []]
    work = {"total": (b.get("work") or {}).get("total"), "parts": {k: {"n": v["n"], "reasons": [{"w": CS.cut(scrub(r["why"]), 90), "n": r["n"]} for r in v["reasons"][:MAX_REASONS]]} for k, v in parts.items()}} if parts else None
    ld = b.get("deploy")
    hl = [{"key": r["key"], "label": CS.cut(scrub(r["label"]), 40), "state": r["state"], "text": CS.cut(plain_health(scrub(r["text"])), 160), "since_local": CS.cut(str(r["since_local"]), 12), "project": CS.cut(str(r.get("project") or ""), 60)}
          for r in b.get("health") or [] if r.get("key") in BD_HEALTH_SHOWN] or None      # #3410: the fixed checks of #3401 with why and since (the sixth, no worker, is the strip's red mark, not a row)
    if hl: hl += red_rows(b.get("health_check"), scrub)
    al = (b.get("agent_alarms") or {}).get("count")      # #3410: the folded agent alarms: only their number, never their names
    prs = [{"n": x["n"], "t": t(x, 60), "w": CS.cut(scrub(STEP_HE.get(str(x.get("why")), str(x.get("why") or ""))), 20), "project": CS.cut(str(x.get("project") or ""), 60)}
           for x in b.get("prs") or [] if isinstance(x, dict) and isinstance(x.get("n"), int)][:MAX_PRS] if isinstance(b.get("prs"), list) else None      # #3735 the open PRs of the snapshot, the panel's one-word why
    op = b.get("open_prs")
    ub = b.get("usage") if isinstance(b.get("usage"), dict) else None
    usage = {"five_h": ub.get("five_h"), "week": ub.get("week"), "five_h_reset": CS.cut(str(ub.get("five_h_reset") or ""), 20) or None, "week_reset": CS.cut(str(ub.get("week_reset") or ""), 20) or None,
             "age_min": ub.get("read_age_min")} if ub else None      # #3735 the panel's usage numbers, reset times and how old the reading is
    pc = ((b.get("credit") or {}).get("pace")) if isinstance(b.get("credit"), dict) else None
    credit = {k: (CS.cut(scrub(str(pc.get(k))), 20) if k in ("status", "ends") else pc.get(k)) for k in PACE_KEYS} if isinstance(pc, dict) and pc.get("status") else None      # #3735 the panel's credit pace (the owner's private page only)
    topics = [{"title": CS.cut(scrub(str(x.get("title") or "")), 40), "status": CS.cut(scrub(str(x.get("status") or "")), 100), "tone": CS.cut(str(x.get("tone") or "plain"), 10), "stale": bool(x.get("stale")), "needs_owner": bool(x.get("needs_owner"))}
              for x in b["topics"] if isinstance(x, dict)][:MAX_TOPICS] if isinstance(b.get("topics"), list) else None      # #3735 the owner's topic rows
    s = {"ask_ai": ask_ai is True,      # #4081 the console shows "ask the AI" only while the watchdog delivers its messages (config console_msgs); switching it on is the owner's money decision
         "lanes": CS.cut(f"עובדים {'≈' if b.get('working_estimate') else ''}{num(cn.get('working'))} מתוך {num(cn.get('allowed'))} מותרים{(' ועוד %d מחוץ למקומות לעובדים' % cn['extra']) if cn.get('extra') else ''}, {num(cn.get('can_start'))} משימות יכולות להתחיל", 300), "governor": CS.cut(scrub(gov or ""), 300), "mode": CS.cut(scrub(mode or ""), 60), "frozen": bool(frozen),
         "mission": CS.cut(scrub(mission or ""), 500),      # #2019 one status line per owner topic (mission.py)
         "counts": {"running": cn.get("working"), "allowed": cn.get("allowed"), "needs_you": n_of("waits_for_you"), "blocked": n_of("blocked"), "waiting": n_of("parked"), "ready": cn.get("can_start")},   # #3397: None = unknown (stale lane line), never 0
         "tiles": tiles, "work": work, "health": hl, "agent_alarms": al if isinstance(al, int) and not isinstance(al, bool) else None,
         "providers": provider_rows(prov) or None,      # #5061 one row per enabled provider (the panel's rows)
         "running": running[:MAX_RUNNING], "blocked": blocked[:MAX_BLOCKED], "tasks": tasks[:MAX_TASKS], "projects": names, "by_project": by_project,
         "deploy": {"at": int(ld["at"]), "ok": bool(ld.get("ok"))} if ld and ld.get("at") else None,
         "areas": area_table(b.get("areas"), scrub),
         "prs": prs, "open_prs": op if isinstance(op, int) and not isinstance(op, bool) else None, "gh_at": b.get("gh_at"), "usage": usage, "credit": credit, "topics": topics}
    while len(json.dumps(s, ensure_ascii=False).encode("utf-8")) > MAX_BYTES:
        for k in ("tasks", "blocked", "running", "prs", "topics"):
            if s[k]: s[k] = s[k][:-1]; break
        else:
            if work and any(v["reasons"] for v in work["parts"].values()):
                for v in work["parts"].values():
                    if v["reasons"]: v["reasons"].pop(); break
            elif s["areas"]: s["areas"] = None      # #5333 last resort: the whole table goes (a cut row would make its total wrong)
            else: break
    return {"project": PROJECT, "repo": repo, "state": s}

def stable(body):
    """The pushed json without the source times: a change of only a time is no change (#3397: on change, at most once a minute)."""
    s = json.loads(json.dumps(body))
    for x in (s.get("state") or {}).get("tiles") or []: x.pop("at", None)
    (s.get("state") or {}).pop("gh_at", None)      # a new GitHub read with the same content is no change (the 5-min resend carries the new time)
    return s

def board_build(now):
    """The ONE snapshot: .runs/board.json, which the watchdog's board_tick writes every minute (#5696: taken as it is while it is under BOARD_FRESH_S old). Missing or old: built here
    by the same board.build() (local files only, no gh, no model), given the old file's health and tiles, so 'OK since' and the last known values keep their time."""
    try: old = json.loads((R.RUNS / "board.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): old = None
    if not isinstance(old, dict): old = {}
    at = old.get("at")
    if isinstance(at, (int, float)) and abs(now - at) < BOARD_FRESH_S: return old
    rows = lambda k: old[k] if isinstance(old.get(k), list) else None
    return CM.board().build(R.RUNS, now, R.pid_alive, prev_health=rows("health"), prev_tiles=rows("tiles"))

# ---------- local, cheap parts ----------
def mode_text(now):
    """'FAST until 21:05' while the owner's lane mode is on, '' when none or expired."""
    try: ov = json.loads((R.RUNS / "override.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return ""
    if not isinstance(ov, dict) or not ov.get("mode") or (ov.get("until") and ov["until"] < now): return ""
    try: return R.override_text(ov)
    except Exception: return ""

def mission_text():
    try:
        import mission, goal
        return " | ".join(x for x in (mission.console_text(), goal.console_text()) if x)      # #2601: the owner goals (N of M children done) share the mission line
    except Exception: return ""

def is_frozen():
    import freeze
    return freeze.is_frozen(R.RUNS)

def governor():
    try: return json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8")).get("text", "")
    except (OSError, ValueError): return ""

class Ctl:
    """The local side of the commands (replaced by a fake in tests)."""
    @property
    def frozen(self): return is_frozen()
    def spawn_freeze(self):
        """`runner.py --freeze` takes minutes (it waits for the windows): started detached and windowless, never waited for."""
        __import__("testguard").popen("console_now.spawn_freeze")   # #2802
        with open(R.RUNS / "freeze.out", "a", encoding="utf-8") as out:
            subprocess.Popen([R.pythonw(), str(HERE / "runner.py"), "--freeze"], cwd=str(HERE.parent.parent),
                             stdout=out, stderr=subprocess.STDOUT, creationflags=R.no_window())
    def unfreeze(self):
        import freeze; freeze.unfreeze(R.RUNS)
    def hc(self, *a, **k): return R.hc(*a, **k)

def console_rule(mode, now):
    """#2873/#2875: the automatic lanes read override.json, and the owner's tap is also an owner rule (3 h, obeyed): fast = up to the ceiling,
    save = at most 60% of the lanes now, normal = the console's rules are gone."""
    import gov_rules
    st = gov_rules.load(R.RUNS)
    for r in [r for r in st["rules"] if str(r.get("reason", "")).startswith("console:")]:
        st = gov_rules.remove_rule(st, r["id"], gov_rules.OWNER, now, "console tap: " + mode)[0]
    if mode != "normal":
        try: cur = int(json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))["lanes"])
        except (OSError, ValueError, KeyError, TypeError): cur = 0
        floor, ceil = R.GOV["floor"], R.GOV["ceiling"]
        kind, n = ("boost", ceil) if mode == "fast" else ("cap", max(floor, min(ceil, int(round(0.6 * cur)))))
        st = gov_rules.add_rule(st, kind, n, 3, "console: " + mode, gov_rules.OWNER, now, None, floor, ceil, 3, "console tap: " + mode)[0]
    gov_rules.save(st, R.RUNS)

NOT_SENT = None               # run_cmd's result when it must be retried next tick (not run, not acknowledged)

def run_cmd(c, ctl, now):
    """One pulled command. -> (ok, a short result line), or NOT_SENT to retry it next tick. Never raises; a bad one changes nothing."""
    k = c.get("cmd")
    ca = c.get("created_at")
    if isinstance(ca, (int, float)) and now - ca / 1000 > MAX_AGE_S: return False, "too old, nothing done"
    if k == "freeze": ctl.spawn_freeze(); return True, "freeze started"
    if k == "unfreeze": ctl.unfreeze(); return True, "continued"
    if k == "mode":
        ov = R.override_make(c.get("arg") or "", now) if c.get("arg") in MODES else None
        if not ov: return False, "bad mode, nothing changed"
        R.RUNS.mkdir(parents=True, exist_ok=True)
        (R.RUNS / "override.json").write_text(json.dumps(ov), encoding="utf-8")
        if R.auto_on(): console_rule(c["arg"], now)
        return True, "mode " + c["arg"]
    if k == "approve":      # #4713 arg = JSON {"ref","quote","channel": "app"|"console"}: queued only by the chat's answer_card (app; #5709: the page's command route takes no approve): #4820 owner 19 Dec, the same power as the inspector chat; ONE function records it
        try: a = json.loads(c.get("arg") or "{}"); ch = a.get("channel") if a.get("channel") in ("app", "console") else "console"
        except Exception: return False, "bad approve, nothing done"
        import qwin
        rc, msg = qwin.owner_answer(ch, str(a.get("ref") or ""), str(a.get("text") or "approve"), str(a.get("quote") or ""), verified=True)
        return (rc == 0), msg[:300]
    if k == "undo":
        if c.get("confirm") is not True: return False, "undo needs the double confirm, nothing done"
        rc, _ = ctl.hc("send", "orchestrator", f"UNDO from the console (cmd {c.get('id')}): the owner confirmed twice on the page. Run /undo now for the newest game change "
                       "(revert through an issue and a PR, reopen the issue of that change); no further yes is needed. One line back when done.", timeout=30)
        return (True, "undo sent") if rc == 0 else NOT_SENT       # orchestrator unreachable: stays queued, tried again next tick (until too old)
    return False, "unknown command, nothing done"

def pull(c, st, now, http, ctl, on_messages=None):
    """GET the queued commands, run each once, acknowledge. -> True when something failed (the caller's backoff counts it).
    Only QUEUED rows count: the plain list also holds done ones (the page shows them), so `?queued=1` and the filter below."""
    base = c["url"].rstrip("/") + "/api/console/"
    path = "cmds?queued=1&msgs=1" if on_messages else "cmds?queued=1"
    code, d = http("GET", base + path, c.get("read_key") or "")
    if code != 200: log(f"commands not read (HTTP {code})"); return True
    if on_messages:
        on_messages(c, d.get("msgs"))
    failed = False
    for cmd in [x for x in (d.get("cmds") or []) if x.get("status") == "queued"][:5]:
        key = f"{cmd.get('id')}:{cmd.get('created_at')}"
        if key not in st.setdefault("done", []):
            r = run_cmd(cmd, ctl, now) if cmd.get("cmd") in CMDS else (False, "unknown command, nothing done")
            if r is NOT_SENT: log(f"cmd {cmd.get('id')} {cmd.get('cmd')}: not sent, retried next tick"); failed = True; continue
            st["done"].append(key); st.setdefault("res", {})[key] = list(r); _save(st)   # BEFORE the ack: a lost ack never runs it twice
            log(f"cmd {cmd.get('id')} {cmd.get('cmd')}: {r[1]}")
        ok, res = st.get("res", {}).get(key) or (True, "already run")
        if http("POST", base + "cmd-done", c["push_key"], {"id": cmd.get("id"), "ok": bool(ok), "result": res[:120]})[0] != 200: failed = True
    return failed

def providers_now():
    """#5061 -> (providers.view(), providers.who) for the payload; (None, None) when the router cannot be read (the rows are then left out, never invented). Never raises."""
    try:
        import providers; return providers.view(), providers.who
    except Exception as e:
        log(f"providers not read: {type(e).__name__}"); return None, None

def tick(now=None, c=None, http=None, model_fn=None, gov_fn=None, repo=None, ctl=None, board_fn=None, on_messages=None):
    """One watchdog pass. -> True when something failed. Never raises, never calls a model."""
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    http = http or CM.http
    try:
        SC.require()                                              # #876: no names list, nothing is sent
        st = _load(); ctl = ctl or Ctl(); failed = False
        last_pull = st.get("pulled")
        try:
            if last_pull is None or not 0 <= now - last_pull < PULL_MIN_GAP_S:
                st["pulled"], st["pull_failed"] = now, True
                st["pull_failed"] = pull(c, st, now, http, ctl, on_messages)
            if build_due(st, now):
                st["tried"] = now
                if model_fn is not None: build_model(now, model_fn); st = {**st, **{k: v for k, v in _load().items() if k in MODEL_KEYS}}      # a test's own model: built here, as before
                else: threading.Thread(target=build_model, args=(now,), name="console-model", daemon=True).start()      # #5068: off the 20 s step
            since = now - st.get("pushed", 0)
            # Commands and the journal model keep their own schedules.
            if since < MIN_GAP_S: return bool(st.get("pull_failed"))
            b = (board_fn or board_build)(now)                         # #3397: the one snapshot; the lists and numbers below are a cut of it
            if repo is None:
                import ghcache; repo = ghcache.REPO
            pv, rec = providers_now()
            body = payload(repo, b, (gov_fn or governor)(), ctl.frozen, mode_text(now), mission=mission_text(), ask_ai=R.CFG.get("console_msgs", False) is True, prov=pv, rec=rec)
            digest = hashlib.sha1(json.dumps(stable(body), sort_keys=True).encode()).hexdigest()
            if digest != st.get("digest") or since >= PUSH_EVERY_S:
                code, _ = http("POST", c["url"].rstrip("/") + CS.STATE_PATH, c["push_key"], body)
                if code == 200: st["digest"], st["pushed"] = digest, now
                else: log(f"state not pushed (HTTP {code}); retried next tick"); failed = True
        finally:
            _save(st)
        return bool(st.get("pull_failed") or failed)
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); return True

if __name__ == "__main__":
    print(json.dumps(payload(CS.ghcache.REPO, board_build(time.time()), governor(), is_frozen(), mode_text(time.time())), ensure_ascii=False)[:2000])
