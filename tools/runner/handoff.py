"""Rolling role handoff (#923): `python tools/runner/handoff.py save|show <role>`.
Live file: .runs/roles/<role>-state.md (never tracked). Local only (#2964): save writes nothing to GitHub (no state/roles branch,
no public copy), show never reads one. Private notes: ~/.oren/roles/<role>-private.md (never pushed). Play data never goes to GitHub (#786)."""
import hashlib, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
PLAY_RE = re.compile("|".join(["play" + "log", "diag" + r"\.key", "LOG_READ" + "_KEY", "read" + "_token", "minutes per day", "play log", "session recording"]), re.I)

def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def live_path(role, runs=None): return Path(runs or _runs()) / "roles" / f"{role}-state.md"
def private_path(role, home=None): return Path(home or Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")) / "roles" / f"{role}-private.md"
def template_path(root=None): return Path(root or HERE.parent.parent) / "docs" / "roles" / "state.template.md"

def playdata_flag(text):
    """#786: -> the first line number that looks like play data, else 0."""
    for i, l in enumerate(text.splitlines(), 1):
        if PLAY_RE.search(l): return i
    return 0

TEACH_RE = re.compile(r"(?:\b(?:use|using|with|via|by|run)[ \t]+[`'\"]*(?:\w+=\w+[ \t]+)?hc[ \t]+send\b(?![`'\"]*[ \t]+-)"      # "send with hc send"
                      r"|\bhc[ \t]+send[ \t]+(?:to[ \t]+)?(?:[<\"'$]|(?:orchestrator|inbox|inspector|executor|worker)\b|[a-z]+[-:]\d))", re.I)      # "hc send <target>"

def raw_send_line(text):
    """#6831: -> the first line number that tells the role to send with a raw `hc send`, else 0. A mere mention or a "do not use it" line is fine."""
    for i, l in enumerate(text.splitlines(), 1):
        for m in TEACH_RE.finditer(l):
            if not re.search(r"(?:\bnot|\bnever|n't|\binstead of)\b[^.;,:]{0,20}$", l[:m.start()], re.I): return i
    return 0

def _log(runs, msg):
    try:
        runs = Path(runs); runs.mkdir(parents=True, exist_ok=True)
        with open(runs / "handoff.log", "a", encoding="utf-8", newline="\n") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError: pass

def _read_within(stream, secs):
    """#2719: stream.read() in a daemon thread, None if it does not finish in `secs` (an open pipe that never closes)."""
    import threading
    box = []
    def run():
        try: box.append(stream.read() or "")
        except (OSError, ValueError): box.append("")
    th = threading.Thread(target=run, daemon=True); th.start(); th.join(secs)
    return box[0] if box else None

def piped_text(stream=None):
    """#1488: text piped to `save` on stdin ('' for a terminal, no stdin or nothing waiting). Read only when data is ready, so an open stdin that never closes cannot hang the call."""
    stream = sys.stdin if stream is None else stream
    ready = False
    try:
        if stream is None or stream.isatty(): return ""
        try:
            import select
            if not select.select([stream], [], [], 0.2)[0]: return ""
            ready = True
        except (ImportError, OSError, ValueError, TypeError): pass         # StringIO / Windows: select cannot poll it
        text = _read_within(stream, 0.5)
        if text is None: return "(piped text not fully read)" if ready else ""   # #2723: data was waiting: save refuses it, never drops it
        return text
    except (OSError, ValueError): return ""

OWNER_SECTIONS = ("OWNER LAST MESSAGE", "OPEN QUESTION TO OWNER")      # #4330: the inspector handoff always carries both

def section(text, name):
    """#4330: body of the `## <name>` section ('' when missing or empty)."""
    m = re.search(r"^##[ \t]+" + re.escape(name) + r"[ \t]*\n(.*?)(?=^##[ \t]|\Z)", text or "", re.M | re.S)
    return m.group(1).strip() if m else ""

def owner_first(text):
    """#4330: the two owner sections moved to the top, each once; the rest follows unchanged."""
    top = [f"## {n}\n{section(text, n)}\n" for n in OWNER_SECTIONS if section(text, n)]
    if not top: return text
    rest = text
    for n in OWNER_SECTIONS:
        rest = re.sub(r"^##[ \t]+" + re.escape(n) + r"[ \t]*\n.*?(?=^##[ \t]|\Z)", "", rest, flags=re.M | re.S)
    return "\n".join(top) + "\n" + rest.lstrip("\n")

def save(role, d, piped=""):
    """d: runs, gh, repo, base, max_lines, scrub (module with require/scrub). -> (rc, line). rc 2 = refused. The state stays on this PC only (#2964).
    piped = text that was piped to the command (#1488): save only checks the live file, so piped text is refused, never dropped."""
    runs = d["runs"]; p = live_path(role, runs)
    if (piped or "").strip(): return 2, f"handoff save refused: text was piped to save, which only checks the live file; write it to {p} first, then run save again (#1488)"
    try: text = p.read_text(encoding="utf-8")
    except OSError: return 2, f"handoff save refused: no live file {p.name}"
    if len(text.splitlines()) > d["max_lines"]:
        return 2, f"handoff save refused: {role} state is over {d['max_lines']} lines"
    if role == "inspector":
        for n in OWNER_SECTIONS:
            if not section(text, n): return 2, f"handoff save refused: the inspector state needs a filled '## {n}' section (the owner's exact last message / the open question or 'none', #4330)"
    try: d["scrub"].require()
    except RuntimeError: return 2, "handoff save refused: the scrub names list is missing (#876)"
    n = playdata_flag(text)
    if n: return 2, f"handoff save refused: line {n} looks like play data (#786)"
    n = raw_send_line(text)
    if n: return 2, f'handoff save refused: line {n} tells the role to use a raw `hc send`; write `python3 tools/runner/msg.py send <to> <ASK|ANSWER|TASK|RESULT|ALARM> "<text>"` there instead (#6831)'
    h = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest(); hp = p.with_name(f"{role}-saved.sha")      # #4909 (4788 B): same content as the last save = nothing to do
    try: same = hp.read_text(encoding="utf-8").strip() == h
    except OSError: same = False
    if same: return 0, f"handoff save {role}: unchanged since the last save, nothing to do (save once per turn, only when the state file changed)"
    try: hp.write_text(h, encoding="utf-8")
    except OSError: pass
    msg = "saved locally"      # #2964: the live file IS the state; nothing goes to GitHub
    _log(runs, f"save {role}: {msg}")
    return 0, f"handoff save {role}: {msg}"

ADDR_ENV = ("HERDR_TERMINAL_ID", "HERDR_TERMINAL", "HERDR_PANE_ID", "HERDR_PANE")

def _term_pid(t):
    fg = t.get("foreground") if isinstance(t.get("foreground"), dict) else {}
    return fg.get("pid") or t.get("foreground_pid") or t.get("pid")

def own_address(env, ts, chain=()):
    """#1208: the herdr address of the terminal this session runs in. First the way qwin.is_inspector finds it: the ONE live terminal
    whose foreground pid is in our own parent-process chain (`chain`, qwin.chain_pids()); then a herdr env variable; then the one row
    `hc ls` marks as self/current. '' = unknown."""
    chain = set(chain or ())
    if chain:
        mine = [t.get("address") for t in ts or [] if t.get("state", "live") == "live" and _term_pid(t) in chain and t.get("address")]
        if len(mine) == 1: return str(mine[0])
    for k in ADDR_ENV:
        if env.get(k): return str(env[k])
    mine = [t.get("address") for t in ts or [] if t.get("self") or t.get("current")]
    return str(mine[0]) if len(mine) == 1 and mine[0] else ""

def tab_check(role, ts, addr):
    """#1208, pure: ONE line `MISMATCH: ...` when the tab this session runs in is named for another control role than `role`; '' when it matches or cannot be told."""
    import recover
    t = next((x for x in ts or [] if addr and x.get("address") == addr), None)
    tr = recover.tab_role(t) if t else None
    if not tr or tr == role: return ""
    return f"MISMATCH: this session is the {role} but runs in the tab named {tr} ({addr}); tell the orchestrator, do not work as the {role} here."

def show(role, d):
    """live file, else the template; then the private notes when present."""
    parts = []
    try: parts.append(owner_first(live_path(role, d["runs"]).read_text(encoding="utf-8")))
    except OSError:
        txt = None
        if txt is None:
            try: txt = Path(d["template"]).read_text(encoding="utf-8")
            except OSError: txt = ""
        parts.append(txt)
    try: parts.append(private_path(role, d.get("home")).read_text(encoding="utf-8"))
    except OSError: pass
    return "\n".join(parts)

# ---------- #924: the watchdog refreshes a control session by itself when its context is long ----------
TAIL_BYTES, FIRST_BYTES = 256 * 1024, 64 * 1024
BACKOFF_H = (1, 2)         # #3350: retry after a handoff that was not written: 1 h, then every 2 h (never switched off)
MAX_FAILS = 3              # #3350: 3 failures in a row: ONE named alarm to the agents; the auto refresh keeps retrying (no "off after 2 failures")
WAIT_SCALE_MAX = 4         # #3350: a retry waits for the handoff file this many times longer (rc 124 / not written), 1x, 2x, 3x, 4x

def slug(cwd): return re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
def transcript_path(root, cwd, session): return Path(root) / slug(cwd) / f"{session}.jsonl"

def _tail(path, max_bytes=TAIL_BYTES):
    """Parsed json lines of the last max_bytes of a file (broken or cut lines skipped), oldest first; [] when unreadable."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2); f.seek(max(0, size - max_bytes)); raw = f.read()
            cut = size > max_bytes
    except OSError: return []
    lines = raw.decode("utf-8", "replace").splitlines()
    out = []
    for i, l in enumerate(lines):
        if cut and i == 0: continue
        try: o = json.loads(l)
        except ValueError: continue
        if isinstance(o, dict): out.append(o)
    if Path(path).name.startswith("rollout-"):      # #6177: a Codex session file
        import codex_role; out = [c for o in out if (c := codex_role.as_claude(o))]
    return out

def _n(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0

def context_tokens(path):
    """Tokens the model just read = input + cache_creation + cache_read of the newest main-chain assistant line; None when there is none.
    Numbers only: no message text is read or kept."""
    if "subagents" in Path(path).parts: return None
    for o in reversed(_tail(path)):
        if o.get("type") != "assistant" or o.get("isSidechain"): continue
        u = (o.get("message") or {}).get("usage")
        if isinstance(u, dict):
            return _n(u.get("input_tokens")) + _n(u.get("cache_creation_input_tokens")) + _n(u.get("cache_read_input_tokens"))
    return None

def _epoch(ts):
    import calendar
    try: return calendar.timegm(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError): return None

FACTORY_RE = re.compile(r"<hc[ >]|HANDOFF (NOW|ALARM)\b|Context notice\b|WATCHDOG\b|ALARM\b|<task-notification|STUCK #\d+:|SOS #\d+\b|#\d+( parked| unparked| owner question|: (merged|its cloud|PR #|worktree|no lane|window|cloud start))")      # #4199: lines the factory sends itself (<hc from=...>, <hc> exit notes)

# #4199: ONE marker for every line the factory types into a session: the msg.py header form `[from>to ...]`. runner.hc("send") adds it when missing.
MARK_RE = re.compile(r"\[(?!owner>)[^\]\s>]+>[^\]\s]+[ \]]|\[from the dot\]")      # the target may be a herdr address (t:9)
OWNER_RE = re.compile(r"\[owner>[^\]\s]+\]")      # owner words relayed by the console / Slack: they DO count as the owner

START_RE = re.compile(r"Read your handoff \(python ")      # #4309: the start prompt recover.py types at each session start
ALARM_OWNER_RE = re.compile(r"\[owner>[^\]\s]+\]\s*(RELAYED IDEA|DOT NO ANSWER|DOT ALARM DIGEST)\b")      # #4309: automatic alarms that carry the [owner>...] marker

def factory_text(to, text, frm="factory"):
    """The text with the factory marker at the start (unchanged when it already has one)."""
    t = str(text)
    if t.lstrip().startswith("/"): return t      # a slash command (/reload-plugins, /clear) must start the line, or the session does not run it
    return t if MARK_RE.match(t.lstrip()) or OWNER_RE.match(t.lstrip()) else f"[{frm}>{to}] {t}"

PASTE_RE = re.compile(r"<pasted_content[^>]*>")

def _owner_line(o):
    """A user line typed by the owner: not a tool result, not meta, not a message from another session (<hc from=). Only the first 20 chars are looked at."""
    if o.get("type") != "user" or o.get("isMeta") or o.get("isSidechain"): return False
    c = (o.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c): return False
        c = next((b.get("text") for b in c if isinstance(b, dict) and isinstance(b.get("text"), str)), "")
    if not isinstance(c, str): return False
    c = c.lstrip()
    m = PASTE_RE.match(c)      # #4199: a factory line wrapped in <pasted_content ...>: look inside the wrapper
    if m: c = c[m.end():].lstrip()
    if START_RE.match(c) or ALARM_OWNER_RE.match(c): return False
    if OWNER_RE.match(c): return True
    return not (MARK_RE.match(c) or FACTORY_RE.match(c[:60]))      # #4199: our own HANDOFF NOW / notices are not the owner

def owner_last(path, back_to=None):
    """Epoch of the newest owner message in the tail, else None (counts as quiet). The tail is the last 256 KB; with back_to (#5063) it grows until it
    holds an owner line, or a line older than back_to, or the whole file: much tool output after his message must not hide it."""
    n = TAIL_BYTES
    while True:
        lines = _tail(path, n)
        for o in reversed(lines):
            if _owner_line(o): return _epoch(o.get("timestamp"))
        oldest = next((t for t in (_epoch(o.get("timestamp")) for o in lines) if t is not None), None)
        if back_to is None or (oldest is not None and oldest < back_to): return None
        try:
            if n >= os.path.getsize(path): return None
        except OSError: return None
        n *= 4

def recent_subagent(path, now, within_s=300):
    """True when a <session>/subagents/*.jsonl changed in the last 5 min."""
    d = Path(path).with_suffix("") / "subagents"
    try: return any(now - f.stat().st_mtime < within_s for f in d.glob("*.jsonl"))
    except OSError: return False

def first_prompt(path):
    try:
        with open(path, "rb") as f: raw = f.read(FIRST_BYTES).decode("utf-8", "replace")
    except OSError: return ""
    for l in raw.splitlines():
        try: o = json.loads(l)
        except ValueError: continue
        if isinstance(o, dict) and o.get("type") == "user" and not o.get("isMeta") and not o.get("isSidechain"):
            c = (o.get("message") or {}).get("content")
            if isinstance(c, list): c = next((b.get("text") for b in c if isinstance(b, dict) and isinstance(b.get("text"), str)), "")
            if isinstance(c, str) and c.strip(): return c
    return ""

def session_title(path):
    """#1213: the --name / custom title of a session ('oren-inbox'), read from the first 64 KB; '' when none."""
    try:
        with open(path, "rb") as f: raw = f.read(FIRST_BYTES).decode("utf-8", "replace")
    except OSError: return ""
    title = ""
    for l in raw.splitlines():
        try: o = json.loads(l)
        except ValueError: continue
        if isinstance(o, dict) and o.get("type") in ("custom-title", "agent-name"):
            t = o.get("customTitle") or o.get("agentName")
            if isinstance(t, str): title = t
    return title

def find_transcript(role, sessions, root, cwd, now, known, classify, window_s=600, title_window_s=86400):
    """control_sessions.json entry first (when its file exists); else (#3431: also when the recorded session has no file) a session started by hand or not yet recorded:
    the newest .jsonl of the cwd folder changed in the last 10 min whose first prompt is the role's, never an earlier session of the role (its `history`). -> Path|None"""
    e = (sessions or {}).get(role) or {}
    if e.get("harness") == "codex": return Path(e["transcript"]) if e.get("transcript") and Path(e["transcript"]).exists() else None      # #6177: never a Claude file of an earlier session
    skip = {*(e.get("history") or []), e.get("session")} - {None}      # #3431: an earlier session of the role is never "the real one" (a just-refreshed session has no file yet)
    if e.get("session"):
        rec = transcript_path(root, e.get("cwd") or cwd, e["session"])
        if rec.exists(): return rec
    try: files = sorted((f for f in (Path(root) / slug(cwd)).glob("*.jsonl") if f.stem not in skip and now - f.stat().st_mtime < window_s), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError: return None
    hit = next((f for f in files if classify(first_prompt(f), known) == role), None)
    if hit: return hit
    # #1213: an idle hand-started session (the inbox) has not written for > 10 min and its first prompt may be the owner's own words: its name still says the role
    try: old = sorted((f for f in (Path(root) / slug(cwd)).glob("*.jsonl") if f.stem not in skip and now - f.stat().st_mtime < title_window_s), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError: return None
    import recover      # #3554: the stamped title <prefix><role>-DDMM-HHMM is the same role as the old <prefix><role>
    def named(f):
        t = recover.STAMP_RE.sub("", session_title(f).strip().lower())
        return t == role or t.endswith("-" + role)      # <prefix>-<role>
    return next((f for f in old if named(f)), None)

def screen_hash(text): return hashlib.sha1((text or "").encode("utf-8", "replace")).hexdigest()

def refresh_due(tokens, threshold, status, status_ms, idle_s, screen_still_s, owner_age_min, quiet_min, busy="",
                frozen=False, locked=False, last_refresh_age_h=None, every_h=4, retry_in_s=0, disabled=False, overdue=False, force=False, hard=False, hard_gap_h=None, never_idle=False, fail_why="", screen_waited=False, subagent="", talking=""):
    """Pure. -> '' when ALL conditions hold (refresh now), else the first reason why not.
    #1213 overdue (over the limit for 30+ min): refresh at the next turn end: a screen that keeps redrawing does not count (never busy, never idle-for-3-min sessions).
    #1383 hard (over the hard size): handoff_every_h does not hold it; only the short hard_gap_h (config) does, so it cannot loop."""
    if tokens is None or tokens < threshold: return "context not long"
    if disabled and not hard: return "auto refresh off after 2 failures" + (f" (last: {fail_why})" if fail_why else "")      # #2831: over the hard size the backoff alone holds it (a disabled refresh left a 244k session for hours)
    if retry_in_s > 0: return "backoff after a failed handoff"
    if subagent: return subagent      # #3961: a running sub-agent holds every restart, forced or hard-size too (it would die with the session); the wait is bounded by an alarm, not by a kill
    if talking: return talking      # #5063: the owner is in a conversation with the role: forced, hard-size and mid-turn restarts wait too
    if not never_idle:      # #1654 never_idle: over the limit, still working, the handoff was asked for and saved, the owner quiet: no turn end will come, so the turn-end checks do not apply
        if status not in ("done", "idle"): return f"status {status}"
        if status_ms is None or status_ms < idle_s * 1000: return "status changed lately"
        if screen_still_s < idle_s and not overdue and not screen_waited: return "screen changed lately"      # #3350 screen_waited: over the limit longer than handoff_screen_max_min = the deferral ends
    if owner_age_min is not None and owner_age_min < quiet_min and not force: return "owner active"
    if busy and not force: return busy      # #1262 force (overdue or over the hard size): the busy-by-screen/subagent guess does not hold it back; status done/idle (turn ended) still does
    if locked: return "recover running"      # #1279: frozen does not block (a frozen runner still needs its control sessions refreshed); only the recover lock does
    gap_h = hard_gap_h if (hard and hard_gap_h is not None) else every_h      # #1383: over the hard size only the short gap counts (the 4 h rule left a 241k+ session unrefreshed for hours)
    if last_refresh_age_h is not None and last_refresh_age_h < gap_h: return "refreshed lately"   # #1213: below the hard size also when overdue (no refresh loop); the blocker log shows if it ever bites
    return ""

def request_refresh(state_file, role, now):
    """#1087: a usage alarm on a control role asks for the refresh; a pending request is kept (not renewed), refresh_due/tick do the rest."""
    sf = Path(state_file)
    try: st = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    req = st.setdefault("_req", {})
    last = st.get(role) if isinstance(st.get(role), (int, float)) else 0
    if req.get(role, 0) > last: return
    req[role] = now
    sf.parent.mkdir(parents=True, exist_ok=True); sf.write_text(json.dumps(st), encoding="utf-8")

def event(runs, now, role, kind, **kw):
    """#1353: one line per refresh / deferred refresh in refreshes.jsonl (numbers and a short reason only), for the daily report line. Never raises."""
    try:
        with open(Path(runs) / "refreshes.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(now), "role": role, "kind": kind, **kw}) + "\n")
    except OSError: pass

def refresh_line(events, now):
    """#1353 pure: the daily report line: refreshes of the last 24 h per role (with the time each role was away) and the refreshes that were
    deferred (the owner wrote after the handoff, or the role was busy) = the work they delayed."""
    ev = [e for e in events if isinstance(e, dict) and now - 86400 <= e.get("ts", 0) <= now]
    if not ev: return "REFRESH: none in the last 24 h"
    ref, dfr = {}, {}
    for e in ev:
        (ref if e.get("kind") == "refreshed" else dfr).setdefault(e.get("role", "?"), []).append(e)
    parts = [f"{r} {len(v)} (away {sum(x.get('secs', 0) for x in v) // 60} min)" for r, v in sorted(ref.items())]
    out = "REFRESH: " + (", ".join(parts) if parts else "none")
    if dfr: out += " · deferred " + ", ".join(f"{r} {len(v)}" for r, v in sorted(dfr.items())) + f" (last: {list(dfr.values())[-1][-1].get('why', 'busy')})"
    return out


def over_alarm(role, text, tell, log):
    """#3374: a session stays over the limit / unreadable: ONE line in the handoff log, nobody is told (the alarm CONTEXT-OVER had no recorded action in 7 days; the
    handoff / restart acts on its own, #3350). `tell` is kept for the caller's signature and never called. -> 0."""
    log(f"handoff: CONTEXT-OVER {role} (not sent, #3374): {text}")
    return 0

HANDOFF_NOW = "HANDOFF NOW: update your state file, run `python tools/runner/handoff.py save {role}`, reply HANDOFF SAVED. Finish the owner's current request first, start no side work and no new sub-agents (a running sub-agent finishes first, then you are restarted); note any running one in your state file."     # #1383, #3961 fallback; the watchdog passes the absolute-path text (recover.handoff_now_text)

# #4810: a role that saves its handoff often (the orchestrator saves every few minutes) is restarted by the watchdog from the file it saved
# last, with no context notice and no HANDOFF NOW save turn, when that file is fresh and not older than the owner's last message.
# #4839: all four control roles start through the same start pack prompt (recover.start_prompt), so all four get the one-call restart;
# a role whose handoff is stale (the inspector and inbox save at milestones) still gets the old notice + HANDOFF NOW path.
SKIP_SAVE_ROLES, SKIP_SAVE_MIN = ("orchestrator", "inspector", "inbox", "executor"), 15
def skip_save_roles(cfg): return tuple((cfg or {}).get("handoff_skip_save_roles", SKIP_SAVE_ROLES))
def skip_save_min(cfg):
    try: return float((cfg or {}).get("handoff_skip_save_min", SKIP_SAVE_MIN))
    except (TypeError, ValueError): return float(SKIP_SAVE_MIN)

def save_skippable(saved_at, now, owner_at, max_min=SKIP_SAVE_MIN):
    """#4810 pure: True when the handoff file (mtime saved_at) is the hand-over as it is: saved in the last max_min minutes and not older than the owner's last message."""
    return saved_at is not None and 0 <= now - saved_at <= float(max_min) * 60 and (owner_at is None or saved_at >= owner_at)

OWNER_WAITS = " Then tell the owner in one line, in the language he writes in, that a restart is due and waits until he has been quiet for {n} minutes."      # #5063
NOTICE = "Context notice: {n}k tokens, hand-off at the next quiet moment (hard restart if it keeps growing). Keep your state file current."     # #2098
# #4839: an owner-task worker (tab owner-task-<issue>, owner_task.term_name): over handoff_owner_task_tokens it gets ONE notice per crossing (re-armed when its
# context falls back under, e.g. after a compaction) to update its progress file. #4964 (owner 20 Dec): then, once the file is saved AFTER the notice, the worker's turn
# has ended and the owner is quiet, the tab is restarted fresh from the file (d["restart"]); no save within OWNER_TASK_RESAVE_S = the notice is sent again.
# #5015: a failed restart is final for the tab (one alarm to the orchestrator, no more notices); a worker that said RESULT: DONE gets no notice.
# #5200: the failed record holds the reason; a record without one (a bare time) was made by the full-path argv bug and is tried again.
OWNER_TASK_TOKENS = 120000
OWNER_TASK_RE = re.compile(r"owner-task-(\d+)")
OWNER_TASK_NOTICE = ("Context notice: {n}k tokens. Update your progress file {path} now (done, in progress, next, owner decisions), so a fresh worker can go on from it. "
                     "When the file is saved and your turn ends you are restarted fresh in this tab and resume from it (#4964): save it only when none of your background agents or shells are still running.")
OWNER_TASK_RESAVE_S, OWNER_TASK_IDLE_S = 1200, 60
def owner_task_progress(issue):
    """The file of PR 4831: the one owner_task.py names in the worker's first message."""
    import owner_task; return owner_task.progress_path(issue)

def said_done(path):
    """#5015: the worker's newest main-chain text reply holds a line starting `RESULT: DONE` (finished: no progress-file notice; close_finished closes the tab, #5200)."""
    for o in reversed(_tail(path)):
        if o.get("type") != "assistant" or o.get("isSidechain"): continue
        c = (o.get("message") or {}).get("content")
        texts = [c] if isinstance(c, str) else [b.get("text") or "" for b in c or () if isinstance(b, dict) and b.get("type") == "text"]
        if not any(texts): continue
        return any(l.strip().startswith("RESULT: DONE") for t in texts for l in t.splitlines())
    return False

def owner_window(path, now, back_s):
    """#5200: what close_finished needs from a worker's transcript: {owner_s: seconds since the owner's newest message (inf: none within back_s), done: said RESULT: DONE}. None = no transcript."""
    if not path: return None
    oa = owner_last(path, now - back_s)
    return {"owner_s": now - oa if oa is not None else float("inf"), "done": said_done(path)}

def owner_task_tabs(ts):
    """#4839 pure: live herdr terminals -> {name: address} of the owner-task-<issue> workers."""
    return {t["name"]: t["address"] for t in ts or () if t.get("state") == "live" and t.get("address") and OWNER_TASK_RE.fullmatch(str(t.get("name") or ""))}

def owner_task_tick(d):
    """#4839: one pass over the owner-task workers. d: tabs {name: addr}, cfg, now, find(name)->transcript Path|None, send(addr, text), log, state_file.
    Sends nothing while the owner wrote in the last handoff_request_quiet_min minutes (he may be typing; the next pass sends it). -> the names noticed."""
    thr = int((d["cfg"] or {}).get("handoff_owner_task_tokens", OWNER_TASK_TOKENS))
    if thr <= 0: return []
    quiet = float((d["cfg"] or {}).get("handoff_request_quiet_min", 2)) * 60
    sf = Path(d["state_file"])
    try: st = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    except (OSError, ValueError): st = {}
    done = st.get("_ot_notice") if isinstance(st.get("_ot_notice"), dict) else {}
    failed = st.get("_ot_failed") if isinstance(st.get("_ot_failed"), dict) else {}
    keep, sent, kfail = {}, [], {}
    for name, addr in sorted((d.get("tabs") or {}).items()):
        if isinstance(failed.get(name), str): kfail[name] = failed[name]; continue      # #5015: its restart failed once: final for this tab (no notice, no restart) until the tab is gone
        tp = d["find"](name)
        tokens = context_tokens(tp) if tp else None
        if tokens is None or tokens < thr: continue      # under the line (or unreadable): the episode is over, re-armed
        issue = OWNER_TASK_RE.fullmatch(name).group(1)
        oa = owner_last(tp)
        if name in done:
            keep[name] = done[name]
            if not d.get("restart") or str((d["cfg"] or {}).get("handoff_owner_task_restart", True)).lower() in ("false", "0", "no"): continue
            saved = d["saved"](issue) if d.get("saved") else None
            if saved is not None and saved >= done[name]:      # #4964: the progress file was saved after the notice: restart at the end of the worker's turn, owner quiet, no sub-agent running
                try: mt = tp.stat().st_mtime
                except OSError: mt = d["now"]
                if (str(d["status"](name)) in ("idle", "done") and d["now"] - mt >= OWNER_TASK_IDLE_S and not recent_subagent(tp, d["now"])
                        and (oa is None or d["now"] - oa >= quiet)):
                    ok, why = d["restart"](name, addr, issue)
                    d["log"](f"handoff: {name} at {int(tokens / 1000)}k: " + ("restarted fresh from its progress file" if ok else f"restart failed ({why})"))
                    keep[name] = d["now"]      # restarted: the next try waits for a save after this time
                    if ok: sent.append(name); __import__("hygiene_flags").acted("handoff_owner_task_restart", runs=Path(d["state_file"]).parent if d.get("state_file") else None)
                    else:      # #5015: a failed restart is recorded once: no more notices for this tab, ONE alarm to the orchestrator (never the owner)
                        del keep[name]; kfail[name] = str(why)
                        try: d.get("alarm") and d["alarm"](f"owner-task tab {name} (#{issue}): the fresh restart at ~{int(tokens / 1000)}k failed ({why}); no more progress-file notices for it. "
                                                           f"Restart it by hand from {owner_task_progress(issue)} if the work goes on.")
                        except Exception as e: d["log"](f"handoff: alarm for {name} failed ({e!r})")
                continue
            if d["now"] - done[name] < OWNER_TASK_RESAVE_S: continue
            del keep[name]      # no save in 20 min: the notice goes out again
        if oa is not None and d["now"] - oa < quiet: continue
        if said_done(tp): continue      # #5015: a finished worker (RESULT: DONE) is not woken for a notice
        try: d["send"](addr, OWNER_TASK_NOTICE.format(n=int(tokens / 1000), path=owner_task_progress(issue)))
        except Exception as e: d["log"](f"handoff: notice to {name} failed ({e!r})"); continue
        keep[name] = d["now"]; sent.append(name); d["log"](f"handoff: {name} at {int(tokens / 1000)}k: sent the progress-file notice once")
    if keep != done or kfail != failed:
        try: cur = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
        except (OSError, ValueError): cur = {}
        cur["_ot_notice"] = keep; cur["_ot_failed"] = kfail
        try: sf.parent.mkdir(parents=True, exist_ok=True); sf.write_text(json.dumps(cur), encoding="utf-8")
        except OSError: pass
    return sent

ALARM_AFTER_MIN, ALARM_EVERY_H = 30, 1     # #1213: over the limit (or unreadable) this long = a red alarm; repeated at most hourly

def tick(d):
    """#1213: _tick (the refresh, #924) + the context numbers for the status line and dashboard + the red alarm for a session that stays
    over the limit, or whose context cannot be read, for 30 min (never silent). d may hold alarm(role, text)."""
    if d["cfg"].get("handoff_auto", True) is False: return ""
    d["_ctx"] = ctx = {}
    msg = _tick(d)
    try: _watch(d, ctx)
    except Exception as e: d["log"](f"handoff: watch failed ({e!r})")
    return msg

def role_limit(cfg, role):
    """#1758: the context limit of one role: handoff_context_tokens_role[role] (orchestrator, inspector, executor ~100k) or the common handoff_context_tokens."""
    base = int(cfg.get("handoff_context_tokens", 150000))
    try: return int((cfg.get("handoff_context_tokens_role") or {}).get(role, base))
    except (TypeError, ValueError): return base

def _watch(d, ctx):
    now, thr = d["now"], int(d["cfg"].get("handoff_context_tokens", 150000))
    after = float(d["cfg"].get("handoff_alarm_min", ALARM_AFTER_MIN)) * 60
    hard_thr = int(d["cfg"].get("handoff_hard_tokens", 250000))
    sf = Path(d["state_file"])
    try: st = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    w = st.setdefault("_watch", {})
    out = {}
    for role in d["roles"]:
        if not d["live"].get(role): w.pop(role, None); continue
        tokens = ctx.get(role)
        if isinstance(tokens, int): out[role] = tokens
        rthr = role_limit(d["cfg"], role)
        bad = "unreadable" if not isinstance(tokens, int) else ("over" if tokens >= rthr else "")
        e = w.get(role) or {}
        if not bad or e.get("kind") != bad:
            w.pop(role, None); e = {}
        if bad:
            if not e: e = w[role] = {"kind": bad, "since": now}
            hard = bad == "over" and 0 < hard_thr <= tokens      # #1383: over the hard size _tick raises its own single alarm (with the reason); no second, hourly one here
            if now - e["since"] >= after and now - e.get("alarm_at", 0) >= ALARM_EVERY_H * 3600 and d.get("alarm") and not hard and role not in (d.get("_gap") or ()):      # #3430: only the gap holds the refresh: it acts by itself when the gap ends
                mins = int((now - e["since"]) / 60)
                fbn = (d.get("_fb") or {}).get(role)
                d["alarm"](role, f"{role} context {'over ' + str(rthr // 1000) + 'k' if bad == 'over' else 'cannot be read'} for {mins} min, not refreshed" + (f" (fallback used: {fbn})" if fbn else ""))
                e["alarm_at"] = now
    st["_ctx"], st["_ctx_limit"] = out, thr
    try:
        cur = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    except (OSError, ValueError): cur = {}
    cur["_watch"], cur["_ctx"], cur["_ctx_limit"] = w, out, thr         # keep what _tick wrote (_auto, _req, role times)
    sf.parent.mkdir(parents=True, exist_ok=True); sf.write_text(json.dumps(cur), encoding="utf-8")


def typed_to(role, addr):
    """#5286: the inspector is sent to by name, so the line goes to its queue (inspector_queue.hold), never typed by window address."""
    return "inspector" if role == "inspector" else addr

def _tick(d):
    """One pass (#924). d: roles (list), live{role: addr}, cfg, now, sessions, root, cwd(role), known, classify, get(addr)->dict, read(addr)->str,
    busy(role, status, addr, screen)->str, frozen, locked, refresh(role)->(rc, line), tell(to, text), orch_alarm(role, text) (optional: alerts.py route), log(msg), state_file, mem (dict kept by the caller).
    At most ONE role is refreshed per tick. -> the line logged or ''."""
    cfg, now = d["cfg"], d["now"]
    if cfg.get("handoff_auto", True) is False: return ""
    ctx = d.setdefault("_ctx", {})
    thr, idle_s = int(cfg.get("handoff_context_tokens", 150000)), float(cfg.get("handoff_idle_s", 180))
    quiet, every = float(cfg.get("handoff_owner_quiet_min", 20)), float(cfg.get("handoff_every_h", 4))
    every_by_role = cfg.get("handoff_every_h_role") or {}      # #1513: per-role gap (the orchestrator is refreshed after its own, shorter gap when over the limit)
    req_min = int(cfg.get("handoff_request_min_tokens", 120000))      # #1482
    req_quiet = float(cfg.get("handoff_request_quiet_min", 2))      # #1087: owner quiet for a usage-alarm refresh
    sf = Path(d["state_file"])
    try: st = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    auto = st.setdefault("_auto", {})
    mem = d["mem"]
    watch = st.get("_watch") or {}
    over_after = float(cfg.get("handoff_alarm_min", ALARM_AFTER_MIN)) * 60
    overdue_idle = float(cfg.get("handoff_overdue_idle_s", 20))
    hard_thr = int(cfg.get("handoff_hard_tokens", 250000))      # #1262
    force_on = cfg.get("handoff_overdue_force", True) is not False   # #1262 switch: false = the old behaviour
    hard_gap_h = float(cfg.get("handoff_hard_min_gap_min", 10)) / 60  # #1383: over the hard size a refresh may follow the last one after this short gap (no loop)
    hard_alarm_s = float(cfg.get("handoff_hard_alarm_min", 45)) * 60  # #1383: still not refreshed after this long over the hard size: one alarm with the reason
    hard_st = st.get("_hard") if isinstance(st.get("_hard"), dict) else {}
    nev_st = st.get("_never") if isinstance(st.get("_never"), dict) else {}      # #1654: role -> {sent_at}: the HANDOFF NOW of a never-idle session
    never_wait = float(cfg.get("handoff_never_idle_wait_s", 120))               # #1654: the session gets this long to write its handoff before it is refreshed
    never_on = cfg.get("handoff_never_idle", True) is not False
    never_after = float(cfg.get("handoff_never_idle_after_min", 5)) * 60      # #1654: over the limit this long and still never idle (a turn end would have refreshed it already)
    never_roles = tuple(cfg.get("handoff_never_idle_roles", ("orchestrator",)))     # #1654: only the roles that really never idle (the owner-facing inspector/inbox keep "never mid-turn")
    notice_st = st.get("_notice") if isinstance(st.get("_notice"), dict) else {}      # #2098: role -> time of the context notice of this episode
    skip_roles, skip_min = skip_save_roles(cfg), skip_save_min(cfg)      # #4810
    hold_min = float(cfg.get("handoff_owner_hold_min", 10))      # #5063: no restart of a role the owner wrote to in this many minutes ...
    hold_cap = int(cfg.get("handoff_owner_hold_tokens", 250000))      # ... as long as its context is below this
    hold_st = st.get("_hold") if isinstance(st.get("_hold"), dict) else {}      # #5063: role -> time of the HANDOFF NOW of a restart that waits for the owner
    hard_dirty = False
    cands = []
    pend = set(d["pending"]()) if d.get("pending") else set()      # #4204: roles whose refresh asked for the handoff and still waits for it: resumed first, the due rules do not apply again
    for role in d["roles"]:
        addr = d["live"].get(role)
        if not addr: mem.pop(role, None); continue
        tp = find_transcript(role, d["sessions"], d["root"], d["cwd"](role), now, d["known"], d["classify"])
        if tp and not tp.exists(): tp = None      # #3350: the recorded session has no file: the same as no transcript
        moved = bool(d.get("moved")) and d["moved"](role)      # #6177: the owner's row (or the plan) says another tool now: the normal hand-off restarts it there
        fb = ""      # #3350: the fallback used when the context cannot be read ("" = the real reading)
        lastr0 = st.get(role) if isinstance(st.get(role), (int, float)) else None
        if not tp:
            if not mem.setdefault("_nolog", {}).get(role): mem["_nolog"][role] = 1; d["log"](f"handoff: no transcript found for {role}, using the time fallback")
            first = mem.setdefault("_blind", {}).setdefault(role, now)
            age_h = (now - (lastr0 if lastr0 is not None else first)) / 3600
            if age_h < float(cfg.get("handoff_blind_h", 6)) and not moved: ctx[role] = None; continue      # #3350: no transcript at all: after handoff_blind_h since the last refresh the session counts as over the limit
            tokens, fb = role_limit(cfg, role), "time since the last refresh"
        else: mem.get("_blind", {}).pop(role, None)
        if tp and d.get("adopt") and tp.stem != ((d["sessions"] or {}).get(role) or {}).get("session"):      # #1812: a hand-started/resumed session is recorded too (recover.record_session), so its tokens are attributed, not 'unknown'
            try: d["adopt"](role, tp.stem, d["cwd"](role))
            except Exception as e: d["log"](f"handoff: could not record the session of {role}: {e!r}")
        if tp:
            tokens = context_tokens(tp)
            if tokens is None:      # #3350: unreadable: the transcript file size (bytes per token from config) is the estimate
                try: size = tp.stat().st_size
                except OSError: size = 0
                est = int(size / float(cfg.get("handoff_bytes_per_token", 4)))
                if est >= role_limit(cfg, role): tokens, fb = est, "transcript size"
        ctx[role] = tokens
        if fb:
            d.setdefault("_fb", {})[role] = fb
            if mem.setdefault("_fblog", {}).get(role) != fb: mem["_fblog"][role] = fb; d["log"](f"handoff: context of {role} unreadable, fallback used: {fb} (~{int((tokens or 0) / 1000)}k)")
        else: mem.get("_fblog", {}).pop(role, None)
        lastr = st.get(role) if isinstance(st.get(role), (int, float)) else None
        pending = (st.get("_req") or {}).get(role, 0) > (lastr or 0)      # #1087: usage alarm asked for it (older than the last refresh = stale)
        if pending and not (tokens is not None and tokens >= req_min): pending = False      # #1482: a usage alarm never refreshes a session smaller than this (a fresh session costs more than it saves); the request stays and counts once the context has grown
        pending = pending or moved
        if role in hard_st and not (bool(tokens) and tokens >= hard_thr > 0): hard_st.pop(role); hard_dirty = True      # #1383: back under the hard size: the episode is over
        rthr = role_limit(cfg, role)      # #1758
        if not pending and (tokens is None or tokens < rthr):
            mem.pop(role, None)
            if nev_st.pop(role, None) is not None: hard_dirty = True
            if notice_st.pop(role, None) is not None: hard_dirty = True
            if hold_st.pop(role, None) is not None: hard_dirty = True
            continue
        g = d["get"](addr) or {}
        # #1279: hc get = {"status": {"state": ..}, "status_ms": <epoch ms of the last change>} (top level): turn it into an age in ms
        stt = g.get("status") if isinstance(g.get("status"), dict) else {"state": g.get("status")}
        sms = g.get("status_ms", stt.get("status_ms"))
        stt = {"state": stt.get("state"), "status_ms": None if not isinstance(sms, (int, float)) else max(0, now * 1000 - sms)}
        screen = d["read"](addr) or ""
        h = screen_hash(screen); m = mem.get(role)
        if not m or m["h"] != h: m = mem[role] = {"h": h, "since": now}
        a = auto.get(role) or {}
        last = st.get(role) if isinstance(st.get(role), (int, float)) else None
        disabled = False      # #3350: the auto refresh is never switched off by failures (backoff only); a legacy "disabled" flag in the state file is ignored
        oa = owner_last(tp, now - hold_min * 60) if tp else None
        try: saved_at = live_path(role, sf.parent).stat().st_mtime if role in skip_roles else None
        except OSError: saved_at = None
        skip = role in skip_roles and save_skippable(saved_at, now, oa, skip_min)      # #4810: its fresh handoff file is the hand-over of an IDLE role: no notice, no HANDOFF NOW, no save turn
        sub = "a sub-agent is running (its transcript changed in the last 5 min), restart waits" if tp and recent_subagent(tp, now) else ""      # #3961
        busy = d["busy"](role, stt.get("state") or "", addr, screen) or ("a subagent transcript changed in the last 5 min" if tp and recent_subagent(tp, now) else "")
        w = watch.get(role) or {}
        overdue = w.get("kind") == "over" and now - w.get("since", now) >= over_after
        hard = bool(tokens) and tokens >= hard_thr > 0       # #1262: a hard upper size forces the refresh (handoff saved first by refresh())
        force = force_on and (overdue or hard)
        overdue = overdue or hard
        ep = None
        if hard:
            ep = hard_st.get(role)
            if not ep: ep = hard_st[role] = {"since": now}; hard_dirty = True      # #1383: the hard-size episode starts here
        talking = f"the owner wrote in the last {hold_min:g} min, the restart waits" if oa is not None and (now - oa) / 60 < hold_min and rthr <= (tokens or 0) < hold_cap else ""      # #5063: the SIZE rule (a usage-alarm request under the limit keeps #1087)
        due = pending or hard or (overdue and stt.get("state") in ("done", "idle")) or (never_on and role in never_roles and w.get("kind") == "over" and now - w.get("since", now) >= never_after and stt.get("state") == "working")
        if talking and due and role not in hold_st and d.get("send") and stt.get("state") in ("working", "done", "idle"):      # #5063: it saves now, the owner is told, the restart waits
            ask = d["handoff_now"](role) if d.get("handoff_now") else HANDOFF_NOW.format(role=role)
            try: d["send"](typed_to(role, addr), ask + OWNER_WAITS.format(n=f"{hold_min:g}"))
            except Exception as e: d["log"](f"handoff: HANDOFF NOW to {role} failed ({e!r})")
            else:
                hold_st[role] = now; hard_dirty = True
                if ep is not None: ep["sent_at"] = now
                if role in never_roles: nev_st[role] = {"sent_at": now}
                d["log"](f"handoff: {role} at {int((tokens or 0) / 1000)}k, restart due but the owner is talking: sent HANDOFF NOW once")
        nsent = None      # #2098: the HANDOFF NOW time a mid-turn refresh waits for
        never_idle = False      # #1654: a session that is never idle (status working all the time) and over the limit a few minutes: HANDOFF NOW once, refresh a short wait later
        if never_on and role in never_roles and w.get("kind") == "over" and now - w.get("since", now) >= never_after and not hard and not talking and stt.get("state") == "working" and (oa is None or (now - oa) / 60 >= req_quiet):
            nv = nev_st.get(role)
            if skip and not nv: pass      # #4810: fresh handoff: no HANDOFF NOW; a busy role is never restarted mid-turn on it, the restart waits for idle (or the hard size, below)
            elif not nv and d.get("send"):
                try: d["send"](typed_to(role, addr), d["handoff_now"](role) if d.get("handoff_now") else HANDOFF_NOW.format(role=role)); nev_st[role] = {"sent_at": now}; hard_dirty = True
                except Exception as e: d["log"](f"handoff: HANDOFF NOW to {role} failed ({e!r})")
                else: d["log"](f"handoff: {role} at {int((tokens or 0) / 1000)}k, over the limit and never idle: sent HANDOFF NOW once")
            elif nv: never_idle = now - nv.get("sent_at", now) >= never_wait; nsent = nv.get("sent_at")
        if hard and never_on and ep.get("sent_at") and stt.get("state") == "working":      # #2098: over the hard cap and still busy: HANDOFF NOW went out, a short wait later it is restarted mid-turn (from handoff_owner_hold_tokens up: owner active or not)
            never_idle = now - ep["sent_at"] >= never_wait; nsent = ep["sent_at"]
        if role in hold_st and role not in never_roles and (tokens or 0) < hold_cap: never_idle = False      # #5063: an owner-facing role that waited for the owner is restarted only at the end of its turn
        screen_waited = w.get("kind") == "over" and now - w.get("since", now) >= float(cfg.get("handoff_screen_max_min", 10)) * 60      # #3350: the screen-changed deferral ends after this long over the limit
        why = refresh_due(tokens if not pending else max(tokens or 0, rthr), rthr, stt.get("state") or "", stt.get("status_ms"), overdue_idle if overdue else idle_s, now - m["since"], None if oa is None else (now - oa) / 60, req_quiet if (pending or overdue) else quiet,
                          busy, d["frozen"], d["locked"], None if last is None else (now - last) / 3600, float(every_by_role.get(role, every)), max(0, a.get("retry_at", 0) - now), disabled, overdue, force, hard, hard_gap_h, never_idle, a.get("last_fail", ""), screen_waited, sub, talking)
        sw = mem.setdefault("_sub", {})      # #3961: how long this role's restart has been held by a sub-agent; one alarm past the bound, the hold itself never ends by a kill
        if sub and why == sub:
            since = sw.setdefault(role, now)
            if now - since >= float(cfg.get("handoff_subagent_max_min", 60)) * 60 and not mem.setdefault("_subalarm", {}).get(role):
                mem["_subalarm"][role] = now
                (d.get("alarm") or (lambda r, t: None))(role, f"{role} restart waits for a running sub-agent for {int((now - since) / 60)} min (bound {int(cfg.get('handoff_subagent_max_min', 60))} min); is the sub-agent hung? finish or stop it, then the restart happens by itself")
        else: sw.pop(role, None); mem.get("_subalarm", {}).pop(role, None)
        if why == "refreshed lately" and not hard: d.setdefault("_gap", set()).add(role)      # #3430: every other condition holds, only the role's refresh gap is left: _watch writes no CONTEXT-OVER line for it
        key = why or "due"                                  # #1213: the log names, per role, which condition holds the refresh back (once per change)
        if mem.setdefault("_why", {}).get(role) != key:
            mem["_why"][role] = key
            if why: d["log"](f"handoff: {role} at {int((tokens or 0) / 1000)}k not refreshed: {why}" + (" (hard size)" if hard else " (overdue)" if overdue else ""))
        if why and not hard and tokens is not None and tokens >= rthr and d.get("send") and stt.get("state") in ("working", "done", "idle") and role not in notice_st and role not in hold_st and not skip:      # #4810: no notice turn while the handoff is fresh (idle = restarted at once; busy = waits)
            try: d["send"](typed_to(role, addr), NOTICE.format(n=int(tokens / 1000))); notice_st[role] = now; hard_dirty = True      # #2098: ONE notice line per episode between the limit and the hard cap
            except Exception as e: d["log"](f"handoff: notice to {role} failed ({e!r})")
            else: d["log"](f"handoff: {role} at {int(tokens / 1000)}k: sent the context notice once")
        if hard and why:
            # #1383: a hard-size role that stays busy gets ONE HANDOFF NOW (it saves while the turn runs, nothing is killed before the save) and is refreshed at the next turn end
            # only a running turn ('working'): 'blocked' = an open menu/permission dialog and an unknown state could take the text + Enter as an answer (review of #1383)
            if stt.get("state") == "working" and not talking and not ep.get("sent_at") and d.get("send"):      # #4810: over the hard size and busy: the old ask, fresh handoff or not
                try: d["send"](typed_to(role, addr), d["handoff_now"](role) if d.get("handoff_now") else HANDOFF_NOW.format(role=role)); ep["sent_at"] = now; hard_dirty = True
                except Exception as e: d["log"](f"handoff: HANDOFF NOW to {role} failed ({e!r})")
                else: d["log"](f"handoff: {role} at {int((tokens or 0) / 1000)}k over the hard size and busy: sent HANDOFF NOW once")
            # one alarm if it still cannot be refreshed after the time from config: names the role and the reason
            if now - ep["since"] >= hard_alarm_s and not ep.get("alarm_at") and d.get("alarm"):
                d["alarm"](role, f"{role} context {int((tokens or 0) / 1000)}k, over the hard size ({hard_thr // 1000}k) for {int((now - ep['since']) / 60)} min, still not refreshed: {why}")
                ep["alarm_at"] = now; hard_dirty = True
        if not talking and (not why or role in pend): cands.append((role, tokens, force, nsent if never_idle else None, tp, hard, skip))
    def save_episodes():      # the file is read again first: what refresh() wrote stays
        try: cur = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
        except (OSError, ValueError): cur = {}
        cur["_hard"] = hard_st; cur["_never"] = nev_st; cur["_notice"] = notice_st; cur["_hold"] = hold_st
        try: sf.write_text(json.dumps(cur), encoding="utf-8")
        except OSError: pass
    if hard_dirty and not cands: save_episodes()
    if not cands: return ""
    cands.sort(key=lambda c: c[0] not in pend)      # #4204: stable: a pending refresh before any new one
    role, tokens, force, sent_at, tp, was_hard, skip = cands[0]
    t_start = time.time()
    try: import alerts as _A; _A.mark_refreshing(role, sf.parent, t_start)      # #3695: alarms to the role wait for the fresh session
    except Exception: pass
    # #1262: the real refresh skips its own busy-by-screen check when forced; #1654: a never-idle role is refreshed mid-turn, after its handoff file is newer than sent_at
    rc, line = d["refresh"](role, force=force, owner_last=lambda: owner_last(tp, now - hold_min * 60) if tp else None, wait_scale=min(WAIT_SCALE_MAX, 1 + (auto.get(role) or {}).get("fails", 0)), **({"mid_turn": True, "sent_at": sent_at, "hard": was_hard} if sent_at is not None else {}), **({"skip_save": True} if skip and sent_at is None and role not in pend else {}))      # #3350: a retry waits longer for the handoff   # #1353: owner_last = checked again before the kill
    try: _A.clear_refreshing(role, sf.parent)
    except Exception: pass
    if rc == 5:      # #4204: asked, the role has not saved yet: nothing counted; the next tick resumes (ONE log line per wait)
        if hard_dirty: save_episodes()      # #5063: else another role's held restart sends its HANDOFF NOW again on every tick
        if mem.setdefault("_wait", {}).get(role) is None: mem["_wait"][role] = now; d["log"](f"handoff: {role} asked for its handoff, waiting without holding the loop")
        return ""
    mem.get("_wait", {}).pop(role, None)
    a = auto.setdefault(role, {})
    if rc == 3:           # the handoff was not written in time: nothing was killed
        a["fails"] = a.get("fails", 0) + 1
        a["last_fail"] = str(line or "no output")[:120]      # #2831: why the last failure happened, shown in the log and the alarm
        a["retry_at"] = now + BACKOFF_H[min(a["fails"] - 1, len(BACKOFF_H) - 1)] * 3600
        if a["fails"] >= MAX_FAILS and not a.get("alarmed"):
            a["alarmed"] = now      # #3350: ONE named alarm (agents only, never the owner); the auto refresh keeps retrying with the backoff
            (d.get("orch_alarm") or (lambda r, t: d["tell"]("orchestrator", t)))(role, f"HANDOFF ALARM: auto refresh of {role} failed {a['fails']} times in a row (last: {a['last_fail']}); it keeps retrying (backoff up to {BACKOFF_H[-1]} h); by hand: `python tools/runner/recover.py refresh {role}`")
        msg = f"handoff: auto refresh of {role} failed ({line}); retry in {BACKOFF_H[min(a['fails'] - 1, len(BACKOFF_H) - 1)]} h"
    elif rc == 4:         # busy at the last moment: just try again next tick
        msg = f"handoff: {role} busy at refresh time, retry next tick"
        event(sf.parent, now, role, "deferred", why=(line or "busy")[:80])
        a["defers"] = a.get("defers", 0) + 1      # #4199: 3 deferrals in a row: back off like a failed save and raise ONE alarm naming the reason
        if a["defers"] >= MAX_FAILS:
            a["retry_at"] = now + BACKOFF_H[0] * 3600
            if not a.get("defer_alarmed"):
                a["defer_alarmed"] = now
                (d.get("orch_alarm") or (lambda r, t: d["tell"]("orchestrator", t)))(role, f"HANDOFF ALARM: auto refresh of {role} deferred {a['defers']} times in a row (last: {(line or 'busy')[:100]}); no HANDOFF NOW for {BACKOFF_H[0]} h; by hand: `python tools/runner/recover.py refresh {role}`")
    else:
        a.pop("fails", None); a.pop("last_fail", None); a.pop("retry_at", None); a.pop("disabled", None); a.pop("disabled_at", None); a.pop("alarmed", None); a.pop("defers", None); a.pop("defer_alarmed", None)
        event(sf.parent, now, role, "refreshed", secs=round(time.time() - t_start), usage=bool((st.get("_req") or {}).get(role)))
        for rule, hit in (("handoff_auto", True), ("handoff_overdue_force", force), ("handoff_never_idle", sent_at is not None)):      # #5907
            if hit: __import__("hygiene_flags").acted(rule, runs=sf.parent)
        mem.pop(role, None); hard_st.pop(role, None); nev_st.pop(role, None); notice_st.pop(role, None); hold_st.pop(role, None)
        msg = f"handoff: refreshed {role} at {int((tokens or 0) / 1000)}k tokens" + (" (usage alarm)" if (st.get("_req") or {}).get(role) else "")   # refresh() already told the inspector (the orchestrator for the inspector)
    try:
        cur = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    except (OSError, ValueError): cur = {}
    if rc not in (3, 4): (cur.get("_req") or {}).pop(role, None)
    cur["_auto"] = auto                                   # refresh() wrote the role's time itself; keep it
    cur["_hard"] = hard_st; cur["_never"] = nev_st; cur["_notice"] = notice_st; cur["_hold"] = hold_st
    try: sf.write_text(json.dumps(cur), encoding="utf-8")
    except OSError: pass
    d["log"](msg)
    return msg

def _deps():
    import runner as R, scrub
    import ghauth
    return dict(runs=R.RUNS, gh=lambda *a: R.run(["gh", *a]), gh_owner=lambda *a: R.run(["gh", *a], env={ghauth.OWNER: "1"}), repo=R.REPO, base=R.BRANCH, scrub=scrub,
                max_lines=int(R.CFG.get("handoff_max_lines", 80)), template=template_path(R.CFG.get("main_checkout", R.ROOT)))

def main(argv):
    if len(argv) != 2 or argv[0] not in ("save", "show"): print("usage: handoff.py save|show <role>"); return 2
    d = _deps()
    if argv[0] == "show":
        try:
            import runner as R
            import qwin
            rows = qwin.live_terminals() or []      # hc ls + hc get per terminal: the foreground pid is in the hc get part
            line = tab_check(argv[1], rows, own_address(os.environ, rows, qwin.chain_pids()))
        except Exception: line = ""      # the check never blocks the handoff text
        if line: print(line)
        print(show(argv[1], d)); return 0
    rc, line = save(argv[1], d, piped_text()); print(line); return rc

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
