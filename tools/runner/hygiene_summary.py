"""#4343 part 1E: the ONE daily owner summary of the task-hygiene parts (design 4.10, 4.7). No model, no tokens.
build(entries, board, waste, now, question=None, alarms=()) -> list of Hebrew lines, in this order:
  1 the board line, 2 the waste line (numbers passed in), 3 one numbered line per action on factory tasks (what, why, "undo N"),
  4 the owner's own tasks (owner_task=true; never grouped), 5 at most one question, 6 alarm lines.
A task is named by what it is (title); its number follows the words. At most 25 lines: above that the factory lines are grouped by kind
(a count and the number range; every action keeps its number and undo; the full list: `hygiene_summary.py list`). A day with no action
sends ONE line ("no changes; N open"). Every line passes scrub.scrub (the kid's name) and a secret filter.
Numbers: factory actions first (by kind, then time), then the owner's own; saved per day in .runs/hygiene_summary.json when sent, so
"undo <number>" finds the log entry again: undo_for(number, day) -> entry; undo(entry, gh) -> (ok, text) for close, fold, rewrite, label.
An undone action marks its issue immune (a {"immune": n} line in the log, hygiene_log.immune()).
tick(now, runs, ...) is the watchdog's once-a-day call at/after 07:45 Israel time; no summary by 09:00 raises one HYGIENE alarm (inspector only). Never raises.
The real send goes through owner_push.send and ONLY when OREN_TEST is unset: under a test it raises RealChannelInTest (a BaseException)."""
import json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hygiene_log as L

MAX_LINES = 25
SEND_AT, ALARM_AT = (7, 45), (9, 0)          # Israel time
STATE = "hygiene_summary.json"
FULL_LIST = "hygiene_full_list.txt"
VERB = {"close": "נסגרה", "fold": "אוחדה", "rewrite": "נוסחה מחדש", "split": "פוצלה", "hold": "הוקפאה", "label": "שונו תוויות של"}
NOUN = {"close": "סגירות", "fold": "איחודים", "rewrite": "ניסוחים מחדש", "split": "פיצולים", "hold": "הקפאות", "label": "שינויי תוויות"}
_SECRET = re.compile(r"(gh[pousr]_\w{20,}|github_pat_\w{20,}|sk-[\w-]{20,}|AKIA[0-9A-Z]{12,}|xox[abprs]-[\w-]{10,}|(?i:bearer)\s+[\w.-]{20,})")

class RealChannelInTest(BaseException):
    """A test reached the real owner channel. BaseException so that no never-raises wrapper hides it."""

def _one(s): return re.sub(r"\s+", " ", str(s if s is not None else "")).strip()

def clean(text, names=None):
    """The name scrub + a secret filter, applied to every line."""
    import scrub
    return _SECRET.sub("[x]", scrub.scrub(text, names))

def actions(entries):
    void = {e.get("undone") for e in entries or [] if isinstance(e, dict) and e.get("void")}      # #5704: logged first, then GitHub refused it: it never happened
    return [e for e in entries or [] if isinstance(e, dict) and e.get("kind") in L.KINDS and isinstance(e.get("issue"), int) and e.get("id") not in void]

def number(entries):
    """-> [(n, entry)]: factory actions (by kind, then time), then the owner's own (by time). Same input = same numbers."""
    acts = actions(entries)
    key = lambda e: (L.KINDS.index(e["kind"]), e.get("ts", 0), e.get("id", ""))
    fac = sorted((e for e in acts if not e.get("owner_task")), key=key)
    own = sorted((e for e in acts if e.get("owner_task")), key=lambda e: (e.get("ts", 0), e.get("id", "")))
    return list(enumerate(fac + own, 1))

def _action_line(n, e, own=False):
    title = _one(e.get("title"))[:60] or "משימה"
    why = _one(e.get("why"))[:90].rstrip(". ")
    return (f"{n}. " + ("במשימה שלך: " if own else "") + f'{VERB[e["kind"]]} "{title}" (#{e["issue"]})'
            + (f": {why}" if why else "") + f". לביטול: undo {n}.")

def board_line(board):
    b = board or {}
    if not b: return "לוח: אין נתונים."
    parts = []
    if "open" in b: parts.append(f"{b['open']} פתוחות")
    if "new" in b:
        parts.append(f"חדשות ב-24 שעות: {b['new']}" + (f" (מהן {b['machine']} מתוך {b['cap']} מותר למכונה)" if "machine" in b and "cap" in b else ""))
    if "closed" in b: parts.append(f"נסגרו {b['closed']}")
    if "merged" in b: parts.append(f"מוזגו {b['merged']}")
    if "stuck_old" in b: parts.append(f"תקועות מעל 24 שעות: {b['stuck_old']} (היעד 0)")      # #6722
    return "לוח: " + ", ".join(parts) + "."

def waste_line(waste):
    w = waste or {}
    names = (("started", "משימות התחילו לחינם"), ("closed_no_change", "משימות של המכונה נסגרו בלי שינוי"), ("third_round", "הגיעו לסבב שלישי"))
    parts = [f"{w[k]} {t}" for k, t in names if k in w]
    return "בזבוז: " + ", ".join(parts) + ". היעד לכל אחד: 0." if parts else "בזבוז: המספרים עוד לא נאספים."

def _question(q):
    if not q: return None
    if isinstance(q, dict): t, more = _one(q.get("text")), int(q.get("more") or 0)
    else: t, more = _one(q), 0
    return f"שאלה אחת: {t}" + (f" עוד {more} ממתינות לימים הבאים." if more else "") if t else None

def build(entries, board, waste, now=None, question=None, alarms=(), names=None, full_list_name=FULL_LIST, weekly=None):
    """-> list of Hebrew lines (at most MAX_LINES unless the owner's own lines alone are more). weekly: the one short weekly line of the groomer's full pass (#4345)."""
    nums = number(entries); q = _question(question); al = [f"התראה: {_one(a)}" for a in (alarms or ()) if _one(a)]
    wk = [_one(weekly)] if _one(weekly) else []
    if not nums and not q and not al and not wk:
        o, s = (board or {}).get("open"), (board or {}).get("stuck_old")
        return [clean("אין שינויים" + (f"; {o} פתוחות" if o is not None else "") + (f"; תקועות מעל 24 שעות: {s}" if s else "") + ".", names)]
    fac = [(n, e) for n, e in nums if not e.get("owner_task")]; own = [(n, e) for n, e in nums if e.get("owner_task")]
    head = [board_line(board), waste_line(waste)] + wk
    tail = ([q] if q else []) + al
    own_lines = [_action_line(n, e, own=True) for n, e in own]
    fac_lines = [_action_line(n, e) for n, e in fac]
    if len(head) + len(fac_lines) + len(own_lines) + len(tail) > MAX_LINES:
        fac_lines = []
        for k in L.KINDS:
            ns = [n for n, e in fac if e["kind"] == k]
            if ns:
                rng = f"{ns[0]}" if len(ns) == 1 else f"{ns[0]}-{ns[-1]}"
                fac_lines.append(f"{rng}. {len(ns)} {NOUN[k]} במשימות המפעל. לביטול: undo {ns[0]} (כל מספר בטווח). הרשימה המלאה: {full_list_name}")
    return [clean(l, names) for l in head + fac_lines + own_lines + tail]

def full_list(entries, names=None):
    """Every action, one line, its number and undo (the grouped summary points here). -> text."""
    return "\n".join(clean(_action_line(n, e, own=bool(e.get("owner_task"))), names) for n, e in number(entries))

# ---- the real channel (never in a test) ----
def real_send(text):
    if os.environ.get("OREN_TEST"): raise RealChannelInTest("hygiene_summary reached owner_push.send under OREN_TEST")
    import owner_push
    return owner_push.send(text)

def il_parts(now):
    import israel_time as T
    d = T.now_il(now); return d.strftime("%Y-%m-%d"), (d.hour, d.minute)

def _state(runs):
    try:
        d = json.loads((Path(runs) / STATE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(runs, st):
    p = Path(runs) / STATE; p.parent.mkdir(parents=True, exist_ok=True)
    nm = st.setdefault("numbers", {}); st["numbers"] = {d: nm[d] for d in sorted(nm)[-14:]}
    p.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")

def default_board(now):
    """Best effort from GitHub and the event log; keys it cannot read are left out."""
    import runner as R, creator, stats, no_lane as NL
    b = {}
    try:
        iss = creator._gh_issues(now - 86400)
        b["new"] = sum(1 for i in iss if i["created"] and i["created"] >= now - 86400)
        b["closed"] = sum(1 for i in iss if i["state"] == "closed")
        b["machine"] = sum(1 for i in iss if i["created"] and i["created"] >= now - 86400 and any(l.startswith("creator:") and l != "creator:agent" for l in i["labels"]))
    except Exception: pass
    try:
        rc, out = R.run(["gh", "api", "-X", "GET", "search/issues", "-f", f"q=repo:{R.REPO} is:issue is:open " + " ".join(f"-label:{x}" for x in sorted(NL.NOT_TASK_LABELS)), "--jq", ".total_count"], timeout=60)
        if rc == 0: b["open"] = int(out.strip())
    except Exception: pass
    try: b["merged"] = len({e["issue"] for e in stats.read_events() if e.get("event") == "merged" and e.get("ts", 0) >= now - 86400})
    except Exception: pass
    try: import wait_labels; b["stuck_old"] = wait_labels.stuck_old(R.RUNS, now)
    except Exception: pass
    return b

def cache_titles():
    """{issue number: title} of the open and recently closed issues in the watchdog's GitHub cache (empty when it is stale or missing)."""
    try:
        import ghcache, runner as R
        c = ghcache._usable(time.time()); sec = ghcache._section(c, R.REPO) if c else None
        return {i["number"]: i["title"] for i in [*(sec or {}).get("open", []), *(sec or {}).get("closed", [])] if isinstance(i, dict) and i.get("title")}
    except Exception: return {}

def fill_titles(entries, titles=None):
    """Names a task by what it is: an entry the producer logged without a title gets the title of its issue from the cache (a copy; the log is not changed)."""
    t = cache_titles() if titles is None else titles
    return [e if e.get("title") or not t.get(e.get("issue")) else {**e, "title": t[e["issue"]]} for e in entries]

def send_summary(now, runs, entries=None, board=None, waste=None, question=None, alarms=(), send=None, names=None, path=None, weekly=None):
    """Builds, sends (injected send or the real one), saves the numbering of the day. -> (sent, lines). Raises only RealChannelInTest."""
    day, _ = il_parts(now)
    if entries is None: entries = L.read(now - 86400, path or Path(runs) / L.NAME)
    entries = fill_titles(entries)
    lines = build(entries, board() if callable(board) else board, waste() if callable(waste) else waste, now, question() if callable(question) else question, alarms, names,
                  weekly=weekly() if callable(weekly) else weekly)
    nums = number(entries)
    if nums:                                                      # the grouped summary points at this file
        try: (Path(runs) / FULL_LIST).write_text(full_list(entries, names) + "\n", encoding="utf-8")
        except OSError: pass
    res = (send or real_send)("\n".join(lines))
    ok = res is not False and res != 0
    if ok:
        st = _state(runs); st["day"] = day; st.setdefault("numbers", {})[day] = {str(n): e["id"] for n, e in nums if e.get("id")}
        _save(runs, st)
    return ok, lines

RETRY_S = 15 * 60   # a failed send is tried again after this long, not on every tick

def tick(now, runs, entries=None, board=None, waste=None, question=None, alarms=(), send=None, alarm=None, names=None, path=None, weekly=None):
    """Once per Israel day at/after 07:45 (state .runs/hygiene_summary.json). Not sent by 09:00 (or sent after 09:00): ONE HYGIENE alarm
    (alarm(text), injected; the watchdog passes its alarm). Never raises (except RealChannelInTest). Skipped under OREN_TEST unless send is injected.
    -> the lines sent, or None."""
    if send is None and os.environ.get("OREN_TEST"): return None
    try:
        import hygiene_flags
        if not hygiene_flags.on("owner-summary"): return None
        day, hm = il_parts(now); st = _state(runs)
        if st.get("day") == day or hm < SEND_AT or now - float(st.get("tried", 0) or 0) < RETRY_S: return None
        st["tried"] = now; _save(runs, st)                                  # a failed send waits RETRY_S before the next try (no gh calls on every tick)
        if board is None and send is None: board = lambda: default_board(now)
        try: ok, lines = send_summary(now, runs, entries, board, waste, question, alarms, send, names, path, weekly)
        except RealChannelInTest: raise
        except Exception: ok, lines = False, []
        if hm >= ALARM_AT and st.get("alarmed") != day and alarm:
            st = _state(runs); st["alarmed"] = day; _save(runs, st)
            alarm(clean("HYGIENE: the daily owner summary " + ("was sent late (after 09:00)." if ok else "was not sent by 09:00."), names))
        if ok: hygiene_flags.acted("owner-summary")
        return lines if ok else None
    except RealChannelInTest: raise
    except Exception: return None

# ---- undo ----
def undo_for(number_, day=None, runs=None, path=None):
    """The log entry of summary line `number_` on `day` (YYYY-MM-DD, default the last day sent), or None."""
    try:
        if runs is None:
            import runner as R; runs = R.RUNS
        st = _state(runs); day = day or st.get("day")
        rid = (st.get("numbers", {}).get(day) or {}).get(str(int(number_)))
        if not rid: return None
        return next((e for e in L.read(0, path or Path(runs) / L.NAME) if e.get("id") == rid), None)
    except Exception: return None

def default_gh(argv, input=None):
    import runner as R
    return R.run(["gh", *argv, "--repo", R.REPO], input=input, timeout=60)

def _labels_of(gh, n):
    rc, out = gh(["issue", "view", str(n), "--json", "labels", "--jq", ".labels[].name"])
    return {l.strip() for l in (out or "").splitlines() if l.strip()} if rc == 0 else None

def _restore_labels(gh, n, old, exact):
    cur = _labels_of(gh, n)
    if cur is None: return False
    old = set(old)
    add = sorted(old - cur); rem = sorted(cur - old) if exact else []
    for flag, ls in (("--add-label", add), ("--remove-label", rem)):
        if ls and gh(["issue", "edit", str(n), flag, ",".join(ls)])[0] != 0: return False
    return True

def undo(entry, gh=None, path=None, now=None):
    """Reverse one logged action with gh(argv, input=None) -> (rc, out) (injected; default the real gh). close: reopen + restore labels;
    fold: reopen the closed members; rewrite: restore the old body; label: restore the old labels. Others: by hand.
    On success the issue is immune and the entry is marked undone. -> (ok, plain text)."""
    gh = gh or default_gh
    import groom_apply
    if entry.get("source") in groom_apply.SOURCES:                                     # #4345, #5704: a groomer or upkeep action restores its full snapshot (state, body, labels, parts)
        return groom_apply.undo_entry(entry, gh, Path(path).parent if path else None, now)
    try:
        kind, n, u = entry["kind"], int(entry["issue"]), entry.get("undo") or {}
        if kind == "close":
            if gh(["issue", "reopen", str(n)])[0] != 0: return False, f"reopen #{n} failed"
            if isinstance(u.get("labels"), list) and not _restore_labels(gh, n, u["labels"], exact=False): return False, f"#{n} reopened, labels not restored"
            if isinstance(u.get("old_body"), str) and gh(["issue", "edit", str(n), "--body-file", "-"], input=u["old_body"])[0] != 0: return False, f"#{n} reopened, old body not restored"   # parked batch close
        elif kind == "fold":
            mem = [int(m) for m in (u.get("members") or [])] + ([int(u["reopen"])] if u.get("reopen") else [])   # fold_followups / parked: the closed issues
            for m in dict.fromkeys(mem):
                if gh(["issue", "reopen", str(m)])[0] != 0: return False, f"reopen #{m} failed"
            if u.get("rolling"):                                                       # fold_followups: the rolling list it filled or made
                if u.get("created"): ok = gh(["issue", "close", str(u["rolling"])])[0] == 0
                elif isinstance(u.get("rolling_old_body"), str): ok = gh(["issue", "edit", str(u["rolling"]), "--body-file", "-"], input=u["rolling_old_body"])[0] == 0
                else: ok = True
                if not ok: return False, f"restoring the rolling list #{u['rolling']} failed"
            if not mem and not u.get("rolling") and not ({"comment_on", "comment", "metric"} & set(u)):   # crash, alarm text, diagnosis, health: a comment or a count only (promised); polish notes dropped from a list restore nowhere
                return False, "comment or note only: no script undo, by hand"
        elif kind == "rewrite":
            body = u.get("body") if isinstance(u.get("body"), str) else u.get("old_body")
            if not isinstance(body, str): return False, "no old body saved"
            if gh(["issue", "edit", str(n), "--body-file", "-"], input=body)[0] != 0: return False, f"restoring the body of #{n} failed"
        elif kind == "label":
            if not isinstance(u.get("labels"), list): return False, "no old labels saved"
            if not _restore_labels(gh, n, u["labels"], exact=True): return False, f"restoring the labels of #{n} failed"
        elif kind == "hold" and entry.get("source") == "alarm_text": pass              # an alarm not filed yet: nothing was changed
        else: return False, f"{kind}: no script undo, by hand"
        L.mark({"undone": entry.get("id"), "issue": n}, now, path); L.mark({"immune": n}, now, path)
        return True, f"undone {kind} of #{n}; immune"
    except Exception as e: return False, f"undo failed: {e!r}"

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] == ["list"] and len(a) <= 2:
        ents = L.read(0); day = a[1] if len(a) == 2 else None
        print(full_list([e for e in ents if not day or il_parts(e["ts"])[0] == day]))
    elif a[:1] == ["undo"] and len(a) >= 2 and a[1].isdigit() and set(a[2:]) <= {"--check"}:
        e = undo_for(int(a[1]))
        if not e: print("no such number"); sys.exit(1)
        if "--check" in a: print("would undo:", e["kind"], "#" + str(e["issue"]), e.get("title", ""))
        else:
            ok, t = undo(e); print(t); sys.exit(0 if ok else 1)
    else: print(__doc__); sys.exit(2)
