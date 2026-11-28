"""sw-factory board writer (#1119): reads the runner's LOCAL files in .runs/ and writes ONE small board.json for main.js.
No network, no gh, no writes anywhere but board.json. A missing or stale source becomes None (= 'unknown' on the board),
never a green or red guess. Usage: python3 board.py [RUNS_DIR] [OUT_FILE] [--loop]   (--loop: rewrite every 60 s until stopped)   (default RUNS = ../../runner/.runs, OUT = RUNS/board.json)"""
import calendar, json, os, sys, time
from pathlib import Path

STALE_S = 600            # a source older than 10 min is unknown
MOVING_RED_S = 1200      # last merge older than 20 min while PRs are ready -> red

def _read(runs, name):
    """-> (data, age_s) or (None, None) when missing/unreadable; age from the file's own mtime."""
    p = Path(runs) / name
    try: return json.loads(p.read_text(encoding="utf-8")), None
    except Exception: return None, None

def _src(runs, name, now, key="ts"):
    """-> data when fresh, else None. Freshness = the file's own timestamp field `key` (epoch s), else its mtime."""
    p = Path(runs) / name
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict): return None
        at = d.get(key)
        if not isinstance(at, (int, float)): at = p.stat().st_mtime
        return d if now - at <= STALE_S else None
    except Exception: return None

def _epoch(iso):
    try: return calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception: return None

def pr_why(p):
    """One word for why an open PR waits."""
    labels = {(l.get("name") if isinstance(l, dict) else l) for l in p.get("labels") or []}
    ci = ((p.get("statusCheckRollup") or [{}])[0] or {}).get("state")
    if p.get("isDraft"): return "draft"
    if "blocked" in labels: return "blocked"
    if p.get("mergeable") == "CONFLICTING": return "conflict"
    if ci in ("FAILURE", "ERROR"): return "ci-red"
    if labels & {"owner-merge", "no-automerge"}: return "owner"
    if ci in ("PENDING", "EXPECTED"): return "ci"
    if p.get("autoMergeRequest"): return "merging"
    return "review"

def build(runs, now=None):
    now = time.time() if now is None else now
    gh = _src(runs, "gh_cache.json", now)
    prs = merged = None
    if gh is not None:
        allp = gh.get("prs") or []
        prs = [{"n": p.get("number"), "why": pr_why(p)} for p in allp if str(p.get("state", "")).upper() == "OPEN"]
        ts = sorted(t for t in (_epoch(p.get("mergedAt")) for p in allp) if t)
        merged = {"last_age_s": int(now - ts[-1]) if ts else None,
                  "last24": sum(1 for t in ts if now - 86400 <= t <= now), "prev24": sum(1 for t in ts if now - 172800 <= t < now - 86400)}
    lanes = _src(runs, "lanes.json", now, "at")
    gov = _src(runs, "governor.json", now, "at") or _src(runs, "governor.json", now)
    usage = _src(runs, "usage.json", now, "at")
    insp = _src(runs, "inspector_mod.json", now, "at")
    ci = _src(runs, "main_ci.json", now, "at")
    rate = (gh or {}).get("rate") or {}
    g = rate.get("graphql")
    gh_pct = round(100 * g[0] / g[1]) if isinstance(g, list) and len(g) == 2 and g[1] else None
    ready = (gov or {}).get("ready")
    moving = None
    if merged is not None:
        age, waiting = merged["last_age_s"], len(prs or [])
        moving = "red" if waiting and (age is None or age > MOVING_RED_S) else "ok"
    return {"at": int(now),
            "lanes": None if lanes is None else {"issues": [int(i) for i in lanes.get("issues") or []]},
            "prs": prs, "merged": merged, "moving": moving,
            "queue": None if ready is None else {"ready": int(ready)},
            "owner_q": None if insp is None or not isinstance((insp.get("data") or insp).get("owner_q"), int) else (insp.get("data") or insp)["owner_q"],
            "gh_pct": gh_pct,
            "main_ci": None if ci is None else (ci.get("state") if ci.get("state") in ("pass", "fail") else None),
            "usage": None if usage is None else {"five_h": usage.get("five_h_pct"), "week": usage.get("week_pct")}}

def main(argv):
    loop = "--loop" in argv; argv = [a for a in argv if a != "--loop"]
    runs = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[2] / "runner" / ".runs"
    out = Path(argv[2]) if len(argv) > 2 else runs / "board.json"
    while True:
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(build(runs), ensure_ascii=False), encoding="utf-8"); os.replace(tmp, out)
        if not loop: return
        time.sleep(60)

if __name__ == "__main__": main(sys.argv)
