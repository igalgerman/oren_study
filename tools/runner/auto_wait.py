"""#5830 (owner: every open, not-running task reads as ready or blocked, with what it waits for).
A ready task that cannot start (running work holds one of its files, or an open 'Blocked by' task) gets `blocked` + the mark `auto-wait` (ready-for-agent off) and one line
'Waits for #n ... (auto)' in its body; the first pass that finds it free gives ready-for-agent back and takes all three off. A `blocked` task held for the owner or the
orchestrator with no written reason gets the line too. A bare `blocked` label stays bare: ticket_groom / stuck_ladder take it off. A task the pick holds for the core limit, a run cap, a merge-OK or its own PR is marked
the same way (holds() below: ready_hold.split); this pass then asks the pick's own pr_waits for the end of a PR hold, because the pick no longer sees a marked task.
Caller: watchdog.blockers_tick. Pure but for the two effects passed in: read(n) -> the live {state, body, labels} or None, edit(n, add, remove, body or None) -> True."""
import hashlib, json, re, time
import blocker_hygiene as BH, doublework
import no_lane as NL

MARK = "auto-wait"
EDITS_MAX = 10
HOLD = {"needs-orchestrator", "parked-final", "ready-for-human", "needs-info", "later", "verifying", "stuck", *NL.NO_LANE}      # another hold: never made ready by this module
OWNER_WAIT = "waiting-owner"      # #6594: this module's own only next to the mark (a merge-OK wait); else another hold
NAMES_TASK = re.compile(r"#\d+")      # #6594: only a wait that names a task reads as `blocked`
LINE = re.compile(r"^Waits for\b.*\(auto\)\s*$")
CORE = "Waits for a core slot (auto)"
CAP = "Waits for room under a run cap (auto)"
MERGE = "Waits for: the merge OK of its open PR (auto)"
OWN_PR = "Waits for: its open PR (auto)"
MAIN_RED = "Waits for main CI (auto)"
MAIN_BLOCKER = re.compile(r"Blocked by: #(\d+)")
MAIN_RED_STATE = "main_red_hold.json"
PR_CHECK_S = 300      # one live pr_waits read per held task in this time (#4172: never every tick)

def strip(body):
    """The body without this module's line."""
    lines = (body or "").split("\n")
    keep = [line for idx, line in enumerate(lines) if not LINE.match(line)
            and not (idx and lines[idx - 1] == MAIN_RED and MAIN_BLOCKER.fullmatch(line))]
    return "\n".join(keep).rstrip() if len(keep) < len(lines) else body or ""

def file_marked(i):
    """A task marked for a FILE or core-slot wait: a marked owner order keeps its files (doublework.ready_orders; the same two waits as waiting_orders)."""
    return MARK in BH.names(i) and any(LINE.match(l) and (": same file " in l or l.strip() == CORE) for l in (i.get("body") or "").split("\n"))

def view(issues):
    """The open list as it would read without the marks: what the pick's rules judge."""
    out = []
    for i in issues:
        L = BH.names(i)
        if MARK in L and not L & (HOLD | {"in-progress"}): L = (L - {"blocked", MARK, OWNER_WAIT}) | {"ready-for-agent"}
        out.append({**i, "labels": sorted(L)})
    return out

def own_slot(core, seen, R, limit, used):
    """The core tasks the pick starts above a full core limit: R.select itself says so (a free express lane, the canary slot). Each is asked alone: while such a slot is free the pick chooses who takes it."""
    if not core: return set()
    running = [i for i in seen if "in-progress" in i["labels"]]
    off = {i["number"] for i in running if R.off_lane(i["number"])}
    big = 10 ** 6
    return {i["number"] for i in core if R.select(running + [i], big, limit, R.EXPRESS, used, None, off, None, None, R.CANARY_SLOT, R.FAST_LANES,
                                                  open_nums=set(), history={"game": 0, "infra": 0}, order=lambda i: (0,))}

def holds(issues, R, prs, game_prs=None, resumes=lambda n: False, now=None):
    """-> {n: wait line} of the ready (or marked) tasks the pick cannot start for the core limit, a run cap, a merge-OK or their own PR: ready_hold.split's buckets.
    Core and factory only when NO such task can start (else the pick chooses which one). A PR hold counts only while R.pr_waits, the pick's own refusal, says so:
    that call also ends it (it drops the hold file), which no pick does for a marked task. split() names one bucket per task and asks the start guard and the files first:
    a task with its own PR in one of those two is asked for its PR hold here all the same, else a run that takes one of its files would end the mark."""
    import ready_hold
    now = time.time() if now is None else now
    seen = view(issues); by = {i["number"]: i for i in seen}
    limit, used = R.core_limit_now(), R.core_held()
    sp = ready_hold.split(seen, prs, limit, used, runner=R, game_prs=game_prs)
    out = {}
    if used >= limit:
        full = [n for n in sp.get("core", []) if not resumes(n) and not doublework.red_p0(by[n]["labels"])]
        own = own_slot([by[n] for n in full], seen, R, limit, used)
        out.update({n: CORE for n in full if n not in own})
    if not any(R.side_of(by[n]["labels"]) == "infra" for n in sp["startable"] if sp.get("factory")):
        out.update({n: CAP for n in sp.get("factory", [])})
    out.update({n: CAP for k in ("run_cap", "parked") for n in sp.get(k, [])})
    mine = {i["number"] for i in issues if MARK in BH.names(i)}
    state = R.RUNS / "auto_wait_pr.json"
    try: old = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError): old = {}
    if not isinstance(old, dict): old = {}
    new = {}
    owner, with_pr = ready_hold.owner_held(prs), ready_hold.open_pr_issues(prs) | ready_hold.open_pr_issues(game_prs)
    hidden = {MERGE: [], OWN_PR: []}
    for n in sp.get("same_file", []) + sp.get("guard", []):
        h = ready_hold._hold_file(R, n)
        if h is not None or n in with_pr: hidden[MERGE if (h or n in owner) and not (h or {}).get("model") else OWN_PR].append(n)
    for ns, line in ((sp.get("owner", []) + sp.get("refused", []) + hidden[MERGE], MERGE),
                     (sp.get("approver", []) + sp.get("pr_wait", []) + sp.get("stacked", []) + hidden[OWN_PR], OWN_PR)):
        for n in ns:
            at, held = old.get(str(n), (0, False))
            if now - at >= PR_CHECK_S:
                try:
                    at, held = now, bool(R.pr_waits(n))
                    if not held and ready_hold._hold_file(R, n): held = n in mine      # "no" with the hold file still there = the gate could not be read (a real end drops the file)
                except Exception: held = n in mine      # unreadable: nothing changes
            new[str(n)] = [at, held]
            if held: out[n] = line
    if new != old: state.parent.mkdir(parents=True, exist_ok=True); state.write_text(json.dumps(new), encoding="utf-8")
    import main_red
    if blockers := main_red.open_main_red(issues):
        for i in issues:
            n = i["number"]
            if n in blockers:
                continue
            try:
                record = json.loads((R.RUNS / str(n) / MAIN_RED_STATE).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if record.get("repo") == R.REPO:
                out[n] = f"{MAIN_RED}\nBlocked by: #{blockers[0]}"
    return out

def _who(labels):
    if labels & {"ready-for-human", "needs-info"}: return "Waits for: an owner step (auto)"
    if labels & {"needs-orchestrator", "parked-final"}: return "Waits for: the orchestrator's decision (auto)"
    return ""

def _why(n, L, body, going, orders, pending, blockers):
    bl = [b for b in dict.fromkeys(blockers(body)) if b != n and b in pending]
    if bl: return "Waits for " + ", ".join(f"#{b}" for b in bl) + " (auto)"
    if doublework.red_p0(L): return ""
    why = doublework.overlap_why(n, body, going) or ("" if "owner-order" in L else doublework.overlap_why(n, body, orders, one=True))
    m = re.match(r"(#\d+) .*" + doublework.SAME_FILE + r" (\S+)$", why)
    return f"Waits for {m[1]}: same file {m[2]} (auto)" if m else ""

def plan(i, going, orders, with_pr, pending, resumes, blockers, held=None, owned=lambda n: False):
    """-> (add, remove, new body or None) for one open issue. with_pr None = the PR list is unknown: no new mark."""
    n, L, old = i["number"], BH.names(i), i.get("body") or ""
    body = strip(old)
    add, remove, line = set(), set(), ""
    ours = MARK in L
    if owned(n):      # the run cap parked it (starts.hit): its hold, not ours
        if ours and "blocked" in L: remove, line = {MARK}, "Waits for: the orchestrator's decision (auto)"
        else: return [], [], None
    free = not owned(n) and not L & (HOLD | {"in-progress"}) and (ours or ("ready-for-agent" in L and not NL.held(L) and with_pr is not None))
    why = _why(n, L, body, going, orders, pending, blockers) if free and n not in (with_pr or ()) and not resumes(n) else ""
    if free:
        hold = (held or {}).get(n, "")
        if hold.startswith(MAIN_RED + "\n"):
            why = hold if int(hold.rsplit("#", 1)[1]) not in blockers(body) else MAIN_RED
        elif not why:
            why = hold
    if ours and not why and not L & (HOLD | {"in-progress"}) and (protected(i) or BH.line_hold(body)):
        return [], [], None
    if owned(n): pass
    elif why:
        add, remove, line = {MARK}, {"ready-for-agent"}, why
        if NAMES_TASK.search(why): add.add("blocked")      # #6594: a core slot, a run cap or its own PR is no other task
        else: remove.add("blocked")
        if why == MERGE: add.add(OWNER_WAIT)
        elif ours: remove.add(OWNER_WAIT)
    elif ours:
        remove = {MARK}
        if "in-progress" in L: remove |= {"blocked", OWNER_WAIT}
        elif L & HOLD and _who(L): line = _who(L)
        elif L & {"verifying", "stuck"}: pass
        else:      # free, or put aside (later / manual / hand): no bare `blocked`; those labels keep it from starting, and it is ready when they go
            add, remove = {"ready-for-agent"}, remove | {"blocked", OWNER_WAIT}
    elif "blocked" in L and not BH.has_reason({**i, "body": body}):      # also when the cache cut the comments: the label alone says whose step it is
        line = _who(L)
    new = (body.rstrip() + "\n\n" + line).lstrip("\n") if line else body
    return sorted(add - L), sorted(remove & L), None if new == old else new

def tick(open_issues, read, edit, going=None, with_pr=frozenset(), pending=frozenset(), resumes=lambda n: False, blockers=None, log=lambda t: None, limit=EDITS_MAX,
         orders=None, held=None, owned=lambda n: False, allow_release=lambda i: True, judge=lambda n, issue: None,
         record_release=lambda n: None):
    """One pass over the FULL open list. going = [(n, body)] of the files taken (runner.files_going). -> the issues changed."""
    blockers = blockers or (lambda body: BH.in_line(body))
    issues = [{**i, "labels": sorted(BH.names(i))} for i in open_issues]
    if going is None: going = [(i["number"], i.get("body") or "") for i in issues if "in-progress" in i["labels"]]
    orders, done = doublework.ready_orders(issues) if orders is None else orders, []
    args = (going, orders, with_pr, pending, resumes, blockers, held, owned)
    for i in sorted(issues, key=lambda i: i["number"]):
        if len(done) >= limit: break
        if not any(plan(i, *args)): continue
        live = read(i["number"])      # the cache may be minutes old: decide again on the live labels and body
        if not live or live.get("state", "OPEN") != "OPEN": continue
        labels = BH.names(live)
        cur = {**i, **live, "comments": live.get("comments"), "body": live.get("body") or "",
               "labels": sorted(labels)}
        hold = BH.comment_hold(cur) if BH.comments_read(live) else None
        if hold and "in-progress" not in labels and not BH.BODY_HOLD.search(live.get("body") or ""):
            if remember_comment_hold(i["number"], cur, hold.end, edit, judge):
                done.append(i["number"])
            continue
        add, remove, body = plan(cur, *args)
        released = "in-progress" not in labels and ("ready-for-agent" in add if MARK in labels else "blocked" in remove)
        if released and (not BH.comments_read(live) or not allow_release(cur)): continue
        if not (add or remove or body is not None) or not edit(i["number"], add, remove, body): continue
        if released:
            record_release(i["number"])
        done.append(i["number"]); log(f"auto-wait: #{i['number']} +{add} -{remove}" + ("" if body is None else " (wait line)"))
    return done

# These labels can describe a legacy dependency-only wait. Other holds require
# their own release path. An owner order by itself is not an owner hold.
DEPENDENCY_HOLDS = {*NL.NO_LANE, "needs-orchestrator"}
WAIT_LABELS = HOLD | {"blocked", MARK, OWNER_WAIT}
PROTECTED_LABELS = (HOLD - DEPENDENCY_HOLDS - {"stuck"}) | {
    "in-progress", "owner-worker", "keep-owner", "owner-decision", "owner",
    "main-red", "guard", "permission", "needs-permission", "needs-approval",
}


def protected(issue):
    """Recognize independent holds in labels, the body or trusted comments."""
    from task_class import HANDS_OFF_LABELS

    if BH.names(issue) & (PROTECTED_LABELS | HANDS_OFF_LABELS):
        return True
    return BH.comment_hold(issue) is not None or any(
        BH.COMMENT_HOLD.match(line) and not LINE.match(line)
        for line in (issue.get("body") or "").splitlines())


HOLD_REVIEW = re.compile(r"^[ \t*-]*Hold review(?:ed)?(?: \(#6501\))?"
                         r"(?:, \d{4}-\d{2}-\d{2} \d{1,2}:\d{2} Israel time)?:", re.I)


def hold_review(issue):
    """Describe the live hold evidence and whether its latest trusted note reviewed it."""
    from trust import login, only

    comments = [(c.get("createdAt") or "", login(c), c["body"])
                for c in only(issue.get("comments"))]
    release, merge = issue.get("last_release", 0), issue.get("last_merge", 0)
    evidence = [issue.get("body") or "", sorted(BH.names(issue)), comments, release, merge]
    signature = hashlib.sha256(json.dumps(evidence).encode()).hexdigest()
    at, _, body = comments[-1] if comments else ("", "", "")
    reviewed_at = BH.event_time(at)
    recorded = (reviewed_at is not None and release is not None and merge is not None
                and reviewed_at >= max(release, merge) and bool(HOLD_REVIEW.match(body)))
    return {"signature": signature, "reviewed_at": reviewed_at if recorded else None}


def remember_comment_hold(n, issue, end, edit, judge):
    """Write the end condition without touching labels or dependencies."""
    judge(n, issue)
    if end is None:
        return False
    body = (issue.get("body") or "").rstrip()
    return edit(n, [], [], f"{body}\n\nHold: {end}".lstrip("\n"))


# #6593: a wait may get a new date once. One record per waiting task, kept by the inbox pass (groom.inbox_waits).
MOVES_ASK = 2                                   # the second new date asks for a decision
KEEP_S = 86400                                  # held again within this time = the same wait
NEXT_STEP = re.compile(r"(?im)^[ \t>*-]*Next step:[ \t]*[^:\n]{2,40}:[ \t]*\S.*$")          # `Next step: <who>: <what>`
WINDOW = re.compile(r"(?im)^[ \t>*-]*Window ends:[ \t*]*(\d{4}-\d{2}-\d{2}[ \t]+\d{1,2}:\d{2})")
OWNER_HOLD_LABELS = {NL.OWNER_STEP, "ready-for-human", "needs-info", "owner-decision", "keep-owner", "owner"}
# The one step that ends a hold which no script and no model releases.
STEPS = {
    "guard": "the orchestrator sets one supervised guard session for the refused step",
    "permission": "the owner changes that one permission, or says no",
    "money": "the owner answers one question about the cost",
    "privacy": "the owner decides the privacy point",
    "secrets": "the owner adds the key or login with one command",
    "owner": "the owner answers its card or does its to-do item",
    "hold": "the orchestrator reads the hold comment and ends it with `Hold released:` or names the step",
}
KINDS = (
    ("guard", re.compile(r"(?<!budget )(?<!name )\bguard\b", re.I)),
    ("permission", re.compile(r"\bpermissions?\b|\bsettings\b", re.I)),
    ("money", re.compile(r"\b(?:money|paid|payments?|charges?|billing|costs?|purchase)\b", re.I)),
    ("privacy", re.compile(r"\bprivacy\b|\bplay (?:data|log)\b", re.I)),
    ("secrets", re.compile(r"\bsecrets?\b|\blogins?\b|\bpasswords?\b|\bcredentials?\b|\bapi[ _-]?keys?\b|\bowner key\b", re.I)),
    ("owner", re.compile(r"(?<!no )\bowner\b(?![- ](?:worker|task|order|window))|\bOWNER-ACTION\b", re.I)),
)


PERMISSION_LABELS = {"permission", "needs-permission", "needs-approval"}
RUN_CAP = "parked-final"


def refusal(issue):
    """#6722: 'guard' or 'permission' when such a refusal holds the task, else ''. A `Due:` line that only says "settings" is no refusal."""
    from due import DUE_RE

    if held_kind(issue) == "guard":
        return "guard"
    body = "\n".join(ln for ln in (issue.get("body") or "").splitlines() if not DUE_RE.match(ln))
    return "permission" if BH.names(issue) & PERMISSION_LABELS or held_kind({**issue, "body": body}) == "permission" else ""


def waits_for_day(issue, now=None):
    """#6722: a held task with a future `Due:`, a clear step and nothing else open waits for its day; it is not stuck.
    Not: a day the stuck pass wrote, the owner's turn, the run cap, a guard or permission refusal. An open blocker is the caller's line."""
    from due import SET_BY, due_line, due_of

    labels, body = BH.names(issue), issue.get("body") or ""
    if labels & (OWNER_HOLD_LABELS | {OWNER_WAIT, RUN_CAP}) or not labels & (NL.HELD | {"needs-orchestrator", "later"}):
        return False
    dated = due_of(body)
    if not dated or dated[1] <= (time.time() if now is None else now):
        return False
    line = due_line(body)
    if SET_BY in line:
        return False
    step = (re.search(r"\w", line.split(dated[0][-5:], 1)[-1]) or NEXT_STEP.search(body) or BH.READING.search(body)
            or re.search(r"(?m)^Waits for\b", body))
    return bool(step) and not refusal(issue)


def held_kind(issue):
    """-> the kind of guard, permission, money, privacy, secrets or owner hold on the task, or ''. It reads labels, hold lines of the body and trusted hold comments; a doubt counts as held."""
    from due import DUE_RE, SET_BY
    from trust import only

    labels = BH.names(issue)
    lines = [ln for ln in (issue.get("body") or "").splitlines()
             if not LINE.match(ln) and SET_BY not in ln and (BH.COMMENT_HOLD.match(ln) or BH.LINE.match(ln) or DUE_RE.match(ln))]
    said = []
    for c in only(issue.get("comments") or []):
        for ln in (c.get("body") or "").splitlines():
            if BH.RELEASE.match(ln): said = []
            elif not LINE.match(ln) and any(p.search(ln) for p in (BH.COMMENT_HOLD, BH.GUARD_REFUSAL, BH.GUARD_WAIT, BH.ACTIVE_HOLD)): said.append(ln)
    text = "\n".join(lines + said)
    for kind, pattern in KINDS:
        if pattern.search(text) or (kind == "permission" and labels & {"permission", "needs-permission", "needs-approval"}) or (kind == "guard" and "guard" in labels):
            return kind
    if labels & OWNER_HOLD_LABELS:
        return "owner"
    return "hold" if said else ""      # a trusted hold comment that no kind names (an access token, a credit card): still held


def first_hold(issue, fallback):
    """The time of the oldest trusted hold comment, else `fallback`."""
    from trust import only

    ats = [BH.event_time(c.get("createdAt")) for c in only(issue.get("comments") or [])
           if BH.COMMENT_HOLD.search(c.get("body") or "")]
    return min([fallback, *[a for a in ats if a]])


def track_holds(now, waiting, open_numbers, holds, seen_since, moved_before=None):
    """Update {str(n): record} from one full snapshot. record: first (first hold), due (last Due text), moves, window (the fixed end of a reading's measuring window),
    step / step_moves (the named step and the moves it answered), undecided, asked (when the decision was asked)."""
    import due

    for n, i in waiting.items():
        body = i.get("body") or ""
        reading = i.get("reading_only") or BH.READING.search(body)
        window = reading and WINDOW.search(body)
        r = holds.get(str(n))
        if r is None:      # a reading with a window takes no earlier count: moves inside its window do not count
            moves = 0 if window else int((moved_before or {}).get(str(n), 0))
            r = holds[str(n)] = {"first": first_hold(i, seen_since[str(n)]), "moves": moves}
        r.pop("left", None)
        if window and "window" not in r and (end := due.due_of(f"Due: {window[1]}")):
            r["window"] = end[1]        # the first value: a window that is moved is not a fixed one
        inside = bool(reading) and now < r.get("window", 0)
        dated = due.due_of(body)
        if dated and dated[0] != r.get("due") and due.SET_BY not in due.due_line(body):      # #6722: the script's day is no move
            if r.get("due") and not inside: r["moves"] += 1
            r["due"] = dated[0]
        steps = NEXT_STEP.findall(body)
        line = steps[-1].strip() if steps else None      # the newest step is the last one
        if line and line != r.get("step"): r.update(step=line, step_moves=r["moves"])
        r["undecided"] = not inside and r["moves"] >= MOVES_ASK and not (line and r.get("step_moves", -1) >= r["moves"])
        if not r["undecided"]: r.pop("asked", None)
    for key in [k for k in holds if int(k) not in waiting]:
        r = holds[key]
        r.setdefault("left", now)
        if int(key) not in open_numbers or now - r["left"] >= KEEP_S: del holds[key]


def due_hold(issue):
    """A hold label plus text after the time on a `Due:` line: that text may be the hold's reason, so the inbox judges it."""
    from due import DUE_RE

    body = issue.get("body") or ""
    return bool(BH.names(issue) & DEPENDENCY_HOLDS) and any(
        re.search(r"\w", body[m.end():].split("\n", 1)[0].replace("_", "")) for m in DUE_RE.finditer(body))


def release_waits(issues, read, edit, closed, now, *, cards=frozenset(),
                  guarded=lambda n: False, prs=frozenset(), log=lambda line: None, trusted=lambda i: True,
                  judge=lambda n, issue: None, record_release=lambda n: None):
    """Inbox fast pass. Read the task and every candidate blocker live before releasing."""
    import due

    closed = set(closed)
    by = {i["number"]: i for i in issues}
    observed = {}

    def live(n):
        if n not in observed:
            try:
                observed[n] = read(n) or {}
            except OSError:
                observed[n] = {}
        return observed[n]

    def until(i):
        body = wait_labels.strip_state(strip(i.get("body")))
        lines = [line for line in body.splitlines() if BH.LINE.match(line)]
        dated = due.due_of(body)
        return body, lines, dated

    import wait_labels      # it imports this module

    eligible = DEPENDENCY_HOLDS | NL.HELD | {MARK, "ready-for-agent"}
    done = []
    migrated = 0
    for cached in issues:
        n = cached["number"]
        labels = BH.names(cached)
        if not NL.is_task(cached) or not labels & (eligible | WAIT_LABELS) or "in-progress" in labels:
            continue
        _, lines, dated = until(cached)
        candidate = (not cached.get("merge_unknown") and n not in prs and cards is not None and n not in cards and labels & eligible
                     and (any(b in closed or by.get(b, {}).get("reading_only") for line in lines for b in BH.refs(line))
                          or (dated and not lines and (dated[1] <= now or "last_merge" not in cached))))      # #6594: with no merged code a date holds nothing
        # A known comment hold also needs a body line when there is no dependency to release.
        if not candidate and not (BH.comment_hold(cached) and not BH.BODY_HOLD.search(cached.get("body") or "")):
            continue
        current = live(n)
        if (current.get("state") != "OPEN" or "in-progress" in BH.names(current)
                or not trusted(current) or not BH.comments_read(current)):
            continue
        current = {**cached, **current}
        hold = BH.comment_hold(current)
        if hold:
            if not BH.BODY_HOLD.search(current.get("body") or ""):
                if hold.end is None:
                    judge(n, current)
                elif migrated < EDITS_MAX:
                    remember_comment_hold(n, current, hold.end, edit, judge)
                    migrated += 1
            continue
        # Live comments can supersede cached evidence. Keep the existing
        # protection for independent holds in either version of the task.
        if (not candidate or guarded(n) or protected(current)
                or protected({**cached, "comments": current["comments"]})):
            continue
        labels = BH.names(current)
        if not labels & eligible or due_hold(current) or due.SET_BY in (current.get("body") or ""):      # #6722: a stuck task is the orchestrator's
            continue
        body, lines, dated = until(current)
        ahead = bool(dated and dated[1] > now and "last_merge" in current)      # #6594: only merged code waits for its date
        if any(BH.REASON.search(line) for line in body.splitlines() if not BH.LINE.match(line)
               and not (dated and due.DUE_RE.match(line))):
            continue
        auto_lines = [line for line in (current.get("body") or "").splitlines() if LINE.match(line)]
        if any(not BH.AUTO_DEPENDENCY.fullmatch(line) for line in auto_lines):
            continue
        if lines:
            if ahead or not all(BH.local_dependency(line) for line in lines):
                continue
            numbers = {b for line in lines for b in BH.refs(line)}
            if not all(
                (b in closed and live(b).get("state") == "CLOSED")
                or (b in by and BH.reading_edge(b, lines, by[b])
                    and live(b).get("state") == "OPEN"
                    and live(b).get("updatedAt") == by[b].get("updatedAt"))
                for b in numbers
            ):
                continue
            body, _ = BH.strip_closed(body, numbers)
        elif not dated or ahead or labels & DEPENDENCY_HOLDS or not NL.held(labels):
            continue
        remove = sorted(labels & (DEPENDENCY_HOLDS | NL.HELD | {MARK}))
        add = [] if "ready-for-agent" in labels else ["ready-for-agent"]
        if edit(n, add, remove, body):
            record_release(n)
            done.append(n)
            log(f"inbox: #{n} released")
    return done
