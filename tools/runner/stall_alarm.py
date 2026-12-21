"""#3226 stall alarm (watchdog, every 5 min, from the gh cache, no new gh calls). Two checks; the alarm goes to the orchestrator only (a watchdog finding never goes to
the owner, CLAUDE.md 'Owner load'); it never fixes anything.
1. Nothing merged for STALL_H (4) hours while at least one PR is green and reviewed (open, not a draft, a PASS / PASS-NOTES verdict for its head, every check green):
   ONE alarm that lists each waiting PR with its blocking reason: owner card, script approver, conflict, behind main, red check, armed, other. (The no-progress alarm
   of #891 counts commits and comments too and never names the reason per PR.) #3991: a PR the owner answered 'no' / 'not now' for its head is not listed and never
   raises the alarm alone (nothing to unblock).
2. An open P0 issue with neither ready-for-agent nor a lane label (core / pack / review) for P0_H (2) hours: ONE alarm naming it. In-progress P0s are fine.
Deduplicated: the state (.runs/stall_alarm.json) remembers what was alarmed; the merge alarm repeats only after the stall ended (a merge, or no PR waits), a P0 only
after it was fixed (the alarm forgets it) and lost its label again. Frozen = no alarm, the clock restarts.
#5068 (owner 21 Dec 2026, one alarm for one fault): check 1 is now a LOG LINE only (prefix MERGE_LOG); the one alarm for a green, reviewed, unmerged PR is the stuck ladder's STUCK-ITEM (stuck_ladder.py), which names the same reason per PR."""
import calendar, json, os, re, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STALL_H, P0_H = 4, 2
MERGE_LOG = "stall (log only, #5068): "
STATE = "stall_alarm.json"
LANES = ("core", "pack", "review")
CACHE_MAX_AGE = 600           # an older cache = watchdog trouble, not a stall: no verdict

def iso(s):
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

def names(x): return {l.get("name") if isinstance(l, dict) else l for l in x.get("labels") or []}

# ---------- pure ----------
def reviewed(p):
    """The PR has a PASS / PASS-NOTES verdict from a trusted author for its current head."""
    import runner as R
    return R.parse_verdict(R.pr_resume_info(p)["verdict"])[0] in ("pass", "notes")

def waiting(prs):
    """Open, not a draft, reviewed for the head, every check green -> the PRs that should merge soon."""
    import merge_rules
    return [p for p in prs or [] if p.get("state") == "OPEN" and not p.get("isDraft") and merge_rules.green(p) and reviewed(p)]

def approver_wait(p):
    """Pure (#3991): True when the cached file list says the PR goes to the Opus script approver first (approver.approver_first), not to an owner card.
    A missing or cut file list is no proof: False."""
    import approver
    files = p.get("files")
    if not files or p.get("files_cut"): return False
    try: return bool(approver.approver_first(files, p.get("labels") or []))
    except Exception: return False

def reason(p, owner_prs=()):
    """ONE blocking reason of a waiting PR: 'owner card' | 'script approver' | 'conflict' | 'behind main' | 'red check' | 'armed' | 'other'.
    #3991: an open owner card names the PR first; an approver-first PR without one waits for the script approver (no card exists); a conflict is not 'behind main'."""
    import merge_ok
    if p.get("number") in set(owner_prs or ()): return "owner card"
    if approver_wait(p): return "script approver"
    if merge_ok.owner_labels(p.get("labels")): return "owner card"
    if (p.get("mergeable") or "").upper() == "CONFLICTING" or (p.get("mergeStateStatus") or "").upper() == "DIRTY": return "conflict"
    if (p.get("mergeStateStatus") or "").upper() == "BEHIND": return "behind main"
    if (p.get("mergeStateStatus") or "").upper() in ("BLOCKED", "UNSTABLE"): return "red check"
    if p.get("autoMergeRequest"): return "armed"
    return "other"

def last_merge(prs):
    return max([iso(p.get("mergedAt")) for p in prs or [] if p.get("state") == "MERGED"] + [0])

def p0_unlabelled(issues, now, hours=P0_H):
    """Open P0 issues with no ready-for-agent, no lane label and no in-progress, older than `hours` -> [numbers]."""
    out = []
    for i in issues or []:
        n = names(i)
        if "P0" in n and not ({"ready-for-agent", "in-progress", *LANES} & n) and now - iso(i.get("createdAt")) >= hours * 3600: out.append(i["number"])
    return sorted(out)

def merge_text(rows, hours):
    return (f"STALL: nothing merged for {hours}h while {len(rows)} green reviewed PR(s) wait. Blocking reason per PR: "
            + "; ".join(f"#{n} {why}" for n, why in rows) + ". Check each one and unblock it.")

def p0_text(nums):
    return ("STALL: open P0 without ready-for-agent or a lane label for " + str(P0_H) + "h+: " + ", ".join(f"#{n}" for n in nums)
            + ". Triage it now (a P-level, an Acceptance list, a lane label, ready-for-agent).")

# ---------- side effects ----------
def _load(runs):
    try: return json.loads((Path(runs) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(runs, st, log):
    try:
        Path(runs).mkdir(parents=True, exist_ok=True)
        (Path(runs) / STATE).write_text(json.dumps(st), encoding="utf-8")
    except OSError as e: log(f"stall alarm state not saved: {e!r}")

def tick(now, cache, send, log=print, runs=None, owner_prs=(), frozen=False, held_prs=()):
    """Watchdog hook: -> the message sent (merge stall and new P0s in ONE message), or None. send(text) delivers it (the orchestrator).
    held_prs (#3991): PRs the owner answered 'no' / 'not now' for their head: nothing to unblock, so never listed and never an alarm alone."""
    held = set(held_prs or ())
    runs = Path(runs or RUNS)
    st = _load(runs)
    if frozen:
        _save(runs, {"since": now}, log); return None
    if not cache or now - cache.get("ts", 0) > CACHE_MAX_AGE: return None
    st.setdefault("since", now)
    parts = []
    prs = cache.get("prs") or []
    stalled_s = now - (last_merge(prs) or st["since"])         # no merge ever seen: counts from the first look, so a restart never alarms at once
    wait = [p for p in waiting(prs) if p.get("number") not in held] if stalled_s >= STALL_H * 3600 else []
    if wait:
        if not st.get("merge_alarm"):
            log(MERGE_LOG + merge_text([(p["number"], reason(p, owner_prs)) for p in sorted(wait, key=lambda p: p["number"])], int(stalled_s // 3600)))
            st["merge_alarm"] = True
    else: st["merge_alarm"] = False                                # the stall ended: the next one alarms again
    now_p0 = p0_unlabelled(cache.get("open"), now)
    new = [n for n in now_p0 if n not in (st.get("p0") or [])]
    if new: parts.append(p0_text(new))
    st["p0"] = now_p0                                              # fixed ones drop out: losing the label again alarms again
    _save(runs, st, log)
    if not parts: return None
    msg = " ".join(parts)
    log(f"stall alarm: {msg}")
    try: send(msg)
    except Exception as e: log(f"stall alarm not delivered: {e!r}")
    return msg
