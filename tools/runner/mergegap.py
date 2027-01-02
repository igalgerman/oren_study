"""#1472: a PR with a review PASS (and TEST: PASS where needed), all checks green and no conflict is merged within MERGE_AFTER_MIN
minutes, or its blocker is named in ONE alarm to the orchestrator. Cause of the waits (retro #1316 / #1449: PR #1414 PASS 15:36, merged
20:12; PR #1431, a P0 main-red fix): the merge happens only inside the issue's own run (runner.ci_merge); when that run is gone, parked,
waiting for a lane or for a usage hold, nothing else looked at a PR that was already reviewed and green ("no automatic re-check exists").
Every watchdog tick (watchdog.mergegap_tick): list the open PRs, take the ones due (stalled), P0 first, then express (#6440), then the longest wait:
- held by a gate or a hold (Tier R / owner-merge / no-automerge, a `blocked` PR or issue = a usage or start-limit park, a tester that has
  not said TEST: PASS): never merged here, named once per head; #5314: an issue that only carries the wait mark (`auto-wait`) is not held;
- else the PR's diff is read (#5691, tester_hold): the runner's tester level (sync / speech code = T3) without a TEST: PASS on this head = held as 'tester';
- else `merge.merge_pr` (the same guard as the runner, `runner.merge_block`, head pinned; nothing is loosened): the merge, or GitHub
  auto-merge; a REFUSED line is the blocker and is named once per head; only 'waiting for green main' is tried again every pass; an auto-merge that is armed and still open is named too.
#5927: a PR named for a reason that no longer holds (label removed, auto-merge taken off, #5736: TEST: PASS came) is tried again on the same head.
#6902: each pending-main refusal and each merge of the sweep writes one line to `log` (PR number and head).
State .runs/mergegap.json {pr: {head, told, why, thead (#5691: the head whose diff needs the tester)}}; #6801: the game repo's PRs in .runs/mergegap-<repo>.json. Pure parts: stalled(); tick() takes gh / merge / alarm as arguments (tests use fakes)."""
import json, re, time
from pathlib import Path

import conflicts, pr_list, tester, trust
import merge_rules as MR
import runner as R
import auto_wait
import no_lane as NL
import pc_down as PD

MERGE_AFTER_MIN = 15   # #3874: not longer than the canary merge deadline (canary.STEPS, 20 min)
OWNER_ONLY = {"owner-merge", "no-automerge", "keep-owner", R._MO.TASK_GATE}      # #6529: the last one = the task's text gates the merge on his answer
FIELDS = "number,title,isDraft,labels,mergeable,autoMergeRequest,statusCheckRollup,headRefName,headRefOid,body,comments,commits,files,updatedAt"
VERDICT = re.compile(r"^\s*VERDICT:\s*(\S+)", re.M)

def _labels(p): return {l.get("name") if isinstance(l, dict) else l for l in p.get("labels") or []}

def _task_labels(issue_labels, n):
    """#5314: the labels of the PR's task without the wait mark (auto_wait.view, #5830): it says why no run starts, often only 'its open PR', and never holds that PR's merge.
    A `blocked` label on the PR itself, a bare one on the task, or another hold next to the mark still holds it."""
    return set(auto_wait.view([{"number": n, "labels": (issue_labels or {}).get(n, ())}])[0]["labels"])

def _task_gate(p, issue_labels, info):
    """#6529: {TASK_GATE} when a task of the PR gates the merge on the owner's answer, else set(). Then the reviewer's PURPLE 'merge it?' in `info` counts as reviewed (merge_ok.gate_verdict)."""
    gated = any(R._MO.has_task_gate((issue_labels or {}).get(n, ())) for n in R.pr_issues(p.get("body")))
    info["verdict"] = R._MO.gate_verdict(info["verdict"], gated=gated)
    return {R._MO.TASK_GATE} if gated else set()

def _path_owner(p):
    """#2855: the merge guard holds a PR by its PATHS too (runner.tier_r_files: merge gate, owner questions, workflows, secrets, owner areas).
    A workflow-only PR is left to the guard (a caps-only patch is not Tier R and needs the patch to tell); so is config.toml (#5713: approver.config_sensitive reads its patch)."""
    import approver
    paths = [(f.get("path") or "") for f in p.get("files") or []]
    if paths and all(x.startswith(".github/workflows/") for x in paths): return False
    return bool(R.tier_r_files([f for f in p.get("files") or [] if f.get("path") != approver.CONFIG_FILE]))

def _ts(iso):
    from datetime import datetime
    try: return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError): return 0.0

green, level_of = MR.green, MR.level_of      # #862: the rule functions live in merge_rules.py (the disarm sweep of merge.yml uses the same)

def _head_comments(p):
    """Comments (trusted authors only, #800) that belong to the head commit: (time, body)."""
    head = max((c.get("committedDate", "") for c in p.get("commits") or []), default="")
    return [(_ts(c.get("createdAt")), c.get("body") or "") for c in trust.only(p.get("comments") or [])
            if R._on_head(c.get("body", ""), c.get("createdAt", ""), head, p.get("headRefOid", ""))], _ts(head)

def _needs_test(p, info, state):
    """The tester level on the file list, or the diff of this head already said so on an earlier look (#5691, state 'thead')."""
    seen = ((state or {}).get(str(p["number"])) or {}).get("thead")
    return tester.parse_result(info["test"])[0] == "fail" or tester.needs_test(level_of(p, info["review"])) or bool(seen) and seen == p.get("headRefOid")

DIFF_UNREAD = "the PR diff could not be read (the tester level needs it)"

def tester_hold(p, gh):
    """#5691: the look right before a merge -> '' (may merge) | 'tester' (the runner's rule on the diff needs a test and this head has no TEST: PASS) | DIFF_UNREAD... (no merge, tried again next pass)."""
    info = R.pr_resume_info({**p, "mergeable": p.get("mergeable", "")})
    kind = tester.parse_result(info["test"])[0]
    if kind == "pass": return ""
    if kind == "fail": return "tester"
    rc, diff = gh("pr", "diff", str(p["number"]))
    if rc or "diff --git" not in (diff or ""): return f"{DIFF_UNREAD}: {(diff or '').strip()[:200]}"
    return "tester" if tester.needs_test(level_of(p, info["review"], diff)) else ""

def _ready_since(p, info):
    """-> (tester passed, time of the last of: the review, the tester's PASS, the head commit)."""
    cs, head_t = _head_comments(p)
    verdict_t = max([t for t, b in cs if VERDICT.search(b)] or [head_t])
    passed = tester.parse_result(info["test"])[0] == "pass"
    test_t = max([t for t, b in cs if re.search(r"^\s*TEST:\s*PASS\b", b, re.M)] or [0.0])
    return passed, max(verdict_t, head_t, test_t if passed else 0.0)

def stalled(prs, now, issue_labels=None, minutes=MERGE_AFTER_MIN, state=None):
    """Pure: open PRs that are reviewed (PASS / PASS-NOTES for the head), green, not draft, not conflicting and have waited `minutes`+
    since the last of: the review, the tester's PASS, the head commit. -> [{pr, n, sha, p0, held, since}] P0 first, then express (#6440), then the oldest wait.
    held = '' (mergeable now) | 'tier-r' | 'blocked' | 'tester'. issue_labels = {issue number: set of labels}. state = the pass's own state (_needs_test)."""
    out = []
    for p in prs:
        if p.get("isDraft") or not green(p) or conflicts.is_dirty(p): continue
        info = R.pr_resume_info({**p, "mergeable": p.get("mergeable", "")})
        gate = _task_gate(p, issue_labels, info)
        if R.parse_verdict(info["verdict"])[0] not in ("pass", "notes"): continue
        n = conflicts.issue_of(p)
        L = _labels(p) | _task_labels(issue_labels, n) | gate
        if _path_owner(p): L = L | {"owner-merge"}                      # #2855: path-derived Tier R = the owner's merge-OK, like the guard
        passed, since = _ready_since(p, info)
        if PD.up_age(since, now, PD.load()) < minutes * 60: continue      # #3564
        needs_test = _needs_test(p, info, state)
        held = "tier-r" if L & OWNER_ONLY else "blocked" if NL.held(L) else "tester" if needs_test and not passed else ""
        out.append({"pr": p["number"], "n": n, "sha": p.get("headRefOid") or "", "p0": "P0" in L, "express": "express" in L, "held": held, "since": since,
                    "auto": p.get("autoMergeRequest") is not None, "labels": sorted(L), "untested": needs_test and not passed,
                    "title": p.get("title") or "", "verdict": info["verdict"], "body": p.get("body") or ""})
    return sorted(out, key=lambda r: (not r["p0"], not r["express"], r["since"], r["pr"]))      # #6440: express merges first (after P0)

SNAP = "mergegap_prs.json"       # #3448: what the last tick saw: {at, rows}; `journal_events.py prs` prints it (no GitHub call)

def snapshot(prs, issue_labels=None, refused=None, declined=None, state=None, capped=()):
    """Pure (#3448): one row per open PR with a review PASS / PASS-NOTES for its head, red, conflicting, draft and held ones too (stalled() skips them).
    -> [{pr, n, sha, since, reason, who}], oldest wait first. refused = {pr: the merge guard's refusal line}. declined = {pr: head} the owner answered 'not now' for (#3451)."""
    out = []
    for p in prs:
        info = R.pr_resume_info({**p, "mergeable": p.get("mergeable", "")})
        gate = _task_gate(p, issue_labels, info)
        red = [] if p.get("isDraft") else info.get("ci_red") or []      # #3492: a failed check on the head: listed with or without a PASS, held for an OK or not
        if not red and R.parse_verdict(info["verdict"])[0] not in ("pass", "notes"): continue
        n = conflicts.issue_of(p)
        L = _labels(p) | _task_labels(issue_labels, n) | gate
        if _path_owner(p): L = L | {"owner-merge"}
        passed, since = _ready_since(p, info)
        needs_test = _needs_test(p, info, state)
        k = str(p["number"])
        if p.get("isDraft"): why, who = "draft", "worker"
        elif red: why, who = "red check: " + ", ".join(red[:3]), "runner (fix run)" + (", not the owner: his OK waits for green" if L & OWNER_ONLY else "")
        elif conflicts.is_dirty(p): why, who = "conflict with main", "worker (resolve run)"
        elif not green(p): why, who = "pending check", "CI"
        elif p["number"] in capped: why, who = R.APPROVER_CAP, "inspector"
        elif L & OWNER_ONLY and (declined or {}).get(k) == (p.get("headRefOid") or "x"): why, who = "held by owner: not now", "owner (said not now; a new head asks again)"      # #3451
        elif L & OWNER_ONLY: why, who = "owner merge OK", "owner"
        elif NL.held(L): why, who = "blocked label", "orchestrator"
        elif needs_test and not passed: why, who = "waits for tester", "tester"
        elif p.get("autoMergeRequest") is not None: why, who = "auto-merge armed", "GitHub (orchestrator if it stays)"
        elif (refused or {}).get(k): why, who = "merge refused: " + " ".join(str(refused[k]).split())[:200], "orchestrator"
        else: why, who = "ready, merge not done yet", "runner / orchestrator"
        out.append({"pr": p["number"], "n": n, "sha": p.get("headRefOid") or "", "since": since, "reason": why, "who": who})
    return sorted(out, key=lambda r: (r["since"], r["pr"]))

def _snap_file(path):
    """The snapshot next to the state file: mergegap.json -> SNAP; #6801: another repo's mergegap-<repo>.json -> mergegap-<repo>_prs.json."""
    stem = Path(path).stem
    return Path(path).parent / (f"{stem}_prs.json" if stem.startswith("mergegap-") else SNAP)

def _write_snapshot(path, now, rows):
    try:
        f = _snap_file(path)
        f.write_text(json.dumps({"at": now, "rows": rows}), encoding="utf-8")
    except OSError: pass

HOLD_TEXT = {"tier-r": "waits for the owner's merge-OK (Tier R, owner-merge / no-automerge)",
             "blocked": "is held: its PR or issue is labelled blocked (usage hold, start limit or a parked issue)",
             "tester": "waits for its tester (no TEST: PASS for this head)"}

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

TIER_R_ALARM_MIN = 120

def _default_card(r):
    """The owner merge-OK card of this head through the existing path (merge_ok.ensure_item de-dups per PR+head; #5299: it makes one only for what is still the owner's, merge_ok.card_allowed)."""
    import merge_ok
    issues = R.pr_issues(r["body"])
    if not issues or merge_ok.recorded(r["pr"], r["sha"]): return None
    return merge_ok.ensure_item(r["pr"], issues, r["sha"], r["title"], r["verdict"], R.cur_repo(), live=lambda: merge_ok.pr_live(r["pr"]), why=r.get("why"), conflicting=lambda: merge_ok.pr_conflicting(r["pr"]))      # #4242: why = the reason the caller knows (the run cap refused the approver), None = the area

def merge_ok_read_failed(r):
    """#4242: counts one failed try for this head (ONE alarm after merge_ok.READ_FAIL_ALARM tries); never raises."""
    try:
        import merge_ok
        merge_ok._read_failed(r["pr"], r["sha"], "failed")
    except Exception: pass

def _default_gate(r):
    import merge_ok
    return merge_ok.gate_state(r["pr"], r["sha"], R.pr_issues(r["body"]))

def _row_read(r):
    """#3952: owner_q.gate_read, each issue read once per row and pass: the older-head look of a 'not now' costs no read on top of the declined check."""
    def read(n):
        import owner_q
        got = r.setdefault("_reads", {})
        if n not in got: got[n] = owner_q.gate_read(n)
        return got[n]
    return read

def _default_declined(r):
    """#3451: the owner already answered 'not now' for exactly this head (an answer record or his chat answer)."""
    import merge_ok
    return merge_ok.declined(r["pr"], r["sha"], R.pr_issues(r["body"]), read=_row_read(r))

def _default_older(r):
    import merge_ok
    return merge_ok.refused_card_head(r["pr"], r["sha"], R.pr_issues(r["body"]), read=_row_read(r))

def _default_rejected(r):
    import merge_ok
    return merge_ok.approver_rejected(r["pr"], r["sha"], R.pr_issues(r["body"]))

def _default_escalate(r):
    """#3015: the approver rejected this head and no card is open: the deliberate card that says so (#2644: never parked silently)."""
    import merge_ok
    return merge_ok.escalate_head(r["pr"], R.pr_issues(r["body"]), r["sha"], r["title"], r["verdict"], R.cur_repo(), live=lambda: merge_ok.pr_live(r["pr"]), conflicting=lambda: merge_ok.pr_conflicting(r["pr"]))

def _default_card_open(r):
    import merge_ok
    return merge_ok.open_card(r["pr"], r["sha"])

TIER_R_PER_TICK = 3      # #3632: Tier R PRs looked at live per pass (each = owner-gate read, card, approver state: ~5 gh calls); the rest wait for the next pass, least recently looked at first
MERGES_PER_TICK = 3      # #3632: merge attempts per pass (each = pr view + guard reads + pr merge); P0 first, the rest wait for the next pass

def _default_main_only(pr, old, new):
    """#3952: True when PR `pr` moved from head `old` to `new` only by merges of main (and the rebuild commit after one): runner.head_moved."""
    return R.head_moved(R._pr_git(pr), old, new, f"{R.REMOTE}/{R.BRANCH}") == "main"

def carry_not_now(prs, state, main_only=None, refusal=None):
    """#3952: the owner's 'not now' stays on a PR whose head moved only by merging main: state[pr]['notnow'] = the current head (read by stats.declined_prs, so no idle alarm).
    New work (main_only False) or a later other answer: not set, it alarms again. It changes no card: the new head is still asked as before (#4546).
    refusal(pr) = his latest noted answer (merge_ok.last_refusal, by PR number only; #6801: another repo's pass turns it off and keeps its own state)."""
    import merge_ok
    main_only = main_only or _default_main_only
    for p in prs:
        k, head = str(p["number"]), p.get("headRefOid") or ""
        s = state.get(k) or {}
        old = (refusal or merge_ok.last_refusal)(p["number"])
        if old is None: old = s.get("notnow") or s.get("declined")
        if not old:
            s.pop("notnow", None)
            if old == "": s.pop("declined", None)       # his latest noted answer is another one: the recorded 'not now' is over
            continue
        if head in (old, s.get("notnow")): held = True
        else:
            try: held = main_only(p["number"], old, head)
            except Exception: held = False                  # unreadable: decide nothing, the next pass tries again
        if held and head: state[k] = {**s, "notnow": head}

def tier_r_step(rows, state, merge, alarm, now, card=None, gate=None, wait_min=TIER_R_ALARM_MIN, first=None, stuck=None, approved=None, rejected=None, card_open=None, escalate=None, limit=None, declined=None, older=None):
    """#2132: a Tier R PR with PASS + green on its head: (1) its merge-OK card exists (one per head, made through ensure_item);
    (2) the gate is OPEN (owner_q answer record for exactly this head) -> merge.merge_pr (its own guard decides again); closed/unreadable -> nothing;
    (3) waiting wait_min+ since PASS/head -> ONE alarm per head. Never a merge without the record. Mutates state.
    #3015: a head the Opus approver REJECTED gets no PASS card and no 'waiting' alarm here, but never parks silently (#2644): when no card is open for it, `escalate` posts the deliberate card that says so.
    #3049: a moved kind the Opus approver APPROVED for this head (no lane hold: a cloud or manual PR, a lane that ended) is merged here
    (merge_block lets it through via APPROVER_OK); a refusal alarms once per head and the wait_min alarm still holds."""
    import merge_ok
    card, gate = card or _default_card, gate or _default_gate
    approved = approved or (lambda r: R._approved_for(r["pr"], r["sha"], R.pr_issues(r["body"])))
    first, stuck = first or (lambda r: R.APPROVER_FIRST(r["pr"], [{"name": x} for x in r.get("labels", ())])), stuck or (lambda r: R.approver_first_stuck(r["pr"], r["sha"], R.pr_issues(r["body"]), {"labels": [{"name": x} for x in r.get("labels", ())], "title": r.get("title") or ""}))
    rejected, card_open, escalate = rejected or _default_rejected, card_open or _default_card_open, escalate or _default_escalate
    older = older or (_default_older if declined is None else (lambda r: ""))
    declined = declined or _default_declined
    todo = [r for r in rows if r["held"] == "tier-r" and not r["untested"] and r["sha"]]
    for r in todo:                                                # #2855: the idle alarm skips a PR that only waits for the owner (its head); #3897: every head, also one over the cap
        state[str(r["pr"])] = {**state.get(str(r["pr"]), {}), "owner": r["sha"]}
    if limit is not None and len(todo) > limit:             # #3632: a fixed number per pass, the longest unvisited first (no PR starves)
        pin = [r for r in todo if state.get(str(r["pr"]), {}).get("appr") == r["sha"]]      # #4983: a head the Opus approver approved is tried EVERY pass, on top of the limit
        todo = pin + sorted([r for r in todo if r not in pin], key=lambda r: (state.get(str(r["pr"]), {}).get("chk", 0), r["pr"]))[:limit]
    for r in todo:
        k, ok = str(r["pr"]), False
        if R.approver_cap_wait(r["pr"], R.pr_issues(r["body"])): continue
        state[k] = {**state.get(k, {}), "chk": now}
        if not R.pr_issues(r["body"]):                              # #3060: no readable issue = no card can be made: ONE alarm per head, never a silent skip
            if state.get(k, {}).get("nhead") != r["sha"]:
                state[k] = {**state.get(k, {}), "nhead": r["sha"]}
                alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#3060): Tier R PR #{r['pr']} is green with PASS but its body names no readable issue (Fixes/Closes/Refs/Part of #n), so it has no merge card: add the line to the PR body.")
            continue
        try:
            if gate(r) == "open":
                state.get(k, {}).pop("declined", None)
                state.get(k, {}).pop("notnow", None)
                code, line = merge(k)
                if code and not retry_later(line) and state.get(k, {}).get("mhead") != r["sha"]:
                    state[k] = {**state.get(k, {}), "mhead": r["sha"]}
                    alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#2132): PR #{r['pr']} has the owner's merge-OK but the merge was refused: {line.strip()[:300]}")
                continue
            no = declined(r)
            if no:                                                    # #3451: his 'not now' for THIS head is his answer: no card, no 'reissue it' alarm; listed as held by the owner (not as waiting). A new head asks again as today
                state[k] = {**{x: v for x, v in state.get(k, {}).items() if x not in ("owner", "notnow")}, "declined": r["sha"]}
                continue
            if no is not None: state.get(k, {}).pop("declined", None)          # #3952: None = the read failed: the recorded 'not now' stays
            # #3952: a 'not now' with no local record: look on the older heads' cards (once per head when there is none; carry_not_now then proves main-only)
            seen = state.get(k, {})
            if not (seen.get("notnow") or seen.get("declined")) and seen.get("ochk") != r["sha"] and (old := older(r)) is not None:
                state[k] = {**seen, **({"declined": old} if old else {"ochk": r["sha"]})}
            if rejected(r):                                           # #3015
                state.get(k, {}).pop("appr", None)                    # #4988: the approval is gone: unpinned, back to the per-pass limit
                if card_open(r) is not True: escalate(r)
                continue
            kind = first(r)
            if kind is None and merge_ok.has_record(r["pr"], r["sha"]): continue      # #4382: the card of this head is already recorded: an unreadable file list is no failed try and no alarm
            if kind is None:                                        # #4242: the kind could not be read (file list read failed): an outward-send PR must not get an owner card from a second, lucky read; try again next pass
                merge_ok_read_failed(r)
                continue
            ap = bool(kind) and approved(r)
            if not ap: state.get(k, {}).pop("appr", None)           # #4988: a pinned head whose approval is gone is unpinned (no extra reads every pass until its head moves)
            if ap:                                                  # #3049: the Opus approver approved this head: merge it here (no lane hold may be left to do it)
                state[k] = {**state.get(k, {}), "appr": r["sha"]}         # #4983: pinned: tried every pass until it merges or its head moves
                code, line, ok = *merge(k), True
                if not code or R.APPROVER_CAP in line or retry_later(line): continue           # #4983: an unreadable read or a spent budget is no refusal: no alarm, the next pass tries again
                if state.get(k, {}).get("ahead") != r["sha"]:
                    state[k] = {**state.get(k, {}), "ahead": r["sha"]}
                    alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#3049): PR #{r['pr']} ({kind}) has the Opus approver's approval for this head but the merge was refused: {line.strip()[:300]}")
            elif kind and (st := stuck(r)) not in R.CARD_STUCK:
                if st != "not started": continue                    # #3049: the Opus approver works on this head: no owner card, no alarm while it works
                if state.get(k, {}).get("nshead") != r["sha"]:      # #3615: no card, but a head whose approver cannot be started is never a silent wait: ONE alarm per head (the start is retried every pass)
                    state[k] = {**state.get(k, {}), "nshead": r["sha"]}
                    alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#3615): PR #{r['pr']} ({kind}) head {r['sha'][:7]}: the Opus approver could not be started (retried each pass): {R.approver_not_started_why(r['pr'], r['sha'], [r['n']] if r.get('n') else []) or 'no reason recorded, see the runner log'}; no owner card is posted for a head it never decided.")
                continue                    # #3049: one of the moved kinds: the Opus approver decides, no owner card and no 2 h alarm while it works (a card once it rejected / never started / never answered)
            else:
                if kind and stuck(r) == "refused" and state.get(k, {}).get("lhead") != r["sha"]:     # #4004: ONE alarm per head: the run cap refused the approver; the owner card says why
                    state[k] = {**state.get(k, {}), "lhead": r["sha"]}
                    alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#4004): PR #{r['pr']} ({kind}) head {r['sha'][:7]}: the run cap refused the Opus approver start; no owner card is made (#5299), it is asked again after {R.APPROVER_AGAIN_H} h. Faster: raise the cap for the issue and push. Who must act: the orchestrator.")
                card({**r, "why": R.APPROVER_WHY_HE["refused"]} if kind and stuck(r) == "refused" else r)      # #4242: the card says the run cap refused the approver (no `why` = the area of the files)
        except Exception as e:
            if state.get(k, {}).get("chead") != r["sha"]:         # #2855: the card could not be made: ONE alarm per head
                state[k] = {**state.get(k, {}), "chead": r["sha"]}
                alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#2855): PR #{r['pr']} waits for the owner's merge-OK and its card could not be made: {str(e)[:200]}")
        if PD.up_age(r["since"], now, PD.load()) >= wait_min * 60 and state.get(k, {}).get("rhead") != r["sha"]:
            try: rj = rejected(r)
            except Exception: rj = False
            if rj: continue                                           # #3015: the approver rejected this head: no 'PASS, waiting' alarm
            try: op = card_open(r)
            except Exception: op = None
            state[k] = {**state.get(k, {}), "rhead": r["sha"]}
            where = "the card is on the owner's list" if op else "no open card for this head could be confirmed on the owner's list: the orchestrator checks it" if op is None else "no open card for this head: the orchestrator reissues it"
            alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#2132): Tier R PR #{r['pr']} is green with PASS for {wait_min // 60}+ h and " + ("the Opus approver approved it, yet it is not merged (look at the merge refusal above)." if ok else f"still has no owner merge-OK ({where})."))

def budget_cut(line):
    """#3632: True when the merge did not run because the watchdog step's time budget ran out (a gh call skipped or cut by it, or no time left
    now): that is no refusal of the PR; the next pass tries the same head again."""
    left = R.ghcache.quick_left()
    return bool(re.search(r"quick budget spent|no time left for GitHub|step was abandoned", line or "")) or (left is not None and left < 1)

def main_wait(line):
    """True when the merge only waits for main's own tests (merge.main_merge_hold: pending, or red, which has its own alarm): nothing is wrong with this PR, the next pass tries the same head again."""
    return "waiting for green main" in (line or "")

def retry_later(line):
    """#4983: True when the merge did not happen only because a read failed (the guard's 'cannot read ...', e.g. the approver check) or the
    step's time ran out, or main is not green yet (main_wait): no refusal, no alarm; the next pass tries the same head again."""
    return budget_cut(line) or main_wait(line) or bool(re.search(r"cannot read (the owner gate|PR|the PR)\b", line or ""))

def owner_refusal(line):
    """Pure (#2855): True when the merge guard's refusal only means the owner's merge-OK is missing (a Tier R label from the PR, its issue or
    its paths, or the CLOSED owner gate of its issue). Anything else (draft, blocked, gate path, unreadable, race) alarms as before."""
    t = line or ""
    return bool(re.search(r"PR has label (no-automerge|owner-merge)\b|the owner gate of #\d+ is CLOSED", t))

def tick(gh, merge, alarm, path, now=None, minutes=MERGE_AFTER_MIN, card=None, gate=None, read_prs=None, log=None, declined=None, refusal=None):
    """One pass: merge what is due (P0 first) or name the blocker once per head. -> the list of rows acted on. A gh error does nothing.
    #2272: it names the PR once per head after `minutes` (30) min, in plain words, with who must act (the owner's 5 Dec bottleneck)."""
    now = time.time() if now is None else now
    card = card or _default_card                                                  # #4004: the watchdog calls tick without card=
    prs = read_prs() if read_prs else pr_list.read(gh, FIELDS)                    # #3632: read_prs = the watchdog's one PR snapshot; #3274: a refused (too large) read retries on the small form
    if prs is None:
        if log: log("#3855 merge gap: the open-PR list was unreadable (read failed or the step was cancelled); nothing written this tick")
        return []
    rc2, out2 = gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,body")
    try: issue_labels = {i["number"]: set(R._MO.label_names(i)) for i in json.loads(out2)} if rc2 == 0 else {}
    except (ValueError, KeyError, TypeError): issue_labels = {}
    state = _load(path)
    open_ = {str(p["number"]) for p in prs}
    state = {k: v for k, v in state.items() if k in open_}                        # merged / closed PRs drop out
    capped = {p["number"] for p in prs if R.approver_cap_wait(p["number"], R.pr_issues(p.get("body")))}
    for pr in capped:
        state.get(str(pr), {}).pop("mgask", None)  # A hand reset must allow another start on the same head.
    eligible = [p for p in prs if p["number"] not in capped]
    rows = stalled(eligible, now, issue_labels, minutes, state)
    by, do_merge = {str(p["number"]): p for p in prs}, merge
    def merge(k):                                                                 # #5691: every merge of this pass (Tier R too) goes through the look at the diff
        hold = tester_hold(by[k], gh)
        if not hold:
            code, line = do_merge(k)
            if log and (not code or main_wait(line)):                             # #6902: the log shows the refusal and the later merge (live check of #6876)
                what = "merged or auto-merge armed" if not code else "refused, waiting for green main"
                log(f"#6902 merge gap: PR #{k} of {R.cur_repo()} head {by[k].get('headRefOid') or ''}: {what}")
            return code, line
        if hold == "tester":                                                      # remembered for this head: held and listed as 'tester' from now on, not read again
            state[k] = {**{x: v for x, v in state.get(k, {}).items() if x != "owner"}, "thead": by[k].get("headRefOid") or ""}
            return 1, f"PR #{k} {HOLD_TEXT['tester']}"
        return 1, f"PR #{k}: {hold}"
    refused = {}
    try:                                                                          # #3448: a refusal seen on the same head earlier stays in the list
        old = json.loads(_snap_file(path).read_text(encoding="utf-8"))
        for o in old.get("rows") or []:
            if str(o.get("reason", "")).startswith("merge refused: "): refused[str(o["pr"])] = (o["sha"], o["reason"][len("merge refused: "):])
    except (OSError, ValueError, AttributeError, KeyError, TypeError): pass
    refused = {k: v[1] for k, v in refused.items() if any(str(p["number"]) == k and (p.get("headRefOid") or "") == v[0] for p in prs)}
    carry_not_now(prs, state, refusal=refusal)                                    # #3952: before tier_r_step, which clears it when the gate is open
    tier_r_step(stalled(eligible, now, issue_labels, 0, state), state, merge, alarm, now, card, gate, limit=TIER_R_PER_TICK, declined=declined)      # #2132: Tier R has its own step (card, gate, 2 h alarm)
    merges = 0
    for r in rows:
        if r["held"] == "tier-r": continue
        k, told = str(r["pr"]), state.get(str(r["pr"]), {})
        now_why = r["held"] or ("auto" if r["auto"] else "merge")
        if told.get("head") == r["sha"] and told.get("told") and (r["held"] or told.get("why") == now_why): continue      # #5927: named for this head and it is still held or the same reason still holds (#5736: its TEST: PASS came since = go on to the merge)
        def name(why, kind=now_why):
            state[k] = {**{x: v for x, v in state.get(k, {}).items() if x in ("notnow", "declined", "thead")}, "head": r["sha"], "told": True, "why": kind}      # #3952: naming it keeps his 'not now'
            alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#1472): PR #{r['pr']} ({r['title'][:80] or 'no title'}) is ready (review PASS, green checks, no conflict) for {minutes}+ min and is not merged: {why} Who must act: the orchestrator.")
        if r["held"]: name(f"it {HOLD_TEXT[r['held']]}."); continue
        if r["auto"]: name("GitHub auto-merge is armed but the PR is still open (look at its merge state, e.g. a required review or a stale branch)."); continue
        if merges >= MERGES_PER_TICK: continue                                    # #3632: the rest waits for the next pass (P0 and the longest wait come first)
        merges += 1
        code, line = merge(str(r["pr"]))
        if code and main_wait(line): refused[k] = line; continue                  # main's tests still run: listed in the snapshot, not named, tried again every pass
        if code and (budget_cut(line) or told.get("why") == "tester" and retry_later(line)): continue      # #3632: the step's time ran out before the merge (#5736: or, after the tester, a failed read): no refusal, no alarm, the next pass tries again
        if code and HOLD_TEXT["tester"] in line and state.get(k, {}).get("thead") == r["sha"] and r["sha"]:      # #5691: the diff needs the tester (#5736: not a guard refusal after its TEST: PASS)
            r["held"], r["untested"] = "tester", True
            name(f"it {HOLD_TEXT['tester']}.", "tester"); continue
        if code and R.APPROVER_CAP in line: continue
        if code and R.APPROVER_UNREADABLE.split("%s")[1] in line: continue        # #4983: the approver check could not read GitHub: no refusal, the next pass tries again
        if code and (DIFF_UNREAD in line or retry_later(line)):                   # #5691: never merged on an unread diff; #5927: any failed read: named once per head, tried again every pass
            if told.get("dhead") != r["sha"]:
                state[k] = {**state.get(k, {}), "dhead": r["sha"]}
                alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#5691): PR #{r['pr']} is ready but not merged: {line.strip()[:300]}. Tried again every pass. Who must act: the orchestrator, if it stays.")
            continue
        if code and owner_refusal(line):                                         # #2855: only the owner's merge-OK is missing: the Tier R path, no alarm
            tier_r_step([{**r, "held": "tier-r"}], state, merge, alarm, now, card, gate)
        elif code and R.MODEL_GATE_REFUSAL in line and not told.get("mgask") == r["sha"]:     # #4004: PASS on this head, no approver run: start it now (once per head); a cap refusal gets the owner card
            state[k] = {**told, "mgask": r["sha"]}
            try:
                st = R.approver_first_stuck(r["pr"], r["sha"], R.pr_issues(r["body"]), {"labels": [{"name": x} for x in r.get("labels", ())], "title": r.get("title") or ""})
                if st == R.APPROVER_CAP: state[k].pop("mgask", None)
                elif st in R.CARD_STUCK: card(r)
            except Exception as e: alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#4004): PR #{r['pr']}: the approver start / owner card failed: {str(e)[:200]}")
        elif code: refused[k] = line; name(f"the merge guard / GitHub refused it: {line.strip()[:300]}")
    _write_snapshot(path, now, snapshot(prs, issue_labels, refused, {k: v.get("notnow") or v["declined"] for k, v in state.items() if isinstance(v, dict) and (v.get("notnow") or v.get("declined"))}, state, capped))              # #3448 (after the pass: a refusal of this tick is in it)
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(state), encoding="utf-8")
    except OSError: pass
    return rows
