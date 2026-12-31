"""#1460 API credit review lane: ONE read-only Opus reviewer through the Agent SDK with an Anthropic API key, until the credit is used up.
Not #1352's api_credit.py (direct API calls for tool-less background jobs): this lane has its own module, config table, state and ledger;
only the key file is shared.

How it plugs in (runner.py, review round): `review(...)` is tried first. It returns (comment, VERDICT line) for a COMPLETE review, or
None = "do it the normal way on the plan" (lane off, key missing, credit used up, any incomplete run). The caller never treats None as a
failure: the same review round simply runs the old reviewer. Nothing here is read by the usage governor (no pacing, no limit).

Rules (issue #1460 Acceptance):
- Off unless config `[credit_review] enabled = true` AND `autoreload_off_confirmed = true` (the owner's word that auto-reload is off) AND a key file exists.
- The key file is the one of #1352: %USERPROFILE%\\.oren\\anthropic_key (override: env OREN_API_KEY_FILE). The key goes ONLY into the env of the
  one SDK call (`ClaudeAgentOptions.env`); never os.environ, never a log, ledger, comment or commit. The reviewer may not Read the key file
  (`read_deny`), and every copy of the key in its text becomes *** (`mask`) before the runner saves or posts it (the repo is public).
- One review at a time: runner.api_review holds the lock `credit-review` (busy -> that review runs the normal way on the plan).
- Credit used up (the API answers a billing error) -> `used_up` is recorded, the partial text is thrown away (never a pass or a fail), and the
  caller runs the review the normal way. After `retry_minutes` ONE new try is made, so a later grant starts the lane again by itself.
- A key that is expired, revoked or invalid (authentication error, or past config `key_expires`) is NOT the credit case: the review runs the normal
  way on the plan, the lane stays off until the key file changes, and ONE owner alert says the key needs renewing (a different text from "credit used up", which sends none).
- Budget limit per run (`max_budget_usd`); one ledger line per run in `.runs/credit_review_ledger.jsonl` (`compare` writes one line per compared PR, flagged compare=true).
Run the tests: python3 tools/runner/test_credit_review.py"""
import atomic_io as AW
import model_pins
import asyncio, json, os, re, shutil, sys, time
import credit_cap, pace
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
KEY_ENV = "ANTHROPIC_API_KEY"
KEY_FILE_ENV = "OREN_API_KEY_FILE"                      # same name as #1352
DEFAULTS = {"enabled": False, "autoreload_off_confirmed": False, "max_budget_usd": 3.0, "max_turns": 60, "retry_minutes": 60, "timeout_s": 3600, "key_expires": ""}
# read-only: reads, searches, `gh ... view|diff`, git reads; nothing that writes or merges (the runner posts the comment itself)
TOOLS = ["Read", "Glob", "Grep", "Skill", "Bash(gh pr view:*)", "Bash(gh pr diff:*)", "Bash(gh issue view:*)", "Bash(python3 tools/runner/view.py:*)", "Bash(python3 tools/runner/owner_q.py gate:*)",
         "Bash(python tools/runner/view.py:*)", "Bash(python tools/runner/owner_q.py gate:*)", "Bash(py tools/runner/view.py:*)", "Bash(py tools/runner/owner_q.py gate:*)",
         "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)", "Bash(git status:*)"]
PY_FWD = sys.executable.replace("\\", "/")     # #1766: the interpreter of this runner, forward slashes
def helper_py():
    """#1766: the interpreter the reviewer prompt names: this runner's own (forward slashes) on the PC, where `python3` is only the broken Store alias; `python3` elsewhere."""
    return PY_FWD if os.name == "nt" and sys.executable else "python3"
for _py in dict.fromkeys([sys.executable, PY_FWD]):      # #1766: allow BOTH the backslash and the forward-slash form
    TOOLS += [f"Bash({_py} tools/runner/view.py:*)", f"Bash({_py} tools/runner/owner_q.py gate:*)"]
DENY = ["Bash(gh pr merge:*)", "Bash(gh pr comment:*)", "Bash(gh pr review:*)", "Bash(gh issue comment:*)", "Bash(gh api:*)", "Edit", "Write"]
CREDIT_RE = re.compile(r"credit balance is too low|billing[_ ]error|insufficient[_ ]credit|out of credit|purchase credits", re.I)
LIMIT_RE = re.compile(r"reached your specified api usage limits?|usage limits? (?:is |are )?reached|regain access", re.I)       # #1983: the org spend limit, NOT an empty balance
KEY_RE = re.compile(r"invalid[ _]x-api-key|invalid api[ _-]?key|authentication[_ ](error|failed)|api key[^.\n]{0,30}(expired|revoked|disabled)|(expired|revoked) api key|\b401\b", re.I)
READ_RE = re.compile(r"^[\s>*`_\-]*READ:?[\s*`_]*diff=ok\s+issue=ok\s+gate=ok[\s*`_.]*$", re.M)    # #1577: the reviewer says it read the diff, the issue WITH comments and the owner gate; #1672: also in `backticks`, **bold** or a list dash
VERDICT_RE = re.compile(r"^\s*VERDICT:\s*\S+.*$", re.M)
READ_ANY_RE = re.compile(r"^[\s>*`_\-]*READ\b:?.*$", re.M)        # READ\b: never a README line

def _denied(res, key=""):
    """#1672: the tool calls the SDK refused (tool + first 80 chars of the command), so a failed run says WHY it read nothing. Never the key."""
    out = []
    for d in (getattr(res, "permission_denials", None) or [])[:8]:
        d = d if isinstance(d, dict) else getattr(d, "__dict__", {})
        inp = d.get("tool_input") or {}
        out.append(mask(f"{d.get('tool_name', '?')}: {inp.get('command') or inp.get('file_path') or inp.get('pattern') or ''}", key)[:80])     # mask first, then cut: a cut key is never masked
    return out

def settings(cfg):
    """The `[credit_review]` table of config.toml over the defaults."""
    out = dict(DEFAULTS); out.update((cfg or {}).get("credit_review") or {})
    return out

def key_file(env=None):
    env = os.environ if env is None else env
    p = env.get(KEY_FILE_ENV)
    return Path(p) if p else Path(env.get("USERPROFILE") or Path.home()) / ".oren" / "anthropic_key"

def read_key(path):
    """The key text, or '' when the file is missing or empty. Never logged."""
    try: return Path(path).read_text(encoding="utf-8").strip()
    except OSError: return ""

def _state_path(runs=None): return Path(runs or RUNS) / "credit_review.json"

def load_state(runs=None):
    try: d = json.loads(_state_path(runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def save_state(st, runs=None):
    try:
        p = _state_path(runs); p.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(p, json.dumps(st))
    except OSError: pass

def off_reason(cfg, env=None):
    """'' when the lane may run, else the reason it is off (config, owner confirmation, key)."""
    s = settings(cfg)
    if not s["enabled"]: return "switched off (config credit_review.enabled)"
    if not s["autoreload_off_confirmed"]: return "owner has not confirmed that auto-reload is off"
    if not read_key(key_file(env)): return "no key file"
    return ""

def cooling(cfg, now=None, runs=None):
    """True while the last 'credit used up' answer is younger than retry_minutes (the normal way runs meanwhile)."""
    if limit_active(cfg, now, runs): return True                       # #1983
    at = load_state(runs).get("used_up_at")
    return bool(at) and (now if now is not None else time.time()) - float(at) < settings(cfg)["retry_minutes"] * 60

def is_credit_error(text="", error=None):
    return error == "billing_error" or bool(CREDIT_RE.search(text or ""))

def is_limit_error(text=""):
    return bool(LIMIT_RE.search(text or ""))

def limit_until(text, now=None):
    """#1983 -> (epoch the access returns, date_read). The date is read from 'regain access on YYYY-MM-DD [at HH:MM] [UTC]' (UTC); unreadable or in the past -> now + 24 h, date_read False."""
    now = time.time() if now is None else now
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[ T]+(?:at\s+)?(\d{1,2}):(\d{2}))?", text or "")
    try:
        if m:
            import calendar
            t = calendar.timegm((int(m[1]), int(m[2]), int(m[3]), int(m[4] or 0), int(m[5] or 0), 0))
            if t > now: return int(t), True
    except (ValueError, OverflowError): pass
    return int(now + 86400), False

def limit_active(cfg=None, now=None, runs=None):
    """True while a usage-limit pause is on (.runs/credit_review.json limit_until in the future): no job and no review starts, no retry."""
    until = load_state(runs).get("limit_until")
    return bool(until) and (now if now is not None else time.time()) < float(until)

def note_limit(text, now=None, runs=None, alert=None, log=lambda m: None, phone=None):
    """#1983 the usage-limit error: pause the lane until the date in it, write ONE log line per pause and send ONE alarm per pause (state limit_alerted = the until
    value; a recovered lane clears it, so a later new limit alarms again). -> the until epoch."""
    now = time.time() if now is None else now
    st = load_state(runs); until, known = limit_until(text, now)
    if st.get("limit_until") and float(st["limit_until"]) > now: return int(st["limit_until"])          # already paused: nothing new
    st["limit_until"] = until
    when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(until))
    log(f"[credit] usage limit reached: lane paused until {when}" + ("" if known else " (no date in the message: 24 h)"))
    save_state(st, runs)
    raise_stop("limit", (f"CREDIT LANE paused: the API usage limit is reached; access returns {when}" + ("" if known else " (no date in the message, paused 24 h)")
               + ". Owner item: raise the limit or wait. No job starts before then."), now, runs, phone or alert)
    return until

STOP = {"limit": ("", "סבב הקרדיט נעצר: הגעת למגבלת השימוש של ה-API. הוא יחזור לבד כשהמגבלה תיפתח, או כשמעלים אותה.", "להעלות את מגבלת השימוש או לחכות"),
        "credit": ("CREDIT LANE stopped: the API credit is used up. Reviews run on the plan until the monthly credit renews (the renewal day, credit_day in config.toml); nothing to do. The lane retries by itself.",
                   "סבב הקרדיט נעצר: הקרדיט ב-API נגמר. הביקורות ממשיכות על התוכנית עד שהקרדיט החודשי מתחדש. אין מה לעשות.", ""),
        "key": ("", "סבב הקרדיט נעצר: מפתח ה-API פג, בוטל או לא תקין. הביקורות ממשיכות על התוכנית.", "לחדש את המפתח ולשמור אותו בקובץ המפתח")}
STOP_KEEP = {"limit": "money", "key": "secret"}      # #5668: the KEEP kind of each stop that has an owner step
ALARM = CARD = CLOSE = None      # hooks (tests set them); None = the real one, and under OREN_TEST nothing

def _real(fn):
    return None if os.environ.get("OREN_TEST") else fn

def _alarm(cause, text, now, runs):
    import alerts; alerts.raise_alarm("CREDIT-STOP", cause, text, now=now, every=1440)       # journal incident + the orchestrator line

def _card(cause, he):
    import owner_todo as OT, console_mirror as CM
    c = CM.conf()
    if not c: return False
    it = OT.build("infra", OT.repo_of("infra"), 3447, he.split(":")[0].split(".")[0], [STOP[cause][2]], "", "step", f"credit-stop-{cause}", no_check_why="the credit review closes this card itself when the stop is over", keep=STOP_KEEP.get(cause, ""), waits_for="הבדיקות בתשלום, שעצורות")
    return OT.add(c, it, OT.Ctx()) in ("added", "exists")

def _close_card(cause, now, runs):
    import owner_todo as OT, console_mirror as CM
    try: import journal_events as E; E.incident_resolve(None, f"CREDIT-STOP|{cause}", "credit run ok", now)
    except Exception: pass
    c = CM.conf()
    if not c: return
    key = OT.make_key("infra", OT.repo_of("infra"), f"credit-stop-{cause}")
    for it in OT.fetch(c) or []:
        if it.get("key") == key: OT.close(c, it, "credit_review")

def raise_stop(cause, text, now, runs=None, push=None):    # push = the PHONE push (owner_push.phone_push in production), never the console-first owner_push.send
    """#3447 ONE alert per stop (usage limit, credit used up, key bad), same shape as login_watch: a journal incident + a line to the orchestrator (alerts.raise_alarm),
    ONE owner to-do card (Hebrew) and ONE phone push. Each part is done once; a push that was not delivered (returns 0/False) leaves the stop unsent and
    stop_tick tries only the push again. Marked sent (state stop_sent) only after delivery. No amounts, balance or key in any text. -> True when delivered."""
    st = load_state(runs)
    if st.get("stop_sent") == cause: return True               # this stop is already told; a DIFFERENT cause is a new stop (limit -> credit / key)
    prev = st.get("stop_sent") or st.get("stop_cause")
    if prev and prev != cause:                                 # the old stop's card and incident end; its parts and mark are cleared
        close_stop(prev, now, runs)
        for k in ("stop_sent", "stop_parts"): st.pop(k, None)
    st["stop_cause"] = cause                                   # a good run closes by this even when the push was never delivered
    parts = st.setdefault("stop_parts", {}); en, he, _ = STOP[cause]; text = text or en
    for name, fn, args in (("alarm", ALARM or _real(_alarm), (cause, text, now, runs)), ("card", CARD or _real(_card), (cause, he))):
        if parts.get(name) == cause or not fn: continue
        if name == "card" and not STOP[cause][2]: continue     # #3968: a stop with no owner step (credit used up: it renews by itself) leaves no to-do card
        try:
            if fn(*args) is not False: parts[name] = cause       # a card that was not made (_card -> False) is tried again
        except Exception: pass
    ok = False
    if push:
        try: ok = push(text + " " + he) not in (0, False)
        except Exception: ok = False
    if ok: st["stop_sent"] = cause
    save_state(st, runs); return ok

def _active(st, now):
    return [c for c, on in (("limit", st.get("limit_until") and float(st["limit_until"]) > now), ("key", st.get("key_bad")), ("credit", st.get("used_up_at"))) if on]

def stop_cause(st, now):
    a = _active(st, now); return a[0] if a else ""

def stop_open(runs=None):
    """True while a stop is on (alerted, or still waiting for its first good run): the watch notes stay quiet."""
    st = load_state(runs); return bool(st.get("stop_sent") or st.get("stop_cause") or stop_cause(st, time.time()))

def stop_tick(now, runs=None, push=None):
    """Every watch tick: a stop whose alert was not delivered (or that was already on before #3447) is raised / retried. Nothing without a stop."""
    st = load_state(runs); act = _active(st, now)
    cause = st.get("stop_cause") if st.get("stop_cause") in act else (act[0] if act else "")    # the latest raised stop wins while it is still on (no ping-pong key <-> credit)
    if cause and st.get("stop_sent") != cause: raise_stop(cause, "", now, runs, push)

def close_stop(cause, now, runs=None):
    try: (CLOSE or _real(_close_card) or (lambda *a: None))(cause, now, runs)
    except Exception: pass

def is_key_error(text="", error=None, status=None):
    """Expired / revoked / invalid key: the API's authentication error (never the billing one)."""
    return error == "authentication_failed" or status == 401 or bool(KEY_RE.search(text or ""))

def key_expired(cfg, today=None):
    """True from the day AFTER config `key_expires` (YYYY-MM-DD, the owner's own expiry date for the key); an unreadable date counts as none."""
    try: return (today or date.today()) > date.fromisoformat(str(settings(cfg)["key_expires"]).strip())
    except ValueError: return False

def key_mark(env=None):
    """Changes when the owner saves a new key file (mtime + size); never the key itself."""
    try: st = key_file(env).stat(); return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError: return ""

ALERT = ("API credit review lane: the API key is expired, revoked or invalid. Reviews run on the plan meanwhile. "
         "Renew it in the Anthropic console and save it in the key file ({path}) AND change key_expires in config.toml to the new date (a new key file alone does not restart the lane while the old date is past). "
         "(מפתח ה-API של סבב הביקורת פג, בוטל או לא תקין. הביקורות רצות על התוכנית. צריך לחדש את המפתח ולשמור אותו בקובץ.)")

NOTE_CAP = 400

def err_note(what, tail=None, key=""):
    """#1952 the real error of a failed run as ONE masked line (<= 400 chars): the exception (type + text) or the SDK's error words, plus the last lines
    the CLI wrote to stderr. Never the key (masked first, then cut, so a cut key can not slip through). It goes to the ledger row and the credit error log."""
    t = what if isinstance(what, str) else f"{type(what).__name__}: {what}" if str(what) else type(what).__name__
    lines = [str(x) for x in (tail or [])][-3:]
    if lines: t += " | stderr: " + " / ".join(lines)
    return mask(re.sub(r"\s+", " ", t).strip(), key)[:NOTE_CAP]

def log_error(who, status, note, runs=None, now=None):
    """#1952 one line per failed run in .runs/credit_errors.log (a failed run's own words: the job log kept only the CLI's connectors warning)."""
    try:
        p = Path(runs or RUNS) / "credit_errors.log"; p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f: f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now if now is not None else time.time()))} {who} {status}: {note}\n")
    except OSError: pass

def ledger(row, runs=None):
    """One line per run. Numbers and words only; the key is never part of a row.
    #1988: a run the SDK gave no cost for (crash, cut-off) is booked at its budget cap as an upper bound, flagged est=true, so the pace counts it."""
    if row.get("cost_usd") is None and row.get("budget_usd") is not None and row.get("status") not in ("credit", "key"):
        try: row = {**row, "cost_usd": float(row["budget_usd"]), "est": True}
        except (TypeError, ValueError): pass
    try:
        p = Path(runs or RUNS) / "credit_review_ledger.jsonl"; p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps(row) + "\n")
    except OSError: pass
    return row                                   # #2053: the row as written (the caller reports its cost, estimate included)

def quiet_sdk(os_name=None, anyio_mod=None):
    """#2007: the Agent SDK starts claude.exe with anyio.open_process and no creationflags; under pythonw (no console) Windows opens a new visible
    console titled 'claude'. Wrap open_process once so every SDK start (the run and its `-v` version check) carries CREATE_NO_WINDOW. Other OS: untouched."""
    if (os_name or os.name) != "nt": return
    if anyio_mod is None:
        import anyio as anyio_mod
    orig = anyio_mod.open_process
    if getattr(orig, "_no_window_wrapped", False): return
    async def open_process(command, **kw):
        kw["creationflags"] = (kw.get("creationflags") or 0) | 0x08000000
        return await orig(command, **kw)
    open_process._no_window_wrapped = True
    anyio_mod.open_process = open_process

async def _sdk_query(prompt, options):
    """The real SDK stream; tests pass their own `query_fn` with the same shape."""
    quiet_sdk()                                    # #2007: no console window for the claude the SDK starts
    from claude_agent_sdk import query
    async for m in query(prompt=prompt, options=options): yield m

def read_deny(path):
    """A Read deny rule for the key file (Claude Code rule paths: '//' = absolute; Windows drive C -> //c/x). Covers Grep/Glob too."""
    s = str(path).replace("\\", "/")
    if re.match(r"^[A-Za-z]:/", s): s = "/" + s[0].lower() + s[2:]
    elif not s.startswith("/"): s = Path(path).absolute().as_posix()
    return f"Read(/{s})"

def mask(text, key):
    """The key never leaves in the reviewer's text (comment, review{rnd}.out, VERDICT line): every copy becomes ***."""
    return text.replace(key, "***") if key and text else text

def installed_cli(os_name=None, which=shutil.which, home=None):
    """#5109: the claude CLI installed on this machine, for `ClaudeAgentOptions.cli_path`: the SDK otherwise runs its bundled one, which only knows
    the old models ('opus' stays old there). Windows: the SDK refuses npm's claude.cmd shim, so only a claude.exe. None found -> the bare name (the
    run fails and goes the normal way on the plan), never None (= the bundled one)."""
    if (os_name or os.name) != "nt": return which("claude") or "claude"
    found = which("claude.exe")
    if found: return found
    shim = which("claude")
    paths = [Path(home or Path.home()) / ".local/bin/claude.exe"]
    if shim: paths.append(Path(shim).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe")
    return next((str(p) for p in paths if p.is_file()), "claude.exe")

def _options(cwd, model, effort, key, s, env=None, tail=None):
    from claude_agent_sdk import ClaudeAgentOptions
    keep = (lambda line: (tail.append(line[:300]), tail.__delitem__(slice(0, -20)))) if tail is not None else None      # #1952: the CLI's stderr tail, for the error note
    return ClaudeAgentOptions(model=model_pins.model_id(model), effort=effort, cwd=str(cwd), allowed_tools=TOOLS, disallowed_tools=DENY + [read_deny(key_file(env))],
                              permission_mode="dontAsk", setting_sources=["user", "project"], max_budget_usd=float(s["max_budget_usd"]),
                              max_turns=int(s["max_turns"]), env={KEY_ENV: key, **model_pins.env()}, stderr=keep, cli_path=installed_cli())

async def _collect(stream, key=""):
    """-> dict(status ok|credit|incomplete|error, text, cost, turns). A partial text is never returned for credit / incomplete."""
    texts, err, res = [], None, None
    async for m in stream:
        name = type(m).__name__
        if name == "AssistantMessage":
            err = err or getattr(m, "error", None)
            texts += [getattr(b, "text", "") for b in getattr(m, "content", []) if hasattr(b, "text")]
        elif name == "ResultMessage": res = m
    cost = getattr(res, "total_cost_usd", None); turns = getattr(res, "num_turns", None); denied = _denied(res, key)
    final = (getattr(res, "result", None) or "") if res is not None else ""
    blob = " ".join([final, *texts[-1:], *(getattr(res, "errors", None) or [])])
    failed = res is None or getattr(res, "is_error", False) or bool(err)        # a finished review that merely MENTIONS billing or a 401 is never an error
    if not failed: blob, err = "", None
    if failed and is_limit_error(blob):
        return {"status": "limit", "text": "", "cost": cost, "turns": turns, "denied": denied, "note": err_note(blob, None, key)}       # #1983: pause until the date in it
    if not is_credit_error(blob, err) and is_key_error(blob, err, getattr(res, "api_error_status", None)):
        return {"status": "key", "text": "", "cost": cost, "turns": turns, "denied": denied}                                    # expired / revoked / invalid key
    if is_credit_error(blob, err): return {"status": "credit", "text": "", "cost": cost, "turns": turns, "denied": denied}     # partial result discarded
    if res is None or getattr(res, "is_error", False) or err:
        words = [f"error={err}" if err else "", f"subtype={getattr(res, 'subtype', '')}" if getattr(res, "is_error", False) and getattr(res, "subtype", "") else "",
                 f"http={getattr(res, 'api_error_status', None)}" if getattr(res, "api_error_status", None) else "", blob.strip() if res is not None else "no result message from the SDK"]
        return {"status": "error", "text": "", "cost": cost, "turns": turns, "denied": denied, "note": err_note(" ".join(w for w in words if w), None, key)}   # #1952: why
    text = final or (texts[-1] if texts else "")
    if not VERDICT_RE.search(text): return {"status": "incomplete", "text": "", "cost": cost, "turns": turns, "denied": denied}   # budget / turn limit: no verdict
    if not READ_RE.search(text):
        m = READ_ANY_RE.findall(text)
        return {"status": "unread", "text": "", "cost": cost, "turns": turns, "denied": denied, "read_line": mask(m[-1].strip(" *`>-_"), key)[:80] if m else "(no READ line)"}         # #1577: it could not read everything: no verdict
    return {"status": "ok", "text": text, "cost": cost, "turns": turns, "denied": denied}

def run_once(prompt, cwd, model, effort, key, s, query_fn=None, env=None):
    """One SDK review run -> {status, text, cost, turns}; the key is masked in the text. Any exception is an 'error' (or 'credit' when its text says so); never raises.
    #1952: a failed run carries `note` = its real error words (exception, SDK error, CLI stderr tail), masked."""
    tail = []
    try:
        stream = (query_fn or _sdk_query)(prompt, None if query_fn else _options(cwd, model, effort, key, s, env, tail))
        r = asyncio.run(asyncio.wait_for(_collect(stream, key), timeout=float(s["timeout_s"])))
        r["text"] = mask(r["text"], key)
        if r["status"] == "error": r["note"] = err_note(r.get("note") or "", tail, key)
        return r
    except Exception as e:
        msg = str(e).replace(key, "***") if key else str(e)
        return {"status": "limit" if is_limit_error(msg) else "credit" if is_credit_error(msg) else "key" if is_key_error(msg) else "error", "text": "", "cost": None, "turns": None, "note": err_note(e, tail, key)}

def note_skip(runs, now, why):
    """#2875: why a review did not go on the credit, for the governor's page (.runs/credit_skips.jsonl). One appended line, so two reviews at once
    lose nothing; cut back to the last 500 when the file grows. Never raises."""
    try:
        p = Path(runs) / "credit_skips.jsonl"
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(now), "why": str(why)[:120]}) + "\n")
        if p.stat().st_size > 200_000:
            AW.write_text(p, "\n".join(p.read_text(encoding="utf-8").splitlines()[-500:]) + "\n")
    except Exception: pass

def review(n, pr, prompt, cwd, model, effort, cfg, env=None, now=None, runs=None, query_fn=None, log=lambda m: None, alert=None, today=None, phone=None):
    """Try the API credit lane for one review round. -> (comment, VERDICT line) for a complete review, else None = run the normal way on the plan."""
    why = off_reason(cfg, env)
    if why: return None
    t = now if now is not None else time.time()
    st = load_state(runs); mark = key_mark(env)
    def tell(): raise_stop("key", ALERT.format(path=key_file(env)), t, runs, phone or alert)   # ONE alert per stop; a new key file / a good run clears it
    if key_expired(cfg, today):
        log(f"[credit_review] #{n}: key past key_expires; this review runs the normal way on the plan"); tell(); return None
    if st.get("key_bad") and st["key_bad"] == mark: return None       # the same bad key: no call until the file changes
    if cooling(cfg, t, runs): return None
    s = settings(cfg)
    why, tok = credit_cap.reserve(cfg, runs or RUNS, t, pace.load(runs or RUNS), today, s["max_budget_usd"])       # #2478: hard daily cap (reserves this run's full budget), plan first while under pace, pause after repeated errors
    if why: note_skip(runs or RUNS, t, why); log(f"[credit_review] #{n}: {why}; this review runs the normal way on the plan"); return None
    key = read_key(key_file(env))
    try: r = run_once(prompt, cwd, model, effort, key, s, query_fn, env)
    except BaseException: credit_cap.release(runs or RUNS, tok); raise
    row = {"ts": int(t), "issue": n, "pr": pr, "model": model, "effort": effort, "status": r["status"], "cost_usd": r.get("cost"),
           "turns": r.get("turns"), "budget_usd": s["max_budget_usd"]}
    for k in ("denied", "read_line"):
        if r.get(k): row[k] = r[k]                                  # #1672: why a run was 'unread' (what the SDK refused, what the READ line said)
    if r["status"] == "error" and r.get("note"):                    # #1952: the cause of an 'error' row, in the ledger and in credit_errors.log
        row["note"] = r["note"]; log_error(f"review #{n}", "error", r["note"], runs, t); log(f"[credit_review] #{n}: error: {r['note'][:200]}")
    ledger(row, runs); credit_cap.release(runs or RUNS, tok)       # the real cost is in the ledger now
    credit_cap.note_run(r["status"], runs or RUNS, t, cfg, alert); credit_cap.check_alarm(cfg, runs or RUNS, t, alert, today)      # #2478
    if r["status"] == "limit":
        note_limit(r.get("note") or "", t, runs, alert, log, phone); return None                 # #1983: the normal way on the plan until the date
    if r["status"] == "credit":
        st = load_state(runs); st["used_up_at"] = int(t); st["used_up_count"] = int(st.get("used_up_count", 0)) + 1; save_state(st, runs)
        raise_stop("credit", STOP["credit"][0], t, runs, phone or alert)
        log(f"[credit_review] #{n}: credit used up; this review runs the normal way on the plan")
        return None
    if r["status"] == "key":
        st = load_state(runs); st["key_bad"] = mark; save_state(st, runs); tell()
        log(f"[credit_review] #{n}: key expired, revoked or invalid; this review runs the normal way on the plan")
        return None
    if r["status"] != "ok":
        log(f"[credit_review] #{n}: {r['status']}; this review runs the normal way on the plan")
        return None
    st = load_state(runs)
    if any(st.get(k) for k in ("used_up_at", "key_bad", "limit_until", "limit_alerted", "stop_sent", "stop_cause")):
        cause = st.get("stop_sent") or st.get("stop_cause")
        for k in ("used_up_at", "key_bad", "limit_until", "limit_alerted", "stop_sent", "stop_parts", "stop_cause"): st.pop(k, None)
        save_state(st, runs)   # the lane works again (a new grant / a new key)
        if cause: close_stop(cause, t, runs)       # #3447: the incident and the card end with the first good run
    line = VERDICT_RE.findall(r["text"])[-1].strip()
    return r["text"], line

def compare(pairs, cfg, env=None, runs=None, query_fn=None, out=print, old_verdict=None):
    """Acceptance 'compared with the current reviewer on a few already reviewed PRs': for each (issue, pr) run the lane read-only and print its
    VERDICT line next to the PR's last recorded one. Prints colours only, posts NOTHING to GitHub, bypasses the cool-down (and says so when the lane is off)."""
    import runner
    why = off_reason(cfg, env)
    if why: out(f"credit_review compare: lane off ({why})"); return []
    s = settings(cfg); key = read_key(key_file(env)); res = []
    for n, pr in pairs:
        model, effort = runner.floors("reviewer", None, None, ())
        why, tok = credit_cap.reserve(cfg, runs or RUNS, time.time(), pace.load(runs or RUNS), None, s["max_budget_usd"])      # #5699: the same caps as a live run
        if why: out(f"#{n} PR {pr}: not run: {why}"); continue
        try:
            r = run_once(runner.api_review_prompt(n, pr, ""), cfg.get("main_checkout", "."), model, effort, key, s, query_fn, env)
            ledger({"ts": int(time.time()), "issue": n, "pr": pr, "model": model, "status": r["status"], "cost_usd": r.get("cost"), "turns": r.get("turns"),
                    "budget_usd": s["max_budget_usd"], "compare": True, **{k: r[k] for k in ("denied", "read_line") if r.get(k)}}, runs)
        finally: credit_cap.release(runs or RUNS, tok)
        new = (VERDICT_RE.findall(r["text"]) or ["(no complete verdict: " + r["status"] + ")"])[-1].strip()
        old = (old_verdict or (lambda p: runner.remote.review_status(p)["line"]))(pr) or "(none recorded)"
        out(f"#{n} PR {pr}: api={new} | current={old} | {'SAME' if new.split()[:2] == old.split()[:2] else 'DIFFERENT'}"); res.append((n, pr, new, old))
    return res

if __name__ == "__main__":      # python3 tools/runner/credit_review.py compare <issue>:<pr> ...   (run it on the PC that holds the key)
    import sys; sys.path.insert(0, str(HERE))
    if len(sys.argv) > 2 and sys.argv[1] == "compare":
        import runner
        compare([tuple(int(x) for x in a.split(":")) for a in sys.argv[2:]], runner.CFG)
    else: print(__doc__)
