"""#2724 Which ready issues can really start? One rule for the C2 idle minutes (health.py) and the IDLE alarm (watchdog live_idle_data).
A ready issue (runner.ready_issues: label ready-for-agent, no blocked / manual / later / open 'Blocked by') is
  owner   - held by the owner: its own Tier R label (no-automerge / owner-merge) or an open PR of it with one, or the runner's merge_ok_hold file for it (#2730, no label needed) (waits for the owner's merge-OK),
  core    - a core issue while the core limit is full (max_core, core_held),
  startable - the rest. Only startable work makes a free lane an idle minute; the alarm names the holder, not the governor."""
import re

OWNER_LABELS = {"no-automerge", "owner-merge"}
FIXES = re.compile(r"(?i)\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?)\s*:?\s+(?:\S*#)(\d+)")
NAMES = {"owner": "owner merge-OK on an open PR", "core": "core limit full", "startable": "startable work (governor / pass)"}

def _names(x): return [l.get("name") if isinstance(l, dict) else l for l in x.get("labels") or []]

def owner_held(prs):
    """Issue numbers with an open PR carrying a Tier R label (PR head lane/<n> or a Fixes line)."""
    out = set()
    for p in prs or []:
        if p.get("state", "OPEN") != "OPEN" or not OWNER_LABELS & set(_names(p)): continue
        m = re.fullmatch(r"lane/(\d+)", p.get("headRefName") or "")
        out |= {int(m[1])} if m else set()
        out |= {int(n) for n in FIXES.findall(p.get("body") or "")}
    return out

def split(issues, prs, max_core, core_held=0, runner=None, waits=None):
    """issues: open issues with label NAMES (and body); prs: the cache's PR list. -> {"startable": [n], "owner": [n], "core": [n]}."""
    R = runner or __import__("runner")
    held = owner_held(prs)
    waits = waits or (lambda n: hasattr(R, "_resume_file") and R._resume_file(n, "merge_ok_hold").exists())      # #2730: the runner's own hold file = the PR waits for the owner's merge-OK, whatever labels the PR has
    out, core = {"startable": [], "owner": [], "core": []}, core_held
    refused = getattr(R, "guard_refused", lambda n: False)      # #3109: the start guard refused it a moment ago: not startable work
    for i in sorted(R.ready_issues(issues), key=lambda i: i["number"]):
        if refused(i["number"]): out.setdefault("guard", []).append(i["number"])      # only present when used
        elif i["number"] in held or waits(i["number"]) or OWNER_LABELS & set(i["labels"]): out["owner"].append(i["number"])
        elif R.lane_of(i["labels"]) == "core":
            if core >= max_core: out["core"].append(i["number"])
            else: core += 1; out["startable"].append(i["number"])
        else: out["startable"].append(i["number"])
    return out

def main_cause(counts):
    """The biggest bucket of {owner, core, startable} counts -> its plain name ('none' when all are 0)."""
    k = max(NAMES, key=lambda k: (counts or {}).get(k, 0))
    return NAMES[k] if (counts or {}).get(k, 0) else "none"

def text(sp):
    """#2752: the one reading of a split for lane texts: '0 startable, 2 held (#5 owner, #7 core)'."""
    held = [(n, k) for k in ("owner", "core") for n in (sp or {}).get(k, [])]
    return f"{len((sp or {}).get('startable', []))} startable, {len(held)} held" + (" (" + ", ".join(f"#{n} {k}" for n, k in sorted(held)) + ")" if held else "")

def blocked(issues, runner=None):
    """#3047: ready issues that wait behind another open issue -> {n: 'blocked behind #b (running|not started)'}. Blockers whose PR only waits for the owner
    do not count (pending_nums: such an issue starts stacked on that PR); so the text names the real holder. Shown by the stall notice (runner.stall_counts)."""
    R = runner or __import__("runner")
    pend, by_n = R.pending_nums(issues), {i["number"]: i for i in issues}
    out = {}
    for i in sorted(issues, key=lambda i: i["number"]):
        L = set(i["labels"])
        if "ready-for-agent" not in L or {"in-progress", "blocked", "manual", "later"} & L: continue
        bl = [b for b in R.blockers(i.get("body")) if b in pend and b != i["number"]]
        if bl: out[i["number"]] = "blocked behind " + ", ".join(f"#{b} ({'running' if 'in-progress' in by_n.get(b, {}).get('labels', ()) else 'not started'})" for b in bl)
    return out
