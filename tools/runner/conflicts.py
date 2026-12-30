"""#262: a green/approved PR that conflicts with main (mergeable_state=dirty) never auto-merges and nothing reacted.
Every watchdog tick: each open PR that is dirty AND has auto-merge set or a review PASS gets a resolve run (the runner's
resolve worker: merge origin/main in, resolve, tests, normal push), lane/* and claude/* heads, one run per PR at a time.
#289: the resolve run is a cloud session on the PR branch (watchdog.resolve_start), never a local worker; a round counts as
running for RESOLVE_WAIT_MIN while the head has not moved.
Two failed rounds (still dirty, head not moved) -> blocked + needs-orchestrator (never ready-for-human: the owner never resolves).
#1376: a GAME PR (listed with `game=`) gets its resolve run in its own repo and checkout: its action carries `repo`, its state key is
`game:<pr>` (a GAME PR 5 and an INFRA PR 5 coexist), its issue is the INFRA issue (issue_of, lookup).
#3496: fewer resolve runs (141 in a day): a PR resolved less than COOLDOWN_MIN ago waits unless auto-merge is set.
#5430: a held PR (label owner-merge / no-automerge, no auto-merge set) gets its first resolve run at once (no merge card is posted while it conflicts, #4417, so
nothing else moves it), then at most one per HELD_COOLDOWN_MIN; none on a head the owner answered no / not now, or one carried from it (a new head can put a new card in front of him).
#3808: a dirty PR that gets no resolve run says why in ONE line (.runs/conflict_skips.json, `note` callback, once per change of reason). Reasons: draft,
no issue (issue_of and the PR lookup find none; the orchestrator is told once), no PASS and no auto-merge (the last verdict is a FIX, e.g. a pre-check: too big, blocked, conflicts), a live run for the issue, the owner's no / not now (SKIP_DECLINED), waiting for the owner's merge-OK (only a PR with no issue, #5430), cooldown (SKIP_HELD_WAIT for a held PR), round still running, two rounds done, or the start was refused (run cap; the orchestrator is told once). A pre-check FIX is no review verdict.
#3807: a refused resolve run (REFUSED) is remembered (.runs/conflict_refused.json {key: {head, main, reason}}) and not asked again while the PR head and main stay the same; it is asked again when either moves, and told again when the reason differs.
State: .runs/conflicts.json {pr: {n, rounds, head, told}}; dashboard count: .runs/pr_conflicts.json [pr numbers]."""
from __future__ import annotations
import json, re, time
import pr_list, trust, merge_ok
from pathlib import Path
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from shapes import PullRequest

MAX_ROUNDS = 2
COOLDOWN_MIN = 60         # #3496: a PR resolved this recently is not resolved again after main moved, unless auto-merge is set (it is about to merge)
HELD_COOLDOWN_MIN = 180   # #5430: the same for a held PR (owner label, no auto-merge): at most 8 runs a day
SKIP_HELD_WAIT = f"held PR (owner label) resolved less than {HELD_COOLDOWN_MIN // 60} hours ago: one resolve run per {HELD_COOLDOWN_MIN // 60} hours"   # #5430: the retro reads these two reasons
SKIP_DECLINED = "the owner answered no / not now on this head"
RESOLVE_WAIT_MIN = 40     # #289: a cloud resolve round has no local window: it counts as running this long (head unchanged)
FIXES = re.compile(r"\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+(?:[\w.-]+/[\w.-]+)?#(\d+)\b", re.I)   # #1376: also the full ref a GAME PR body carries
VERDICT = re.compile(r"^\s*VERDICT:(?!\s*FIX pre-check \(no review was started\))\s*(\S+)", re.M)   # #3808: a pre-check is no review
BUSY = re.compile(r"^(?:run|resolve)-(\d+)$|^issue-(\d+)-resolve\d+$")
REFUSED = "resolve run refused: "
NO_ISSUE = "no issue number (head names none, no Fixes #n, the PR lookup finds none)"
UNREAD = "PR lookup refused by GitHub, asked again next tick"
LOOKUPS = 5               # #3808: issues mentioned in a body that the PR lookup is asked about
FIELDS = "number,headRefName,headRefOid,mergeable,mergeStateStatus,autoMergeRequest,isDraft,body,comments,labels"

def key_of(p: PullRequest) -> str:
    """State key of a PR: its number for INFRA, `game:<number>` for a GAME PR (#1376)."""
    return ("game:" if p.get("repo") else "") + str(p["number"])

def issue_of(p: PullRequest) -> int | None:
    """Issue number of a PR: lane/<n>[-<k>], else the first Fixes/Closes/Resolves #n in its body, else a cloud head claude/github-issue-<n>-*,
    else what tick's PR lookup found (p["issue"]); None when none."""
    head = p.get("headRefName") or ""
    m = re.match(r"^lane/(\d+)(?:-\d+)?$", head) or FIXES.search(p.get("body") or "") or re.match(r"^claude/github-issue-(\d+)-", head)
    return int(m[1]) if m else p.get("issue")

def pr_numbers(gh, path):
    """#5196: is_pr(n) over the INFRA numbers: a PR number (a merged PR mentioned in a body) is never an issue, so it is read once and remembered in `path`.
    A failed or unreadable read = unknown = False (the lookup is asked as before, nothing is remembered)."""
    known = set(_load(path).get("prs") or [])
    def is_pr(n):
        if n in known: return True
        import remote
        rc, out = gh("api", f"repos/{remote.REPO}/issues/{n}")
        try: hit = rc == 0 and "pull_request" in json.loads(out)
        except (ValueError, TypeError): hit = False
        if hit:
            known.add(n)
            try: path.write_text(json.dumps({"prs": sorted(known)}), encoding="utf-8")
            except OSError: pass
        return hit
    return is_pr

def lookup(p: PullRequest, find) -> int | None:
    """#3808: a claude/* (#4816: or lane/*) head that names no issue: the runner's own PR lookup (find(n) -> (pr, branch, ...), the find_pr rule: lane,
    RESULT line, Fixes) is asked about the number of a lane/<n>-<word> head, then the issues the body mentions, `Refs #n` first, at most LOOKUPS.
    -> issue number or None."""
    body = p.get("body") or ""
    # #4870: this regex also matches lane/<n>-<digits> (a numbered retry branch); issue_of already maps those directly, so lookup only sees them when
    # issue_of found nothing; the find() check below still decides
    nums = dict.fromkeys(int(n) for n in re.findall(r"^lane/(\d+)-", p.get("headRefName") or "") + re.findall(r"\bRefs\s+(?:[\w.-]+/[\w.-]+)?#(\d+)", body, re.I) + re.findall(r"#(\d+)\b", body))
    return next((n for n in list(nums)[:LOOKUPS] if tuple(find(n)[:2]) == (p["number"], p["headRefName"])), None)

def is_dirty(p: PullRequest) -> bool:
    return (p.get("mergeable") or "").upper() == "CONFLICTING" or (p.get("mergeStateStatus") or "").upper() == "DIRTY"

def last_verdict(p: PullRequest) -> str:
    hits = [h for c in trust.only(p.get("comments")) for h in VERDICT.findall(c.get("body") or "")]    # #800
    return hits[-1].upper() if hits else ""

def eligible(p: PullRequest, passed) -> bool:
    """Auto-merge set, or a review PASS / PASS-NOTES (runner stats for local runs, the last VERDICT comment for cloud reviews)."""
    return p.get("autoMergeRequest") is not None or issue_of(p) in passed or last_verdict(p).startswith("PASS")

def waits_for_owner(p: PullRequest) -> bool:
    """#3496: a held PR: Tier R label, no auto-merge set. The owner or the Opus approver decides its merge."""
    return bool(merge_ok.owner_labels(p.get("labels"))) and p.get("autoMergeRequest") is None

def cooldown_min(p: PullRequest) -> int:
    return HELD_COOLDOWN_MIN if waits_for_owner(p) else COOLDOWN_MIN

def owner_declined(p: PullRequest) -> bool:
    """#5430: True when the owner's noted answer on this head is a no / not now, or on the head it was carried from (the newest answered head counts).
    merge_ok.noted() alone stops before a declined head (#4546), so the recorded carries are followed here. Read in the MAIN repo state: the merge card of a GAME PR sits on its INFRA issue too, and mech_update notes its carries there. Never raises."""
    try:
        import owner_q as OQ
        pr, head, seen = p["number"], p.get("headRefOid"), set()
        with OQ.in_repo(""):
            carried = merge_ok.carry_map()
            while head and head not in seen:
                if a := merge_ok.noted(pr, head): return OQ.refusal(a["answer"])
                seen.add(head); head = carried.get(f"{pr}:{head}")
    except Exception: pass
    return False

def busy(ts):
    """Issues with a live run-<n> (its own flow resolves), resolve-<n> or issue-<n>-resolve<k> window."""
    out = set()
    for t in ts:
        m = BUSY.match(t.get("name") or "")
        if m and t.get("state") == "live": out.add(int(m[1] or m[2]))
    return out

def decide(prs: list[PullRequest], busy, passed, state, max_rounds=MAX_ROUNDS, now=None, wait_min=RESOLVE_WAIT_MIN, skips=None, refused=None, main="", declined=lambda p: False, held=lambda n: False):
    """Pure: -> [{do: start|escalate, pr, n, branch, round}]. state is changed in place (str(pr) -> {n, rounds, head, told, at}).
    now (#289): a round started less than wait_min ago on the same head is still running (cloud session): wait.
    refused (#3807): {key: {head, main, reason}} of resolve runs the start refused: held back while the PR head and `main` (sha) are the same.
    declined(p) (#5430): True when the owner said no / not now to this head of a held PR (tick passes owner_declined).
    held(n) (#5915, #6427): True = the CI queue is long and task n is not urgent: no resolve run now, its round state is kept as it is."""
    acts, open_ = [], {key_of(p) for p in prs}
    skips = {} if skips is None else skips                                 # #3808: key -> why a dirty PR got no resolve run
    for k in [k for k in state if k not in open_]: state.pop(k)            # merged / closed
    for p in prs:
        k, n = key_of(p), issue_of(p)
        if not is_dirty(p):
            s = state.get(k)
            if (p.get("mergeable") or "").upper() == "MERGEABLE" and (now is None or not s or now - s.get("at", -1e18) >= cooldown_min(p) * 60): state.pop(k, None)   # resolved (#3496: the record stays through the cooldown); UNKNOWN = GitHub still computing
            continue
        why = ("draft" if p.get("isDraft") else "waits for the owner's merge-OK" if n is None and waits_for_owner(p)   # #4816: the true reason first
               else (p.get("unread") or NO_ISSUE) if n is None
               else "no review PASS and no auto-merge (last verdict: " + (last_verdict(p) or "none") + ")" if not eligible(p, passed)
               else f"a run for #{n} is live" if n in busy else SKIP_DECLINED if waits_for_owner(p) and declined(p)
               else "the CI queue is long" if held(n) else "")
        if why: skips[k] = why; continue
        r = (refused or {}).get(k)
        if r and r.get("head") == p.get("headRefOid") and r.get("main") == main: skips[k] = r["reason"]; continue   # #3807: the same refusal again would change nothing
        s = state.get(k)
        if s and now is not None and p.get("autoMergeRequest") is None and now - s.get("at", -1e18) < cooldown_min(p) * 60:
            skips[k] = SKIP_HELD_WAIT if waits_for_owner(p) else f"resolved less than {COOLDOWN_MIN} min ago, no auto-merge set"; continue   # #3496: resolved a moment ago, not about to merge: wait
        if s and s.get("head") != p.get("headRefOid"): s = None               # a push landed (the resolve worked), main moved again: start over
        if s and now is not None and now - s.get("at", -1e18) < wait_min * 60:
            skips[k] = "a resolve round is still running"; continue   # #289: the cloud round is still working
        if s and s["rounds"] >= max_rounds:
            skips[k] = f"{s['rounds']} resolve rounds done, escalated"
            if not s.get("told"):
                s["told"] = True
                acts.append({"do": "escalate", "pr": p["number"], "n": n, "branch": p.get("headRefName"), "round": s["rounds"], "repo": p.get("repo") or ""})
            continue
        rnd = (s["rounds"] if s else 0) + 1
        state[k] = {"n": n, "rounds": rnd, "head": p.get("headRefOid"), "told": False, **({"at": now} if now is not None else {})}
        acts.append({"do": "start", "pr": p["number"], "n": n, "branch": p.get("headRefName"), "round": rnd, "repo": p.get("repo") or ""})
    return acts

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def list_prs(gh) -> list[PullRequest] | None:
    return pr_list.read(gh, FIELDS)                                    # #3274: a refused (too large) read retries on the small form; None = unreadable

def tick(busy_issues, passed_of, gh, start, say, path, now=None, game=None, in_repo=None, read_prs=None, note=None, find=None, read_game=None, main=None, held=lambda n: False):
    """One pass. passed_of(issue numbers) -> set with a review PASS; start(action) -> True when the resolve run started (else it may
    set action["why"]); say(text) tells the orchestrator. A gh error does nothing.
    #1376: game = the GAME repo name and in_repo(repo) = the context that sends `gh pr ...` to it: its open PRs are listed too
    (marked with `repo`), a GAME list that fails leaves the INFRA PRs alone.
    #5461: a GAME list that fails (None, not []) is no "PR closed": every `game:*` entry of the three state files is kept as it is.
    #3807: main() -> the sha of main (a refused resolve run is asked again only when the PR head or main moved; none = the PR head alone).
    #3808: find = the runner's PR lookup for a dirty claude/* or lane/* (#4816) PR that names no issue; one that still maps to none is told to the orchestrator once.
    #4587: read_game = the loop's own snapshot of the GAME repo's open PRs (the watchdog shares it with the stall alarm): no second list, and no `gh pr view` per PR after a refused list."""
    prs = read_prs() if read_prs else list_prs(gh)     # #3632: read_prs = the watchdog's one PR snapshot of this loop (no own list + per-PR reads)
    if prs is None: return []
    prs = [dict(p) for p in prs]
    all_prs = prs if read_prs and all("files" in p for p in prs) else None      # INFRA PRs with files: the churn read needs no second list
    if game and not read_game and in_repo:             # a caller without a loop snapshot: list the GAME repo in its own context
        def read_game():
            with in_repo(game): return list_prs(gh)
    unread_game = False
    if game and read_game:                             # #4587: ONE way to the list (the watchdog passes its loop snapshot only)
        gp = read_game()
        unread_game = gp is None
        prs += [{**p, "repo": game} for p in gp or []]
    path = Path(path)
    try: (path.parent / "pr_conflicts.json").write_text(json.dumps(sorted(p["number"] for p in prs if is_dirty(p))), encoding="utf-8")
    except OSError: pass
    for p in prs:
        if find and is_dirty(p) and not p.get("isDraft") and issue_of(p) is None and (p.get("headRefName") or "").startswith(("claude/", "lane/")):   # #4816: lane/<n>-<word> too
            import remote
            try: p["issue"] = lookup(p, find)
            except remote.ReadRefused: p["unread"] = UNREAD               # unknown is not absent: no alarm on a refused read
    def unseen(d): return {k: v for k, v in d.items() if unread_game and k.startswith("game:")}   # #5461: kept as they are this tick
    state = _load(path)
    kept = unseen(state)
    for k in kept: state.pop(k)
    nums = {n for p in prs for n in [issue_of(p)] if n}
    skips = {}
    rp = path.parent / "conflict_refused.json"                             # #3807
    live = {key_of(p) for p in prs if is_dirty(p) or (p.get("mergeable") or "").upper() != "MERGEABLE"}   # GitHub still computing (UNKNOWN) keeps the record
    refused = {k: v for k, v in _load(rp).items() if k in live}            # merged / closed / clean: the record goes
    refused.update(unseen(_load(rp)))
    try: main_sha = (main() if main else "") or ""
    except Exception: main_sha = ""
    acts = decide(prs, busy_issues, passed_of(nums), state, now=time.time() if now is None else now, skips=skips, refused=refused, main=main_sha, declined=owner_declined, held=held)
    for a in acts: skips.pop(("game:" if a.get("repo") else "") + str(a["pr"]), None)
    sp = path.parent / "conflict_skips.json"                               # #3808: one visible line per PR and reason, again only when the reason changes
    old = _load(sp)
    skips.update(unseen(old))
    for p in prs:                                                          # GitHub still computing: keep the line, do not say it again
        k = key_of(p)
        if k in old and not is_dirty(p) and (p.get("mergeable") or "").upper() != "MERGEABLE": skips[k] = old[k]
        if old.get(k) == NO_ISSUE and skips.get(k) == UNREAD: skips[k] = NO_ISSUE   # a refused read does not re-arm the alarm
        if skips.get(k) == NO_ISSUE and old.get(k) != NO_ISSUE:           # #3808: one alarm, not only a line in a skip file
            say(f"CONFLICT (watchdog #262): PR #{p['number']}{' in ' + p['repo'] if p.get('repo') else ''} ({p.get('headRefName')}) conflicts with main and "
                f"{NO_ISSUE}: no resolve run will start. Orchestrator: resolve it by hand.")
    for a in acts:
        k = ("game:" if a.get("repo") else "") + str(a["pr"])
        if a["do"] == "start" and not start(a):
            st = state.get(k, {})                                              # not started: this round does not count
            st["rounds"] -= 1
            if st["rounds"] <= 0: state.pop(k, None)
            else: st.pop("at", None)                                           # #4218: a refused round 2+ is not running and not in cooldown: no stamp
            skips[k] = REFUSED + str(a.get("why") or "it could not start")[:200]   # #3808: e.g. the run cap
            refused[k] = {"head": next((p.get("headRefOid") for p in prs if key_of(p) == k), None), "main": main_sha, "reason": skips[k]}   # #3807: not asked again until the head or main moves
            if old.get(k) != skips[k]:                                     # #3807: told once per reason (a different reason is told again)
                say(f"CONFLICT (watchdog #262): PR #{a['pr']} (issue #{a['n']}) conflicts with main and its {skips[k]}")
        elif a["do"] == "start":
            refused.pop(k, None)
            try:                                                           # #2052: why it conflicted (the daily CONFLICTS line)
                import churn
                lst = [{"number": q["number"], "files": q.get("files") or []} for q in all_prs] if all_prs is not None else pr_list.read(gh, "number,files")   # #3632: files come with the snapshot; else a read (#3274: small form when refused)
                fl = [{"number": o["number"], "files": [f.get("path") for f in o.get("files") or []]} for o in lst] if lst is not None else []
                me = next((o for o in fl if o["number"] == a["pr"]), None)
                if me is not None and not a.get("repo"): churn.record(a["pr"], churn.cause_of(me, fl), files=churn.shared_files(me, fl))
            except Exception: pass
        elif a["do"] == "escalate":
            where = f" in {a['repo']}" if a.get("repo") else ""
            why = (f"PR #{a['pr']}{where} ({a['branch']}) still conflicts with main after {a['round']} automatic resolve rounds (watchdog #262).")
            gh("issue", "edit", str(a["n"]), "--add-label", "blocked", "--add-label", "needs-orchestrator", "--remove-label", "in-progress")
            gh("issue", "comment", str(a["n"]), "--body", "Runner: " + why + " Orchestrator: resolve it by hand or send it back to the lane.")
            say(f"CONFLICT (watchdog #262): {why} Issue #{a['n']} is blocked + needs-orchestrator.")
    for k, w in skips.items():
        if old.get(k) != w and note: note(f"#262 PR {k} conflicts with main, no resolve run: {w}")
    state.update(kept)
    try: sp.write_text(json.dumps(skips), encoding="utf-8"); rp.write_text(json.dumps(refused), encoding="utf-8")
    except OSError: pass
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
    except OSError: pass
    return acts
