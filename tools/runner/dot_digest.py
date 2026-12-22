#!/usr/bin/env python3
"""#2191 the dot's morning digest: ONE short post a day, COUNTS ONLY (no title, number, name, play data or secret), read from the caches.
  python3 tools/runner/dot_digest.py        prints the text (posts nothing)
Watchdog hook `tick(now, post)`: at most once per local day, never inside quiet hours (config `digest_quiet_hours`, default "22-8"; a quiet moment
is retried later, the day is marked only after a successful post). The dot answers questions about it with its read ops."""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import ghcache, eta as E, localcfg, slack_bridge as B, progress_alarm as PA, no_lane as NL

def _cfg():
    try: return localcfg.load(HERE)
    except Exception: return {}

def text(now=None):
    """-> the digest line, or '' when the cache cannot answer (nothing is guessed)."""
    now = now or time.time()
    if ghcache.freshness(now)[0] != "ok": return ""
    c = ghcache.load()
    ev = [e for e in E.stats.read_events() if e.get("ts", 0) >= now - 86400]
    merged = len({e.get("pr") or ("i", e.get("issue"), e.get("ts")) for e in ev if e.get("event") == "merged"})
    ps, fx = (sum(e.get("event") == k for e in ev) for k in ("review_pass", "review_fix"))
    prs = sum(str(p.get("state", "")).upper() == "OPEN" for p in c.get("prs") or [])
    labs = [{(l["name"] if isinstance(l, dict) else l) for l in i.get("labels", [])} for i in c.get("open") or [] if NL.is_task(i)]      # #5344: tasks only
    bugs = sum(bool({"P0", "P1"} & l and ({"bug", "owner-reported"} & l or "P0" in l)) for l in labs)
    return (f"Morning digest: {merged} merged in 24 h, reviews {ps} pass / {fx} fix, {prs} open PRs, {len(labs)} open tasks, "
            f"{bugs} open P0/P1 bugs, {sum('blocked' in l for l in labs)} blocked, {sum('ready-for-human' in l for l in labs)} waiting for the owner.")

def slack_post(run, text):
    """The real post: slack_io.py post --topic dot --as inspector (only the inspector may post). Exit 3 = NOT VERIFIED: it may still arrive, so it counts as posted (never a second digest)."""
    return run([sys.executable, str(HERE / "slack_io.py"), "post", "--topic", "dot", "--as", "inspector", "--text", text], timeout=30)[0] in (0, 3)

def tick(now=None, post=print, state=None, cfg=None):
    """-> 'posted' | 'quiet' | 'done today' | 'no data' | 'refused' | 'failed'. Never raises."""
    now = now or time.time(); path = Path(state or ghcache.RUNS / "dot_digest.json")
    try:
        lt = time.localtime(now); day = time.strftime("%Y-%m-%d", lt)
        try: st = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError): st = {}
        if st.get("day") == day: return "done today"
        if PA.quiet_now(str((cfg if cfg is not None else _cfg()).get("digest_quiet_hours", "22-8")), lt.tm_hour): return "quiet"
        t = text(now)
        if not t: return "no data"
        if B.scan(t, __import__("dot_request")._names()): return "refused"
        if post(t) is False: return "failed"
        path.write_text(json.dumps({"day": day}), encoding="utf-8")
        return "posted"
    except Exception: return "failed"

if __name__ == "__main__":
    print(text() or "digest unavailable: the watchdog cache cannot answer now")
