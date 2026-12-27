#!/usr/bin/env python3
"""#3353 `ROY REQUEST <id> DO <task> "<owner words>"`: the verified Dot id may start an owner worker (owner_task.py start --via dot), the same as the owner's
request to the inspector (#2649), but ONLY while the owner's private switch `<private folder>/dot/relay_owner_order` is on, and only under its daily cap.
The switch is a small json {"on": true, "daily_cap": N}; no file, unreadable or "on" not true = off. The owner turns it on with the ready script
tools/owner_scripts/3321_dot_powers.py (--undo = off again); no agent runs it.
  do(text, ...) -> ('ok', receipt line) | ('no', reason). Refused (reason in the thread, ONE audit line without the text, no worker): wrong sender, switch off,
  no task / no quote, a hard-stop word in the task (dot_ops.hard_stop: money, secrets, settings, merge, approvals ...), cap reached.
  tick(...) -> the result line (PR link, or why it stopped) in the same thread when the worker ends; each record is posted once.
The worker keeps its hard stops, opens a PR and never merges; owner-only areas and Tier R still reach the owner card. Docs: docs/agents/dot-protocol.md ('DO')."""
import contextlib, hashlib, json, re, sys, time
from pathlib import Path
try: import fcntl
except ImportError: fcntl = None            # Windows PC: msvcrt lock below
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dot_ops as D, tiers as TI
import spam_gate as SG

SWITCH = "dot/relay_owner_order"           # in the private folder
DEFAULT_CAP = 3
RESULT_AFTER = 3 * 86400                   # no result line after this long: one line saying so, the record is dropped
QUOTE = re.compile(r'(.*\S)\s+(?:"([^"]*)"|“([^”]*)”)', re.S)
# #3353 DO-only deny words (plain words for settings / approvals / gates), on top of dot_ops.hard_stop
DO_DENY = re.compile(r"(?i)(\bsettings?\b|\bapprov\w*|\bgates?\b|\bowner[- ]?(merge|order|q)\b|\bsign[- ]?off\b|\bswitch\b|\bauthori[sz]\w*|הגדרות|הגדרה|אישור|לאשר|אשר\b|שער אישור)")
# Hebrew hard stops for DO, wider than dot_ops.DENY (also a bare 'pay' / 'secret'): money, secrets, permissions, force push, merge
DO_DENY_HE = re.compile(r"(תשלום|לשלם|שלם\b|חשבונית|רכישה|לקנות|כרטיס אשראי|סיסמ|טוקן|מפתח ?api|מפתח סודי|סודי|הרשאות|הרשאה|דחיפה בכוח|מיזוג|למזג|למרג|מרג'|מרג\b)", re.I)
USAGE = 'usage: DO <task> "<the owner\'s words>"'

def _path(home, name): return TI.home(home) / name

def switch(home=None):
    """-> (on, daily_cap). Anything unexpected is off."""
    try: d = json.loads(_path(home, SWITCH).read_text(encoding="utf-8"))
    except (OSError, ValueError): return False, 0
    if not isinstance(d, dict) or d.get("on") is not True: return False, 0
    cap = d.get("daily_cap", DEFAULT_CAP)
    return (True, cap) if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 0 else (False, 0)

def dot_id(home=None):
    """The one verified Dot account (dot_id, else roy_id) from the private folder; '' when none."""
    i = TI.ids(home); return i.get("dot") or i.get("roy") or ""

def _day(now): return time.strftime("%Y-%m-%d", time.localtime(now))

def used(home, now):
    try: d = json.loads(_path(home, "dot/relay_owner_order_count.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return 0
    return d.get("n", 0) if isinstance(d, dict) and d.get("day") == _day(now) and isinstance(d.get("n"), int) else 0

def _count(home, now):
    p = _path(home, "dot/relay_owner_order_count.json"); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"day": _day(now), "n": used(home, now) + 1}), encoding="utf-8")

def relay_ok(user, home=None, now=None, task=None, quote=None, thread=None):
    """'' when the author `user` of an owner_task start --via dot --relay-switch may stand for the owner's request (fast_path.owner_order_ok), else why not.
    The SAME gate as do(): switch, verified Dot id, forbidden list on the task, daily cap, and the quote must be one the bridge verified as the owner's own message (do() records it)."""
    now = time.time() if now is None else now
    on, cap = switch(home)
    if not on: return "the Dot owner-order switch (dot/relay_owner_order) is off"
    if not user or user != dot_id(home): return "author is not the verified Dot id"
    if not (task or "").strip(): return "no task text to check against the forbidden list"
    k = forbidden(task)
    if k: return f"forbidden request ({k})"
    v = _verified(home).get(str(thread or ""))
    if not isinstance(v, dict) or v.get("q") != _qh(quote) or now - float(v.get("at", 0)) > 3600: return "the quote is not verified as the owner's own message"
    if quote_used(home, quote, now): return "this owner quote already started a worker (one quote = one worker)"
    if used(home, now) >= cap: return f"the Dot owner-order daily cap ({cap}) is reached"
    return ""

USED_FILE = "dot/relay_owner_order_used.json"      # quote hash -> time it started a worker: one owner quote starts at most ONE worker
USED_KEEP = 86400

@contextlib.contextmanager
def _lock(home):
    """One lock for the check-and-spend of a quote and of the daily cap, so two parallel requests cannot both pass."""
    p = _path(home, "dot/relay_owner_order.lock"); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a+b") as f:
        if fcntl: fcntl.flock(f, fcntl.LOCK_EX)
        else:
            import msvcrt
            while True:
                try: f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1); break
                except OSError: time.sleep(0.05)
        try: yield
        finally:
            if fcntl: fcntl.flock(f, fcntl.LOCK_UN)
            else: f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

def _used_quotes(home, now):
    try: d = json.loads(_path(home, USED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return {k: v for k, v in d.items() if isinstance(v, (int, float)) and now - v < USED_KEEP} if isinstance(d, dict) else {}

def quote_used(home, quote, now): return _qh(quote) in _used_quotes(home, now)

def _spend_quote(home, quote, now):
    d = _used_quotes(home, now); d[_qh(quote)] = now
    p = _path(home, USED_FILE); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")

def _qh(quote): return hashlib.sha256(" ".join(str(quote or "").split()).encode("utf-8")).hexdigest()[:16]

def forbidden(task):
    """'' or the kind of the forbidden request in the task text: dot_ops hard stops + the DO-only plain-word deny list. ONE check for every start path."""
    kind = D.hard_stop("dot_do", {"task": task or ""})
    if kind: return kind
    if DO_DENY.search(task or ""): return "plain-word settings/approval/gate"
    return "plain-word hard stop (hebrew)" if DO_DENY_HE.search(task or "") else ""

def _verified(home): 
    try: d = json.loads(_path(home, "dot/relay_owner_order_verified.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _mark_verified(home, thread, quote, now):
    d = {k: v for k, v in _verified(home).items() if isinstance(v, dict) and now - float(v.get("at", 0)) < 3600}
    d[str(thread)] = {"q": _qh(quote), "at": now}
    p = _path(home, "dot/relay_owner_order_verified.json"); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")

def _unmark_verified(home, thread):
    d = _verified(home)
    if d.pop(str(thread), None) is not None:
        _path(home, "dot/relay_owner_order_verified.json").write_text(json.dumps(d), encoding="utf-8")

def thread_keys(home=None):
    """'<channel>:<thread>' (normalised like the bridge's dot_threads) of every started DO worker still waiting for its result line: the bridge lets these replies through."""
    return {re.sub(r"[^A-Z0-9]", "", str(r.get("channel") or "")[:16]) + ":" + re.sub(r"[^0-9.]", "", str(r.get("thread") or "")[:24]) for r in pending(home).values() if isinstance(r, dict)}

def pending(home=None):
    try: d = json.loads(_path(home, "dot/relay_owner_order_pending.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _save_pending(home, d):
    p = _path(home, "dot/relay_owner_order_pending.json"); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")

def _audit(rid, result, why, home, now):
    """One line: when, the request id, the result word, the reason word. Never the task or the quote."""
    p = _path(home, "audit/dot_do.jsonl"); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f: f.write(json.dumps({"at": now, "rid": str(rid)[:40], "result": result, "why": why}) + "\n")

def parse(text):
    """-> (task, quote, '') or (None, None, why)."""
    t = " ".join((text or "").split())
    if not t: return None, None, USAGE
    m = QUOTE.fullmatch(t)
    if not m: return None, None, "no owner quote: the owner's own words must be in quotes after the task. " + USAGE
    task, quote = m[1].strip(), " ".join((m[2] if m[2] is not None else m[3]).split())
    if not quote: return None, None, "no owner quote: the quoted owner words are empty. " + USAGE
    if not task: return None, None, USAGE
    return task, quote, ""

def _link(n):
    try:
        import projects as P
        return f"https://github.com/{P.get('infra')['repo']}/issues/{n}"
    except Exception: return f"#{n}"

def _started(rc, out):
    """The issue number (a string) of owner_task's OWN start line, else None. rc 0: 'owner worker #N started ...'. rc!=0 with an issue made: 'issue #N made but ...' or
    'owner worker #N is running ...' (the runner picks it up). Any other text (e.g. file.py's 'issue not created (2): duplicate of #M') is no start."""
    rx = r"owner worker #(\d+) started" if rc == 0 else r"(?:issue #(\d+) made but|owner worker #(\d+) is running)"
    for ln in (out or "").splitlines():
        m = re.match(rx, ln.strip())
        if m: return next(g for g in m.groups() if g)
    return None

QUOTE_MIN_WORDS = 3      # a one-word quote like yes never authorizes a start

def do(text, rid="", sender=None, channel=None, thread=None, home=None, clock=time.time, alarm=None, run=None, owner_said=None):
    """-> ('ok', receipt) | ('no', reason). Order: sender, switch, parse, forbidden, verified owner message, cap, start.
    owner_said(quote) -> True only when the BRIDGE found the owner's own typed message (from the last 10 minutes) with these words (never the Dot's text); None = not verified = refused."""
    now = clock(); run = run or D._run; alarm = alarm or (lambda m: SG.send_via(D._run, "inspector", "[dot>inspector] " + m))
    def no(why, kind="refused", word=None):
        _audit(rid, kind, word or why.split(":")[0][:60], home, now); return "no", why
    if not sender or sender != dot_id(home): return no("refused: the sender is not the verified Dot id", word="wrong sender")
    on, cap = switch(home)
    if not on: return no("refused: the Dot owner-order switch is off (the owner turns it on with his script)", word="switch off")
    task, quote, why = parse(text)
    if why: return no("refused: " + why, word="no quote" if "quote" in why else "usage")
    kind = forbidden(task)
    if kind:
        if not kind.startswith("plain-word"): import dot_exec as X; X._alarm_once("do_" + kind, alarm, home, now)      # an English hard stop alarms the inspector once
        _audit(rid, "denied", "hard stop " + kind, home, now); return "no", D.DENIED_MSG.format(kind=kind.replace("plain-word ", ""))
    if not channel or not thread: return no("refused: no thread to answer in", word="no thread")
    if len(quote.split()) < QUOTE_MIN_WORDS: return no(f"refused: the quote is too short (at least {QUOTE_MIN_WORDS} words of the owner's own message)", word="quote too short")
    if " ".join(task.split()).lower() not in quote.lower(): return no("refused: the quote must contain the task text word for word (the task must be the owner's own recent message)", word="quote lacks task")
    try: said = bool(owner_said and owner_said(quote))
    except Exception: said = False
    if not said: return no("refused: no verified owner message from the last 10 minutes with these words (the quote must be the owner's own message, not text the Dot wrote)", word="quote not verified")
    with _lock(home):      # check and spend under one lock: the cap is a hard limit and a quote starts at most one worker
        if quote_used(home, quote, now): return no("refused: this owner quote already started a worker (one quote = one worker)", word="quote used")
        if used(home, now) >= cap: return no(f"refused: the Dot owner-order daily cap ({cap}) is reached; try tomorrow", word="cap reached")
        _mark_verified(home, thread, quote, now)
        cmd = [sys.executable, str(HERE / "owner_task.py"), "start", "--via", "dot", "--relay-switch", f"--user={sender}", f"--thread={thread}",
               f"--order-thread={thread}", f"--quote={quote}", "--", task]
        rc, out = run(cmd, 180)
        line = " ".join((out or "").split())
        n = _started(rc, out)
        if not n:
            _unmark_verified(home, thread)      # #3918: no start = the verified record must not stay valid for the side path
            _audit(rid, "failed", f"rc {rc}", home, now); return "no", "refused: " + (line[-200:] or f"the worker did not start (rc {rc})")
        _count(home, now)      # an issue exists (also when owner_task says rc!=0, e.g. the tab did not open and the runner picks it up): it counts and its result is posted
        _spend_quote(home, quote, now)
        p = pending(home); p[n] = {"channel": channel, "thread": thread, "rid": rid, "at": now}; _save_pending(home, p)
    _audit(rid, "started", f"issue {n}" + (f" rc {rc}" if rc else ""), home, now)
    return "ok", line[:300] + " | " + _link(n)

def _fetch(n):
    """-> (state, the last RESULT:/VERDICT: line of the issue's comments) or None when GitHub does not answer."""
    import projects as P
    g = f"repos/{P.get('infra')['repo']}/issues/{n}"
    rc, out = D._run(["gh", "api", g])
    try: iss = json.loads(out) if rc == 0 else None
    except ValueError: iss = None
    if not isinstance(iss, dict): return None
    page = max(1, -(-int(iss.get("comments") or 0) // 100))
    rc, out = D._run(["gh", "api", f"{g}/comments?per_page=100&page={page}"])
    try: cs = json.loads(out) if rc == 0 else None
    except ValueError: cs = None
    if not isinstance(cs, list): return None
    import trust
    line = ""
    for c in trust.only(cs):      # #5925 the repo is public: only the owner's and the bot's lines count
        for x in str((c or {}).get("body") or "").splitlines():
            if re.match(r"\s*(RESULT|VERDICT):", x): line = x.strip()
    return iss.get("state", "open"), line

def _post(channel, thread, text):
    rc, _ = D._run([sys.executable, str(HERE / "slack_io.py"), "reply", "--channel", channel, "--thread", thread, "--text", text, "--as", "inspector"], 60)
    return rc in (0, 3)          # 3 = not verified: it may still arrive, so it counts as posted

def tick(home=None, now=None, fetch=None, post=None):
    """One pass over the started workers: an ended one (a RESULT line, or its issue closed) gets ONE result line in its request thread; after 3 days with
    nothing, one line saying so. A failed post or fetch keeps the record for the next pass. -> how many lines were posted. Never raises."""
    now = time.time() if now is None else now; fetch = fetch or _fetch; post = post or _post; n_posted = 0
    try:
        p = pending(home)
        for n, rec in sorted(p.items()):
            try:
                r = fetch(n)
                if r is None: continue
                state, line = r
                if line: text = f"owner worker #{n} ended: {line[:300]}"
                elif state == "closed": text = f"owner worker #{n} ended: the issue is closed with no result line, see {_link(n)}"
                elif now - float(rec.get("at", now)) > RESULT_AFTER: text = f"owner worker #{n}: no result after 3 days, see {_link(n)}"
                else: continue
                if post(rec["channel"], rec["thread"], f"FACTORY INFO {rec['rid']} {text}"): del p[n]; n_posted += 1
            except Exception: continue
        _save_pending(home, p) if n_posted else None
    except Exception: pass
    return n_posted

if __name__ == "__main__":
    print(f"{tick()} result line(s) posted")
