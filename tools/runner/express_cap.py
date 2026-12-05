"""#2475: express lane limit. Two classes, written in docs/agents/flow-runner.md ('Express and show stopper'):
SHOW STOPPER (label `showstopper`) = the factory or live game is broken or unsafe; not capped, needs a reason line and an alarm.
EXPRESS (label `express`) = owner urgent order with a reason line; capped at CAP_N running and CAP_PCT percent of the running items.
Over the cap the NEWEST express runs are downgraded to normal (label off, comment why); the owner is not asked.
Alarm (Slack + Dot, never Telegram) when the express share stays over CAP_PCT for ALARM_H hours. Daily line: express, show stoppers, share.
Pure functions (plan, refuse, share, alarm_text, daily_line) + tick(); the share is also written to .runs/express_cap.json for the governor log (#2461 reads it, no second field).
CLI: `python3 express_cap.py label <issue> express|showstopper` (the labeler: refuses without a `Reason: <one line>` in the body or a comment)."""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
EXPRESS, SHOW = "express", "showstopper"
CAP_N, CAP_PCT, ALARM_H = 3, 30, 2
STATE = "express_cap.json"
REASON = re.compile(r"^\s*Reason:\s*(\S.*)$", re.M | re.I)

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

def share(running):
    """Pure: running = [{number, labels, labeled_at}] -> (express n, show stopper n, total, percent of express)."""
    ex = sum(1 for i in running if EXPRESS in i["labels"] and SHOW not in i["labels"])
    ss = sum(1 for i in running if SHOW in i["labels"])
    tot = len(running)
    return ex, ss, tot, (100.0 * ex / tot if tot else 0.0)

def plan(running, cap_n=CAP_N, cap_pct=CAP_PCT):
    """Pure: -> [issue numbers to downgrade], the NEWEST express first dropped until the express count is within both caps.
    Cap = min(cap_n, floor(cap_pct % of total running)); show stoppers count in the total but are never downgraded."""
    exp = sorted((i for i in running if EXPRESS in i["labels"] and SHOW not in i["labels"]), key=lambda i: (i.get("labeled_at", 0), i["number"]))
    allowed = min(cap_n, int(len(running) * cap_pct / 100.0))
    allowed = max(allowed, 1) if len(running) <= 3 and exp else allowed     # a tiny queue never downgrades its only express item
    return [i["number"] for i in exp[allowed:]]

def downgrade_comment(n, cap_n=CAP_N, cap_pct=CAP_PCT):
    return (f"Express limit: #{n} is downgraded to a normal issue (the `express` label is removed). At most {cap_n} express runs at once and "
            f"{cap_pct} percent of the running items; the newest express goes first. The owner is not asked. Set `showstopper` only if the factory or live game is broken or unsafe.")

def alarm_text(running, since_h):
    ex, ss, tot, pct = share(running)
    names = ", ".join(f"#{i['number']}" for i in running if EXPRESS in i["labels"])
    return f"EXPRESS ALARM: express share {pct:.0f}% ({ex} of {tot} running) over {CAP_PCT}% for {since_h:.0f} h. Express: {names}. Show stoppers: {ss}."

def daily_line(running):
    ex, ss, tot, pct = share(running)
    return f"express {ex}, show stoppers {ss}, share {pct:.0f}% ({ex}/{tot} running)"

def tick(running, now=None, downgrade=None, alarm=None, state=None, daily=None):
    """Downgrade over-cap express runs (downgrade(n, comment)), alarm once per episode when the share stays over the cap ALARM_H hours
    (alarm(text)), once a day send daily(line). State in .runs/express_cap.json {over_since, alarmed, day, pct}."""
    now = now or time.time(); path = Path(state or RUNS / STATE)
    try: st = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    drop = plan(running)
    for n in drop:
        if downgrade: downgrade(n, downgrade_comment(n))
    gone = set(drop)
    after = [dict(i, labels=[l for l in i["labels"] if l != EXPRESS]) if i["number"] in gone else i for i in running]
    ex, ss, tot, pct = share(running)                 # the share BEFORE the downgrade: it is what the owner sees as 'express is normal'
    if pct > CAP_PCT:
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
    """Real read: open in-progress issues -> [{number, labels, labeled_at}]."""
    import runner as R
    rc, out = R.gh("issue", "list", "--state", "open", "--label", "in-progress", "--limit", "100", "--json", "number,labels,updatedAt")
    if rc != 0: return []
    return [{"number": i["number"], "labels": [l["name"] for l in i["labels"]], "labeled_at": i.get("updatedAt", "")} for i in json.loads(out)]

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
