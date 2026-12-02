"""#866 Idle alarm that works with the PC off: the cloud twin of #891 (progress_alarm.py). Run by the cloud-idle workflow every 15 min.
Ready-for-agent issues exist and no progress for IDLE_MIN (30) min -> ONE console push (secrets CONSOLE_URL / CONSOLE_PUSH_KEY, same card as owner_push.py #879).
Progress = progress_alarm.last_progress (PR merged/opened, commit on lane/* or claude/*, issue closed, RESULT/VERDICT comment); `in-progress` alone is not progress.
decide() is pure and shares the rules of #891 (one progress definition); while the PC watchdog beat is fresh (< 10 min) this job stays silent.
At most one message per 3 h while it lasts, one 'back to work' when progress returns. The text has no issue titles, no secrets.
State is a small JSON file the workflow keeps in the actions cache."""
import json, os, sys, time, urllib.request
import progress_alarm as P

IDLE_MIN, AGAIN_H, BEAT_FRESH_S = 30, 3, 600

def decide(now, last, ready, beat_age_s, st, idle_min=IDLE_MIN):
    """Pure. -> ('send'|'remind'|'recovered'|'no', new state). beat_age_s None = no PC beat known."""
    st = dict(st or {}); st.setdefault("since", now)
    if beat_age_s is not None and beat_age_s < BEAT_FRESH_S: return "no", st      # the PC watchdog is alive: its own alarm (#891) speaks
    if st.get("alarm_at"):
        if last > st.get("alarm_last", 0):
            for k in ("alarm_at", "sent_at", "alarm_last"): st.pop(k, None)
            return "recovered", st
        if ready > 0 and now - st["sent_at"] >= AGAIN_H * 3600:
            st["sent_at"] = now; return "remind", st
        return "no", st
    if ready <= 0 or now - max(last, st["since"]) < idle_min * 60: return "no", st
    st["alarm_at"] = st["sent_at"] = now; st["alarm_last"] = max(last, st["since"])
    return "send", st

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
    send(msg)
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
    brs = [b for b in _gh(f"repos/{repo}/branches?per_page=100") if b["name"].startswith(("lane/", "claude/"))]
    commits = []
    for b in brs[:20]:
        try: commits += [{"committedDate": c["commit"]["committer"]["date"]} for c in _gh(f"repos/{repo}/commits?sha={b['name']}&per_page=1")]
        except Exception: pass
    cache = {"prs": [{"mergedAt": p.get("merged_at"), "createdAt": p.get("created_at"), "commits": commits} for p in prs],
             "closed": [{"closedAt": i.get("closed_at")} for i in closed if not i.get("pull_request")],
             "open": [{"comments": [{"createdAt": c["created_at"], "body": c.get("body")} for c in cmts]}]}
    return ready, cache

def console_send(text):
    body = json.dumps({"repo": os.environ["REPO"], "project": "oren", "text_he": text}).encode("utf-8")
    r = urllib.request.Request(os.environ["CONSOLE_URL"].rstrip("/") + "/api/console/notice", data=body, method="POST",
                               headers={"x-console-key": os.environ["CONSOLE_PUSH_KEY"], "content-type": "application/json", "user-agent": "cloud-idle"})
    urllib.request.urlopen(r, timeout=30).read()

def main():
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
