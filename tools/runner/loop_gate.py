"""#4324 the re-spend gate: loop waste AFTER the first review (plan sections 2 and 4, phase 2). Pure decisions plus a small log; runner.py carries only hook calls.
One switch `loop-gate` (hygiene_flags): off | shadow | on, default shadow (the decision is logged as a would-be, today's behaviour runs). Fail-open everywhere:
any error, or a fact that cannot be read, means the runner acts as today. No owner card, question or message is sent from here.

1. Proof for red (judge_proof): a `VERDICT: FIX` point blocks only when it names a file:line (that exists in the PR head) or a test name; an unproven point is
   logged on the PR as a note and starts no fix round. All points unproven = the verdict is a PASS.
2. No second review of the same version (skip_review): a head that already has a verdict gets no new review; after a PASS a new review runs only when the PR's own
   changed lines differ from the reviewed head (a merge of main alone does not count).
3. Stop after a pass (decide): a PR with a PASS on its own lines and CI not red goes to merge (FINISH), never to another fix round.
4. The ladder after LADDER_RUNS (4) model runs (build, review, one fix, one check) (decide): green + pass = FINISH; only unproven points = FINISH; ONE proven
   blocking point = one last fix run with that exact list, then CI decides; anything else = a protected task goes to the orchestrator, an ordinary factory task is
   closed with one line (listed weekly); a protected task is never closed by the script. No diagnosis issue, no planner run.
   finish_ok() is the ONE FINISH rule (a sweep that wants the same rule imports it, never a copy; no other caller today).
   The last fix and a FINISH write a `gate` row to the review log (not a model PASS): the merge gate counts the head as covered, opus_pass does not (the Opus approver looks first).
5. Acceptance quality gate (acceptance_quality / acceptance_gate): an ordinary task whose Acceptance has no checkable line or more than 8 points goes once to the
   inbox for a rewrite instead of starting a worker. Shadow first; it acts only when the switch is `on` AND the shadow log is 7 days old with fewer than
   1 in 10 would-holds wrongly held (the task was built and merged with no rewrite).
Stats events: loop_stop (rung / why), loop_hold; the HYGIENE line counts them (note()).
Run: python3 tools/runner/test_loop_gate.py"""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hygiene_flags as HF

LOG, STATE = "loop_gate_log.jsonl", "loop_gate_state.json"
LADDER_RUNS = 4                  # build, review, one fix, one check
MAX_POINTS = 8                   # Acceptance points
SHADOW_DAYS, WRONG_MAX = 7, 0.10
HOLD_MAX_S = 24 * 3600           # an Acceptance hold ends by itself after a day (the task starts as today)
IO = {}                          # tests inject: runs, now

def _runs():
    if IO.get("runs"): return Path(IO["runs"])
    import runner as R
    return R.RUNS

def mode():
    """off | shadow | on. An unknown value or any error counts as off (the runner acts as today)."""
    try:
        s = HF.state("loop-gate")
        return s if s in ("off", "shadow", "on") else "off"
    except Exception: return "off"

def _read(p, default):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default
def _write(p, d):
    try: Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass

def log(kind, n, runs=None, now=None, **kw):
    """One line to the gate log (the nightly HYGIENE note counts it). Never raises."""
    try:
        p = Path(runs or _runs()) / LOG; p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh: fh.write(json.dumps({"ts": time.time() if now is None else now, "kind": kind, "issue": n, "mode": mode(), **kw}) + "\n")
    except Exception: pass

# ---------- 1. proof for red ----------
FILE_LINE = re.compile(r"(?<![\w/.-])@?((?:[\w.+-]+/)*[\w.+-]*\w\.[A-Za-z][A-Za-z0-9]{0,5}):(\d+)(?:-\d+)?\b")
TEST_NAME = re.compile(r"\b(test_\w+|[\w.-]+\.test\.(?:js|mjs|ts)|test_[\w-]+\.py)\b")

def split_points(verdict):
    """`VERDICT: FIX a; b` (the points one verdict line carries, `;` separated, the severity form `[1] @f.py:3 text` too) -> [point texts]. A bare FIX -> []."""
    first = (verdict or "").strip().split("\n")[0]
    t = re.sub(r"^(?:VERDICT:\s*)?FIX\b[:\s-]*", "", first)
    return [p.strip() for p in re.split(r";\s+|;$", t) if p.strip()]

def proven(point, exists=None):
    """True when the point names a file:line from the PR head (exists(path, line) -> True | False | None; None = cannot tell = counts as proof) or a failing test name."""
    for m in FILE_LINE.finditer(point or ""):
        path, line = m.group(1), int(m.group(2))
        try: ok = exists(path, line) if exists else None
        except Exception: ok = None
        if ok is None or ok: return True
    m = TEST_NAME.search(point or "")
    if m:
        name = m.group(1)
        if not re.search(r"[./]", name): return True                    # a bare test name: there is no cheap way to check it
        try: ok = exists(name, None) if exists else None
        except Exception: ok = None
        return ok is None or bool(ok)
    return False

def judge_proof(verdict, exists=None):
    """A FIX verdict -> {"proven": [...], "unproven": [...], "verdict": the verdict with only the proven points, or a PASS when none is proven}.
    A verdict that is not a FIX, or a bare FIX (no point to judge), comes back unchanged with empty lists."""
    first = (verdict or "").strip().split("\n")[0]
    if not re.match(r"VERDICT:\s*FIX\b", first): return {"proven": [], "unproven": [], "verdict": verdict}
    pts = split_points(first)
    if not pts: return {"proven": [], "unproven": [], "verdict": verdict}
    ok = [p for p in pts if proven(p, exists)]
    bad = [p for p in pts if p not in ok]
    new = ("VERDICT: FIX " + "; ".join(ok)) if ok else "VERDICT: PASS"
    return {"proven": ok, "unproven": bad, "verdict": new}

def note_text(unproven, why="no file and line or failing test name from the PR head"):
    """The PR comment for points that start no fix round (a plain list, no verdict line)."""
    return ("Runner (loop gate, #4324): these review points are logged as notes and start no fix round (" + why + "):\n"
            + "\n".join("- " + p for p in unproven) + "\n")

# ---------- 2. no second review of the same version ----------
def last_pass_head(pr, runs=None):
    """The newest head with a review PASS / PASS-NOTES in the review log, '' when none."""
    import review_log
    got = [r.get("head") for r in review_log.rows(runs) if r.get("pr") == int(pr) and r.get("kind") in ("review", "rereview") and r.get("verdict") in review_log.PASSES]
    return got[-1] if got else ""

def _would_carry(pr, old, new, runs, cfg, git, main_ref):
    """review_cut.skip_main_merge's test without its carry write (shadow reads only)."""
    import mechsync, review_cut, review_log
    return bool(review_cut.enabled(cfg) and review_log.opus_pass(pr, old, runs) and mechsync.only_main_moved(git, old, new, main_ref))

def skip_review(pr, head, runs, cfg, git, main_ref, write=True):
    """-> why a review of `head` is not needed ('same-head' | 'main-merge'), '' = review it. A head with a verdict is not reviewed again; a head that is only clean
    merges of main on a PASSed head (the PR's own lines are the same) is not either (CI decides). write=False never carries the PASS row (shadow reads only); never raises."""
    try:
        import review_cut, review_log
        if not head: return ""
        if review_log.pass_on_head(pr, head, runs): return "same-head"
        old = last_pass_head(pr, runs)
        if old and old != head and (review_cut.skip_main_merge(pr, old, head, runs, cfg, git, main_ref) if write else _would_carry(pr, old, head, runs, cfg, git, main_ref)): return "main-merge"
    except Exception: pass
    return ""

def own_pass(pr, head, runs, git, main_ref):
    """True when a review PASS exists on `head` or on an earlier head whose own changed lines equal those of `head` (main merges only in between)."""
    try:
        import mechsync, review_log
        if review_log.pass_on_head(pr, head, runs): return True
        old = last_pass_head(pr, runs)
        return bool(old and old != head and mechsync.only_main_moved(git, old, head, main_ref))
    except Exception: return False

# ---------- 3 and 4. the decision ----------
def finish_ok(own_pass_, ci):
    """THE FINISH rule (shared with the daily sweep): the PR has a PASS on its own lines and its CI is not red -> send it to the merge path, no model run."""
    return bool(own_pass_) and ci != "red"

def decide(kind, proven_pts, unproven_pts, runs_done, own_pass_, ci, group, last_fix_used=False):
    """What the loop does with a review verdict of kind `kind`. Pure. -> {"action": continue | finish | last-fix | escalate | close, "rung": str, "points": [..], "why": str}.
    continue = today's path (a fix round with the proven points). The ladder applies from LADDER_RUNS model runs on; the PASS and proof rules apply always."""
    out = lambda a, rung="", pts=(), why="": {"action": a, "rung": rung, "points": list(pts), "why": why}
    if kind != "fix": return out("continue")
    if finish_ok(own_pass_, ci): return out("finish", "pass", why="a PASS on the PR's own lines and CI is not red: merge, no fix round")
    if not proven_pts and unproven_pts and ci != "red": return out("finish", "unproven", why="only points with no file:line or test name: logged as notes")
    if runs_done < LADDER_RUNS: return out("continue", pts=proven_pts)
    if len(proven_pts) == 1 and not last_fix_used: return out("last-fix", "one-point", proven_pts, "one proven blocking point: one last fix run, then CI decides")
    if group == "ordinary": return out("close", "ordinary", proven_pts, f"{runs_done} model runs and still blocking: an ordinary factory task is closed with one line")
    return out("escalate", "protected", proven_pts, f"{runs_done} model runs and still blocking: a protected task goes to the orchestrator")

def close_text(points):
    return ("Runner (loop gate, #4324): closed as not planned after " + str(LADDER_RUNS) + " model runs with a blocking review point left; listed in the weekly round. "
            "Undo: reopen this issue. Blocking: " + "; ".join(points)[:300])

def escalation_text(n, points, runs_done, reviews):
    """The issue comment when the ladder hands a PROTECTED task to the orchestrator (not the 'still RED after N fix rounds' text: the ladder counts model runs)."""
    each = 9000 // max(1, len(reviews))
    parts = [f"### Review {i}\n```\n{(t or '').strip()[-each:]}\n```" for i, t in enumerate(reviews, 1)]
    return (f"Runner (loop gate, #4324): {runs_done} model runs and the review still blocks with: " + "; ".join(points)[:600]
            + f". For the orchestrator: decide (fix by hand, split, or close). Reviews of #{n} in this run:\n\n" + "\n\n".join(parts))

def record_gate(pr, head, n=None, runs=None):
    """The head is covered for the merge gate without a model PASS: one `gate` row (review_log.head_covered counts it; opus_pass, pass_on_head and last_pass_head do not,
    so the Opus approver still looks first and a later review is not skipped for it). Never raises."""
    try:
        import review_log
        return review_log.record(pr, head, "loop-gate", "", "gate", "pass", runs or _runs(), task=n)
    except Exception: return False

def ci_state(red_checks, pending=False):
    """'red' when any check of the head failed, else 'pending' | 'green'."""
    return "red" if red_checks else ("pending" if pending else "green")

def exists_in_head(git, head):
    """-> exists(path, line) over git(args) -> (rc, out): True when `path` is in the PR head (and has `line` lines), False when it is not, None (cannot tell: counts as proof)
    when the head commit itself cannot be read."""
    def ex(path, line):
        if not head or git(["cat-file", "-e", head + "^{commit}"])[0]: return None
        rc, out = git(["show", f"{head}:{path}"])
        if rc: return False
        return True if line is None else len(out.splitlines()) >= int(line)
    return ex

def last_fix_used(n, runs=None):
    """True when the ONE last fix run of the ladder was already taken for task n."""
    try: return bool((_read(Path(runs or _runs()) / STATE, {}).get("last_fix") or {}).get(str(n)))
    except Exception: return False                 # a state file that is not a dict: as if never used (fail-open)

def mark_last_fix(n, runs=None):
    try:
        p = Path(runs or _runs()) / STATE; st = _read(p, {}); st.setdefault("last_fix", {})[str(n)] = int(time.time()); _write(p, st)
    except Exception: pass

def skip_hook(n, pr, head, runs, cfg, git_factory, main_ref, stat=None, now=None):
    """The runner's review-start hook (rule 2): -> the reason a review is not run ('main-merge'; a same-head PASS is skipped by review_cut already), '' = review it.
    Shadow logs the would-skip and returns ''; off returns ''."""
    try:
        m = mode()
        if m == "off": return ""
        box = []
        def git(a):                                             # fetched only when a git question is asked at all
            if not box: box.append(git_factory())
            return box[0](a)
        why = skip_review(pr, head, runs, cfg, git, main_ref, write=(m == "on"))
        if why != "main-merge": return ""
        log("would-stop" if m == "shadow" else "stop", n, runs, now, rung="skip", action="skip-review", why=why, pr=pr)
        if m == "shadow": return ""
        if stat: stat("loop_stop", rung="skip", action="skip-review", why=why)
        return why
    except Exception: return ""

# ---------- the loop hook: one call after a review verdict ----------
FIX_FIRST = re.compile(r"VERDICT:\s*FIX\b")
HEADER = "Loop gate (#4324): only the points on the VERDICT line above start this fix round; the other points of the review below are notes, do not fix them.\n"

def after_review(n, pr, verdict, rv, group, ad, runs=None, now=None):
    """The ONE runner hook after a review's FIX verdict. ad = adapters {runs_done() -> int, own_pass() -> bool, red_checks() -> [names], exists(path, line), comment(text), stat(event, **kw),
    last_fix_used -> bool}. -> None (today's path: shadow, off, not a FIX with points, any error) or {"action", "verdict", "rv", "why", "points"} with action
    reduced (a fix round with only the proven points) | finish (treat as PASS: merge path) | last-fix | close | escalate. Logs every decision (a would-be in shadow)."""
    try:
        m = mode()
        first = (verdict or "").strip().split("\n")[0]
        if m == "off" or not FIX_FIRST.match(first) or "FIX pre-check" in first: return None
        j = judge_proof(verdict, ad.get("exists"))
        if not j["proven"] and not j["unproven"]: return None
        d = decide("fix", j["proven"], j["unproven"], int(ad["runs_done"]()), bool(ad["own_pass"]()), ci_state(ad["red_checks"]()), group, bool(ad.get("last_fix_used")))
        act, rung = d["action"], d["rung"]
        if act == "continue":
            if not (j["unproven"] and j["proven"]): return None
            act, rung, d = "reduced", "proof", {**d, "why": "points with no file:line or test name are notes"}
        out = {"action": act, "why": d["why"], "points": d["points"] or j["proven"], "verdict": verdict, "rv": rv}
        if act == "reduced": out.update(verdict=j["verdict"], rv=HEADER + j["verdict"] + "\n\n" + (rv or ""))
        elif act == "last-fix": out.update(verdict="VERDICT: FIX " + d["points"][0], rv=HEADER + "VERDICT: FIX " + d["points"][0] + "\n\n" + (rv or ""))
        elif act == "finish": out.update(verdict="VERDICT: PASS", rv=rv)
        log("would-stop" if m == "shadow" else "stop", n, runs, now, rung=rung, action=act, why=d["why"][:160], pr=pr)
        if m == "shadow": return None
        try: ad["stat"]("loop_stop", rung=rung, action=act, why=d["why"][:120])
        except Exception: pass
        notes = j["unproven"] + (j["proven"] if act == "finish" else [])
        if notes and act in ("reduced", "finish"):
            try: ad["comment"](note_text(notes, d["why"] if act == "finish" else "no file and line or failing test name from the PR head"))
            except Exception: pass
        return out
    except Exception: return None

# ---------- 5. the Acceptance quality gate ----------
HEAD = re.compile(r"^#{2,3}\s*Acceptance\b.*$", re.I | re.M)
NEXT = re.compile(r"^(?:#{1,3}\s+\S|Out of scope\b)", re.I)
BULLET = re.compile(r"^\s*(?:[-*]\s*(?:\[[ xX]\]\s*)?|\d+[.)]\s+)(.+)$")
CHECKABLE = re.compile(r"`[^`]+`|\b[\w./-]+\.(?:py|js|html|css|json|toml|md|sh|yml|yaml)\b|\b(?:test|tests)\b|\btest_\w+|\b(?:python3?|node|bash|gh|npm|pytest|curl)\b|\bexit \d|\b(?:fails?|passes|prints|returns|logs?|shows?|sends?|posts?|comments?|closes|opens|counts?)\b", re.I)

def acceptance_points(body):
    """The bullet points of the `## Acceptance` section (up to the next heading or `Out of scope`), a wrapped line joins its point."""
    m = HEAD.search(body or "")
    if not m: return []
    out = []
    for line in (body or "")[m.end():].splitlines():
        if NEXT.match(line.strip()): break
        b = BULLET.match(line)
        if b: out.append(b.group(1).strip())
        elif out and line.strip() and line.startswith((" ", "\t")): out[-1] += " " + line.strip()
    return out

def acceptance_quality(body):
    """-> (ok, why). Not ok: more than MAX_POINTS points, or no point with a checkable word (a test name, a file, a command or an observable result). An issue with NO Acceptance
    section is not judged here (the runner's own gate asks the inbox for it)."""
    pts = acceptance_points(body)
    if not pts: return True, ""
    if len(pts) > MAX_POINTS: return False, f"{len(pts)} Acceptance points (more than {MAX_POINTS})"
    if not any(CHECKABLE.search(p) for p in pts): return False, "no checkable Acceptance line (no test name, file, command or observable result)"
    return True, ""

def _fp(body):
    import hashlib; return hashlib.sha1(" ".join(acceptance_points(body)).encode("utf-8")).hexdigest()[:12]

def acceptance_acts(st, now, m=None):
    """True when the hold really holds: switch `on` AND the shadow log is SHADOW_DAYS old AND under WRONG_MAX of its would-holds were wrongly held."""
    m = m or mode()
    if m != "on": return False
    since = st.get("shadow_since")
    if not since or now - since < SHADOW_DAYS * 86400: return False
    done = [v for v in (st.get("would") or {}).values() if v.get("wrong") is not None]
    return bool(done) and sum(1 for v in done if v["wrong"]) / len(done) < WRONG_MAX      # no judged would-hold = no evidence = no action

def acceptance_gate(issue, group, now=None, runs=None, ask=None, stat=None):
    """The start check of one pick. -> True = hold this pick (acts only per acceptance_acts); False = starts as today (also on any error or switch off). A task is asked ONCE
    (ask(text) -> the inbox line); a rewrite (the Acceptance changed) or HOLD_MAX_S ends the hold. Only an ordinary factory task, never P0 / express / bug."""
    try:
        m = mode()
        if m == "off" or group != "ordinary": return False
        names = {(l.get("name") if isinstance(l, dict) else l) for l in issue.get("labels") or []}
        if names & {"P0", "express", "bug"}: return False
        ok, why = acceptance_quality(issue.get("body"))
        if ok: return False
        now = time.time() if now is None else now; runs = Path(runs) if runs else _runs(); n = issue["number"]; fp = _fp(issue.get("body"))
        st = _read(runs / STATE, {}); st.setdefault("shadow_since", now); acts = acceptance_acts(st, now, m)
        w = st.setdefault("would", {}); rec = w.get(str(n))
        if not rec or rec.get("fp") != fp:
            rec = w[str(n)] = {"fp": fp, "at": now, "why": why, "asked": False, "wrong": None}
            log("acceptance-would" if not acts else "acceptance-hold", n, runs, now, why=why)
            if stat: stat(n, "loop_hold", why=why, acts=acts)
        held = acts and now - rec["at"] < HOLD_MAX_S
        if acts and not rec["asked"] and ask:                       # no way to ask (no inbox) = never hold: nobody would see the line
            ask(f"rewrite Acceptance: #{n} ({why}); make every point checkable (a test name, a file, a command or an observable result), at most {MAX_POINTS} points")
            rec["asked"] = True
        _write(runs / STATE, st)
        return bool(held and rec["asked"])
    except Exception: return False

def acceptance_tick(now, closed_issues, fetch, runs=None):
    """Judges each open would-hold whose issue is in `closed_issues` (the cache's closed list: only the numbers are used, its closed rows carry no body).
    fetch(n) -> {"body", "state_reason"} read LIVE (None = could not read: tried again next tick). Only a COMPLETED close is judged: WRONG when the body has
    the same Acceptance text it was judged on, RIGHT when the text changed. Any other close (not planned, duplicate) is no evidence: marked `skip`, never
    asked again. A closed one is judged once; never raises."""
    try:
        runs = Path(runs) if runs else _runs(); st = _read(runs / STATE, {}); w = st.get("would") or {}
        for i in closed_issues or []:
            rec = w.get(str(i.get("number")))
            if not rec or rec.get("wrong") is not None or rec.get("skip"): continue
            try: got = fetch(int(i["number"]))
            except Exception: got = None
            if not isinstance(got, dict) or "body" not in got: continue
            reason = str(got.get("state_reason") or "").lower()
            if reason != "completed": rec["skip"] = reason or "unknown"; continue
            rec["wrong"] = _fp(got.get("body")) == rec["fp"]
        st["would"] = w; _write(runs / STATE, st)
    except Exception: pass

# ---------- the nightly note ----------
def note(now=None, runs=None):
    """The HYGIENE line part: ' | loop gate <mode>: 3 stops (pass 1, unproven 1, ladder 1), 2 would-holds' ('' when it never ran in the last day)."""
    try:
        now = time.time() if now is None else now; runs = Path(runs) if runs else _runs(); p = runs / LOG
        ev = []
        for l in (p.read_text(encoding="utf-8").splitlines() if p.exists() else []):
            try: e = json.loads(l)
            except ValueError: continue
            if isinstance(e, dict) and e.get("ts", 0) >= now - 86400: ev.append(e)
        if not ev: return ""
        by = lambda k: sum(1 for e in ev if e.get("kind") == k)
        stops = [e for e in ev if e.get("kind") in ("stop", "would-stop")]
        parts = ", ".join(f"{r} {sum(1 for e in stops if e.get('rung') == r)}" for r in ("proof", "pass", "unproven", "one-point", "ordinary", "protected", "skip") if any(e.get("rung") == r for e in stops))
        holds = by("acceptance-hold") + by("acceptance-would")
        return f" | loop gate {mode()}: {len(stops)} stops" + (f" ({parts})" if parts else "") + f", {holds} acceptance holds"
    except Exception: return ""
