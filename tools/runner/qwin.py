"""Owner questions: how an answer is recorded and relayed (#220, #608, #803). #875: no PC page, no question window, no phone push: nothing opens by itself.
The owner answers on the console card, on the panel (not built yet, #3313), or in the chat with the inspector.
  - `answer()` relays an answer from the console (console_mirror pulls the D1 row): record on the asking issue (App bot only), ANSWERED in the questions issue,
    the orchestrator told, a cloud worker gets it in its session. First answer wins.
  - #803 the chat with the inspector: `qwin.py chat-answer <key> "<answer>" --quote "<his exact words>"` runs only when its process tree goes back to the live
    inspector terminal (is_inspector); it writes a bot record `via=inspector-chat`, nothing else, and it is in force at once (#1360: final marker right after
    the record; the tick only retries a missing marker). #907: the chain is walked by opening each process, so a shell that Git Bash replaced (exited, still
    held) does not end it; a parent created after its child (a reused pid) or one that cannot be opened ends it.
  - #875, #4488 a merge-ok question (Tier R PR) is answered on the console card or in the inspector chat, console up or down (`merge_ok.WHERE`): the chat takes
    only the two exact options. There is no page fallback any more (it replaced #1301's).
  - #4488 a standing approval for named tasks: `qwin.py chat-standing "<issues>" --quote "<his exact words>" --question "<what he was asked>"` (`--revoke` instead of --question; inspector only, local
    private file): a PR whose every issue is named counts as approved while no merge card is up for it; a changed scope does not. #6493: it ends after 7 days or when a task closes.
  - a reply that is a question back (ends with '?', names no option) is never an answer: relayed, the question stays open
  - #4959 fast: chat-answer finds the card in the open list (a cached one is fine; GitHub too slow -> the watchdog's own entry), checks a merge card against the
    cached PR state, writes the local record (in force at once: the gate reads it, #2634) and QUEUES every GitHub post; at most FG_BUDGET_S on GitHub, no post.
    The next watchdog loop posts the queue (owner_q.flush_pending) and then does the relay (qwin.tick -> chat_flush: ANSWERED, orchestrator, cloud session).
  - #5406 a merge card he answered 'not now' takes one LATER chat yes for the same head (key or PR number; never from the console, never re-asked).
Usage: python tools/runner/qwin.py chat-answer <key>[,<key>...] "<answer>" --quote "<quote>"
       python tools/runner/qwin.py chat-standing "<issues, like 61,62>" --quote "<quote>" (--question "<question>" | --revoke)
       python tools/runner/qwin.py whoami   (#907 read-only self-test: the chain and the verdict, posts nothing)
"""
import atomic_io as AW
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import runner as R
import owner_q as OQ
import trust
import owner_push as OP
import recover

STATE = R.RUNS / "qwin.json"
CHAT_STATE = OQ.CHAT_STATE
STANDING_STATE = OQ.STANDING_STATE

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
def _send_remote(session, text, n=None):
    import remote, starts
    try: return remote.send(session, text, n=n)   # #3674: an agent run, counted for the task
    except starts.LimitHit as e: return {"ok": False, "error": f"LIMIT: {e}"}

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

def issue_no(q):
    m = re.match(r"#(\d+)$", OQ.issue_ref(q.get("source") or "") or OQ.issue_ref(q.get("window") or "") or "")
    return int(m[1]) if m else 0

def win_name(q):
    n = issue_no(q)
    return f"question-{n}" if n else f"question-{q['key'][:6]}"      # a label for logs and the chat state; no window carries it any more

def dedupe(qs):
    """#2096: two open questions of the same gate(s) and the same text are one: the oldest wins. Pure -> (kept, {kept key: [duplicate keys]})."""
    seen, dup, out = {}, {}, []
    for q in sorted(qs, key=lambda q: q.get("at") or ""):
        sig = (tuple(sorted(q.get("gates") or [])), (q.get("text") or "").strip())
        if q.get("gates") and sig[1] and sig in seen: dup.setdefault(seen[sig], []).append(q["key"]); continue
        seen[sig] = q["key"]; out.append(q)
    keep = {q["key"] for q in out}
    return [q for q in qs if q["key"] in keep], dup

HE_LETTERS = "אבגדהוזחט"

def split_options(text):
    """'question? 1) a 2) b' -> ('question?', ['a', 'b']); no numbered options -> (text, []).
    #4442: Hebrew letters count too ('א) a ב) b' or '(א) a (ב) b'), in order from א."""
    t = (text or "").strip()
    parts = re.split(r"\s*(?<!\d)\b(\d)[.)]\s+", t)
    nums = parts[1::2]
    if len(nums) >= 2 and nums == [str(i) for i in range(1, len(nums) + 1)]:
        return parts[0].strip(), [o.strip() for o in parts[2::2]]
    parts = re.split(r"(?:^|(?<=\s))\(?([" + HE_LETTERS + r"])[.)]\s+", t)
    lets = parts[1::2]
    if len(lets) >= 2 and lets == list(HE_LETTERS[:len(lets)]):
        return parts[0].strip(), [o.strip() for o in parts[2::2]]
    return t, []

def _lines_options(rest):
    """#4442: choices one per line ('א) x', '1. x', 'אפשרות א: x', 'Option A: x') -> (details without them, options); fewer than two in order -> (rest, [])."""
    pick, keep = [], []
    for ln in rest.split("\n"):
        m = re.match(r"\s*(?:\(?(\d|[" + HE_LETTERS + r"])[.)]|(?:אפשרות|option)\s+(\d|[" + HE_LETTERS + r"A-Za-z])\s*[:.)-])\s*(\S.*)$", ln, re.I)
        if m: pick.append(((m.group(1) or m.group(2)).lower(), m.group(3).strip()))
        else: keep.append(ln)
    ks = [k for k, _ in pick]
    ok = len(ks) >= 2 and (ks == [str(i) for i in range(1, len(ks) + 1)] or ks == list(HE_LETTERS[:len(ks)]) or ks == list("abcdefgh"[:len(ks)]))
    if not ok: return rest, []
    return "\n".join(keep).strip(), [o for _, o in pick]

def headline(q):
    """#699: ('one Hebrew line', options, details): the first line of the question; everything else is details. The console card shows it (console_mirror)."""
    first, _, rest = (q.get("text", "") or "").strip().partition("\n")
    text, opts = split_options(first)
    rest = rest.strip()
    if not opts: rest, opts = _lines_options(rest)
    return text, [o.rstrip(",;،؛ ") for o in opts], rest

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
        _hc("send", who, R.one_line(f"OWNER FOLLOW-UP QUESTION (not an answer; the question {src or key} stays open): "
            f"{(q_text or '')[:200]} -> owner asks back: {text}"), timeout=30)
    log(f"{key}: the reply is a question back, not an answer (relayed, question stays open)")

def is_merge_ok(e):
    """#904: a merge-ok question (Tier R PR): answered on the console card or in the inspector chat (#875); the daily to-do reminder counts it."""
    import merge_ok; return merge_ok.is_merge_ok(e.get("text"))

def is_note(e):
    """#632: not a question (nothing to answer): ai-observer notes, 'PR #n waits for your merge'."""
    return (e.get("source") or "").startswith("ai-observer") or bool(re.match(r"PR #\d+ waits for your merge", e.get("text") or ""))

def tick(ts=None, now=None):
    """One watchdog pass (#875: only this): the chat answers. A recorded chat answer whose final marker is missing is finished; entries of questions that
    are gone are dropped. No page, no window, no phone push. `ts` (the herdr terminals) is kept for the watchdog's call and not used."""
    now = time.time() if now is None else now
    qs = OQ.open_list()
    if qs is None:                                        # #2096: unreadable: nothing changes; the cause is logged
        log("open list could not be read (GitHub read failed or refused): nothing changed this tick"); return
    qs, _dups = dedupe(qs)                                # #2096: one entry per gate decision
    st = load()
    for k in [k for k in st if k not in {q["key"] for q in qs}]: st.pop(k)
    chat_tick(st, qs, now)                                # #803/#1360/#4959: chat answers in force, then their relay; chat_tick saves st BEFORE the relay (#4973)

def session_of(n):
    try: return json.loads((R.RUNS / str(n) / "remote.json").read_text(encoding="utf-8")).get("session", "")
    except Exception: pass
    rc, out = _gh("issue", "view", str(n), "--json", "comments")
    try: bodies = [c.get("body", "") for c in trust.only(json.loads(out).get("comments", []))] if rc == 0 else []
    except ValueError: bodies = []
    return next((m[0].rsplit("/", 1)[-1] for b in reversed(bodies) for m in [re.search(r"https://claude\.ai/code/session_\w+", b or "")] if m), "")

def answer(key, text, records=True, via="", repo=""):
    """Relay the owner's answer: comment on the source issue, ANSWERED in the questions issue, tell the orchestrator,
    and a cloud worker (remote-<n>) gets it in its session. -> dict of what was done.
    #977: `repo` = the question's own repo (a console project): the record, the gates and ANSWERED go there, nowhere else."""
    with OQ.in_repo(repo): return _answer(key, text, records, via)

def _twins(key):
    """#2096: the other open questions of the same gate decision as `key` (same gates, same text), whichever of them dedupe kept."""
    qs = OQ.open_list() or []
    kept, dups = dedupe(qs)
    group = next(([k, *ds] for k, ds in dups.items() if key == k or key in ds), [])
    return [k for k in group if k != key]

def _answer(key, text, records, via):
    other = OQ.repo_now() != R.REPO                      # #977: no cloud session belongs to another repo's question
    st = {} if other else load()
    qt = (st.get(key) or {}).get("text") or next((q.get("text", "") for q in OQ.open_list() or [] if q["key"] == key), "")
    if question_back(text, qt):                          # #894: never an answer: no record, no ANSWERED, no gate
        relay_question_back(key, qt, text, (st.get(key) or {}).get("source", "")); return {"question_back": True}
    info = st.get(key) or next(({"source": q.get("source", ""), "issue": issue_no(q), "text": q.get("text", ""),
                                      "gates": q.get("gates", [])}
                                     for q in OQ.open_list() or [] if q["key"] == key), {})
    n, src, done = info.get("issue", 0), info.get("source", ""), {}
    card = OQ.card_text(key, info.get("text", "") or qt)                             # #5701: read before the entry changes
    unclear = bool(info.get("gates")) and not OQ.answer_kind(text, card)
    if records:                                          # #3399: every recorded answer is ONE owner_answer journal event: key + channel only (never the text)
        try: import journal_events; journal_events.on_owner_answer(R.RUNS, key, via)
        except Exception: pass
    if n and records: done["issue"] = _app_post(n, OQ.answer_body(key, text, via, card))      # #800: the record is written only by the App bot; queued when it cannot
    for g in [g for g in info.get("gates", []) if g != n and records]:     # #630: the record also on each issue the question gates
        done.setdefault("gates", {})[g] = _app_post(g, OQ.answer_body(key, text, via, card))
    twins = [] if other else _twins(key)                 # #2096: read BEFORE the mark: open_list drops an answered key and then no twin is found
    done["answered"] = OQ.mark_answered(key, text)
    for d in twins: OQ.mark_answered(d, text)            # one record per gate decision: its duplicates (same gate, same text) are closed with it
    resumes = not other and src.startswith("remote-") and n and R.where_of(n) == "remote"   # #135: runner-managed: the watchdog resumes the session from the issue comment
    if not other and src.startswith("remote-") and n and not resumes:
        s = session_of(n)
        done["remote"] = bool(s) and _send_remote(s, f"OWNER ANSWER to your QUESTION on #{n}: {text}\nContinue the issue with this answer.", n=n).get("ok", False)
    _hc("send", "orchestrator", f"OWNER ANSWERED (console or chat, {src or key}{', repo ' + OQ.repo_now() if other else ''}): {info.get('text', '')[:200]} -> {text}\n"
        + ("The runner resumes the cloud session with it (#135). " if resumes else "The cloud session got it (remote.py send). " if done.get("remote") else f"Relay it to {src or 'the asker'} (`msg.py send` / the menu option). ")
        + (f"UNCLEAR ANSWER (#5701): no yes, no no and no option of the card, so it opens no gate of {', '.join(f'#{g}' for g in info['gates'])}. Never act on it as a yes: "
           + (f"ask him in the chat; the inspector records his clear answer on this same card (qwin.py chat-answer {key}). " if is_merge_ok(info) else "ask him ONE clear yes/no card with --gates (docs/agents/flow-owner-questions.md). ")
           if unclear else "Unpark the issue if it was parked."), timeout=30)
    if not other:                                        # remembered for owner_q.answered_elsewhere (an answer in another channel whose record is not on GitHub yet)
        st.setdefault(key, {"name": win_name({**info, "key": key}), "issue": n, "source": src, "text": info.get("text", ""), "gates": info.get("gates", [])})["answered"] = True; save(st)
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
    if not a: return False
    exe = re.split(r"[\\/]", a[0])[-1].lower()
    if not re.match(r"claude(\.exe|\.cmd)?$", exe): return False
    if not any(x == "--remote-control" and re.fullmatch(re.escape(recover.RC_PREFIX) + r"inspector(-\d{4}-\d{4})?", a[i + 1]) for i, x in enumerate(a[:-1])): return False
    if _norm(_term_cwd(t)) != _norm(inspector_dir): return False
    pid = _term_pid(t)
    return bool(pid) and pid in set(chain_pids or [])

def walk_chain(start, query, limit=32, same_tick=False):
    """Pure (#907): the parent chain from `start` -> [(pid, info)], info = query(pid) = {'ppid', 'ctime', ...} or None.
    It goes through a parent that has exited but is still held by its own parent (Git Bash replaces a shell that way, and a
    snapshot of running processes misses it). It stops at a parent that cannot be opened, at a missing creation time, and
    at a parent created after its child (a reused pid). At most `limit` steps.
    same_tick (Linux, #5318): a parent of the same creation time counts: the clock there has 10 ms steps, and the kernel always names a live parent."""
    out, seen, pid, child_ct = [], set(), start, None
    while pid and len(out) < limit and pid not in seen:
        info = query(pid)
        if not info or not info.get("ctime"): break
        if child_ct is not None and not (info["ctime"] < child_ct or same_tick and info["ctime"] == child_ct): break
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

def _proc_linux(pid):
    """#5318: the same facts from /proc (ctime = seconds since boot); None when the process is gone."""
    import procs
    r = procs.row(pid)
    return r and {"ppid": r["ppid"], "ctime": r["start"], "alive": True, "name": r["name"]}

def _chain_info(limit=32):
    """Our own parent chain [(pid, info)]; [] on any failure."""
    try: return walk_chain(os.getpid(), _proc if os.name == "nt" else _proc_linux, limit, same_tick=os.name != "nt")
    except Exception: return []

def chain_pids(limit=32):
    """Our own parent-process chain (pids, walk_chain); [] on any failure."""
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
def _on_codex(): import codex_role; return codex_role.on_codex("inspector", R.RUNS)

def chat_block():
    """The one check of who may act as the inspector, with no message or log: '' = may, 'codex' (#6177: the inspector runs on Codex) or 'caller' (not the live inspector). Also used by tap_card.py (#6506)."""
    if _on_codex(): return "codex"
    return "" if is_inspector(_chain(), live_terminals(), _inspector_dir()) else "caller"

def _not_inspector():
    """Why the caller may not record an answer of the owner's chat ('' = it may): chat_block(), with the refusal logged and told."""
    why = chat_block()
    if why == "codex":
        import role_switch; log(f"chat-answer REFUSED: {role_switch.NO_ANSWER}"); return f"refused: {role_switch.NO_ANSWER}"
    if why: refuse("the caller is not the inspector"); return "refused: not the inspector"
    return ""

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
    ok = not _on_codex() and is_inspector([p for p, _ in chain], ts, d)
    lines.append("verdict: INSPECTOR (chat-answer would run)" if ok else "verdict: NOT the inspector (chat-answer would refuse)")
    return (0 if ok else 1), "\n".join(lines)

def refuse(why):
    log(f"chat-answer REFUSED: {why}")
    OP.send("תשובה מהצ'אט נדחתה: ניסיון מסשן אחר (לא האינספקטור). לא נרשם כלום.")   # #896: console notice, else the phone push
    return 1

FG_BUDGET_S = 2.5    # #4959: a chat answer waits at most this on GitHub in all (a card or PR state not in a cache); no post (was 25 s, #2229). Measured with gh slow: whole call ~4 s
CACHE_OK_S = 900     # #4959: the open-card list and the PR state may come from a cache up to this old (our own writes make it fresh; the merge gate still checks the head)
BG_BUDGET_S = 120    # #4959: the tick's chat_flush (posts + relay) waits at most this on GitHub; what is left stays queued for the next loop
RELAY_STUCK_S = 600  # #4959: a relay started this long ago and still not done (that tick died mid-way) is done again by the next tick
def FINAL(key): return f"<!-- owner-answer-final:{key} -->"

def split_keys(keys): return [k for k in re.split(r"[\s,]+", keys or "") if k]

def chat_answer(keys, text, quote):
    """#803: the inspector records the owner's chat answer: one bot record per issue, nothing else. -> (exit code, message).
    #4959: `keys` = one card key or several ('k1,k2'), one answer for all; the local record is in force at once, every GitHub post is queued for the watchdog."""
    with R.ghcache.quick(FG_BUDGET_S), OQ.cache_age(CACHE_OK_S): return _chat_answer(split_keys(keys), text, quote)

def _chat_answer(keys, text, quote):
    if not (quote or "").strip(): return 2, "--quote is required (1-500 characters: the owner's exact words)"
    if not keys: return 2, "a question key is required"
    if no := _not_inspector(): return 1, no
    rc, out, ql = 0, [], OQ.open_list()                   # #4959: one read (or cache hit) for all the keys
    for k in keys:
        r = _record(k, text, quote, "inspector-chat", ql)
        rc = rc or r[0]; out.append(r[1] if len(keys) == 1 else f"{k}: {r[1]}")
    return rc, "; ".join(out)

def chat_flush(keys=None):
    """#4959: the GitHub half of a chat answer, run by the watchdog's qwin.tick: post the queued records of these keys (owner_q.flush_answers, App only, #800;
    the loop's flush_pending usually posted them already), then the relay of each answer that is due. Anything not done stays queued for the next loop."""
    gh = _gh if _gh is not _gh_real else None         # a fake `_gh` (tests) is used as the App, as in _app_post
    with R.ghcache.quick(BG_BUDGET_S):
        try: OQ.flush_answers(gh, keys)
        except Exception as ex: log(f"chat_flush: posting failed ({ex!r}); flush_pending retries")
        _relay_due(keys)
    return 0

def _relay_due(keys=None, now=None):
    """#4959: what answer() does after the records (ANSWERED, twins, orchestrator, cloud session) for each final chat answer whose relay is due (or was started
    RELAY_STUCK_S ago and never finished). Claimed first ('started'), so two ticks (a second watchdog, a hand-run tick) do not both do it."""
    now = time.time() if now is None else now
    cs = load_chat()
    due = [k for k, c in cs.items() if (keys is None or k in keys) and isinstance(c, dict) and c.get("final")
           and (c.get("relay") == "due" or c.get("relay") == "started" and now - c.get("relay_at", 0) > RELAY_STUCK_S)]
    for k in due:
        cs = load_chat(); c = cs.get(k)
        if not c: continue
        c["relay"], c["relay_at"] = "started", now; save_chat(cs)
        st = load()
        if k not in st:                                   # the tick dropped the entry (a queued key is not in the open list): _answer reads the card from it
            st[k] = {"name": c.get("name", k), "issue": c.get("issue", 0), "gates": c.get("gates", []), "text": c.get("text", ""), "answered": True}; save(st)
        try: answer(k, c["answer"], records=False)
        except Exception as ex: log(f"{k}: relay failed ({ex!r}); the tick retries it after {RELAY_STUCK_S // 60} min"); continue
        cs = load_chat()
        if k in cs: cs[k]["relay"] = "done"; save_chat(cs)

PERMISSION_WORDS = re.compile(r"(?i)(permiss|allow|deny|denied|settings|\.claude|sandbox|auto[- ]?mode|bypass|הרשא|הרשה|רשאי|מורשה|היתר|הגדרות|חסימ)")      # #4713: fail closed, any wording near permissions / settings / rules
CHANNELS = ("inspector", "dot", "app", "console")

def _open_cards():
    """The open cards: the open list (#4959: a cached one is fine), else the watchdog's own entries (local); None when neither can be read."""
    ql = OQ.open_list()
    if ql is not None: return ql
    st = load()
    return [{"key": k, "issue": e.get("issue", 0), "gates": e.get("gates", []), "text": e.get("text", ""), "window": f"#{e['issue']}" if e.get("issue") else ""}
            for k, e in st.items() if isinstance(e, dict) and not e.get("answered")] or None

def norm_ref(ref):
    """#4713: ONE normal form of a ref (spaces and every leading # dropped), used by the all-check and by resolve_ref."""
    return re.sub(r"^[\s#]+", "", (ref or "").strip()).strip()

def resolve_ref(ref, ql):
    """#4713: the owner's ref -> the open card keys: a card key, a PR number ('4595' or '#4595' or a PR url) or 'all' (every open merge-OK card, recommended yes). -> list of keys."""
    r = norm_ref(ref)
    if r.lower() == "all": return [q["key"] for q in ql if is_merge_ok(q) and not PERMISSION_WORDS.search(q.get("text", ""))]
    m = re.search(r"/pull/(\d+)", r) or re.fullmatch(r"(\d+)", r)
    if m:
        import merge_ok as MOK
        n = int(m[1]); return [q["key"] for q in ql if is_merge_ok(q) and (MOK.mark_of(q.get("text", "")) or (None,))[0] == n]
    return [q["key"] for q in ql if q["key"] == r]

def owner_answer(channel, ref, text, quote, verified=False):
    """#4713 THE one owner-answer function: the inspector chat, the Dot, the Claude app (connector) and the console all end here, with the same safety
    (exact option only, the owner's quote stored, PR head check, one record). `verified` = the CALLER proved the words are the owner's own (the Dot bridge: owner_said;
    the connector / console: their answer key); the inspector is proved by its process chain. Permission-rule cards: never from the Dot; from the others only when the quote names it.
    #4820 (owner 19 Dec, #4788: "Duet == inspector same permsitions!!!"): the app channel has exactly the inspector chat's power ('all' and a named permission card).
    `text` = 'approve' (-> the merge-OK option) or the exact option. -> (exit code, message)."""
    if channel not in CHANNELS: return 2, f"unknown channel {channel}"
    quote = R.redact((quote or "").strip())
    if not quote or len(quote) > 500: return 2, "the owner's exact words are required (1-500 characters)"
    if channel == "inspector":
        if no := _not_inspector(): return 1, no
    elif not verified: return 1, f"refused: the {channel} caller did not verify the words are the owner's"
    with R.ghcache.quick(FG_BUDGET_S), OQ.cache_age(CACHE_OK_S): return _owner_answer(channel, ref, text, quote)     # #4959: GitHub posts wait for the watchdog

def _owner_answer(channel, ref, text, quote):
    """owner_answer's card part -> (exit code, message)."""
    ql = _open_cards()
    if ql is None: return 2, "unreadable, retry: GitHub could not be read"
    ref = norm_ref(ref)                              # ONE normal form: '#all', '##all', ' ALL ' are all 'all'
    is_all = ref.lower() == "all"
    keys = resolve_ref(ref, ql)
    import merge_ok as MOK
    if not keys and not is_all and (d := MOK.declined_card(ref)): ql, keys = ql + [d], [d["key"]]      # #5406
    if not keys: return 1, f"no open card for {ref}"
    if (text or "").strip().lower() in ("approve", "yes", "אשר", "מאשר"): text = MOK.OK
    out, rc = [], 0
    for k in keys:
        q = next(x for x in ql if x["key"] == k)
        if PERMISSION_WORDS.search(q.get("text", "")) and (channel == "dot" or not PERMISSION_WORDS.search(quote)):
            r = (1, "refused: a permission-rule change needs the owner's explicit word" + (" (never through the Dot)" if channel == "dot" else ""))
        else: r = _record(k, text, quote, channel)       # #4959: its open-list read is a cache hit (cache_age) or ends at once (budget spent)
        out.append(f"{k}: {r[1]}"); rc = rc or (0 if is_all and r[0] else r[0])
    return rc, "; ".join(out)

_UNREAD = object()

def _record(key, text, quote, via, ql=_UNREAD):
    """`ql` = the open list the caller already read (#4959: once per call), else it is read here (a cached list is fine inside OQ.cache_age)."""
    quote = R.redact((quote or "").strip())
    if not quote or len(quote) > 500: return 2, "--quote is required (1-500 characters: the owner's exact words)"
    if ql is _UNREAD: ql = OQ.open_list()
    if ql is None:                                       # #2229: GitHub slow/refused (#4959: or past the short budget): the watchdog's own entry for this question (kept locally) still says which issues get the record
        e = load().get(key)
        if not e or e.get("answered"): return 2, "unreadable, retry: GitHub could not be read (this is not 'no open question')"   # #2093
        ql = [{"key": key, "gates": e.get("gates", []), "text": e.get("text", ""), "window": f"#{e['issue']}" if e.get("issue") else ""}]
    card, late = next((q for q in ql if q["key"] == key), None), False
    if not card and via != "console":                    # #5406: his later yes in a chat for a head he declined: it goes on that card (no card is re-posted)
        import merge_ok as MOK
        if card := MOK.declined_card(key): key, late = card["key"], True
    if not card: return 1, f"no open question {key}" + ("" if via == "console" else " and no merge card he declined found for it (GitHub slow? retry)")
    info = {"issue": issue_no(card), "gates": card.get("gates", []), "text": card.get("text", ""), "window": card.get("window", "")}
    noted = None
    if is_merge_ok(info):                                # #1299: the answer is one of the two options; his own words stay in the quote
        import merge_ok as MOK
        text = MOK.plain_option(text)                    # #3500: the '(מומלץ)' mark of a rejected change's card is not part of the answer
        if text not in (MOK.OK, MOK.LATER): return 1, f"refused: a merge-OK question takes only the exact option '{MOK.OK}' or '{MOK.LATER}' (his own words go in --quote)"
        mk, u = MOK.mark_of(info["text"]), MOK.PR_URL_RE.search(info["text"] or "")
        live = pr_state(mk[0], u[1] if u else None) if mk else None      # #3358: PR state + head read once (#4959: cached); unreadable = no guess, the merge gate still checks the head
        why = MOK.stale_why(info["text"], *live) if live else ""
        if why:
            return 1, f"refused: this merge-OK card is moot ({why}" + (f": {live[1][:7]}" if "new head" in why else "") + "); nothing recorded, the PR gets its own new card"
        if late and text != MOK.OK and MOK.declined(mk[0], mk[1], info["gates"]): return 1, f"refused: '{MOK.LATER}' is already recorded for this head; only a later '{MOK.OK}' changes it"
        if late and not MOK.is_rejection(info["text"]) and MOK.approver_rejected(mk[0], mk[1], info["gates"]):
            return 1, "refused: the merge approver rejected this head after the card; a late yes does not override it"
        noted = (MOK, mk)
    elif question_back(text, info["text"]): relay_question_back(key, info["text"], text); return 1, "that is a question back, not an answer: relayed, the question stays open"
    body = OQ.chat_answer_body(key, text, quote, card=OQ.card_text(key, info["text"]))
    for n in _issues_of(info): OQ.queue_answer(n, body)    # #4959: queued, never posted here: the watchdog's flush_pending (or qwin.chat_flush) posts it
    cs = load_chat(); c = cs[key] = {"answer": text, "quote": quote, "seen": 0, "name": f"question-{info['issue']}" if info["issue"] else f"question-{key[:6]}", "issue": info["issue"],
                                     "gates": info["gates"], "merge_ok": is_merge_ok(info), "text": info["text"],
                                     "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}   # #2965: when the owner answered (the gate picks the latest answer by time); #1360: in force at once; a new answer replaces an old (undone) entry
    st = load(); e = st.get(key) or {"name": c["name"], "issue": info["issue"], "gates": info["gates"], "text": info["text"]}
    finalize(key, e, c, 0); st[key] = e; save(st); save_chat(cs)
    if noted and noted[1]:
        try: noted[0].note_answer(noted[1][0], noted[1][1], text, key, via=via)      # #3935: his chat answer to this head is noted like a console answer: never asked again, no reminder
        except Exception: pass
    try: import journal_events; journal_events.on_owner_answer(R.RUNS, key, via)      # #3399: every recorded answer is ONE owner_answer event (key + channel)
    except Exception: pass
    log(f"chat answer recorded for {key} (in force at once)")
    return 0, "recorded: in force at once (GitHub record queued: the watchdog's flush_pending posts it, its qwin tick relays it)"   # #2229, #4959

def pr_state(pr, repo=None):
    """#4959: (state, head) of the PR for the moot-card check: from the shared status cache (up to CACHE_OK_S old; a write of ours to the PR makes it a miss),
    else one read inside the caller's GitHub budget (merge_ok.pr_live). None = unreadable (no guess: the merge gate checks the head)."""
    import merge_ok as MOK
    try:
        hit = R.ghcache.answer(["gh", "pr", "view", str(pr), "--json", "state,headRefOid", "--repo", repo or R.cur_repo()], max_age=CACHE_OK_S)
        d = json.loads(hit[1]) if hit and hit[0] == 0 else None
        if isinstance(d, dict) and d.get("state") and d.get("headRefOid"): return str(d["state"]).upper(), d["headRefOid"]
    except Exception: pass
    return MOK.pr_live(pr, repo)

STANDING_DAYS = 7      # #6493: a standing approval ends by itself after this many days

def chat_standing(issues, quote, mode="", question=""):
    """#4488: the inspector records a STANDING merge approval the owner gave in the chat for NAMED tasks (`issues` = '61,62' or '#61 #62'; his exact words in `quote`, the `question` they answered).
    Only the live inspector terminal (like chat-answer); local private file only (nothing goes to GitHub); `mode` 'revoke' withdraws those issues. It counts for a PR whose every issue is
    named and that has no merge card yet (merge_ok.standing_open): review, CI and the head check stay, a changed scope is not covered.
    #6493: once a card is up only his answer on it counts (`chat-answer`); it ends after STANDING_DAYS or when its task closes; it never opens a change of his fixed list or of who approves
    (merge_ok.card_only). -> (exit code, message)."""
    quote, question = R.redact((quote or "").strip()), R.redact((question or "").strip())
    nums = [int(x) for x in re.findall(r"\d+", issues or "")] if re.fullmatch(r"[\s#,\d]+", issues or "") else []
    if not nums: return 2, "issue numbers are required, like 61,62"
    if not quote or len(quote) > 500: return 2, "--quote is required (1-500 characters: the owner's exact words)"
    if mode != "revoke" and (not question or len(question) > 500): return 2, "--question is required (1-500 characters: the question his words answered)"
    if no := _not_inspector(): return 1, no
    if mode != "revoke":
        import merge_ok as MOK
        if bad := [f"#{n}" for n in nums if MOK.TASK_STATE(n) != "open"]: return 2, f"{', '.join(bad)}: closed, closed once before, or not readable now: a standing approval does not count there, his answer goes on the merge card"
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)); now = time.time()
    recs = OQ.local_standing()
    recs.append({"issues": sorted(set(nums)), "quote": quote, "at": iso(now), **({"revoked": True} if mode == "revoke" else {"question": question, "until": iso(now + STANDING_DAYS * 86400)})})
    if mode == "revoke":                                 # a revoke closes every earlier record that names one of these issues: the list keeps no stale approval
        for r in recs[:-1]:
            if isinstance(r, dict) and set(r.get("issues") or []) & set(nums): r["revoked"] = True
    STANDING_STATE.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(STANDING_STATE, json.dumps(recs, ensure_ascii=False))
    log(f"standing merge approval {'revoked' if mode == 'revoke' else 'recorded'} for {nums}")
    return 0, f"{'revoked' if mode == 'revoke' else 'recorded'}: standing merge approval for " + ", ".join(f"#{n}" for n in nums)

def _issues_of(e): return [n for n in dict.fromkeys([e.get("issue", 0), *e.get("gates", [])]) if n]

CHAT_READ_TTL_S = 300   # #4587: an open question's issues are read for a chat answer record at most this often (the watchdog loop is 2+ min: it read every issue every loop)

def _find_chat(e):
    """The chat answer on the question's issues (bot-written, #800) -> {key: {'answer','quote','final','undo'}}.
    #4587: the comments come from owner_q's one on-disk cache, accepted up to CHAT_READ_TTL_S old (it survives the per-pass reload of this module; our own write to an issue makes it fresh)."""
    out = {}
    for n in _issues_of(e):
        for k, v in OQ.chat_states(OQ.comments(n, max_age=CHAT_READ_TTL_S) or []).items():
            o = out.setdefault(k, {"answer": v["answer"], "quote": v.get("quote", ""), "final": False, "undo": False})
            o["final"] |= v["final"]; o["undo"] |= v["undo"]
    return out

def finalize(key, e, c, now):
    """The chat answer is in force: final marker, then what answer() does (ANSWERED, relay).
    #4959: local only: the final marker is queued and the relay is due; the watchdog loop does both (flush_pending, then qwin.tick -> chat_flush)."""
    for n in _issues_of(e): OQ.queue_answer(n, FINAL(key))
    e["answered"] = True; c["final"] = True; c["relay"] = "due"
    log(f"{e.get('name', key)}: chat answer in force for {key}")

def chat_tick(st, qs, now):
    """#803/#1360/#4959 watchdog pass: finishes a recorded chat answer whose final marker could not be written when it was recorded (retry),
    then saves `st` (qwin.json) and runs chat_flush for every final answer whose relay is due: the queued GitHub records and the relay of each new chat answer.
    #4973: `st` is saved BEFORE the relay (the relay loads and saves qwin.json itself; a later save of this `st` would drop the answered entry it writes).
    A question answered elsewhere never gets its chat answer in force."""
    cs, open_keys, queued = load_chat(), {q["key"] for q in qs}, OQ.queued_keys()
    gone = lambda k: k not in open_keys and k not in queued and (cs[k].get("relay") or "done") == "done"     # #4959: a queued key is not in the open list: its local record stays until posted and relayed
    for k in [k for k in cs if gone(k) or (st.get(k) or {}).get("answered") and not cs[k].get("final")]: cs.pop(k)
    for q in qs:                                         # #875: every open question is walked from the open list (an entry is made here, nothing else makes one before an answer)
        if q["key"] not in st and not is_note(q):
            st[q["key"]] = {"name": win_name(q), "issue": issue_no(q), "source": q.get("source", ""), "gates": q.get("gates", []), "text": q.get("text", "")}
    for key, e in st.items():
        if e.get("answered") or key not in open_keys or is_note(e): continue
        found = _find_chat(e).get(key)
        if not found or found["undo"] or (cs.get(key) or {}).get("undo"): continue   # #1360: an answer the owner undid (before #1360) stays undone
        c = cs.setdefault(key, {"answer": found["answer"], "quote": found.get("quote", ""), "seen": now, "name": e.get("name", key),
                                "issue": e.get("issue", 0), "gates": e.get("gates", []), "merge_ok": is_merge_ok(e)})
        if c.get("final"): continue
        finalize(key, e, c, now)
    save_chat(cs); save(st)                              # #4973: st on disk before the relay reads and writes it
    due = [k for k, c in cs.items() if c.get("final") and c.get("relay") in ("due", "started")]
    if due: chat_flush(due)                              # #4959: the relay of a chat answer (its records were queued; flush_pending posts them first in the loop)

def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) >= 1 and argv[0] == "answer":
        print("refused: the owner's answer is recorded on the console card, or with `chat-answer` by the inspector (#803)"); return 2
    if len(argv) >= 3 and argv[0] == "chat-answer":
        quote = argv[argv.index("--quote") + 1] if "--quote" in argv[:-1] else ""
        rc, msg = chat_answer(argv[1], argv[2], quote); print(msg); return rc
    if len(argv) >= 2 and argv[0] == "chat-standing":      # #4488: chat-standing <issues> --quote "<his exact words>" (--question "<what he was asked>" | --revoke)
        rest = argv[2:]; words = ("--quote", "--question")
        if any(a not in (*words, "--revoke") and not (i and rest[i - 1] in words) for i, a in enumerate(rest)): print("unknown flag; use --quote <words> (--question <question> | --revoke)"); return 2
        quote, question = (rest[rest.index(w) + 1] if w in rest[:-1] else "" for w in words)
        rc, msg = chat_standing(argv[1], quote, "revoke" if "--revoke" in rest else "", question); print(msg); return rc
    if len(argv) >= 2 and argv[0] == "approve":      # #4713 approve <ref|all> --quote "<his words>" (the inspector's channel; Dot / app / console call owner_answer directly)
        quote = argv[argv.index("--quote") + 1] if "--quote" in argv[:-1] else ""
        rc, msg = owner_answer("inspector", argv[1], "approve", quote); print(msg); return rc
    if argv[:1] == ["whoami"]:
        rc, msg = whoami(); print(msg); return rc
    print(__doc__); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
