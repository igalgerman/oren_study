"""Rolling role handoff (#923): `python tools/runner/handoff.py save|show <role>`.
Live file: .runs/roles/<role>-state.md (never tracked). Public copy: docs/roles/<role>-state.md on branch state/roles (REST contents API,
never main, no PR, no CI). Private notes: ~/.oren/roles/<role>-private.md (never pushed). Play data never goes to GitHub (#786)."""
import base64, hashlib, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
STATE_BRANCH = "state/roles"
PLAY_RE = re.compile("|".join(["play" + "log", "diag" + r"\.key", "LOG_READ" + "_KEY", "read" + "_token", "minutes per day", "play log", "session recording"]), re.I)

def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def live_path(role, runs=None): return Path(runs or _runs()) / "roles" / f"{role}-state.md"
def private_path(role, home=None): return Path(home or Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")) / "roles" / f"{role}-private.md"
def template_path(root=None): return Path(root or HERE.parent.parent) / "docs" / "roles" / "state.template.md"
def public_name(role): return f"docs/roles/{role}-state.md"

def playdata_flag(text):
    """#786: -> the first line number that looks like play data, else 0."""
    for i, l in enumerate(text.splitlines(), 1):
        if PLAY_RE.search(l): return i
    return 0

def _log(runs, msg):
    try:
        runs = Path(runs); runs.mkdir(parents=True, exist_ok=True)
        with open(runs / "handoff.log", "a", encoding="utf-8", newline="\n") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError: pass

TOKEN_RE = re.compile(r"(gh[pousr]_\w+|github_pat_\w+|(?i:bearer|token)\s+\S+)")
RETRY_WAITS = (1, 3)       # #1609: a failed gh call is tried 3 times (waits between), then once as the owner login

def _call(gh, args, runs, sleep=None, gh_owner=None):
    """#1609: one gh call that is retried (transient failure, budget-guard slowdown) and, when it still fails, tried once as the owner login
    (an App token problem). Every failed call logs the call, its exit code and gh's error text (no token) to handoff.log. A 404 is an answer
    (the branch or file is not there yet): returned at once, not logged. -> (rc, out)"""
    shown = " ".join(str(a)[:60] for a in args if not str(a).startswith("content="))[:160]
    def fail(who, rc, out): _log(runs, f"gh {shown} [{who}] exit {rc}: " + TOKEN_RE.sub("<token>", (out or "").strip().replace("\n", " "))[:200])
    for i in range(len(RETRY_WAITS) + 1):
        rc, out = gh(*args)
        if rc == 0 or "404" in (out or "") or "Not Found" in (out or ""): return rc, out
        fail("app" if gh_owner else "gh", rc, out)
        if i < len(RETRY_WAITS): (sleep or time.sleep)(RETRY_WAITS[i])
    if gh_owner:
        rc, out = gh_owner(*args)
        if rc: fail("owner login", rc, out)
        else: _log(runs, f"gh {shown}: worked with the owner login after the App calls failed")
    return rc, out

def push(role, text, gh, repo, base, runs, now=None, sleep=None, gh_owner=None):
    """Write the public copy to state/roles with the contents API. gh(*args) -> (rc, out). -> (ok, msg)"""
    api = f"repos/{repo}"; path = public_name(role)
    g = lambda *a: _call(gh, a, runs, sleep, gh_owner)
    rc, out = g("api", f"{api}/git/ref/heads/{STATE_BRANCH}")
    if rc:
        if "404" not in out and "Not Found" not in out: return False, f"cannot read {STATE_BRANCH}"   # #1609: a failed read is not a missing branch
        rc, out = g("api", f"{api}/git/ref/heads/{base}")
        if rc: return False, f"no {base} sha"
        sha = json.loads(out)["object"]["sha"]
        rc, out = g("api", "-X", "POST", f"{api}/git/refs", "-f", f"ref=refs/heads/{STATE_BRANCH}", "-f", f"sha={sha}")
        if rc: return False, f"cannot create {STATE_BRANCH}"
    rc, out = g("api", f"{api}/contents/{path}?ref={STATE_BRANCH}")
    args = []
    if rc == 0:
        try: args = ["-f", f"sha={json.loads(out)['sha']}"]
        except (ValueError, KeyError): pass
    rc, out = g("api", "-X", "PUT", f"{api}/contents/{path}", "-f", f"message=Handoff {role} state (#923)",
                "-f", "content=" + base64.b64encode(text.encode("utf-8")).decode(), "-f", f"branch={STATE_BRANCH}", *args)
    return (rc == 0), ("pushed" if rc == 0 else "push failed")

def _read_within(stream, secs):
    """#2719: stream.read() in a daemon thread, '' if it does not finish in `secs` (an open pipe that never closes)."""
    import threading
    box = []
    def run():
        try: box.append(stream.read() or "")
        except (OSError, ValueError): box.append("")
    th = threading.Thread(target=run, daemon=True); th.start(); th.join(secs)
    return box[0] if box else ""

def piped_text(stream=None):
    """#1488: text piped to `save` on stdin ('' for a terminal, no stdin or nothing waiting). Read only when data is ready, so an open stdin that never closes cannot hang the call."""
    stream = sys.stdin if stream is None else stream
    try:
        if stream is None or stream.isatty(): return ""
        try:
            import select
            if not select.select([stream], [], [], 0.2)[0]: return ""
        except (ImportError, OSError, ValueError, TypeError): pass         # StringIO / Windows: select cannot poll it
        return _read_within(stream, 0.5)
    except (OSError, ValueError): return ""

def save(role, d, piped=""):
    """d: runs, gh, repo, base, max_lines, scrub (module with require/scrub). -> (rc, line). rc 2 = refused. A failed push keeps the live file.
    piped = text that was piped to the command (#1488): save pushes only the live file, so piped text is refused, never dropped."""
    runs = d["runs"]; p = live_path(role, runs)
    if (piped or "").strip(): return 2, f"handoff save refused: text was piped to save, which only pushes the live file; write it to {p} first, then run save again (#1488)"
    try: text = p.read_text(encoding="utf-8")
    except OSError: return 2, f"handoff save refused: no live file {p.name}"
    if len(text.splitlines()) > d["max_lines"]:
        return 2, f"handoff save refused: {role} state is over {d['max_lines']} lines"
    try: d["scrub"].require()
    except RuntimeError: return 2, "handoff save refused: the scrub names list is missing (#876)"
    n = playdata_flag(text)
    if n: return 2, f"handoff save refused: line {n} looks like play data (#786)"
    clean = d["scrub"].scrub(text)
    ok, msg = push(role, clean, d["gh"], d["repo"], d["base"], runs, sleep=d.get("sleep"), gh_owner=d.get("gh_owner"))
    _log(runs, f"save {role}: {msg}")
    return (0 if ok else 1), f"handoff save {role}: {msg}" + ("" if ok else " (live file kept, the next save retries)")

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
    """live file, else the branch copy, else the template; then the private notes when present."""
    parts = []
    try: parts.append(live_path(role, d["runs"]).read_text(encoding="utf-8"))
    except OSError:
        txt = None
        rc, out = d["gh"]("api", f"repos/{d['repo']}/contents/{public_name(role)}?ref={STATE_BRANCH}")
        if rc == 0:
            try: txt = base64.b64decode(json.loads(out)["content"]).decode("utf-8")
            except (ValueError, KeyError): txt = None
        if txt is None:
            try: txt = Path(d["template"]).read_text(encoding="utf-8")
            except OSError: txt = ""
        parts.append(txt)
    try: parts.append(private_path(role, d.get("home")).read_text(encoding="utf-8"))
    except OSError: pass
    return "\n".join(parts)

# ---------- #924: the watchdog refreshes a control session by itself when its context is long ----------
TAIL_BYTES, FIRST_BYTES = 256 * 1024, 64 * 1024
BACKOFF_H = (1, 2, 4)      # retry after a handoff that was not written: 1 h, then 2 h, then 4 h
MAX_FAILS = 2              # 2 failures in a row: one alarm, no more auto refresh until a manual refresh works

def slug(cwd): return re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
def transcript_path(root, cwd, session): return Path(root) / slug(cwd) / f"{session}.jsonl"

def _tail(path):
    """Parsed json lines of the last TAIL_BYTES of a file (broken or cut lines skipped), oldest first; [] when unreadable."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2); f.seek(max(0, size - TAIL_BYTES)); raw = f.read()
            cut = size > TAIL_BYTES
    except OSError: return []
    lines = raw.decode("utf-8", "replace").splitlines()
    out = []
    for i, l in enumerate(lines):
        if cut and i == 0: continue
        try: o = json.loads(l)
        except ValueError: continue
        if isinstance(o, dict): out.append(o)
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

def _owner_line(o):
    """A user line typed by the owner: not a tool result, not meta, not a message from another session (<hc from=). Only the first 20 chars are looked at."""
    if o.get("type") != "user" or o.get("isMeta") or o.get("isSidechain"): return False
    c = (o.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c): return False
        c = next((b.get("text") for b in c if isinstance(b, dict) and isinstance(b.get("text"), str)), "")
    return isinstance(c, str) and not c.lstrip()[:20].startswith("<hc from=")

def owner_last(path):
    """Epoch of the newest owner message in the tail, else None (None = no owner message in the last 256 KB, counts as quiet)."""
    for o in reversed(_tail(path)):
        if _owner_line(o): return _epoch(o.get("timestamp"))
    return None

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
    """control_sessions.json entry first; a hand-started session: the newest .jsonl of the cwd folder changed in the last 10 min whose first prompt is the role's. -> Path|None"""
    e = (sessions or {}).get(role) or {}
    if e.get("session"): return transcript_path(root, e.get("cwd") or cwd, e["session"])
    try: files = sorted((f for f in (Path(root) / slug(cwd)).glob("*.jsonl") if now - f.stat().st_mtime < window_s), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError: return None
    hit = next((f for f in files if classify(first_prompt(f), known) == role), None)
    if hit: return hit
    # #1213: an idle hand-started session (the inbox) has not written for > 10 min and its first prompt may be the owner's own words: its name still says the role
    try: old = sorted((f for f in (Path(root) / slug(cwd)).glob("*.jsonl") if now - f.stat().st_mtime < title_window_s), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError: return None
    return next((f for f in old if re.sub(r"^oren-", "", session_title(f).strip().lower()) == role), None)

def screen_hash(text): return hashlib.sha1((text or "").encode("utf-8", "replace")).hexdigest()

def refresh_due(tokens, threshold, status, status_ms, idle_s, screen_still_s, owner_age_min, quiet_min, busy="",
                frozen=False, locked=False, last_refresh_age_h=None, every_h=4, retry_in_s=0, disabled=False, overdue=False, force=False, hard=False, hard_gap_h=None, never_idle=False, fail_why=""):
    """Pure. -> '' when ALL conditions hold (refresh now), else the first reason why not.
    #1213 overdue (over the limit for 30+ min): refresh at the next turn end: a screen that keeps redrawing does not count (never busy, never idle-for-3-min sessions).
    #1383 hard (over the hard size): handoff_every_h does not hold it; only the short hard_gap_h (config) does, so it cannot loop."""
    if tokens is None or tokens < threshold: return "context not long"
    if disabled and not hard: return "auto refresh off after 2 failures" + (f" (last: {fail_why})" if fail_why else "")      # #2831: over the hard size the backoff alone holds it (a disabled refresh left a 244k session for hours)
    if retry_in_s > 0: return "backoff after a failed handoff"
    if not never_idle:      # #1654 never_idle: over the limit, still working, the handoff was asked for and saved, the owner quiet: no turn end will come, so the turn-end checks do not apply
        if status not in ("done", "idle"): return f"status {status}"
        if status_ms is None or status_ms < idle_s * 1000: return "status changed lately"
        if screen_still_s < idle_s and not overdue: return "screen changed lately"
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

OWNER_FACING = ("inspector", "inbox")     # #1213: the roles the owner talks to: told by owner push before an overdue refresh (cfg handoff_owner_facing)
TG_OVER = "\U0001F534 \u05d4\u05d4\u05e7\u05e9\u05e8 \u05e9\u05dc {role} \u05d2\u05d3\u05d5\u05dc \u05de\u05d3\u05d9 \u05d0\u05d5 \u05dc\u05d0 \u05e0\u05d9\u05ea\u05df \u05dc\u05e7\u05e8\u05d5\u05d0, \u05d5\u05d4\u05e8\u05d9\u05e2\u05e0\u05d5\u05df \u05d4\u05d0\u05d5\u05d8\u05d5\u05de\u05d8\u05d9 \u05dc\u05d0 \u05e2\u05d1\u05d3 \u05d1\u05d7\u05e6\u05d9 \u05d4\u05e9\u05e2\u05d4 \u05d4\u05d0\u05d7\u05e8\u05d5\u05e0\u05d4"
TG_RESTART = "\U0001F7E1 {role}: \u05d4\u05d4\u05e7\u05e9\u05e8 \u05d2\u05d3\u05d5\u05dc \u05de\u05d3\u05d9. \u05d4\u05d5\u05d0 \u05d9\u05ea\u05d7\u05d9\u05dc \u05de\u05d7\u05d3\u05e9 \u05d1\u05e8\u05d2\u05e2 \u05d4\u05e9\u05e7\u05d8 \u05d4\u05d1\u05d0"   # "<role>: the context is too big. It restarts fresh at the next quiet moment"

def over_alarm(role, text, tg, alarm, log):
    """#1213: the red alarm AND the Hebrew owner push, with the send RESULT logged (owner_push.send returns 1 when sent, 0 = not sent).
    Not sent -> a second, loud alarm says so (the owner has not been told)."""
    alarm("CONTEXT-OVER", role, "NEEDS-ATTENTION: " + text)
    try: sent = tg(TG_OVER.format(role=role))
    except Exception: sent = 0
    if sent: log(f"handoff: CONTEXT-OVER {role} owner push sent id={sent}"); return sent
    log(f"handoff: CONTEXT-OVER {role} owner push NOT sent")
    alarm("CONTEXT-OVER-NOT-SENT", role, f"NEEDS-ATTENTION: CONTEXT-OVER {role}: the owner push was NOT sent (no console card and no phone push); the owner does not know. {text}", info=False)
    return 0

HANDOFF_NOW = "HANDOFF NOW: update your state file, run `python tools/runner/handoff.py save {role}`, reply HANDOFF SAVED. Finish the owner's current request first, start no side work; you are restarted at the next quiet moment."     # #1383 fallback; the watchdog passes the absolute-path text (recover.handoff_now_text)

NOTICE = "Context notice: {n}k tokens, hand-off at the next quiet moment (hard restart if it keeps growing). Keep your state file current."     # #2098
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
            if now - e["since"] >= after and now - e.get("alarm_at", 0) >= ALARM_EVERY_H * 3600 and d.get("alarm") and not hard:
                mins = int((now - e["since"]) / 60)
                d["alarm"](role, f"{role} context {'over ' + str(rthr // 1000) + 'k' if bad == 'over' else 'cannot be read'} for {mins} min, not refreshed")
                e["alarm_at"] = now
    st["_ctx"], st["_ctx_limit"] = out, thr
    try:
        cur = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    except (OSError, ValueError): cur = {}
    cur["_watch"], cur["_ctx"], cur["_ctx_limit"] = w, out, thr         # keep what _tick wrote (_auto, _req, role times)
    sf.parent.mkdir(parents=True, exist_ok=True); sf.write_text(json.dumps(cur), encoding="utf-8")

def _tick(d):
    """One pass (#924). d: roles (list), live{role: addr}, cfg, now, sessions, root, cwd(role), known, classify, get(addr)->dict, read(addr)->str,
    busy(role, status, addr, screen)->str, frozen, locked, refresh(role)->(rc, line), tell(to, text), log(msg), state_file, mem (dict kept by the caller).
    At most ONE role is refreshed per tick. -> the line logged or ''."""
    cfg, now = d["cfg"], d["now"]
    if cfg.get("handoff_auto", True) is False: return ""
    ctx = d.setdefault("_ctx", {})
    thr, idle_s = int(cfg.get("handoff_context_tokens", 150000)), float(cfg.get("handoff_idle_s", 180))
    quiet, every = float(cfg.get("handoff_owner_quiet_min", 20)), float(cfg.get("handoff_every_h", 4))
    every_by_role = cfg.get("handoff_every_h_role") or {}      # #1513: per-role gap (the orchestrator is refreshed after 1.5 h when over the limit)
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
    hard_gap_h = float(cfg.get("handoff_hard_min_gap_min", 20)) / 60  # #1383: over the hard size a refresh may follow the last one after this short gap (no loop)
    hard_alarm_s = float(cfg.get("handoff_hard_alarm_min", 45)) * 60  # #1383: still not refreshed after this long over the hard size: one alarm with the reason
    hard_st = st.get("_hard") if isinstance(st.get("_hard"), dict) else {}
    nev_st = st.get("_never") if isinstance(st.get("_never"), dict) else {}      # #1654: role -> {sent_at}: the HANDOFF NOW of a never-idle session
    never_wait = float(cfg.get("handoff_never_idle_wait_s", 120))               # #1654: the session gets this long to write its handoff before it is refreshed
    never_on = cfg.get("handoff_never_idle", True) is not False
    never_after = float(cfg.get("handoff_never_idle_after_min", 5)) * 60      # #1654: over the limit this long and still never idle (a turn end would have refreshed it already)
    never_roles = tuple(cfg.get("handoff_never_idle_roles", ("orchestrator",)))     # #1654: only the roles that really never idle (the owner-facing inspector/inbox keep "never mid-turn")
    notice_st = st.get("_notice") if isinstance(st.get("_notice"), dict) else {}      # #2098: role -> time of the context notice of this episode
    hard_dirty = False
    cands = []
    for role in d["roles"]:
        addr = d["live"].get(role)
        if not addr: mem.pop(role, None); continue
        tp = find_transcript(role, d["sessions"], d["root"], d["cwd"](role), now, d["known"], d["classify"])
        if not tp:
            ctx[role] = None
            if not mem.setdefault("_nolog", {}).get(role): mem["_nolog"][role] = 1; d["log"](f"handoff: no transcript found for {role}, no auto refresh")
            continue
        if d.get("adopt") and tp.stem != ((d["sessions"] or {}).get(role) or {}).get("session"):      # #1812: a hand-started/resumed session is recorded too (recover.record_session), so its tokens are attributed, not 'unknown'
            try: d["adopt"](role, tp.stem, d["cwd"](role))
            except Exception as e: d["log"](f"handoff: could not record the session of {role}: {e!r}")
        tokens = context_tokens(tp); ctx[role] = tokens
        lastr = st.get(role) if isinstance(st.get(role), (int, float)) else None
        pending = (st.get("_req") or {}).get(role, 0) > (lastr or 0)      # #1087: usage alarm asked for it (older than the last refresh = stale)
        if pending and not (tokens is not None and tokens >= req_min): pending = False      # #1482: a usage alarm never refreshes a session smaller than this (a fresh session costs more than it saves); the request stays and counts once the context has grown
        if role in hard_st and not (bool(tokens) and tokens >= hard_thr > 0): hard_st.pop(role); hard_dirty = True      # #1383: back under the hard size: the episode is over
        rthr = role_limit(cfg, role)      # #1758
        if not pending and (tokens is None or tokens < rthr):
            mem.pop(role, None)
            if nev_st.pop(role, None) is not None: hard_dirty = True
            if notice_st.pop(role, None) is not None: hard_dirty = True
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
        disabled = bool(a.get("disabled")) and not (last and last > a.get("disabled_at", 0))   # a manual refresh that worked clears it
        oa = owner_last(tp)
        busy = d["busy"](role, stt.get("state") or "", addr, screen) or ("a subagent transcript changed in the last 5 min" if recent_subagent(tp, now) else "")
        w = watch.get(role) or {}
        overdue = w.get("kind") == "over" and now - w.get("since", now) >= over_after
        hard = bool(tokens) and tokens >= hard_thr > 0       # #1262: a hard upper size forces the refresh (handoff saved first by refresh())
        force = force_on and (overdue or hard)
        overdue = overdue or hard
        ep = None
        if hard:
            ep = hard_st.get(role)
            if not ep: ep = hard_st[role] = {"since": now}; hard_dirty = True      # #1383: the hard-size episode starts here
        nsent = None      # #2098: the HANDOFF NOW time a mid-turn refresh waits for
        never_idle = False      # #1654: a session that is never idle (status working all the time) and over the limit a few minutes: HANDOFF NOW once, refresh a short wait later
        if never_on and role in never_roles and w.get("kind") == "over" and now - w.get("since", now) >= never_after and not hard and stt.get("state") == "working" and (oa is None or (now - oa) / 60 >= req_quiet):
            nv = nev_st.get(role)
            if not nv and d.get("send"):
                try: d["send"](addr, d["handoff_now"](role) if d.get("handoff_now") else HANDOFF_NOW.format(role=role)); nev_st[role] = {"sent_at": now}; hard_dirty = True
                except Exception as e: d["log"](f"handoff: HANDOFF NOW to {role} failed ({e!r})")
                else: d["log"](f"handoff: {role} at {int((tokens or 0) / 1000)}k, over the limit and never idle: sent HANDOFF NOW once")
            elif nv: never_idle = now - nv.get("sent_at", now) >= never_wait; nsent = nv.get("sent_at")
        if hard and never_on and ep.get("sent_at") and stt.get("state") == "working":      # #2098: over the hard cap and still busy: HANDOFF NOW went out, a short wait later it is restarted mid-turn (owner active or not)
            never_idle = now - ep["sent_at"] >= never_wait; nsent = ep["sent_at"]
        why = refresh_due(tokens if not pending else max(tokens or 0, rthr), rthr, stt.get("state") or "", stt.get("status_ms"), overdue_idle if overdue else idle_s, now - m["since"], None if oa is None else (now - oa) / 60, req_quiet if (pending or overdue) else quiet,
                          busy, d["frozen"], d["locked"], None if last is None else (now - last) / 3600, float(every_by_role.get(role, every)), max(0, a.get("retry_at", 0) - now), disabled, overdue, force, hard, hard_gap_h, never_idle, a.get("last_fail", ""))
        told_now = False
        if overdue and role in tuple(cfg.get("handoff_owner_facing", OWNER_FACING)) and d.get("tg") and not w.get("told_at"):
            sent = d["tg"](TG_RESTART.format(role=role))      # #1213: ONE line to the owner before an owner-facing role restarts; the refresh follows at a later tick
            told_now = True
            (st.setdefault("_watch", {}).setdefault(role, dict(w)))["told_at"] = now
            d["log"](f"handoff: told the owner {role} restarts fresh at the next quiet moment (owner push " + (f"sent id={sent})" if sent else "NOT sent)"))
            try: sf.write_text(json.dumps(st), encoding="utf-8")
            except OSError: pass
        if told_now and not why: why = "owner told just now, refresh at the next tick"
        key = why or "due"                                  # #1213: the log names, per role, which condition holds the refresh back (once per change)
        if mem.setdefault("_why", {}).get(role) != key:
            mem["_why"][role] = key
            if why: d["log"](f"handoff: {role} at {int((tokens or 0) / 1000)}k not refreshed: {why}" + (" (hard size)" if hard else " (overdue)" if overdue else ""))
        if why and not hard and tokens is not None and tokens >= rthr and d.get("send") and stt.get("state") in ("working", "done", "idle") and role not in notice_st:
            try: d["send"](addr, NOTICE.format(n=int(tokens / 1000))); notice_st[role] = now; hard_dirty = True      # #2098: ONE notice line per episode between the limit and the hard cap
            except Exception as e: d["log"](f"handoff: notice to {role} failed ({e!r})")
            else: d["log"](f"handoff: {role} at {int(tokens / 1000)}k: sent the context notice once")
        if hard and why:
            # #1383: a hard-size role that stays busy gets ONE HANDOFF NOW (it saves while the turn runs, nothing is killed before the save) and is refreshed at the next turn end
            # only a running turn ('working'): 'blocked' = an open menu/permission dialog and an unknown state could take the text + Enter as an answer (review of #1383)
            if stt.get("state") == "working" and not ep.get("sent_at") and d.get("send"):
                try: d["send"](addr, d["handoff_now"](role) if d.get("handoff_now") else HANDOFF_NOW.format(role=role)); ep["sent_at"] = now; hard_dirty = True
                except Exception as e: d["log"](f"handoff: HANDOFF NOW to {role} failed ({e!r})")
                else: d["log"](f"handoff: {role} at {int((tokens or 0) / 1000)}k over the hard size and busy: sent HANDOFF NOW once")
            # one alarm if it still cannot be refreshed after the time from config: names the role and the reason
            if now - ep["since"] >= hard_alarm_s and not ep.get("alarm_at") and d.get("alarm"):
                d["alarm"](role, f"{role} context {int((tokens or 0) / 1000)}k, over the hard size ({hard_thr // 1000}k) for {int((now - ep['since']) / 60)} min, still not refreshed: {why}")
                ep["alarm_at"] = now; hard_dirty = True
        if not why: cands.append((role, tokens, force, nsent if never_idle else None, tp, hard))
    if hard_dirty and not cands:
        try: cur = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
        except (OSError, ValueError): cur = {}
        cur["_hard"] = hard_st; cur["_never"] = nev_st; cur["_notice"] = notice_st
        try: sf.write_text(json.dumps(cur), encoding="utf-8")
        except OSError: pass
    if not cands: return ""
    role, tokens, force, sent_at, tp, was_hard = cands[0]
    t_start = time.time()
    # #1262: the real refresh skips its own busy-by-screen check when forced; #1654: a never-idle role is refreshed mid-turn, after its handoff file is newer than sent_at
    rc, line = d["refresh"](role, force=force, owner_last=lambda: owner_last(tp), **({"mid_turn": True, "sent_at": sent_at, "hard": was_hard} if sent_at is not None else {}))   # #1353: owner_last = checked again before the kill
    a = auto.setdefault(role, {})
    if rc == 3:           # the handoff was not written in time: nothing was killed
        a["fails"] = a.get("fails", 0) + 1
        a["last_fail"] = str(line or "no output")[:120]      # #2831: why the last failure happened, shown in the log and the alarm
        a["retry_at"] = now + BACKOFF_H[min(a["fails"] - 1, len(BACKOFF_H) - 1)] * 3600
        if a["fails"] >= MAX_FAILS and not a.get("disabled"):
            a["disabled"], a["disabled_at"] = True, now
            d["tell"]("orchestrator" if role == "inspector" else "inspector", f"HANDOFF ALARM: auto refresh of {role} failed {a['fails']} times in a row (last: {a['last_fail']}); off until `python tools/runner/recover.py refresh {role}` works")
        msg = f"handoff: auto refresh of {role} failed ({line}); retry in {BACKOFF_H[min(a['fails'] - 1, len(BACKOFF_H) - 1)]} h"
    elif rc == 4:         # busy at the last moment: just try again next tick
        msg = f"handoff: {role} busy at refresh time, retry next tick"
        event(sf.parent, now, role, "deferred", why=(line or "busy")[:80])
    else:
        a.pop("fails", None); a.pop("last_fail", None); a.pop("retry_at", None); a.pop("disabled", None); a.pop("disabled_at", None)
        event(sf.parent, now, role, "refreshed", secs=round(time.time() - t_start), usage=bool((st.get("_req") or {}).get(role)))
        mem.pop(role, None); hard_st.pop(role, None); nev_st.pop(role, None); notice_st.pop(role, None)
        msg = f"handoff: refreshed {role} at {int((tokens or 0) / 1000)}k tokens" + (" (usage alarm)" if (st.get("_req") or {}).get(role) else "")   # refresh() already told the inspector (the orchestrator for the inspector)
    try:
        cur = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    except (OSError, ValueError): cur = {}
    if rc not in (3, 4): (cur.get("_req") or {}).pop(role, None)
    cur["_auto"] = auto                                   # refresh() wrote the role's time itself; keep it
    cur["_hard"] = hard_st; cur["_never"] = nev_st; cur["_notice"] = notice_st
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
