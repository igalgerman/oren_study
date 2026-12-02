"""#1472: a PR with a review PASS (and TEST: PASS where needed), all checks green and no conflict is merged within MERGE_AFTER_MIN
minutes, or its blocker is named in ONE alarm to the orchestrator. Cause of the waits (retro #1316 / #1449: PR #1414 PASS 15:36, merged
20:12; PR #1431, a P0 main-red fix): the merge happens only inside the issue's own run (runner.ci_merge); when that run is gone, parked,
waiting for a lane or for a usage hold, nothing else looked at a PR that was already reviewed and green ("no automatic re-check exists").
Every watchdog tick (watchdog.mergegap_tick): list the open PRs, take the ones due (stalled), P0 first, then the longest wait:
- held by a gate or a hold (Tier R / owner-merge / no-automerge, a `blocked` PR or issue = a usage or start-limit park, a tester that has
  not said TEST: PASS): never merged here, named once per head;
- else `merge.merge_pr` (the same guard as the runner, `runner.merge_block`, head pinned; nothing is loosened): the merge, or GitHub
  auto-merge; a REFUSED line is the blocker and is named once per head; an auto-merge that is armed and still open is named too.
State .runs/mergegap.json {pr: {head, told}}. Pure parts: stalled(); tick() takes gh / merge / alarm as arguments (tests use fakes)."""
import json, re, time
from pathlib import Path

import conflicts, tester, trust
import runner as R

MERGE_AFTER_MIN = 30
OWNER_ONLY = {"owner-merge", "no-automerge", "keep-owner"}
FIELDS = "number,isDraft,labels,mergeable,autoMergeRequest,statusCheckRollup,headRefName,headRefOid,body,comments,commits,files,updatedAt"
VERDICT = re.compile(r"^\s*VERDICT:\s*(\S+)", re.M)

def _labels(p): return {l.get("name") if isinstance(l, dict) else l for l in p.get("labels") or []}

def _ts(iso):
    from datetime import datetime
    try: return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError): return 0.0

def green(p):
    c = p.get("statusCheckRollup") or []
    return bool(c) and all((x.get("conclusion") or x.get("status")) in ("SUCCESS", "SKIPPED", "NEUTRAL") for x in c)

def level_of(p, review):
    """The tester level of the head's review; #1478: a readable file list with no game-tree file = T0 (the runner skips the tester too)."""
    level = tester.parse_level(review)
    files = [f.get("path", "") for f in p.get("files") or []]
    return "T0" if files and not any(f.startswith("oren2/") for f in files) else level  # game-tree-ok: path prefix only, no read

def _head_comments(p):
    """Comments (trusted authors only, #800) that belong to the head commit: (time, body)."""
    head = max((c.get("committedDate", "") for c in p.get("commits") or []), default="")
    return [(_ts(c.get("createdAt")), c.get("body") or "") for c in trust.only(p.get("comments") or [])
            if R._on_head(c.get("body", ""), c.get("createdAt", ""), head, p.get("headRefOid", ""))], _ts(head)

def stalled(prs, now, issue_labels=None, minutes=MERGE_AFTER_MIN):
    """Pure: open PRs that are reviewed (PASS / PASS-NOTES for the head), green, not draft, not conflicting and have waited `minutes`+
    since the last of: the review, the tester's PASS, the head commit. -> [{pr, n, sha, p0, held, since}] P0 first, then the oldest wait.
    held = '' (mergeable now) | 'tier-r' | 'blocked' | 'tester'. issue_labels = {issue number: set of labels}."""
    out = []
    for p in prs:
        if p.get("isDraft") or not green(p) or conflicts.is_dirty(p): continue
        info = R.pr_resume_info({**p, "mergeable": p.get("mergeable", "")})
        if R.parse_verdict(info["verdict"])[0] not in ("pass", "notes"): continue
        n = conflicts.issue_of(p)
        L = _labels(p) | set((issue_labels or {}).get(n, ()))
        cs, head_t = _head_comments(p)
        verdict_t = max([t for t, b in cs if VERDICT.search(b)] or [head_t])
        passed = tester.parse_result(info["test"])[0] == "pass"
        test_t = max([t for t, b in cs if re.search(r"^\s*TEST:\s*PASS\b", b, re.M)] or [0.0])
        since = max(verdict_t, head_t, test_t if passed else 0.0)
        if now - since < minutes * 60: continue
        needs_test = tester.needs_test(level_of(p, info["review"]))
        held = "tier-r" if L & OWNER_ONLY else "blocked" if "blocked" in L else "tester" if needs_test and not passed else ""
        out.append({"pr": p["number"], "n": n, "sha": p.get("headRefOid") or "", "p0": "P0" in L, "held": held, "since": since,
                    "auto": p.get("autoMergeRequest") is not None})
    return sorted(out, key=lambda r: (not r["p0"], r["since"], r["pr"]))

HOLD_TEXT = {"tier-r": "waits for the owner's merge-OK (Tier R, owner-merge / no-automerge)",
             "blocked": "is held: its PR or issue is labelled blocked (usage hold, start limit or a parked issue)",
             "tester": "waits for its tester (no TEST: PASS for this head)"}

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(gh, merge, alarm, path, now=None, minutes=MERGE_AFTER_MIN):
    """One pass: merge what is due (P0 first) or name the blocker once per head. -> the list of rows acted on. A gh error does nothing."""
    now = time.time() if now is None else now
    rc, out = gh("pr", "list", "--state", "open", "--limit", "100", "--json", FIELDS)
    if rc: return []
    try: prs = json.loads(out)
    except ValueError: return []
    rc2, out2 = gh("issue", "list", "--state", "open", "--limit", "200", "--json", "number,labels")
    try: issue_labels = {i["number"]: {l["name"] for l in i["labels"]} for i in json.loads(out2)} if rc2 == 0 else {}
    except (ValueError, KeyError, TypeError): issue_labels = {}
    state = _load(path)
    open_ = {str(p["number"]) for p in prs}
    state = {k: v for k, v in state.items() if k in open_}                        # merged / closed PRs drop out
    rows = stalled(prs, now, issue_labels, minutes)
    for r in rows:
        k, told = str(r["pr"]), state.get(str(r["pr"]), {})
        if told.get("head") == r["sha"] and told.get("told"): continue            # named for this head already
        def name(why):
            state[k] = {"head": r["sha"], "told": True}
            alarm("MERGE-GAP", f"pr-{r['pr']}", f"WATCHDOG (#1472): PR #{r['pr']} has a review PASS and green checks for {minutes}+ min and is not merged: {why}")
        if r["held"]: name(f"it {HOLD_TEXT[r['held']]}."); continue
        if r["auto"]: name("GitHub auto-merge is armed but the PR is still open (look at its merge state, e.g. a required review or a stale branch)."); continue
        code, line = merge(str(r["pr"]))
        if code: name(f"the merge guard / GitHub refused it: {line.strip()[:300]}")
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(state), encoding="utf-8")
    except OSError: pass
    return rows
