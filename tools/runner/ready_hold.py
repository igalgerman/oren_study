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
    for i in sorted(R.ready_issues(issues), key=lambda i: i["number"]):
        if i["number"] in held or waits(i["number"]) or OWNER_LABELS & set(i["labels"]): out["owner"].append(i["number"])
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
