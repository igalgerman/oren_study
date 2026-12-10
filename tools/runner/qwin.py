"""#220 Owner questions pop up, for every open owner question (the pinned issue 'Questions for the owner', owner_q.py #193:
worker/reviewer PURPLE/cloud QUESTION:/intake/orchestrator). The watchdog calls tick() every minute.
#368: deterministic, no LLM in the critical path:
  - a new open question -> tick itself writes .runs/questions/<key>.json and starts tools/ask/ask.py detached
    (CREATE_NO_WINDOW; ask.py opens the Hebrew page in the default browser), records the page URL from <key>.log
  - tick reads the page's answer (<key>.answers.json) itself -> answer(): relayed, owner_q answered, page stopped
  - #390 phone, at the SAME time as the page (owner 26 Nov 20:15): NOT from a freshly opened window (Claude Code calls a new
    session 'active' and skips the push). One `hc send` line to a long-lived Remote Control session that is idle (PUSHERS:
    inbox, else orchestrator): send this exact push and write a PUSH-RESULT line (#803: no session records an answer). Busy sessions get nothing; the push waits for the next tick with an idle one.
  - its result is read from that session's screen and logged once in watchdog.log: sent / NOT sent / no result line in
    10 min / no idle session for 10 min (Claude Code skips the push while the owner is active on this PC)
  - #896 the old messenger channel (Telegram) is removed: no reply or button in any message records an answer; the answer channels are the console card, the
    PC page and the chat with the inspector. Alarms use owner_push.py (console notice, else the phone push).
  - first answer wins (page, console card or chat); the other side closes (answer() stops ask.py)
  - never two pages for the same question; at most MAX_WINDOWS questions at once, the rest wait (oldest first)
  - answered elsewhere (gone from the open list) -> ask.py stopped
  - question-* windows are not used any more: a live one (old) is unpinned and closed (#310)
  - the owner is never asked inside a terminal: the push line says no AskUserQuestion (Hebrew shows reversed there, #310)
  - unanswered for 2 h -> one reminder push through the same session
  - #803 third channel, the chat with the inspector: `qwin.py chat-answer <key> "<answer>" --quote "<his exact words>"` runs only when
    its process tree goes back to the live inspector terminal (is_inspector); it writes a bot record `via=inspector-chat`, nothing
    else, and it is in force at once (#1360: final marker right after the record, no undo wait; the tick only retries a missing marker)
    #907: the chain is walked by opening each process, so a shell that Git Bash replaced (exited, still held) does not end
    it; a parent created after its child (a reused pid) or one that cannot be opened ends it.
  - #894 a page that died (crash, kill, 24 h timeout) while its question is open is restarted by tick (backoff 1/2/5/10 min); a question
    "answered" but still open 10 min later gets its page again; `qwin.py page <key>` starts / prints the page (the ping says so);
    a reply that is a question back (ends with '?', names no option) is never an answer: relayed, the question stays open
  - #1301 a merge-ok question (Tier R PR) is card only, EXCEPT while the console is unavailable (merge_ok.console_down: no console.json, console_answers
    off, or 30 min not on the card): then it also gets the page, with exactly its two options; still no phone push, no reminder
Usage: python tools/runner/qwin.py page <key>   (start or show the page of an open question)
Usage: python tools/runner/qwin.py chat-answer <key> "<answer>" --quote "<quote>"   (the old `answer` CLI is gone, #803)
       python tools/runner/qwin.py whoami   (#907 read-only self-test: the chain and the verdict, posts nothing)
"""
import json, os, re, signal, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import runner as R
import owner_q as OQ
import trust
import owner_push as OP
import recover

MAX_WINDOWS = 3
REMIND_S = 2 * 3600
RESULT_S = 600                                        # #390: no PUSH-RESULT / 'Not sent' on the screen in 10 min -> logged once
NO_IDLE_S = 600                                       # #390: no idle pushing session for 10 min -> logged once
PUSHERS = ("inbox", "orchestrator")                   # #390: long-lived Remote Control sessions that send the phone push
IDLE = ("idle", "done")
BACKOFF_S = (60, 120, 300, 600)                       # #894: a dead page is restarted after 1, 2, 5, 10 min (max 1 per question per tick)
CONFIRM_S = 600                                       # #894: "answered" but still open after 10 min (relay not confirmed) -> the page again
STATE = R.RUNS / "qwin.json"
NOPUSH = R.RUNS / "qwin_nopush.json"                  # #1419: sessions that reported the PushNotification tool missing: never chosen for a push
DIR = R.RUNS / "questions"
ASK = (HERE.parent / "ask" / "ask.py").as_posix()
CHAT_STATE = OQ.CHAT_STATE

# swapped by the tests
def _hc(*a, **kw): return R.hc(*a, **kw)
def _gh(*a, **kw):
    with R.ghcache.quick(OQ.QUICK_S): return R.gh(*a, **kw)   # #469: never more than 10 s on GitHub per call
_gh_real = _gh
def _app_post(n, text):
    """#800: App-bot post or queue; a fake `_gh` (tests) is used as the App."""
    with R.ghcache.quick(OQ.LONG_S): return OQ.post_or_queue(n, text,   # #912: answer-record write, longer timeout
          _gh if _gh is not _gh_real else None)
def _run(cmd, **kw): return R.run(cmd, **kw)
def _herdr_ok(): return Path(R.HERDR_APP).exists()
def _spawn(cmd, out, err, env=None):
    """#368: start ask.py detached, no console window; -> pid. #3303: on Windows also BREAKAWAY from the watchdog's job (like slack_io.detach_flags, #2047), so a running page survives a watchdog self-restart."""
    import slack_io
    flags, fallback = slack_io.detach_flags()
    kw = dict(stdin=subprocess.DEVNULL, cwd=str(HERE.parent.parent), start_new_session=os.name != "nt",
              env=({**os.environ, **env} if env else None))
    with open(out, "w", encoding="utf-8") as o, open(err, "w", encoding="utf-8") as e:
        try: return subprocess.Popen(cmd, stdout=o, stderr=e, creationflags=R.no_window() | flags if flags else R.no_window() | (0x200 if os.name == "nt" else 0), **kw).pid
        except OSError:
            if not fallback: raise
            return subprocess.Popen(cmd, stdout=o, stderr=e, creationflags=R.no_window() | fallback, **kw).pid
def _alive(pid):
    """#894: is the page process still running? (reaps our own zombie child first; never signals on Windows)"""
    if not pid: return False
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32; h = k.OpenProcess(0x1000, False, int(pid))
            if not h: return False
            code = ctypes.c_ulong(); ok = k.GetExitCodeProcess(h, ctypes.byref(code)); k.CloseHandle(h)
            return bool(ok) and code.value == 259
        except Exception: return False
    try:
        if os.waitpid(pid, os.WNOHANG)[0] == pid: return False
    except ChildProcessError: pass
    except Exception: return False
    try: os.kill(pid, 0); return True
    except Exception: return False
def _kill(pid):
    try: os.kill(pid, signal.SIGTERM)
    except Exception: pass
def _send_remote(session, text):
    import remote; return remote.send(session, text)

def log(msg):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    with open(R.RUNS / "watchdog.log", "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "qwin: " + msg + "\n")

def load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception: return {}

def save(s):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")

def nopush():
    """#1419: names of the sessions that reported the PushNotification tool missing."""
    try: return set(json.loads(NOPUSH.read_text(encoding="utf-8")))
    except Exception: return set()

def mark_nopush(name, on=True):
    cur = nopush(); cur.add(name) if on else cur.discard(name)
    R.RUNS.mkdir(parents=True, exist_ok=True)
    NOPUSH.write_text(json.dumps(sorted(cur)), encoding="utf-8")

_FLAGS = R.RUNS / "qwin_flags.json"
def st_flag(k):
    try: return bool(json.loads(_FLAGS.read_text(encoding="utf-8")).get(k))
    except Exception: return False
def set_flag(k, v):
    try: d = json.loads(_FLAGS.read_text(encoding="utf-8"))
    except Exception: d = {}
    d[k] = v; R.RUNS.mkdir(parents=True, exist_ok=True); _FLAGS.write_text(json.dumps(d), encoding="utf-8")

TOOL_MISSING = re.compile(r"(?i)no such tool|tool (?:is )?(?:not (?:available|found)|missing|unavailable)|not available in this session|unknown tool|PushNotification (?:is )?(?:not (?:available|found)|missing|unavailable)")

def issue_no(q):
    m = re.match(r"#(\d+)$", OQ.issue_ref(q.get("source") or "") or OQ.issue_ref(q.get("window") or "") or "")
    return int(m[1]) if m else 0

def win_name(q):
    n = issue_no(q)
    return f"question-{n}" if n else f"question-{q['key'][:6]}"

def dedupe(qs):
    """#2096: two open questions of the same gate(s) and the same text show one page: the oldest wins. Pure -> (kept, {kept key: [duplicate keys]})."""
    seen, dup, out = {}, {}, []
    for q in sorted(qs, key=lambda q: q.get("at") or ""):
        sig = (tuple(sorted(q.get("gates") or [])), (q.get("text") or "").strip())
        if q.get("gates") and sig[1] and sig in seen: dup.setdefault(seen[sig], []).append(q["key"]); continue
        seen[sig] = q["key"]; out.append(q)
    keep = {q["key"] for q in out}
    return [q for q in qs if q["key"] in keep], dup

_PAGED = R.RUNS / "qwin_paged.json"
def paged():
    """#2096: keys that already had their page (kept after the entry is closed): a key gets its page once."""
    try: return set(json.loads(_PAGED.read_text(encoding="utf-8")))
    except Exception: return set()
def mark_paged(k, on=True):
    cur = paged(); cur.add(k) if on else cur.discard(k)
    R.RUNS.mkdir(parents=True, exist_ok=True); _PAGED.write_text(json.dumps(sorted(cur)), encoding="utf-8")

def ask_page():
    """#2562: config ask_page (default true). false = no local page, no question-* window, no PC phone push; answers (qwin.answer, owner_q.py) still work."""
    return bool(R.CFG.get("ask_page", True))

_PAGE_ANS = R.RUNS / "qwin_page_answers.json"
def count_page_answer(now=None):
    """#2562: remember when an answer arrived through the page (timestamps only, no text)."""
    now = time.time() if now is None else now
    try: ts = json.loads(_PAGE_ANS.read_text(encoding="utf-8"))
    except Exception: ts = []
    ts = [t for t in ts if now - t < 7 * 86400] + [now]
    R.RUNS.mkdir(parents=True, exist_ok=True); _PAGE_ANS.write_text(json.dumps(ts), encoding="utf-8")
def page_answers(now=None, hours=24, runs=None):
    """#2562: number of answers that came through the page in the last `hours` h."""
    now = time.time() if now is None else now
    try: ts = json.loads(((runs / "qwin_page_answers.json") if runs else _PAGE_ANS).read_text(encoding="utf-8"))
    except Exception: return 0
    return sum(1 for t in ts if now - t < hours * 3600)

def plan(open_qs, ts, st, now, down=(), paged=()):
    """Pure: -> (start, close, remind). open_qs: open questions oldest first; ts: herdr terminals; st: {key: {name, since, reminded}}.
    start = questions that get their page + push now; close = keys answered elsewhere; remind = keys pushed, unanswered 2 h (once).
    paged (#2096): keys whose page was already shown and closed: not started again.
    down (#1301): keys of merge-ok questions whose owner console is unavailable: only these get a page (no push, see tick)."""
    keys = {q["key"] for q in open_qs}
    close = [k for k in st if k not in keys]
    remind = [k for k in st if k in keys and st[k].get("via") and now - st[k]["since"] >= REMIND_S and not st[k].get("reminded")]
    busy = {st[k]["name"] for k in st if k in keys and not st[k].get("answered") and not is_note(st[k]) and not is_merge_ok(st[k])}   # #368: its page is waiting
    start = []
    for q in open_qs:
        if q["key"] in st or q["key"] in paged: continue    # one window per question, ever (no duplicates after a restart either; #2096: not after its page was closed)
        if is_merge_ok(q):                              # #904: card only; #1301: the PC page only while the console is unavailable
            if q["key"] in down: start.append(q)        # #1363: it neither takes nor waits for a regular window slot
            continue
        if is_note(q): start.append(q); continue        # #696: a notice has no page and takes no slot
        name = win_name(q)
        if name in busy or len(busy) >= MAX_WINDOWS: continue   # waits: same issue's earlier question, or 3 windows open
        busy.add(name); start.append(q)
    return start, close, remind

def leftovers(ts):
    """#310/#390: live question-* windows. None is opened any more (the push goes through PUSHERS), so every one is old."""
    return sorted({t["name"] for t in ts if t.get("state") == "live" and (t.get("name") or "").startswith("question-")})

def close_window(name):
    pin(name, False); _hc("kill", name, timeout=30); _hc("rm", name, timeout=30)

def split_options(text):
    """'question? 1) a 2) b' -> ('question?', ['a', 'b']); no numbered options -> (text, [])."""
    parts = re.split(r"\s*(?<!\d)\b(\d)[.)]\s+", (text or "").strip())
    nums = parts[1::2]
    if len(nums) >= 2 and nums == [str(i) for i in range(1, len(nums) + 1)]:
        return parts[0].strip(), [o.strip() for o in parts[2::2]]
    return (text or "").strip(), []

def headline(q):
    """#699: ('one Hebrew line', options, details): the first line of the question; everything else is details (hidden under 'עוד')."""
    first, _, rest = (q.get("text", "") or "").strip().partition("\n")
    text, opts = split_options(first)
    return text, opts, rest.strip()

def page_data(q):
    """#368: the Hebrew page (tools/ask) for one question: the options as buttons (+ own answer), else a free answer.
    #699: one line first, the details collapsed under 'עוד'."""
    text, opts, rest = headline(q)
    if is_merge_ok(q): import merge_ok as MOK; opts = [MOK.OK, MOK.LATER]    # #1363: always exactly the two options, even when the text does not parse
    item = {"id": "a", "text": text, "options": opts, "other": not is_merge_ok(q)} if opts else {"id": "a", "text": text, "free": True}   # #1301: a merge-OK page has exactly its two options
    if rest: item["details"] = rest
    return {"title": "שאלה ממערכת המשחק", "intro": "בחר תשובה ולחץ שלח.", "questions": [item]}

def reopen_hint(q):
    """#894: how to get the page back when it is gone."""
    return f"\nהדף נסגר? python tools/runner/qwin.py page {q['key']}" if q.get("key") else ""

def push_text(q):
    """#368: the exact phone push: the question, numbered options, how to answer."""
    text, opts, _ = headline(q)
    return text + "".join(f"\n{i}. {o}" for i, o in enumerate(opts, 1)) + (
        "\nענה במספר בצ'אט, או בדף שנפתח בדפדפן" if opts else "\nענה בצ'אט, או בדף שנפתח בדפדפן") + reopen_hint(q)

def question_back(text, q_text):
    """#894: a reply that is a question back (ends with '?' and names no option) is never an answer."""
    t = (text or "").strip()
    if not t.endswith(("?", "\uff1f")): return False
    opts = split_options(q_text)[1]
    low = t.lower()
    if any(o.lower().replace("(מומלץ)", "").strip() and o.lower().replace("(מומלץ)", "").strip() in low for o in opts): return False
    return not any(n.isdigit() and 1 <= int(n) <= len(opts) for n in re.findall(r"\d+", t))

def relay_question_back(key, q_text, text, src=""):
    """#894: not an answer: no record, no gate; the orchestrator/inspector get it as a follow-up question; the question stays open."""
    for who in ("orchestrator", "inspector"):
        _hc("send", who, R.one_line(f"OWNER FOLLOW-UP QUESTION (not an answer; the question {src or key} stays open, its page stays live): "
            f"{(q_text or '')[:200]} -> owner asks back: {text}"), timeout=30)
    log(f"{key}: the reply is a question back, not an answer (relayed, question stays open)")

def is_merge_ok(e):
    """#904: a merge-ok question (Tier R PR): the owner card only - no page, no phone push, no reminder (the daily to-do reminder counts it)."""
    import merge_ok; return merge_ok.is_merge_ok(e.get("text"))

def merge_ok_console_down(q, now):
    """#1301: why the owner console cannot carry this open merge-ok question ('' = it can; merge_ok.console_down). Lazy import: console_mirror imports this module."""
    import merge_ok as MOK
    try:
        import console_mirror as CM
        cm = CM._load()
        carded, asked = q["key"] in (cm.get("carded") or []), CM._ms(q.get("at"))
        if asked is not None and cm.get("pushed_at"): asked = max(asked, cm["pushed_at"] * 1000)   # #1363: the 30 min count from the last good mirror
    except Exception as ex: log(f"merge_ok_console_down({q.get('key')}): {ex!r}: counted as not carded"); carded, asked = False, None
    return MOK.console_down(_console_conf_ok(), bool(R.CFG.get("console_answers", False)), carded, None if asked is None else asked / 1000, now)

def is_note(e):
    """#632: not a question (nothing to answer): ai-observer notes, 'PR #n waits for your merge'."""
    return (e.get("source") or "").startswith("ai-observer") or bool(re.match(r"PR #\d+ waits for your merge", e.get("text") or ""))

def push_message(q):
    """#390: the ONE line a long-lived idle session gets (hc send): push this text, report. #803: no session records an answer."""
    return R.one_line(
        f"PHONE PUSH (owner-q:{q['key']}, #390): send ONE PushNotification with exactly this text: {R.one_line(push_text(q))} "
        f"-- Right after it, write one line: PUSH-RESULT <key> ok, or PUSH-RESULT <key> failed <the reason the tool gave>. "
        "The owner answers on the console card, on the page, or in the chat with the inspector (never record an answer yourself). "
        "Never ask him inside the terminal (no AskUserQuestion: Hebrew shows reversed there). Then go on with your own work.")

OPEN_FAILS = [0]   # #842: count of pages that could not open; the watchdog backs off while it grows

def start_page(q, browser=True):
    """#368: write <key>.json and start ask.py ourselves -> pid (0 = could not start).
    #3303: browser=False (every automatic restart): the page runs but opens no browser tab (ASK_NO_BROWSER); the first start and `qwin.py page` open one."""
    DIR.mkdir(parents=True, exist_ok=True)
    base = DIR / q["key"]
    (DIR / f"{q['key']}.json").write_text(json.dumps(page_data(q), ensure_ascii=False), encoding="utf-8")
    try: return _spawn([sys.executable, ASK, (DIR / f"{q['key']}.json").as_posix(), "--timeout-min", "1440"],
                       str(base) + ".out", str(base) + ".log", **({} if browser else {"env": {"ASK_NO_BROWSER": "1"}}))
    except Exception as e: OPEN_FAILS[0] += 1; log(f"could not start ask.py for {q['key']}: {e}"); return 0

def page_url(key):
    try: return next((l.strip() for l in (DIR / f"{key}.log").read_text(encoding="utf-8").splitlines() if l.startswith("http")), "")
    except Exception: return ""

def page_answer(key):
    """The page's answer (ask.py wrote <key>.answers.json) or None."""
    try: a = json.loads((DIR / f"{key}.answers.json").read_text(encoding="utf-8")).get("answers", {}).get("a")
    except Exception: return None
    if a is None: return None
    return ", ".join(map(str, a)) if isinstance(a, list) else str(a)

def pin(name, on):
    info = {}
    for line in reversed((_hc("get", name, "--json", timeout=30)[1] or "").strip().splitlines()):
        try: info = json.loads(line); break
        except ValueError: continue
    if info.get("address") and _herdr_ok():
        _run([R.HERDR_APP, "do", "terminal.pin", "--terminal", info["address"], "--pinned", "true" if on else "false"], timeout=30)
    return info.get("address", "")

def new_entry(q, now):
    name = win_name(q)
    return {"name": name, "since": now, "source": q.get("source", ""), "issue": issue_no(q), "text": q.get("text", ""),
            "gates": q.get("gates", []), "pid": 0 if is_note(q) else start_page(q), "last_start": now, "restarts": 0}

def restart_page(key, e, now, why, by_hand=False):
    """#894: the page again (old answers file dropped, new URL read from the new log); logged once.
    #3303: an automatic restart never starts anything with ask_page = false and never opens a browser tab; only `qwin.py page` (by_hand) opens one."""
    if not by_hand and not ask_page(): return
    try: (DIR / f"{key}.answers.json").unlink()
    except OSError: pass
    (DIR / f"{key}.closed").unlink(missing_ok=True); e.pop("closed", None)
    e["pid"] = start_page({"key": key, "text": e.get("text", "")}, browser=by_hand); e["last_start"] = now; e["page"] = ""
    e["restarts"] = max(e.get("restarts", 0), 0) + 1
    log(f"{e['name']}: page restarted for {key} ({why}; pid {e['pid']})")

def keep_page_alive(key, e, now):
    """#894: an open, unanswered question always has a live page: dead -> restarted with backoff 1, 2, 5, 10 min.
    #2096: except a page the owner closed (ask.py left <key>.closed): it stays closed until `qwin.py page <key>` asks for it by hand."""
    if not ask_page(): return                            # #3303: no page is kept alive or restarted, also for entries that already exist
    if e.get("closed") or (DIR / f"{key}.closed").exists() and not _alive(e.get("pid")):
        if not e.get("closed"): e["closed"] = True; log(f"{e['name']}: the owner closed the page of {key}: not reopened (qwin.py page {key} brings it back)")
        return
    if _alive(e.get("pid")):
        if now - e.get("last_start", e["since"]) >= BACKOFF_S[-1]: e["restarts"] = 0     # it lived: start the backoff over
        return
    n = e.get("restarts", 0)
    if now - e.get("last_start", e["since"]) >= BACKOFF_S[min(n, len(BACKOFF_S) - 1)]:
        restart_page(key, e, now, "it was not running")

def page_cmd(key, now=None):
    """#894: `qwin.py page <key>`: start the page of an open question, or print the URL of the live one. -> (rc, message)"""
    now = time.time() if now is None else now
    qs = OQ.open_list()
    if qs is None: return 1, "cannot read the open questions now: try again"
    q = next((q for q in qs if q["key"] == key), None)
    if not q: return 1, f"no open question {key}"
    st = load(); e = st.get(key)
    if e is None: e = st[key] = new_entry(q, now); log(f"{e['name']}: page started for {key} by hand (pid {e['pid']})")
    elif not _alive(e.get("pid")): e["answered"] = False; e.pop("answered_at", None); restart_page(key, e, now, "asked by hand", by_hand=True)
    save(st)
    for _ in range(50):
        if page_url(key): break
        time.sleep(0.1)
    return 0, page_url(key) or "page starting: run the command again in a few seconds"

def tick(ts, now=None):
    """One watchdog pass: start pages and their phone pushes together, read the answers, remind, check push results."""
    now = time.time() if now is None else now
    qs = OQ.open_list()
    if qs is None:                                        # #2096: unreadable: nothing changes (no restart, no new page); the cause is logged
        log("open list could not be read (GitHub read failed or refused): no page opened, none restarted this tick"); return
    qs, _dups = dedupe(qs)                                # #2096: one page per gate decision
    st = load()
    for k in paged() - {q["key"] for q in qs}: mark_paged(k, False)      # #2096: a question that is gone is forgotten
    down = {q["key"] for q in qs if is_merge_ok(q) and merge_ok_console_down(q, now)}      # #1301
    start, close, remind = plan(qs, ts, st, now, down, paged())
    if not ask_page(): start = [q for q in start if is_note(q)]     # #2562: no page, no window, no phone push; notices have none anyway
    for k, e in list(st.items()):                                           # #1363: console back: the PC page goes, unless the owner already tapped it
        if k in {q["key"] for q in qs} and is_merge_ok(e) and k not in down and not e.get("answered") and page_answer(k) is None and k not in close:
            close.append(k); mark_paged(k, False)           # #1363: closed for the console, not by an answer: the PC page may come back
    for name in leftovers(ts):
        close_window(name); log(f"{name}: old question window closed (#390: the push goes through {'/'.join(PUSHERS)})")
    for k in close:
        e = st.pop(k)
        if e.get("pid") and _alive(e["pid"]): _kill(e["pid"])               # answered (confirmed closed) or elsewhere: the page goes too
        log(f"{e['name']}: answered, closed")
    for q in start:                                       # #368: the page, started by python itself
        name, key = win_name(q), q["key"]
        st[key] = new_entry(q, now); mark_paged(key)
        log(f"{name}: page started for {key} (pid {st[key]['pid']})")
    skip = nopush()                                   # #1419: a session without the PushNotification tool is not chosen again
    idle = [t["name"] for n in PUSHERS if n not in skip for t in ts if t.get("name") == n and t.get("state") == "live" and t.get("status") in IDLE]
    if all(n in skip for n in PUSHERS):               # #1419: nobody can push: said once; the page and the console card still carry the question
        if not st_flag("no_pusher"):
            set_flag("no_pusher", True)
            log("no session can send a phone push (" + "/".join(PUSHERS) + " report the PushNotification tool missing): the owner question page and console card carry the question")
            _hc("send", "orchestrator", "ALARM (phone push, #1419): no control session has the PushNotification tool, so owner questions get no phone push. "
                "Check why the tool is missing in the Remote Control sessions; the question page and console card still work.", timeout=30)
    elif st_flag("no_pusher"): set_flag("no_pusher", False)
    cs_chat = load_chat()
    for key, e in st.items():
        if is_note(e): continue
        if e.get("answered") and "answered_at" not in e: e["answered_at"] = now
        if (cs_chat.get(key) or {}).get("final"): e["answered"] = True; continue    # #2096: a chat answer is in force: never a page again
        if e.get("answered") and now - e["answered_at"] >= CONFIRM_S:     # #894: answered, but still open: the relay did not close it
            e["answered"] = False; e.pop("answered_at", None); e["restarts"] = 0
            if not _alive(e.get("pid")): restart_page(key, e, now, "answered but still open")
        if e.get("answered"): continue                  # #696: a notice: no page, no push, nothing to answer
        if not e.get("page") and page_url(key): e["page"] = page_url(key); log(f"{e['name']}: page at {e['page']}")
        a = page_answer(key)
        if a is not None and (load().get(key) or {}).get("answered"):     # #2679: a CLI answer was saved after this tick loaded its state: already relayed, no second note
            e["answered"] = True; e["answered_at"] = now; continue
        if a is not None:                                 # #368: the page answered: relay it ourselves
            if answer(key, a, from_page=True).get("question_back"):
                e["restarts"] = -1                          # a question back: the page (it exited) comes back at once, backoff over
                if not _alive(e.get("pid")): restart_page(key, e, now, "question back, not an answer")
                else: (DIR / f"{key}.answers.json").unlink(missing_ok=True)
            else:
                e["answered"] = True; e["answered_at"] = now; count_page_answer(now); log(f"{e['name']}: answered on the page")
                continue
        keep_page_alive(key, e, now)
        if e.get("via") or is_merge_ok(e): continue       # #1301: a merge-ok page has no phone push, no reminder (the daily to-do list counts it)
        if not idle:                                      # #390: busy sessions get nothing; next tick
            if now - e["since"] >= NO_IDLE_S and not e.get("no_idle"):
                e["no_idle"] = True; log(f"{e['name']}: no idle session ({'/'.join(PUSHERS)}) for {NO_IDLE_S // 60} min: phone push not sent yet, only the page has the question")
            continue
        via = idle.pop(0)                                 # one push per session per tick
        if _hc("send", via, push_message({"key": key, "text": e.get("text", "")}), timeout=30)[0] == 0:
            e["via"], e["pushed"] = via, now; log(f"{e['name']}: phone push for {key} handed to {via}")
    for k in remind:
        e = st[k]
        if e.get("answered") or e.get("via") not in idle: continue    # its session busy: next tick
        idle.remove(e["via"])
        if _hc("send", e["via"], "WATCHDOG REMINDER: 2 hours without an answer. " + push_message({"key": k, "text": e.get("text", "")}), timeout=30)[0] == 0:
            e["reminded"] = True; log(f"{e['name']}: 2 h reminder via {e['via']}")
    check_pushes(st, now)
    chat_tick(st, qs, now)                                # #803/#1360: finish a chat answer whose final marker is missing
    save(st)

def push_result(screen, key):
    """#390: -> 'ok' / 'failed' / None from the pushing session's screen, after the last request for this key."""
    seg = (screen or "").split(f"owner-q:{key}")[-1] if f"owner-q:{key}" in (screen or "") else ""
    if "Not sent" in seg or re.search(rf"PUSH-RESULT {re.escape(key)} failed", seg): return "failed"
    if re.search(rf"PUSH-RESULT {re.escape(key)} ok", seg): return "ok"
    return None

def check_pushes(st, now=None):
    """#390: read each push's result on its session's screen; say it in watchdog.log once per question."""
    now = time.time() if now is None else now
    for e in st.values():
        if not e.get("via") or e.get("answered") or e.get("not_sent") or e.get("push_ok"): continue
        r = push_result(_hc("read", e["via"], "--lines", "80", timeout=30)[1], next(k for k, v in st.items() if v is e))
        if r == "failed" and TOOL_MISSING.search(_hc("read", e["via"], "--lines", "80", timeout=30)[1] or ""):   # #1419: not a busy session: it cannot push at all
            key, via = next(k for k, v in st.items() if v is e), e.pop("via"); e.pop("pushed", None)
            mark_nopush(via)
            log(f"{e['name']}: {via} has no PushNotification tool: not chosen for phone pushes again; the question goes to another session")
        elif r == "failed":
            e["not_sent"] = True
            log(f"{e['name']}: phone push NOT sent by {e['via']} (Claude Code: owner active in that terminal); the browser page "
                "and the console card have the question")
        elif r == "ok":
            mark_nopush(e["via"], False) if e["via"] in nopush() else None
            e["push_ok"] = True; log(f"{e['name']}: phone push sent by {e['via']}")
        elif now - e.get("pushed", now) >= RESULT_S and not e.get("no_result"):
            e["no_result"] = True; log(f"{e['name']}: no push result from {e['via']} in {RESULT_S // 60} min")

def session_of(n):
    try: return json.loads((R.RUNS / str(n) / "remote.json").read_text(encoding="utf-8")).get("session", "")
    except Exception: pass
    rc, out = _gh("issue", "view", str(n), "--json", "comments")
    try: bodies = [c.get("body", "") for c in trust.only(json.loads(out).get("comments", []))] if rc == 0 else []
    except ValueError: bodies = []
    return next((m[0].rsplit("/", 1)[-1] for b in reversed(bodies) for m in [re.search(r"https://claude\.ai/code/session_\w+", b or "")] if m), "")

def answer(key, text, from_page=False, records=True, via="", repo=""):
    """Relay the owner's answer: comment on the source issue, ANSWERED in the questions issue, tell the orchestrator,
    and a cloud worker (remote-<n>) gets it in its session. -> dict of what was done.
    #977: `repo` = the question's own repo (a console project): the record, the gates and ANSWERED go there, nowhere else."""
    with OQ.in_repo(repo): return _answer(key, text, from_page, records, via)

def _twins(key):
    """#2096: the other open questions of the same gate decision as `key` (same gates, same text), whichever of them dedupe kept."""
    qs = OQ.open_list() or []
    kept, dups = dedupe(qs)
    group = next(([k, *ds] for k, ds in dups.items() if key == k or key in ds), [])
    return [k for k in group if k != key]

def _answer(key, text, from_page, records, via):
    other = OQ.repo_now() != R.REPO                      # #977: no window, page, Telegram or cloud session belongs to another repo's question
    st = {} if other else load()
    qt = (st.get(key) or {}).get("text") or next((q.get("text", "") for q in OQ.open_list() or [] if q["key"] == key), "")
    if question_back(text, qt):                          # #894: never an answer: no record, no ANSWERED, no gate
        relay_question_back(key, qt, text, (st.get(key) or {}).get("source", "")); return {"question_back": True}
    info = st.get(key) or next(({"source": q.get("source", ""), "issue": issue_no(q), "text": q.get("text", ""),
                                      "gates": q.get("gates", [])}
                                     for q in OQ.open_list() or [] if q["key"] == key), {})
    n, src, done = info.get("issue", 0), info.get("source", ""), {}
    if n and records: done["issue"] = _app_post(n, OQ.answer_body(key, text, via))      # #800: the record is written only by the App bot; queued when it cannot
    for g in [g for g in info.get("gates", []) if g != n and records]:     # #630: the record also on each issue the question gates
        done.setdefault("gates", {})[g] = _app_post(g, OQ.answer_body(key, text, via))
    twins = [] if other else _twins(key)                 # #2096: read BEFORE the mark: open_list drops an answered key and then no twin is found
    done["answered"] = OQ.mark_answered(key, text)
    for d in twins: OQ.mark_answered(d, text)            # one record per gate decision: its duplicates (same gate, same text) are closed with it
    resumes = not other and src.startswith("remote-") and n and R.where_of(n) == "remote"   # #135: runner-managed: the watchdog resumes the session from the issue comment
    if not other and src.startswith("remote-") and n and not resumes:
        s = session_of(n)
        done["remote"] = bool(s) and _send_remote(s, f"OWNER ANSWER to your QUESTION on #{n}: {text}\nContinue the issue with this answer.").get("ok", False)
    _hc("send", "orchestrator", f"OWNER ANSWERED (question window, {src or key}{', repo ' + OQ.repo_now() if other else ''}): {info.get('text', '')[:200]} -> {text}\n"
        + ("The runner resumes the cloud session with it (#135). " if resumes else "The cloud session got it (remote.py send). " if done.get("remote") else f"Relay it to {src or 'the asker'} (hc send / the menu option). ")
        + "Unpark the issue if it was parked.", timeout=30)
    if not other and info.get("pid") and not from_page and not info.get("answered"):
        _kill(info["pid"]); done["stopped"] = True            # #368: the chat won: the page (ask.py) goes
    if key in st: st[key]["answered"] = True; save(st)
    return done

# ---------- #803: the inspector chat channel ----------
def load_chat():
    try: return json.loads(CHAT_STATE.read_text(encoding="utf-8"))
    except Exception: return {}

def save_chat(c):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    CHAT_STATE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")

def _norm(p): return str(p or "").replace("\\", "/").rstrip("/").lower()

def _term_pid(t):
    fg = t.get("foreground") if isinstance(t.get("foreground"), dict) else {}
    return fg.get("pid") or t.get("foreground_pid") or t.get("pid")

def _term_cwd(t):
    fg = t.get("foreground") if isinstance(t.get("foreground"), dict) else {}
    return t.get("cwd") or fg.get("cwd") or ""

def is_inspector(chain_pids, terminals, inspector_dir):
    """Pure (#803): True only when exactly ONE live terminal has the control role inspector, its foreground is `claude` with
    `--remote-control oren-inspector` in the inspector folder, and that claude pid is in the caller's parent chain.
    terminals None (herdr unreadable) or anything else -> False."""
    if not terminals: return False
    ins = [t for t in terminals if t.get("state", "live") == "live" and recover.control_role(t) == "inspector"]
    if len(ins) != 1: return False
    t = ins[0]; a = recover._argv(t)
    if not a or not re.match(r"claude(\.exe|\.cmd)?$", re.split(r"[\\/]", a[0])[-1].lower()): return False
    if not any(x == "--remote-control" and a[i + 1] == "oren-inspector" for i, x in enumerate(a[:-1])): return False
    if _norm(_term_cwd(t)) != _norm(inspector_dir): return False
    pid = _term_pid(t)
    return bool(pid) and pid in set(chain_pids or [])

def walk_chain(start, query, limit=32):
    """Pure (#907): the parent chain from `start` -> [(pid, info)], info = query(pid) = {'ppid', 'ctime', ...} or None.
    It goes through a parent that has exited but is still held by its own parent (Git Bash replaces a shell that way, and a
    snapshot of running processes misses it). It stops at a parent that cannot be opened, at a missing creation time, and
    at a parent created after its child (a reused pid). At most `limit` steps."""
    out, seen, pid, child_ct = [], set(), start, None
    while pid and len(out) < limit and pid not in seen:
        info = query(pid)
        if not info or not info.get("ctime"): break
        if child_ct is not None and not info["ctime"] < child_ct: break
        out.append((pid, info)); seen.add(pid); child_ct, pid = info["ctime"], info.get("ppid")
    return out

def _proc(pid):
    """Windows: {'ppid','ctime','alive','name'} for a pid, also for an exited process that is still held; None when it
    cannot be opened. ppid is the pid of the process that created it (NtQueryInformationProcess), ctime its creation time."""
    import ctypes
    from ctypes import wintypes
    class PBI(ctypes.Structure):
        _fields_ = [("ExitStatus", ctypes.c_void_p), ("PebBaseAddress", ctypes.c_void_p), ("AffinityMask", ctypes.c_void_p),
                    ("BasePriority", ctypes.c_void_p), ("UniqueProcessId", ctypes.c_void_p), ("InheritedFromUniqueProcessId", ctypes.c_void_p)]
    k, nt = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k.OpenProcess.restype, k.OpenProcess.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    nt.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p]
    nt.NtQueryInformationProcess.restype = ctypes.c_long
    h = k.OpenProcess(0x1000, False, pid)                     # PROCESS_QUERY_LIMITED_INFORMATION
    if not h: return None
    try:
        pbi = PBI()
        if nt.NtQueryInformationProcess(h, 0, ctypes.byref(pbi), ctypes.sizeof(pbi), None) != 0: return None
        c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
        if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)): return None
        code = wintypes.DWORD(); k.GetExitCodeProcess(h, ctypes.byref(code))
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        name = buf.value.replace("\\", "/").split("/")[-1] if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
        return {"ppid": pbi.InheritedFromUniqueProcessId or 0, "ctime": (c.dwHighDateTime << 32) | c.dwLowDateTime,
                "alive": code.value == 259, "name": name}
    finally: k.CloseHandle(h)

def _chain_info(limit=32):
    """Our own parent chain [(pid, info)] on Windows; [] elsewhere or on any failure."""
    if os.name != "nt": return []
    try: return walk_chain(os.getpid(), _proc, limit)
    except Exception: return []

def chain_pids(limit=32):
    """Our own parent-process chain on Windows (pids, walk_chain over _proc); [] elsewhere or on any failure."""
    return [p for p, _ in _chain_info(limit)]

def live_terminals():
    """hc ls --json, then hc get <t> --json for each live terminal -> list of merged dicts, or None when herdr is unreadable."""
    rc, out = _hc("ls", "--json", timeout=30)
    if rc: return None
    rows = None
    for line in reversed((out or "").strip().splitlines()):
        try: rows = json.loads(line).get("terminals"); break
        except (ValueError, AttributeError): continue
    if rows is None: return None
    res = []
    for r in rows:
        if r.get("state", "live") != "live": continue
        d = {}
        for line in reversed((_hc("get", r.get("address") or r.get("name") or "", "--json", timeout=30)[1] or "").strip().splitlines()):
            try: d = json.loads(line); break
            except ValueError: continue
        res.append({**r, **d})
    return res

def _inspector_dir(): return Path(R.MAIN_CHECKOUT).parent
def _chain(): return chain_pids()

def whoami():
    """#907 read-only self-test: the caller's parent chain, the inspector terminal herdr shows, and the verdict chat-answer
    would give. It posts nothing, sends nothing and writes no log line. -> (0 inspector / 1 not, text)"""
    chain, ts, d = _chain_info(), live_terminals(), _inspector_dir()
    lines = ["parent chain (pid name parent):"]
    lines += [f"  {p} {i.get('name') or '?'} {i.get('ppid')}{'' if i.get('alive', True) else ' (exited)'}" for p, i in chain]
    ins = [t for t in ts or [] if t.get("state", "live") == "live" and recover.control_role(t) == "inspector"]
    lines.append("herdr: unreadable" if ts is None else "inspector terminals: " + (", ".join(
        f"{t.get('address') or t.get('name')} pid {_term_pid(t)} cwd {_term_cwd(t)}" for t in ins) or "none"))
    lines.append(f"inspector folder: {d}")
    ok = is_inspector([p for p, _ in chain], ts, d)
    lines.append("verdict: INSPECTOR (chat-answer would run)" if ok else "verdict: NOT the inspector (chat-answer would refuse)")
    return (0 if ok else 1), "\n".join(lines)

def refuse(why):
    log(f"chat-answer REFUSED: {why}")
    OP.send("תשובה מהצ'אט נדחתה: ניסיון מסשן אחר (לא האינספקטור). לא נרשם כלום.")   # #896: console notice, else the phone push
    return 1

CHAT_BUDGET_S = 25   # #2229: the whole chat-answer waits at most this on GitHub (open read + every record write); a write that does not fit is queued (post_or_queue)

def chat_answer(key, text, quote):
    """#803: the inspector records the owner's chat answer: one bot record per issue, nothing else. -> (exit code, message).
    #2229: one shared GitHub budget for the whole call (each read/write used to wait up to 60 s: ~7 calls hung past the 180 s timeout)."""
    with R.ghcache.quick(CHAT_BUDGET_S): return _chat_answer(key, text, quote)

def _chat_answer(key, text, quote):
    quote = R.redact((quote or "").strip())
    if not quote or len(quote) > 500: return 2, "--quote is required (1-500 characters: the owner's exact words)"
    if not is_inspector(_chain(), live_terminals(), _inspector_dir()): refuse("the caller is not the inspector"); return 1, "refused: not the inspector"
    ql = OQ.open_list()
    if ql is None:                                       # #2229: GitHub slow/refused: the watchdog's own entry for this question (kept locally) still says which issues get the record
        e = load().get(key)
        if not e or e.get("answered"): return 2, "unreadable, retry: GitHub could not be read (this is not 'no open question')"   # #2093
        ql = [{"key": key, "gates": e.get("gates", []), "text": e.get("text", ""), "window": f"#{e['issue']}" if e.get("issue") else ""}]
    info = next(({"issue": issue_no(q), "gates": q.get("gates", []), "text": q.get("text", ""), "window": q.get("window", "")} for q in ql if q["key"] == key), None)
    if not info: return 1, f"no open question {key}"
    if is_merge_ok(info):                                # #1299: the answer is one of the two options; his own words stay in the quote
        import merge_ok as MOK
        text = (text or "").strip()
        if text not in (MOK.OK, MOK.LATER): return 1, f"refused: a merge-OK question takes only the exact option '{MOK.OK}' or '{MOK.LATER}' (his own words go in --quote)"
    elif question_back(text, info["text"]): relay_question_back(key, info["text"], text); return 1, "that is a question back, not an answer: relayed, the question stays open"
    body = OQ.chat_answer_body(key, text, quote)
    for n in dict.fromkeys([info["issue"], *info["gates"]]):
        if n: _app_post(n, body)
    cs = load_chat(); c = cs[key] = {"answer": text, "quote": quote, "seen": 0, "name": f"question-{info['issue']}" if info["issue"] else f"question-{key[:6]}", "issue": info["issue"],
                                     "gates": info["gates"], "merge_ok": is_merge_ok(info),
                                     "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}   # #2965: when the owner answered (the gate picks the latest answer by time); #1360: in force at once; a new answer replaces an old (undone) entry
    e = load().get(key) or {"name": c["name"], "issue": info["issue"], "gates": info["gates"], "text": info["text"]}
    finalize(key, e, c, 0); save_chat(cs)
    log(f"chat answer recorded for {key} (in force at once)")
    if OQ.queued_keys() & {key}: return 0, "recorded: in force at once (GitHub record queued, flush_pending posts it)"   # #2229
    return 0, "recorded: in force at once"

def _issues_of(e): return [n for n in dict.fromkeys([e.get("issue", 0), *e.get("gates", [])]) if n]

def _post_all(e, text):
    for n in _issues_of(e): _app_post(n, text)

def _find_chat(e):
    """The chat answer on the question's issues (bot-written, #800) -> {key: {'answer','quote','final','undo'}}."""
    out = {}
    for n in _issues_of(e):
        for k, v in OQ.chat_states(OQ.comments(n) or []).items():
            o = out.setdefault(k, {"answer": v["answer"], "quote": v.get("quote", ""), "final": False, "undo": False})
            o["final"] |= v["final"]; o["undo"] |= v["undo"]
    return out

def finalize(key, e, c, now):
    """The chat answer is in force: final marker, then what answer() does (ANSWERED, relay, page stopped), `✓ נכנסה לתוקף`."""
    _post_all(e, f"<!-- owner-answer-final:{key} -->")
    answer(key, c["answer"], records=False); e["answered"] = True
    c["final"] = True
    log(f"{e['name']}: chat answer in force for {key}")

def _console_conf_ok():
    """#1221: is there a usable console.json (url + push_key)? Lazy import: console_mirror imports this module."""
    try:
        import console_mirror as CM
        return CM.conf() is not None
    except Exception: return False

def chat_tick(st, qs, now):
    """#803/#1360 watchdog pass: a recorded chat answer is in force at once; this only finishes one whose final marker could not be written
    when it was recorded (retry). A question answered elsewhere never gets its chat answer in force."""
    cs, open_keys = load_chat(), {q["key"] for q in qs}
    for k in [k for k in cs if k not in open_keys or (st.get(k) or {}).get("answered") and not cs[k].get("final")]: cs.pop(k)
    ents = dict(st)                                      # #1299: merge-ok questions are card only (no watchdog entry): walk them from the open list
    for q in qs:
        if q["key"] not in ents and is_merge_ok(q):
            ents[q["key"]] = {"name": win_name(q), "issue": issue_no(q), "gates": q.get("gates", []), "text": q.get("text", "")}
    for key, e in ents.items():
        if e.get("answered") or key not in open_keys or is_note(e): continue
        found = _find_chat(e).get(key)
        if not found or found["undo"] or (cs.get(key) or {}).get("undo"): continue   # #1360: an answer the owner undid (before #1360) stays undone
        c = cs.setdefault(key, {"answer": found["answer"], "quote": found.get("quote", ""), "seen": now, "name": e.get("name", key),
                                "issue": e.get("issue", 0), "gates": e.get("gates", []), "merge_ok": is_merge_ok(e)})
        if c.get("final"): continue
        finalize(key, e, c, now)
    save_chat(cs)

def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) >= 1 and argv[0] == "answer":
        print("refused: the owner's answer is recorded on the console card, on the page, or with `chat-answer` by the inspector (#803)"); return 2
    if len(argv) >= 3 and argv[0] == "chat-answer":
        quote = argv[argv.index("--quote") + 1] if "--quote" in argv[:-1] else ""
        rc, msg = chat_answer(argv[1], argv[2], quote); print(msg); return rc
    if argv[:1] == ["whoami"]:
        rc, msg = whoami(); print(msg); return rc
    if len(argv) == 2 and argv[0] == "page":
        rc, msg = page_cmd(argv[1]); print(msg); return rc
    print(__doc__); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
