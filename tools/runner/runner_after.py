"""#5562, #6583: a task whose PR was merged outside a run (held for the merge-OK, merged by hand, a Codex PR) gets the after-merge
step (finish_issue: live check, `LIVE:` line, close) on the next pass: no model run, no lane, no counted start. Until it ran, no start path takes the
issue (runner.due_hold asks after_hold; codex_task.py asks it too), unless the body names a fix round written after the merge. It runs once per merged PR: finish_issue (`@after_step`) writes .runs/<n>/after_merge when its writes went
through (a failed GitHub write or a crash = no mark, tried again next pass); only a PR merged later counts again.
New code beside runner.py (#4912), which re-exports every name here (`from runner_after import *`); runner's names are read through _R() at call time."""
import functools, json, re, sys
from time import gmtime, strftime, time as _clock

def _R(): return sys.modules["runner"]

__all__ = ['AFTER_SEEN', 'after_hold', 'after_ok', 'after_step', 'after_pending', 'after_merge_step', 'issue_closed_live', 'closed_at_merge', 'reopened_at', 'CANARY_RUN', 'record_canary_run']

AFTER_SEEN = {}      # {n: (read at, why)}: every start path asks; the answer costs GitHub reads
SEEN_TTL_S = 60      # a merge can happen at any moment
CANARY_RUN = "Canary run "      # canary.py starts its comment of a new run with this
DUE = "waits for the after-merge step: its PR #%s is merged (#5562)"
READING = "waits for its live reading: PR #%s is merged, its live point is open and no live check failed (#6780)"
FIX_ROUND_RE =re.compile(r"(?im)^[\s*_>#-]*Fix round\b[^\n\d]{0,10}(\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2})\b")

def _marker(n): return _R().RUNS / str(n) / "after_merge"

def _canary_marker(n): return _R().RUNS / str(n) / "canary_run_since"

def record_canary_run(n, since):
    """Publish the new run boundary before the watchdog reopens the rolling issue."""
    import atomic_io
    marker = _canary_marker(n)
    marker.parent.mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(marker, since)
    AFTER_SEEN.pop(n, None)

def _done_until(n):
    """The time (ISO) until which every merged PR of issue n had its step, else ''."""
    try: return _marker(n).read_text(encoding="utf-8").strip()
    except OSError: return ""

_FAILED = set()      # issues with a failed GitHub read or write in the finish_issue that runs now

def after_ok(n, ok):
    """Pass on the result of a read or write that decides issue n's outcome; False = the step is not done."""
    if not ok: _FAILED.add(n)
    return ok

def after_step(finish):
    """Around finish_issue (in a run, by hand or by the step): when its outcome reached GitHub, every PR merged until its start is done."""
    @functools.wraps(finish)
    def step(n, *a, **k):
        _FAILED.discard(n); start = strftime("%Y-%m-%dT%H:%M:%SZ", gmtime())
        out = finish(n, *a, **k)
        AFTER_SEEN.pop(n, None)
        if n not in _FAILED:
            try:
                _marker(n).parent.mkdir(parents=True, exist_ok=True)
                _marker(n).write_text(start, encoding="utf-8")
            except OSError: pass
        return out
    return step

_PASSED = [None, set()]      # [(path, mtime, size) of stats.jsonl, its issues]: read again only when it changed

def _passed():
    """The issues a run here brought to a review PASS (local: no GitHub read for any other issue)."""
    R = _R(); p = R.RUNS / "stats.jsonl"
    try: st = p.stat(); key = (str(p), st.st_mtime_ns, st.st_size)
    except OSError: return set()
    if _PASSED[0] != key: _PASSED[:] = [key, {e.get("issue") for e in R.stats.read_events(p) if e.get("event") == "review_pass"}]
    return _PASSED[1]

def _own_branch(n, head):
    """#6583: is `head` a branch of issue n's own work? Another task's PR whose body only names n is not."""
    return bool(re.fullmatch(rf"lane/{n}(?:-(?:\d+|redo\d*))?|claude/github-issue-{n}-.*", head or ""))

def _may_have_merged(n):
    """#6583: a local sign that issue n has a PR (no GitHub read for any other issue): a run here passed it, Codex has its approval record or handoff
    mark (#6545; its PR never logs a review_pass), or the cached PR list shows a merged PR of its own branch."""
    from codex_task import approval_file, handed_file
    R = _R(); runs = R.RUNS / "codex"
    if n in _passed() or approval_file(runs, n).exists() or handed_file(runs, n).exists(): return True
    import world_map
    return any(_own_branch(n, p.get("headRefName")) for _, p in world_map.merged_prs(R.ghcache.view()))

def _merged_pr(n):
    """-> (number, mergedAt) of issue n's PR that waits for the after-merge step, or None. Raises when GitHub cannot be read.
    #6583: a merged PR of the task's own branch counts whatever the review log says; any other match needs the runner's review PASS."""
    R = _R()
    import review_log
    if R.remote.pr_for(n, run=R.run)[0]: return None
    done = _done_until(n)
    since = max(R.reopened_at(n, 0, strict=True), done)      # past the mark too: a handled lane/<n> must not hide a later lane/<n>-2
    p = R.remote.find_pr_repo(n, run=R.run, state="merged", fields="number,mergedAt,headRefName", merged_since=since or None)[0]
    if not p: return None
    if done and (p.get("mergedAt") or "") <= done: return None
    found = p["number"], p.get("mergedAt") or ""
    if _own_branch(n, p.get("headRefName")): return found
    last = [r for r in review_log.rows(R.RUNS) if r.get("pr") == int(p["number"]) and r.get("kind") in ("review", "rereview")]
    return found if n in _passed() and last and last[-1].get("verdict") in review_log.COVERED else None

def _fix_round_after(body, merged_at):
    """#6583: the body names a fix round (`Fix round YYYY-MM-DD HH:MM`, local time as `Due:`) written after the merge."""
    import due
    R = _R()
    times = (due._epoch(t) for t in FIX_ROUND_RE.findall(body or ""))
    return bool(merged_at) and any(t and t > R.iso_ts(merged_at) for t in times)

def reopened_at(n, min_closed=3600, strict=False):
    """#4037: the time (ISO) of the latest reopen of issue n after it had stayed closed for an hour or more, else ''. The runner's own reopen minutes after
    a merge close (no LIVE line yet) is not one. Unreadable = ''. #4220: min_closed=0 = any reopen (limit_park: a failed LIVE check's quick reopen counts).
    #4052: the whole timeline is read, page by page (an issue with over 100 events); a reopen after a merge close (`commit_id` set) with no `LIVE:` line
    posted between the close and the reopen is the runner's own (finish_issue, however slow the deploy), not one.
    #6349: GitHub stops recording close/reopen events on a long-lived issue (the rolling canary #653: none after ~300), so the canary's own comment
    of a new run (CANARY_RUN, trusted author) counts as a reopen too."""
    R = _R()
    try:
        # #6359: the rolling issue's timeline can omit the new run comment as well as the reopen.
        try: return _canary_marker(n).read_text(encoding="utf-8").strip()
        except FileNotFoundError: pass
        items = []
        for page in range(1, 51):
            rc, out = R.gh("api", f"repos/{R.REPO}/issues/{n}/timeline?per_page=100&page={page}")
            if rc: raise ValueError("timeline unreadable")
            got = json.loads(out); items += got
            if len(got) < 100: break
        closed, merge_close, live, last = None, False, False, ""
        for e in sorted(items, key=lambda e: e.get("created_at") or ""):
            t = e.get("created_at") or ""
            if e.get("event") == "closed": closed, merge_close, live = t, bool(e.get("commit_id")), False
            elif e.get("event") == "commented" and (e.get("body") or "").startswith(CANARY_RUN) and R.trust.ok(e): last = t
            elif e.get("event") == "commented" and R.LIVE_RE.search(e.get("body") or ""): live = True
            elif e.get("event") == "reopened" and closed and (R.iso_ts(t) - R.iso_ts(closed)) >= min_closed and (min_closed == 0 or not merge_close or live): last = t
        return last
    except Exception:
        if strict: raise      # #5562: 'unknown' is not 'never reopened'
        return ""

FAILED_CHECK_RE = re.compile(r"(?m)^LIVE(?:-CHECK| check) (?:failed|FAILED)\b")      # live_cmd.run_check, runner.live_proof

def _reading_pr(n):
    """#6780: -> (number, mergedAt) of issue n's own merged PR when only a live reading is left: an open live point and no failed live
    check after that merge; else None. An owner-reported bug with no `CAUSES:` line and a red main still want their worker.
    Raises when GitHub cannot be read."""
    R = _R()
    import review_log, runner_live
    if R.remote.pr_for(n, run=R.run)[0]: return None
    since = R.reopened_at(n, 1, strict=True)      # a person's reopen = new work
    p = R.remote.find_pr_repo(n, run=R.run, state="merged", fields="number,mergedAt,headRefName,body", merged_since=since or None)[0]
    if not p: return None
    if not _own_branch(n, p.get("headRefName")):
        last = [r for r in review_log.rows(R.RUNS) if r.get("pr") == int(p["number"]) and r.get("kind") in ("review", "rereview")]
        if not (n in _passed() and last and last[-1].get("verdict") in review_log.COVERED): return None
    rc, out = R.gh("issue", "view", str(n), "--json", "body,comments,labels")
    if rc: raise R.remote.ReadRefused("issue unavailable")
    d = json.loads(out)
    labels = {l["name"] for l in d["labels"]}
    said = R.trust.only(d["comments"])
    if "main-red" in labels or (R.OWNER_REPORTED in labels and not R.has_causes_line([c.get("body", "") for c in said])): return None
    if not runner_live._open_point_why(p.get("body") or "", d["body"] or "", runner_live.NAMED_LIVE): return None
    merged_at = p.get("mergedAt") or ""
    failed = any((c.get("createdAt") or "") >= merged_at and FAILED_CHECK_RE.search(c.get("body") or "") for c in said)
    return None if failed else (p["number"], merged_at)

def after_hold(n, now=None, body=None):
    """-> '' or why issue n gets no worker: its after-merge step is due, only a live reading is left (#6780), or GitHub cannot say (nothing
    is started, asked again next pass). #6583: a fix round named in `body` after the merge lifts the hold."""
    now = _clock() if now is None else now
    hit = AFTER_SEEN.get(n)
    if hit and 0 <= now - hit[0] < SEEN_TTL_S: why, pr = hit[1]
    else:
        if not _may_have_merged(n): return ""
        try:
            why, pr = DUE, _merged_pr(n)
            if not pr: why, pr = READING, _reading_pr(n)
        except Exception as e: return f"waits: its PRs are unreadable ({type(e).__name__}) (#5562)"
        AFTER_SEEN[n] = (now, (why, pr))
    return why % pr[0] if pr and not _fix_round_after(body, pr[1]) else ""

CLOSED_WINDOW_S = 24 * 3600      # #6659: an older close is history
AT_MERGE_S = 120                 # GitHub closes a `Fixes` task within seconds of the merge

def closed_at_merge():
    """Find recent merge-close candidates in the bounded cache. Timing is only a filter;
    the closing event must be confirmed before running the gate."""
    R = _R()
    c = R.ghcache.view() or {}
    merged = [p for p in c.get("prs") or [] if p.get("mergedAt")]
    games = [p for p in (c.get("game") or {}).get("prs") or [] if p.get("mergedAt")]
    exempt = R.LIVE_EXEMPT | {"main-red", "canary"}
    out = []
    for i in c.get("closed") or []:
        n, closed = i.get("number"), i.get("closedAt")
        labels = [l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []]
        if not closed or exempt & set(labels) or _clock() - R.iso_ts(closed) > CLOSED_WINDOW_S: continue
        # a game-repo PR counts by its branch only: its closing numbers are that repo's own issues
        mine = [p for p in merged if _own_branch(n, p.get("headRefName")) or any(r.get("number") == n for r in p.get("closingIssuesReferences") or [])]
        mine += [p for p in games if _own_branch(n, p.get("headRefName"))]
        at = [p["mergedAt"] for p in mine if abs(R.iso_ts(closed) - R.iso_ts(p["mergedAt"])) <= AT_MERGE_S]
        if at and _done_until(n) < max(at):
            out.append({"number": n, "labels": labels, "closed": True, "closedAt": closed})
    return out

CLOSE_EVENT_S = 5                # GitHub often stamps the close event 1 s after the issue's closedAt

_CLOSE_EVENT = """query($owner:String!,$repo:String!,$number:Int!) {
  repository(owner:$owner,name:$repo) {
    issue(number:$number) {
      state closedAt
      timelineItems(last:1,itemTypes:[CLOSED_EVENT]) {
        nodes { ... on ClosedEvent {
          createdAt
          closer { __typename ... on PullRequest { mergedAt } }
        } }
      }
    }
  }
}"""

def issue_closed_live(n, cached, *, expected_close=None):
    """Read issue state fresh. Recovery also verifies that the confirmed closure is still current."""
    R = _R()
    tick = R.ghcache._TICK
    previous = getattr(tick, "nomemo", False)
    tick.nomemo = True
    query = "[.state, .closed_at] | @tsv" if expected_close else ".state"
    try:
        rc, out = R.gh("api", f"repos/{R.REPO}/issues/{n}", "--jq", query)
    finally:
        tick.nomemo = previous
    state, _, closed_at = (out or "").strip().partition("\t") if not rc else ("", "", "")
    state = state.lower()
    if expected_close:
        if state not in ("open", "closed") or (state == "closed" and not closed_at):
            raise R.remote.ReadRefused("issue state unavailable")
        return state == "closed" and closed_at == expected_close
    return state == "closed" if state in ("open", "closed") else cached

def _confirmed_merge_close(n, closed_at):
    """Confirm the current closure with one timeline event, read live under the issue lock."""
    R = _R()
    owner, repo = R.REPO.split("/", 1)
    tick = R.ghcache._TICK
    previous = getattr(tick, "nomemo", False)
    tick.nomemo = True
    try:
        rc, raw = R.gh("api", "graphql", "-f", f"query={_CLOSE_EVENT}", "-f", f"owner={owner}",
                       "-f", f"repo={repo}", "-F", f"number={n}")
    finally:
        tick.nomemo = previous
    if rc:
        raise R.remote.ReadRefused("closing event unavailable")
    answer = json.loads(raw)
    if answer.get("errors"):
        raise R.remote.ReadRefused("closing event unavailable")
    issue = answer["data"]["repository"]["issue"]
    if issue["state"] != "CLOSED" or issue["closedAt"] != closed_at:
        return False
    events = issue["timelineItems"]["nodes"]
    if not events or abs(R.iso_ts(events[0]["createdAt"]) - R.iso_ts(closed_at)) > CLOSE_EVENT_S:
        return False
    closer = events[0]["closer"] or {}
    merged_at = closer.get("mergedAt")
    return (closer.get("__typename") == "PullRequest" and merged_at
            and abs(R.iso_ts(closed_at) - R.iso_ts(merged_at)) <= AT_MERGE_S
            and _done_until(n) < merged_at)


def after_pending(issues):
    """The issues whose after-merge step is due now: the ready ones (a future `Due:` holds it; an unreadable GitHub answer is not 'due') and
    those GitHub closed at the merge (#6659)."""
    R = _R()
    import due
    ready = [i for i in issues if "ready-for-agent" in i["labels"] and not {"in-progress", "blocked", "verifying", "stuck", "waiting-owner", "later"} & set(i["labels"])
             and not R.NL.no_lane(i["labels"]) and not ((d := due.due_of(i.get("body"))) and d[1] > _clock())]
    due_now = [i for i in ready if R.after_hold(i["number"], body=i.get("body")).startswith(DUE.split("#%s")[0])]
    return due_now + [i for i in R.closed_at_merge() if i["number"] not in {d["number"] for d in due_now}]

def after_merge_step(issues):
    """Run the closing gate for every due issue, as the runner's own merge does. The rules of finish_issue do not change."""
    R = _R()
    for i in after_pending(issues):
        n = i["number"]
        try:
            with R.FileLock(f"issue-{n}"):
                closed_at = i.get("closedAt")
                if closed_at and not _confirmed_merge_close(n, closed_at):
                    continue
                game = R.merged_is_game(n, **({"strict": True} if closed_at else {}))
                if game and __import__("d1_meter_tick").cf_tests_resume_at(): continue      # #6247: its live check waits for the reset; never sleep under the house lock
                live = R.live_proof_retry() if game else None
                text = f"Merged outside a runner run; the after-merge step ran by itself (#5562).{R.merged_proof(n)}"
                closed = R.finish_issue(n, text, live=live, **({"expected_close": closed_at} if closed_at else {}))
                if closed: R.starts.end_run(n)
                R.log_line(f"{R.now()} #{n}: after-merge step (merged outside a run): " + ("closed" if closed else "not closed, see the issue"))
        except R.Blocked: pass      # a run holds the issue: it runs the step itself
        except Exception as e: R.log_line(f"{R.now()} #{n}: after-merge step failed, the next pass tries again: {e!r}")
