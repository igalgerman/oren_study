"""#2475: express lane limit. Two classes, written in docs/agents/flow-runner.md ('Express and show stopper'):
SHOW STOPPER (label `showstopper`) = the factory or live game is broken or unsafe; not capped, needs a reason line and an alarm.
EXPRESS (label `express`) = owner urgent order with a reason line; capped at X running (#6440: X = config express_lanes, the number of express lanes; no percent rule).
Over X the NEWEST express runs are downgraded to normal (label off, comment why); the owner is not asked.
Alarm (watchdog alarm, never Slack or Telegram) when more than X express issues keep running for ALARM_H hours. Daily line (log only): express, show stoppers, share.
Pure functions (plan, refuse, share, alarm_text, daily_line) + tick(); the share is also written to .runs/express_cap.json for the governor log (#2461 reads it, no second field).
CLI: `python3 express_cap.py label <issue> express|showstopper` (the labeler: refuses without a `Reason: <one line>` in the body or a comment)."""
import json, os, re, sys, time
from pathlib import Path

import localcfg

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
EXPRESS, SHOW = "express", "showstopper"
ALARM_H = 2
STATE = "express_cap.json"
SYSTEM_LABELS = ("canary",)                # #2475 review: set by the factory itself (health revert, canary lane #450), never downgraded
SYSTEM_TITLES = ("Health: ", "Health regression: ")     # issues filed by health_act / health_regress (express without a human reason line)
REASON = re.compile(r"^\s*Reason:\s*(\S.*)$", re.M | re.I)

def cap_n():
    """#6440: X, the one number of express lanes (config express_lanes)."""
    return int(localcfg.load().get("express_lanes", 0))

def reason_of(*texts):
    """Pure: the first non-empty `Reason: ...` line in the texts, else ''."""
    for t in texts:
        m = REASON.search(t or "")
        if m: return m.group(1).strip()
    return ""

def refuse(label, texts):
    """Pure (the labeler rule): '' when `label` may be set, else why not. Only express / showstopper need a reason line."""
    if label not in (EXPRESS, SHOW): return ""
    if reason_of(*texts): return ""
    return f"label '{label}' refused: no reason line. Add one line `Reason: <why>` to the issue body or a comment first."

def exempt(i):
    """Pure: a system-set express issue is a show-stopper case by definition: it is never downgraded."""
    return bool(set(SYSTEM_LABELS) & set(i["labels"])) or str(i.get("title", "")).startswith(SYSTEM_TITLES)

def share(running):
    """Pure: running = [{number, labels, labeled_at}] -> (express n, show stopper n, total, percent of express)."""
    ex = sum(1 for i in running if EXPRESS in i["labels"] and SHOW not in i["labels"])
    ss = sum(1 for i in running if SHOW in i["labels"])
    tot = len(running)
    return ex, ss, tot, (100.0 * ex / tot if tot else 0.0)

def plan(running, cap=None):    # the parameter is for tests only
    """Pure: -> [issue numbers to downgrade], the NEWEST express first dropped until at most X (cap_n) express run.
    Show stoppers and system-set express are never downgraded."""
    exp = sorted((i for i in running if EXPRESS in i["labels"] and SHOW not in i["labels"] and not exempt(i)), key=lambda i: (i.get("labeled_at", 0), i["number"]))   # labeled_at = when `express` was added
    return [i["number"] for i in exp[cap_n() if cap is None else cap:]]

def downgrade_comment(n, cap=None):
    return (f"Express limit: #{n} is downgraded to a normal issue (the `express` label is removed). At most {cap_n() if cap is None else cap} express runs at once "
            f"(the express lanes); the newest express goes first. The owner is not asked. Set `showstopper` only if the factory or live game is broken or unsafe.")

def alarm_text(running, since_h):
    ex, ss, tot, pct = share(running)
    names = ", ".join(f"#{i['number']}" for i in running if EXPRESS in i["labels"])
    return f"EXPRESS ALARM: {ex} express running, over the {cap_n()} express lanes, for {since_h:.0f} h ({tot} running, share {pct:.0f}%). Express: {names}. Show stoppers: {ss}."

def daily_line(running):
    ex, ss, tot, pct = share(running)
    return f"express {ex}, show stoppers {ss}, share {pct:.0f}% ({ex}/{tot} running)"

def tick(running, now=None, downgrade=None, alarm=None, state=None, daily=None, show_alarm=None):
    """Downgrade over-cap express runs (downgrade(n, comment)), alarm once per episode when more than X express run for ALARM_H hours
    (alarm(text)), once a day send daily(line). State in .runs/express_cap.json {over_since, alarmed, day, pct}."""
    now = now or time.time(); path = Path(state or RUNS / STATE)
    try: st = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    drop = plan(running)
    for n in drop:
        if downgrade: downgrade(n, downgrade_comment(n))
    seen = set(st.get("ss_alarmed", []))                # a show stopper alarms ONCE per issue while it runs
    now_ss = [i["number"] for i in running if SHOW in i["labels"]]
    for n in now_ss:
        if n not in seen and show_alarm: show_alarm(f"SHOW STOPPER running: #{n} (reason line required, see docs/agents/flow-runner.md)")
    st["ss_alarmed"] = sorted(set(now_ss) | (seen & set(now_ss)))
    ex, ss, tot, pct = share(running)                 # the count BEFORE the downgrade; the downgrade runs every tick, so the alarm fires mainly for exempt system express or a downgrade that fails
    if ex > cap_n():
        st.setdefault("over_since", now)
        if now - st["over_since"] >= ALARM_H * 3600 and not st.get("alarmed"):
            st["alarmed"] = True
            if alarm: alarm(alarm_text(running, (now - st["over_since"]) / 3600))
    else: st.pop("over_since", None); st.pop("alarmed", None)
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    if st.get("day") != day:
        st["day"] = day
        if daily: daily(daily_line(running))
    st["pct"] = round(pct, 1); st["express"] = ex; st["showstoppers"] = ss; st["running"] = tot
    try: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return drop

def _running():
    """Real read: open in-progress issues -> [{number, labels, labeled_at}]. An express run that holds no lane (past review PASS, R.off_lane) gave its express
    lane back (runner_picks.express_running), so it is left out; a show stopper stays (its one alarm)."""
    import runner as R
    rc, out = R.gh("issue", "list", "--state", "open", "--label", "in-progress", "--limit", "100", "--json", "number,labels,title")
    if rc != 0: return []
    res = []
    for i in json.loads(out):
        labels = [l["name"] for l in i["labels"]]
        if EXPRESS in labels and SHOW not in labels and R.off_lane(i["number"]): continue
        res.append({"number": i["number"], "labels": labels, "title": i.get("title", ""), "labeled_at": labeled_at(i["number"], EXPRESS, R) if EXPRESS in labels else 0})
    return res

def labeled_at(n, label, R):
    """Epoch of the LAST time `label` was added to issue n (issue events), not updatedAt (any comment moves that). 0 when unreadable."""
    last, page = 0, 0
    while True:      # #5692: oldest first, 100 a page: the newest label may be on any page
        page += 1
        rc, out = R.run(["gh", "api", f"repos/{R.REPO}/issues/{n}/events?per_page=100&page={page}"])
        try: rows = json.loads(out) if rc == 0 else None
        except ValueError: rows = None
        if not isinstance(rows, list): return 0
        last = max(last, events_time(out, label))
        if len(rows) < 100: return last

def events_time(out, label):
    """Pure: the events JSON -> epoch of the last `labeled` event for `label`, else 0."""
    try: ev = json.loads(out)
    except ValueError: return 0
    ts = [e["created_at"] for e in ev if isinstance(e, dict) and e.get("event") == "labeled" and (e.get("label") or {}).get("name") == label]
    if not ts: return 0
    import calendar
    return calendar.timegm(time.strptime(max(ts)[:19], "%Y-%m-%dT%H:%M:%S"))

def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) == 3 and a[0] == "label":
        import runner as R
        n, label = a[1], a[2]
        rc, out = R.gh("issue", "view", n, "--json", "body,comments")
        d = json.loads(out) if rc == 0 else {}
        why = refuse(label, [d.get("body", "")] + [c.get("body", "") for c in d.get("comments", [])])
        if why: print(why); return 2
        print(R.gh("issue", "edit", n, "--add-label", label)[1]); return 0
    print("usage: express_cap.py label <issue> express|showstopper"); return 2

if __name__ == "__main__": sys.exit(main())
