"""#866 Idle alarm that works with the PC off: the cloud twin of #891 (progress_alarm.py). Run by the cloud-watch workflow (job idle, every 10 min, #1701).
Ready-for-agent issues exist and no progress for IDLE_MIN (cloud_idle_min, 30) min -> ONE console push (secrets CONSOLE_URL / CONSOLE_PUSH_KEY, same card as owner_push.py #879).
Progress = progress_alarm.last_progress (PR merged/opened, commit on lane/* or claude/*, issue closed, RESULT/VERDICT comment); `in-progress` alone is not progress.
decide() calls progress_alarm.decide (one function with #891); while the PC watchdog beat is fresh (< 10 min) or was never published (PC_BEAT_TS unset) this job stays silent.
At most one message per cloud_idle_again_h (3) h while it lasts, one 'back to work' when progress returns. The text has no issue titles, no secrets.
State is a small JSON file the workflow keeps in the actions cache."""
import json, os, sys, time, urllib.request
import progress_alarm as P

IDLE_MIN = float(P._C.get("cloud_idle_min", 30))              # config.toml: cloud_idle_min, cloud_idle_again_h, cloud_idle_beat_fresh_s
AGAIN_H = float(P._C.get("cloud_idle_again_h", 3))
BEAT_FRESH_S = float(P._C.get("cloud_idle_beat_fresh_s", 600))

def decide(now, last, ready, beat_age_s, st, idle_min=IDLE_MIN, again_h=AGAIN_H):
    """Pure. -> ('send'|'remind'|'recovered'|'no', new state). Only the PC-beat check is local; the rest is progress_alarm.decide (one function, #891).
    beat_age_s None = the PC never published a beat (nothing to double-send against, and no publisher yet): stay silent."""
    if beat_age_s is None or beat_age_s < BEAT_FRESH_S:                           # PC watchdog alive: its own alarm (#891) speaks; never published: silent
        st = dict(st or {}); st.setdefault("since", now); return "no", st
    return P.decide(now, last, ready, st, min_=idle_min, remind_h=again_h)

def message(kind, idle_min, ready, last, now):
    if kind == "recovered": return "חזר לעבוד"
    mins = int((now - last) / 60) if last else idle_min
    return f"{'תזכורת: ' if kind == 'remind' else ''}אין התקדמות {max(mins, idle_min)} דקות: {ready} משימות מוכנות. תיקון: בדוק את המחשב ואת המשגיח."

def tick(now, cache, ready, beat_age_s, st, send):
    """-> (message or None, new state). cache is gh_cache-shaped (prs, closed, open)."""
    last = P.last_progress(cache)
    act, st = decide(now, last, ready, beat_age_s, st)
    if act == "no": return None, st
    msg = message(act, IDLE_MIN, ready, last, now)
    try: send(msg)
    except Exception as e: print(f"cloud idle push not delivered: {e!r}"); msg = None     # the state is saved either way: no retry loop, no failed-run email
    return msg, st

# ---------- side effects (workflow only) ----------
def _gh(path):
    r = urllib.request.Request("https://api.github.com/" + path, headers={"authorization": "Bearer " + os.environ["GH_TOKEN"], "accept": "application/vnd.github+json", "user-agent": "cloud-idle"})
    with urllib.request.urlopen(r, timeout=30) as f: return json.loads(f.read().decode("utf-8"))

def gather(repo):
    """Build the cache shape from the REST API: ready count + progress sources."""
    iss = _gh(f"repos/{repo}/issues?state=open&labels=ready-for-agent&per_page=100")
    ready = sum(1 for i in iss if not i.get("pull_request") and "Blocked by: #" not in (i.get("body") or ""))
    prs = _gh(f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page=30")
    closed = _gh(f"repos/{repo}/issues?state=closed&sort=updated&direction=desc&per_page=30")
    cmts = _gh(f"repos/{repo}/issues/comments?sort=created&direction=desc&per_page=50")
    brs = [b for b in _gh(f"repos/{repo}/branches?per_page=100") if b["name"].startswith(("lane/", "claude/"))]   # all of them: the list is not ordered by activity
    commits = []
    for b in brs:
        try: commits += [{"committedDate": c["commit"]["committer"]["date"]} for c in _gh(f"repos/{repo}/commits?sha={b['name']}&per_page=1")]
        except Exception: pass
    cache = {"prs": [{"mergedAt": p.get("merged_at"), "createdAt": p.get("created_at"), "commits": []} for p in prs] + [{"commits": commits}],     # branch heads in their own entry: they count even when no PR is listed
             "closed": [{"closedAt": i.get("closed_at")} for i in closed if not i.get("pull_request")],
             "open": [{"comments": [{"createdAt": c["created_at"], "body": c.get("body")} for c in cmts]}]}
    return ready, cache

def console_send(text):
    body = json.dumps({"repo": os.environ["REPO"], "project": "oren", "text_he": text}).encode("utf-8")
    r = urllib.request.Request(os.environ["CONSOLE_URL"].rstrip("/") + "/api/console/notice", data=body, method="POST",
                               headers={"x-console-key": os.environ["CONSOLE_PUSH_KEY"], "content-type": "application/json", "user-agent": "cloud-idle"})
    urllib.request.urlopen(r, timeout=30).read()

def main():
    if not (os.environ.get("CONSOLE_URL", "").strip() and os.environ.get("CONSOLE_PUSH_KEY", "").strip()):
        print("no secrets"); return                                   # not set up yet: exit 0, no failed-run email every 15 min
    path = sys.argv[1] if len(sys.argv) > 1 else "idle_state.json"
    try: st = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError): st = {}
    now = int(time.time())
    ready, cache = gather(os.environ["REPO"])
    beat = os.environ.get("PC_BEAT_TS", "").strip()
    age = now - int(beat) if beat.isdigit() else None
    msg, st = tick(now, cache, ready, age, st, console_send)
    json.dump(st, open(path, "w", encoding="utf-8"))
    print("sent" if msg else "quiet")

if __name__ == "__main__": main()
