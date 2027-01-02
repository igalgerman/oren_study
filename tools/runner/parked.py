"""#282 nothing put aside is forgotten. Issues without ready-for-agent on purpose (batch members, labels manual/later,
the rolling polish lists) each need a reason; the watchdog checks them once an hour, the nightly job lists them once a day.
- Batch members ('In batch #N', from the batch issue's title/member list) are safe while their batch is open and
  ready-for-agent, running or blocked (#5435). Batch closed while a member stays open -> the member gets ready-for-agent back.
- later (not manual: manual is parked on purpose, #1028) for PARK_H+ with no open owner question, no live run/PR and no future 'until/due YYYY-MM-DD' date -> alarm.
- 'Polish backlog (<lane>)' becomes ready-for-agent (P3) at POLISH_MAX notes or when the oldest note is POLISH_H old; a note a completed polish list already had as its task is never served again (#5225).
Pure functions take gh JSON with labels as names; tick() does the side effects through an injected gh."""
import calendar, json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blocker_hygiene as BH
import no_lane as NL
import runner as R
import creator   # #4315: creator:<name> tag on every issue
import desks     # #3499: desks.MARK marks the pinned phone-links issue (a standing issue)
import hygiene_flags as HF   # #4343 part 1B: flags `batch` (row 10) and `polish` (row 11); "off" = today's behaviour
import hygiene_log
import prio_ladder

WEEK_S = int(R.CFG.get("polish_list_days", 7)) * 86400   # #4343 row 11 / #4344: one polish list per lane per week (config polish_list_days)
NON_CODE = re.compile(r"(?i)\b(ci (has )?(not|n't) (run|ran|started)|ci (is )?(still )?(pending|running)|no change(s)? (needed|required)|nothing to (do|change)|looks good|lgtm|n/?a|already (fixed|done)|not a (code )?(task|change)|tests? (still )?(pass|green))\b")
PARKED_ALERT_MIN = 1440
PARK_H, POLISH_MAX, POLISH_H, EVERY_S = 2, 8, 24, 3600   # #1478: a polish list is ready at 8 notes (was 5)
AT_FILE = R.RUNS / "parked-at.json"   # #978: the once-per-hour limit is on disk: a watchdog reload must not run the promotion again
MAX_BODY = 20000   # #1097: one polish list body/comment stays readable and far below the GitHub limit: longer note lists are split into more comments
POLISH_PR = 8   # #978: a worker takes at most this many notes per PR; the rest stay listed
OWNER_Q_TITLE = "Questions for the owner"
DATE_RE = re.compile(r"(?i)\b(?:until|due)\b[:\s]+(\d{4}-\d{2}-\d{2})")

def epoch(s):
    try: return calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError): return None

def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

import batch_lists as BL      # #5068: the pure batch readers live in batch_lists.py (the tree check reads them too, without importing the runner)
is_batch, is_polish, members, batch_map = BL.is_batch, BL.is_polish, BL.members, BL.batch_map

def batch_safe(b):
    return b is not None and b["state"] == "OPEN" and bool({"ready-for-agent", "in-progress"} & set(b["labels"]))

def batch_holds(b, open_nums=frozenset()):
    """#5435: the member waits with its batch: the batch is safe, or open and blocked (label, or an open blocker)."""
    if b is None or b["state"] != "OPEN": return False
    return batch_safe(b) or NL.held(b["labels"]) or any(x != b["number"] and x in open_nums for x in R.blockers(b.get("body")))

def kind(i, bm):
    """Dashboard bucket of a not-started issue: 'batch' (member of a safe or blocked batch), 'manual', 'later', or None."""
    L = set(i["labels"])
    if batch_holds(bm.get(i["number"])): return "batch"
    if NL.system_item(L): return "standing"      # #5068: a rolling list or a pinned mailbox is outside every task count
    if NL.no_lane(L): return NL.OWNER_STEP if NL.is_owner_step(L) else NL.HAND
    if "later" in L: return "later"
    return None

def orphans(issues, bm):
    """[(member, batch)]: open task members of closed batches that are neither ready nor running."""
    return [(i["number"], bm[i["number"]]["number"]) for i in issues
            if i["state"] == "OPEN" and i["number"] in bm and bm[i["number"]]["state"] == "CLOSED"
            and not NL.system_item(i["labels"])
            and not {"ready-for-agent", "in-progress"} & set(i["labels"])]

def batch_clean(issues):
    """#4343 row 10, pure: every OPEN batch whose members were fixed on the side -> [{"batch", "action": "close"|"strike", "closed": [n], "body": new body}].
    A closed member's list line is struck (`- [x] ~~#n ...~~ (closed)`); a batch whose members are ALL known and closed is closed. A member not in `issues` counts as open."""
    state = {i["number"]: i["state"] for i in issues}
    out = []
    for b in issues:
        if b["state"] != "OPEN" or not is_batch(b): continue
        ms = members(b) - {b["number"]}
        closed = sorted(n for n in ms if state.get(n) == "CLOSED")
        if not ms or not closed: continue
        body = b.get("body") or ""
        for n in closed: body = re.sub(rf"(?m)^(\s*-\s*)\[[ xX]\](\s*)(#{n}\b)(?!.*~~)(.*)$", r"\1[x]\2~~\3\4~~ (closed)", body)
        if len(closed) == len(ms): out.append({"batch": b["number"], "action": "close", "closed": closed, "body": body})
        elif body != (b.get("body") or ""): out.append({"batch": b["number"], "action": "strike", "closed": closed, "body": body})
    return out

def twin_lists(polish):
    """#4343 row 11, pure: [(keep, drop)] of open polish lists of the SAME lane, none running or ready: the newest keeps the notes (as _carry already does), the older ones fold into it."""
    by = {}
    for i in polish:
        if not _BUSY & set(i["labels"]): by.setdefault(_lane(i), []).append(i)
    return [(max(v, key=lambda x: x["number"]), d) for v in by.values() if len(v) > 1 for d in v if d["number"] != max(v, key=lambda x: x["number"])["number"]]

def unblockable(issues):
    """#1708: [(issue, blockers)] open issues labelled blocked whose 'Blocked by' issues are ALL known and closed. Never an issue that waits
    for the owner (ready-for-human), is parked on purpose (later/manual), runs, or names no blocker."""
    state = {i["number"]: i["state"] for i in issues}
    out = []
    for i in _open(issues):
        L = set(i["labels"])
        if not NL.held(L) or ({"ready-for-human", "later", "in-progress", "auto-wait", "verifying"} | NL.NO_LANE) & L: continue      # #5830: auto_wait lifts its own mark
        bl = [b for b in R.blockers(i.get("body")) if b != i["number"]]
        if bl and all(state.get(b) == "CLOSED" for b in bl): out.append((i["number"], bl))
    return out

def pr_of(n, prs):
    """The open PR for issue n: head lane/<n>, or 'Closes/Fixes #n' in its title/body."""
    pat = re.compile(rf"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#{n}\b")
    return next((p["number"] for p in prs if p.get("headRefName") == f"lane/{n}" or pat.search((p.get("title") or "") + "\n" + (p.get("body") or ""))), None)

def date_of(i):
    m = DATE_RE.search(i.get("body") or "")
    return m[1] if m else None

def _open(issues): return [i for i in issues if i["state"] == "OPEN"]

def parked_alarms(issues, prs, qs, now, hours=PARK_H):
    """-> [(key, text)] for later/manual issues untouched for `hours` with no owner question, no live run/PR, no future date."""
    out = []
    for i in _open(issues):
        L, n = set(i["labels"]), i["number"]
        if "later" not in L or NL.no_lane(L) or is_polish(i) or i.get("title") == OWNER_Q_TITLE: continue
        if n in qs or "in-progress" in L or pr_of(n, prs): continue
        if (now - (epoch(i.get("updatedAt")) or now)) / 3600 < hours: continue
        d = date_of(i)
        if d and d >= time.strftime("%Y-%m-%d", time.gmtime(now)): continue
        out.append((f"pk{n}", f"parked without owner question: #{n}" + (f" (date passed: {d})" if d else "")))
    return out

def _key(line): return " ".join(line.split())   # #5225: the same note, whatever its spacing

def _notes(text): return [l for l in (text or "").splitlines() if l.startswith("- ")]

def done_notes(closed):
    """#5225, pure: the keys of every note that was the TASK of a completed polish list: the 'Notes for this PR' section of a split list, or
    body + comments of an unsplit one ('Every note in this issue...'). A list never handed to a worker (folded twin, failed promotion) has neither."""
    out = set()
    for i in closed:
        if i.get("state") != "CLOSED" or i.get("stateReason") != "COMPLETED" or not is_polish(i): continue
        body = i.get("body") or ""
        if "## Notes for this PR" in body: task = _notes(body.split("## Notes for this PR", 1)[1].split("\n## ")[0])
        elif "Every note in this issue and its comments is done" in body:
            task = _notes(body.split("\n## Acceptance")[0]) + [l for c in i.get("comments") or [] for l in _notes(c.get("body"))]
        else: continue
        out.update(_key(l) for l in task)
    return out

def closed_done(gh):
    """done_notes of the closed polish lists, or None when they cannot be read."""
    rc, out = gh("issue", "list", "--state", "closed", "--search", '"Polish backlog" in:title reason:completed', "--limit", "500",
                 "--json", "number,title,state,stateReason,body,comments")
    try: got = json.loads(out or "[]") if rc == 0 else None
    except ValueError: got = None
    return done_notes(got) if isinstance(got, list) else None

def polish_notes(i, comments, done=()):
    """Epoch of every note ('- ' line) of a rolling polish list: body lines at the issue's creation, comment lines at the comment's."""
    lines = lambda t: sum(1 for l in _notes(t) if l[2:].strip() and code_note(l) and _key(l) not in done)   # #2729: an empty "- " is no note a worker can read; #4343: nor is a note that is no code task
    out = [epoch(i.get("createdAt"))] * lines(i.get("body"))
    for c in comments: out += [epoch(c.get("created_at") or c.get("createdAt"))] * lines(c.get("body"))
    return [t for t in out if t]

def code_note(line):
    """#4343 row 11, pure: False for a note that is not a code task ("CI not run yet", "no change needed", "looks good"); every note is kept with the flag `polish` off."""
    return not HF.on("polish") or not NON_CODE.search(line or "")

def polish_due(i, comments, now, last=None, done=()):
    """last = when the lane's last list was promoted (#4343 row 11: with the flag on, not again within a week; #4495: never within 24 h)."""
    if i["state"] != "OPEN" or not is_polish(i) or "ready-for-agent" in i["labels"] or NL.held(i["labels"]): return False   # #4345: a list the groomer set aside as blocked waits (#3649)
    if last and now - last < (WEEK_S if HF.on("polish") else POLISH_H * 3600): return False   # #4495: at most one list per lane per 24 h even with the flag off (the flag keeps the longer week rule, #4344)
    ts = polish_notes(i, comments, done)
    return len(ts) >= POLISH_MAX or bool(ts) and now - min(ts) >= POLISH_H * 3600

def with_acceptance(body, n=None):
    """The runner starts no issue without an Acceptance section (#186): add a short one to a polish list."""
    if R.has_acceptance(body): return body
    if n is not None:
        return (body or "").rstrip() + (f"\n\n## Acceptance\n- Exactly the {n} notes under 'Notes for this PR' are done, in ONE PR. Ignore the comments of this issue: the later notes live in the next polish list.\n"
                                       "- All suites green.\nOut of scope: every other note.\n")
    return (body or "").rstrip() + ("\n\n## Acceptance\n- Every note in this issue and its comments is done, in ONE PR.\n- All suites green.\n"
                                    "Out of scope: anything not in the notes.\n")

def note_lines(i, comments, done=()):
    """Every note line ('- ...') of a polish list, oldest first (body, then comments), without the ones an earlier list did (#5225)."""
    out = _notes(i.get("body"))
    for c in comments: out += _notes(c.get("body"))
    return [l for l in out if code_note(l) and _key(l) not in done]

def split_list(i, comments, done=()):
    """-> (body, rest): with more than POLISH_PR notes the issue keeps the oldest POLISH_PR as its task and `rest` are the other
    note lines (for the next list); with fewer: (None, []). With a done note among them (#5225) the task is always rebuilt."""
    ls = note_lines(i, comments, done)
    if len(ls) <= POLISH_PR and len(ls) == len(note_lines(i, comments)): return None, []
    head = "Rolling list of BLUE review notes (polish only), first batch.\n\n## Notes for this PR\n" + "\n".join(ls[:POLISH_PR])
    return head, ls[POLISH_PR:]

def chunks(lines, limit=MAX_BODY):
    """Split note lines (oldest first) into texts of at most `limit` characters, never cutting a line (#1097)."""
    out, cur, n = [], [], 0
    for l in lines:
        l = l[:limit]
        if cur and n + len(l) + 1 > limit: out.append("\n".join(cur)); cur, n = [], 0
        cur.append(l); n += len(l) + 1
    if cur: out.append("\n".join(cur))
    return out

def _api(api):
    """The `gh api` runner: injected (tests) or R.run. Never R.gh: it adds --repo and `gh api` rejects that (#978)."""
    return api or (lambda *a: R.run(["gh", "api", *a]))

def list_comments(n, api=None):
    """All comments of issue n (pages of 100, #978), or None when unreadable. `gh api` takes no --repo (R.gh would add it)."""
    api = _api(api)
    out, page = [], 1
    while True:
        rc, text = api(f"repos/{R.REPO}/issues/{n}/comments?per_page=100&page={page}")
        try: got = json.loads(text or "[]") if rc == 0 else None
        except ValueError: got = None
        if not isinstance(got, list): return None
        out += got
        if len(got) < 100: return out
        page += 1

def reason(i, issues, prs, qs, bm, now):
    """Why an open issue without ready-for-agent is not forgotten, or None (= alarm)."""
    L, n = set(i["labels"]), i["number"]
    open_nums = R.pending_nums(_open(issues))          # #2633: same rule as select(): an open 'later' blocker is done, not "waits for"
    if "in-progress" in L: return "running"
    if NL.system_item(L): return "standing list"        # #5068: marker label (rolling-list / standing), never a task
    if "ai-observer" in L: return "standing feed"       # #1287: the observer's feed issue is never worked, so it is never 'not triaged'
    p = pr_of(n, prs)
    if p: return f"PR #{p}"
    if batch_holds(bm.get(n), open_nums): return f"batch #{bm[n]['number']}"
    if i.get("title") == OWNER_Q_TITLE: return "owner questions list"
    if desks.MARK in (i.get("body") or ""): return "standing phone links"   # #3499: desks.py rewrites the body every few minutes, so a reason line there cannot stay
    if is_polish(i): return f"polish list (ready at {POLISH_MAX} notes or {POLISH_H} h)"
    if n in qs: return (f"{NL.OWNER_STEP}, " if NL.is_owner_step(L) else f"{NL.HAND}, " if NL.is_hand_work(L) else "later, " if "later" in L else "") + "waiting for owner question"
    d = date_of(i)
    if d and d >= time.strftime("%Y-%m-%d", time.gmtime(now)): return ("later until " if "later" in L else "due ") + d
    bl = [b for b in R.blockers(i.get("body")) if b in open_nums and b != n]
    if bl: return "waits for " + ", ".join(f"#{b}" for b in bl)
    if BH.BODY_HOLD.search(i.get("body") or ""): return "hold in issue body"
    if NL.held(L) and "needs-orchestrator" in L: return "blocked (needs-orchestrator)"
    if "retro" in L: return "retro proposals (orchestrator)"
    if "followup" in L: return "follow-up (waits for budget surplus)"   # #4231
    if not NL.is_task(i): return "not a task"      # #5344
    return None

def reasons(issues, prs, qs, now):
    bm = batch_map(issues)
    return [(i["number"], reason(i, issues, prs, qs, bm, now)) for i in sorted(_open(issues), key=lambda i: i["number"])
            if "ready-for-agent" not in i["labels"] and NL.is_task(i)]      # #5344: non-tasks are not waiting work

def night_report(issues, prs, qs, now):
    rs = reasons(issues, prs, qs, now)
    ok = "; ".join(f"#{n} {r}" for n, r in rs if r) or "-"
    bad = [n for n, r in rs if not r]
    return f"NIGHT REPORT (#282): {len(rs)} open issue(s) not ready-for-agent: {ok}" + (" · ALARM no reason: " + " ".join(f"#{n}" for n in bad) if bad else "")

# ---------- side effects ----------
def owner_q_issues():
    """Issue numbers that have an open owner question (#193), or None when it cannot be read."""
    import owner_q
    qs = owner_q.open_list()
    if qs is None: return None
    return {int(r[1:]) for r in (owner_q_ref(q) for q in qs) if r}

def owner_q_ref(q):
    """'#n' of the issue an owner question is about ('' when none)."""
    import owner_q
    return owner_q.issue_ref(q.get("window") or q.get("source"))

def fetch(gh, state="all"):
    """-> (issues, open PRs) or None. #4587: state "open" when closed issues do not matter (the gh cache answers it: no live read)."""
    rc, out = gh("issue", "list", "--state", state, "--limit", "1000", "--json", "number,title,state,labels,body,createdAt,updatedAt")
    rc2, out2 = gh("pr", "list", "--state", "open", "--limit", "200", "--json", "number,title,body,headRefName")
    if rc or rc2: return None
    return [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i["labels"]]} for i in json.loads(out)], json.loads(out2)

def _lane(i): return re.search(r"\(([^)]*)\)", i["title"])[1]
_BUSY = {"ready-for-agent", "in-progress"}

def _last_at(st, disk=False):
    """When the tick last ran: the in-memory state or (production: no injected state) the file, whichever is newer; a missing or broken file = never."""
    if not disk: return st.get("at", 0)
    try: saved = float(json.loads(AT_FILE.read_text()).get("at", 0))
    except (OSError, ValueError, TypeError, AttributeError): saved = 0
    return max(st.get("at", 0), saved)

def _mark(st, now, disk=False):
    st["at"] = now
    if not disk: return
    try: R.RUNS.mkdir(exist_ok=True); AT_FILE.write_text(json.dumps({"at": now, "polish_at": _polish_at(st, disk)}))   # #4343 row 11: the per-lane promotion times live in the same file; #4495: read them first, a restart must not erase them
    except OSError: pass

def _id(out, pat):
    m = re.search(pat, out or "")
    return m[1] if m else None

def _carry(gh, i, rest, collecting, api=None):
    """Put `rest` (note lines) into the ONE collecting list of the lane (comments of at most MAX_BODY) or, when none, a new list
    (first chunk = body, more = comments). Texts go by stdin (--body-file -), never on the command line (#1097: WinError 206).
    -> undo() callable, or None when it failed (then everything made so far is taken back: no note lost, no half list, #978)."""
    parts = chunks(rest)
    made, new_no = [], None                                # comment ids made so far; number of the list created here
    def undo():
        for c in made:
            try: _api(api)("-X", "DELETE", f"repos/{R.REPO}/issues/comments/{c}")
            except Exception: pass
        if new_no:
            try: gh("issue", "close", new_no, "--comment", f"Promotion of #{i['number']} failed: the notes stay there.")
            except Exception: pass
    if collecting: target, todo = str(collecting["number"]), parts
    else:
        gh("label", "create", creator.label("followup"), "--color", "ededed", "--force"); gh("label", "create", NL.LIST, "--color", "ededed", "--force")
        rc, out = gh("issue", "create", "--title", i["title"], "--label", _lane(i), "--label", NL.LIST, "--label", creator.label("followup"), "--body-file", "-",
                     input="Rolling list of BLUE review notes (polish only), carried over from #%d.\n\n" % i["number"] + parts[0])
        new_no = _id(out, r"/issues/(\d+)")
        if rc: return None
        if new_no:                                         # same cache as post_polish: a note right after this finds the new list (search lags)
            try: R.RUNS.mkdir(exist_ok=True); (R.RUNS / f"polish-{_lane(i)}.num").write_text(new_no)
            except OSError: pass
        target, todo = new_no, parts[1:]
    try:
        for t in todo:
            rc, out = gh("issue", "comment", target, "--body-file", "-", input=t)
            if rc: undo(); return None
            c = _id(out, r"issuecomment-(\d+)")
            if c: made.append(c)
    except Exception: undo(); raise
    return undo

BATCH_EVERY_S, BATCH_HOLD_S = 600, 3600     # #6814: look for batches every 10 min; a member of a fresh batch is left out for an hour, a cached list may not show the batch yet
BATCH_FILE = R.RUNS / "auto-batch.json"

def _batch_state(st, disk):
    got = st.get("auto_batch") or {}
    if disk and not got:                                    # after a restart: from the file; a missing or broken one = never ran
        try: got = json.loads(BATCH_FILE.read_text())
        except (OSError, ValueError): got = {}
    if not isinstance(got, dict): got = {}
    try: return {"at": float(got.get("at") or 0), "members": {int(k): float(v) for k, v in (got.get("members") or {}).items()}}
    except (AttributeError, TypeError, ValueError): return {"at": 0.0, "members": {}}

def _auto_batch(issues, prs, gh, log, st, now, disk):
    """#4917, #6814: ready small P2/P3 issues of one area + sub -> one batch issue (flag auto-batch). -> notes. Never raises."""
    import batch_plan, atomic_io
    s = _batch_state(st, disk)
    held = {n: t for n, t in s["members"].items() if now - t < BATCH_HOLD_S}
    seen = []
    def note(*a, input=None):                               # a member counts as batched only once its batch exists
        if a[:2] == ("issue", "comment") and str(a[2]).isdigit(): seen.append(int(a[2]))
        return gh(*a, input=input)
    made = []
    try: made = batch_plan.auto([i for i in issues if i["number"] not in held], prs, note, log)
    except Exception as e: log(f"auto-batch failed: {e!r}"[:200])
    st["auto_batch"] = {"at": now, "members": {**held, **{n: now for n in seen}}}
    if disk:
        try: R.RUNS.mkdir(exist_ok=True); atomic_io.write_text(BATCH_FILE, json.dumps(st["auto_batch"]))
        except OSError: pass
    return [f"auto-batch #{n} filed" for n in made]

def batch_tick(gh=None, log=print, now=None, st=None):
    """#6814, watchdog, every 10 min: only the batches, on the shared open list (no closed issues, no live read). A new task waits at most this long for company; a ready one is never held for it."""
    disk = st is None
    gh, now, st = gh or R.gh, now or time.time(), _st if st is None else st
    if not HF.on("auto-batch") or now - _batch_state(st, disk)["at"] < BATCH_EVERY_S: return None
    got = fetch(gh, "open")
    if got is None: log("auto-batch: GitHub unreadable"); return None
    notes = _auto_batch(*got, gh, log, st, now, disk)
    if notes: log("parked: " + " · ".join(notes))
    return notes

def tick(gh=None, tell=print, log=print, now=None, questions=owner_q_issues, st=None, api=None, alarm=None):
    """Watchdog, once an hour: orphaned batch members and ONE due polish list per lane get ready-for-agent; parked issues -> ONE note
    to the orchestrator. Any gh error: nothing is done."""
    disk = st is None                                      # tests inject their own state and never touch the file
    gh, now, st = gh or R.gh, now or time.time(), _st if st is None else st
    if now - _last_at(st, disk) < EVERY_S: return None
    _mark(st, now, disk)
    got, qs = fetch(gh), questions()
    if got is None or qs is None: log("parked: GitHub unreadable"); return None
    issues, prs = got
    notes = []
    bm = batch_map(issues)
    day = __import__("israel_time").day(now)
    if HF.on("batch") and st.get("batch_day") != day:        # #4343 row 10: once a day strike closed members, close a batch with no open member
        st["batch_day"] = day
        for p in batch_clean(issues):
            b = next(x for x in issues if x["number"] == p["batch"]); old = b.get("body") or ""
            if p["action"] == "strike" and gh("issue", "edit", str(p["batch"]), "--body-file", "-", input=p["body"])[0] == 0:
                hygiene_log.log_action("rewrite", p["batch"], "parked", f"batch: struck closed member(s) {', '.join('#%d' % n for n in p['closed'])}", {"old_body": old})
                notes.append(f"batch #{p['batch']}: struck {len(p['closed'])} closed member(s)")
            elif p["action"] == "close" and gh("issue", "close", str(p["batch"]), "--comment", "Every member of this batch is closed (fixed on the side): nothing left to run, batch closed (#4343).")[0] == 0:
                hygiene_log.log_action("close", p["batch"], "parked", "batch with no open member closed", {"reopen": p["batch"], "old_body": old, "members": p["closed"]})
                notes.append(f"batch #{p['batch']} closed (no open member)")
    notes += _auto_batch(issues, prs, gh, log, st, now, disk)
    for n, b in orphans(issues, bm):
        gh("issue", "edit", str(n), "--add-label", "ready-for-agent")
        gh("issue", "comment", str(n), "--body", f"Batch #{b} closed while this issue stayed open: ready-for-agent is back (#282).")
        notes.append(f"#{n} back to ready-for-agent (batch #{b} closed)")
    polish = sorted((i for i in _open(issues) if is_polish(i)), key=lambda i: i["number"])
    pat = _polish_at(st, disk)
    done = closed_done(gh) if polish else set()            # #5225: notes an earlier list already did
    if done is None: log("parked: closed polish lists unreadable"); polish, done = [], set()
    if polish and HF.on("polish"):                         # #4343 row 11: twin lists of one lane are merged into the newest
        gone = set()
        for keep, drop in twin_lists(polish):
            if any(polish_due(x, list_comments(x["number"], api) or [], now, pat.get(_lane(x)), done) for x in (keep, drop)): continue   # a due list is promoted first and carries its rest into the other (#978)
            if _merge_twin(gh, keep, drop, api, done): gone.add(drop["number"]); notes.append(f"polish #{drop['number']} merged into #{keep['number']} (twin list)")
        polish = [i for i in polish if i["number"] not in gone]
    open_nums = R.pending_nums(_open(issues))             # #3649: same rule as issue selection
    stuck = lambda i: "in-progress" not in i["labels"] and any(b in open_nums and b != i["number"] for b in R.blockers(i.get("body")))   # a released list that cannot start holds no slot
    busy = {_lane(i) for i in polish if _BUSY & set(i["labels"]) and not stuck(i)}          # #978: one promoted batch per lane at a time
    for i in polish:
        lane = _lane(i)
        if _BUSY & set(i["labels"]) or lane in busy: continue
        if not prio_ladder.is_project(i["labels"]): continue      # #5720: factory polish is rung 5 (nice to have): it stays a list, no worker starts it
        cs = list_comments(i["number"], api)
        if cs is None or not polish_due(i, cs, now, pat.get(lane), done): continue
        head, rest = split_list(i, cs, done)
        undo = None
        body = "\n".join(l for l in (i.get("body") or "").splitlines() if code_note(l) or not l.startswith("- ")) if HF.on("polish") else None   # #4343: no note that is not a code task
        try: ok = _promote(gh, polish, i, lane, head, rest, api, body)
        except Exception as e:                             # #1097: gh itself crashed (WinError 206 ...): skip this list, the tick goes on
            log(f"parked: promotion of #{i['number']} failed: {e!r}"); continue
        if ok:
            busy.add(lane); pat[lane] = now; _mark(st, st.get("at", now), disk)
            raw = [l for l in (i.get("body") or "").splitlines() + [l for c in cs for l in (c.get("body") or "").splitlines()] if l.startswith("- ") and not code_note(l)]
            old = [l for l in note_lines(i, cs) if _key(l) in done]
            if old: hygiene_log.log_action("fold", i["number"], "parked", f"{len(old)} note(s) an earlier polish list already did left out (#5225)", {"notes": old})
            if raw: hygiene_log.log_action("fold", i["number"], "parked", f"{len(raw)} note(s) that are not code tasks left out of the promoted polish list", {"notes": raw})
            notes.append(f"#{i['number']} polish list is ready-for-agent (P3)" + (f", {len(rest)} notes carried on" if rest else ""))
    for _, t in parked_alarms(issues, prs, qs, now):      # #1028: through alerts.py, the same notice at most once a day
        (alarm or (lambda *a, **k: None))("parked", re.search(r"#\d+", t)[0], t, every=PARKED_ALERT_MIN)
    try:                                                   # #6814: an estimate above the limit that is neither split nor explained; at most once a day per task
        import batch_plan
        for n, est in batch_plan.oversize(issues):
            (alarm or (lambda *a, **k: None))("parked", f"size#{n}", f"#{n} is estimated at ~{est} lines (limit ~{batch_plan.SIZE_MAX}): split it (split_plan.py plan) or write `Cannot split: <why>`; it may start meanwhile", every=PARKED_ALERT_MIN)
    except Exception as e: log(f"size check failed: {e!r}"[:200])
    if notes:
        tell("PARKED (watchdog, #282): " + " · ".join(notes)); log("parked: " + " · ".join(notes))
    return notes

def _polish_at(st, disk):
    """#4343 row 11: {lane: when its last polish list was promoted}; kept in the state and (production) in AT_FILE so a watchdog reload keeps it."""
    pat = st.setdefault("polish_at", {})
    if disk:
        try: pat.update({k: max(float(v), pat.get(k, 0)) for k, v in json.loads(AT_FILE.read_text()).get("polish_at", {}).items()})
        except (OSError, ValueError, TypeError, AttributeError): pass
    return pat

def _merge_twin(gh, keep, drop, api=None, done=()):
    """#4343 row 11: the notes of the older twin go into the newer list, then the twin is closed with a comment and logged. True when merged; nothing is lost on a failure."""
    cs = list_comments(drop["number"], api)
    if cs is None: return False
    lines = note_lines(drop, cs, done)
    if lines and _carry(gh, drop, lines, keep, api) is None: return False
    if gh("issue", "close", str(drop["number"]), "--comment", f"Twin polish list: its {len(lines)} note(s) moved into #{keep['number']} (#4343).")[0] != 0: return False
    hygiene_log.log_action("fold", drop["number"], "parked", f"twin polish list merged into #{keep['number']}", {"reopen": drop["number"], "into": keep["number"], "notes": lines})
    return True

def _live_lists(gh, polish, lane):
    """#3063: the lane's open, not-busy polish lists RIGHT NOW: the tick's snapshot plus a fresh search, because post_polish may have made
    a list after the snapshot was read (carrying into a second list would give the lane two). An unreadable search = the snapshot alone."""
    out = {x["number"]: x for x in polish if _lane(x) == lane and not _BUSY & set(x["labels"])}
    title = R.polish_title(lane)
    rc, text = gh("issue", "list", "--state", "open", "--search", f'"{title}" in:title', "--json", "number,title,labels")
    try: found = json.loads(text) if rc == 0 else []
    except (ValueError, TypeError): found = []
    for x in found if isinstance(found, list) else []:
        labels = [l["name"] if isinstance(l, dict) else l for l in x.get("labels") or []]
        if x.get("title") == title and not _BUSY & set(labels) and x["number"] not in out: out[x["number"]] = {**x, "labels": labels}
    return list(out.values())

def _promote(gh, polish, i, lane, head, rest, api, body=None):
    """One due polish list -> ready-for-agent (carrying the rest first). True when promoted; False = nothing changed.
    A crash inside (exception) takes the carried copy back before it propagates (#1097)."""
    undo = None
    try:
        with R._POLISH_LOCK:                               # same lock as post_polish: no new list while a note is being posted
            if rest:                                       # the rest goes into the lane's ONE collecting list first, so no note is lost
                others = [x for x in _live_lists(gh, polish, lane) if x["number"] != i["number"]]
                undo = _carry(gh, i, rest, max(others, key=lambda x: x["number"], default=None), api)
                if undo is None: return False
            rc, _ = gh("issue", "edit", str(i["number"]), "--add-label", "ready-for-agent", "--add-label", "P3", "--remove-label", "later", "--remove-label", NL.LIST, *(["--remove-label", NL.NOT_TASK] if NL.NOT_TASK in (i.get("labels") or []) else []),
                       *[x for k, v in (("model:", "model:sonnet"), ("effort:", "effort:medium")) if not any(l.startswith(k) for l in i.get("labels") or []) for x in ("--add-label", v)],   # #3525: a ready list always has model + effort, an existing one is kept
                       *[x for p in ("P0", "P1", "P2") if p in (i.get("labels") or []) for x in ("--remove-label", p)],   # #1474: one P label only
                       "--body-file", "-", input=with_acceptance(head or body or i.get("body"), len(_notes(head)) if head else None))
            if rc:                                         # not promoted: take the carried copy back, the notes stay here
                if undo: undo()
                return False
        return True
    except Exception:
        if undo:
            try: undo()
            except Exception: pass
        raise

_st = {}
