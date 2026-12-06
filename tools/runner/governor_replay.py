#!/usr/bin/env python3
"""#2470 governor replay: run the governor offline over past usage samples with the current rule and with a candidate rule, side by side.

  python3 tools/runner/governor_replay.py --days 7 [--rule candidate.json] [--set ceiling=12 ...] [--from YYYY-MM-DD --to YYYY-MM-DD]

Reads only: .runs/usage_hist.jsonl (one sample per runner pass: week %, 5h %, buckets, busy lanes). It calls the pure runner.governor() for every sample,
with the live GOV numbers (current rule) and with the candidate numbers laid over them (a JSON file of GOV keys such as {"ceiling": 12, "reserve": 8}, or --set key=value).
No API call, no write to the live settings or logs. The full per-day table goes to the private data folder (playlog.HOME/governor_replay/); stdout prints it
too plus ONE neutral conclusion line, the only text that may go to GitHub (rule #786: no per-day numbers there).
Limits (said in the table header): the samples carry no ready-issue count, no efficiency windows and no owner override, so both columns replay the core plan
(ready unknown, wins empty); the logged column is what the live runner really allowed. Running lanes are the real ones: a candidate does not change them.
Per day: allowed lanes (time-weighted mean), running lanes, week % burned, idle lane-hours (hours x allowed lanes not running)."""
import datetime, json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
GAP_S = 3600           # a gap between two samples longer than this is not counted
HIST_S = 16 * 3600     # samples the governor sees before each decision (its fit uses 6 h, the stale check ~2 h)

def usage_of(h):
    """a usage_hist sample -> the usage.json shape the governor reads (ISO `at`, buckets); None when the sample has no buckets."""
    if not isinstance(h.get("buckets"), list): return None
    return {"at": datetime.datetime.fromtimestamp(h["at"], datetime.timezone.utc).isoformat(), "buckets": h["buckets"]}

def read_hist(runs):
    out = []
    try:
        for l in (Path(runs) / "usage_hist.jsonl").read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and isinstance(d.get("at"), (int, float)): out.append(d)
    except OSError: pass
    return sorted(out, key=lambda h: h["at"])

def replay(hist, rule=None):
    """Pure: samples (oldest first) + a rule {GOV key: value} (None = the live numbers) -> [{at, allowed}] through the pure runner.governor(), the lane count carried as `prev`."""
    import runner
    out, prev, buf = [], None, []
    for h in hist:
        buf = [x for x in buf if h["at"] - x["at"] <= HIST_S] + [h]
        u = usage_of(h)
        if u is None: continue
        try: gv = runner.governor(u, buf, h["at"], g=dict(rule or {}), prev=prev, wins=[], busy=int(h.get("busy") or 0), ready=None)
        except Exception: continue
        n = 0 if gv.get("stop") else int(gv.get("lanes") or 0)
        prev = int(gv.get("lanes") or 0)
        out.append({"at": h["at"], "allowed": n})
    return out

def per_day(hist, old, new):
    """Pure: -> {day: {running, logged, old, new, burn, idle_old, idle_new, hours}} (time-weighted over the samples; gaps over an hour are skipped)."""
    A = {r["at"]: r["allowed"] for r in old}; B = {r["at"]: r["allowed"] for r in new}
    days = {}
    for a, b in zip(hist, hist[1:]):
        dt = b["at"] - a["at"]
        if dt <= 0 or dt > GAP_S or a["at"] not in A or a["at"] not in B: continue
        d = days.setdefault(time.strftime("%Y-%m-%d", time.localtime(a["at"])),
                            {"hours": 0.0, "running": 0.0, "logged": 0.0, "old": 0.0, "new": 0.0, "idle_old": 0.0, "idle_new": 0.0, "weeks": []})
        hr, run = dt / 3600, int(a.get("busy") or 0)
        d["hours"] += hr; d["running"] += run * hr; d["logged"] += float(a.get("lanes") or 0) * hr
        d["old"] += A[a["at"]] * hr; d["new"] += B[a["at"]] * hr
        d["idle_old"] += max(0, A[a["at"]] - run) * hr; d["idle_new"] += max(0, B[a["at"]] - run) * hr
        if isinstance(a.get("week"), (int, float)): d["weeks"].append(a["week"])
    out = {}
    for day, d in days.items():
        w = d.pop("weeks"); h = d["hours"] or 1.0
        burn = None
        if len(w) >= 2: burn = w[-1] - w[0] if w[-1] >= w[0] else w[-1]      # a weekly reset inside the day: the last value
        out[day] = {"hours": round(d["hours"], 1), "running": d["running"] / h, "logged": d["logged"] / h, "old": d["old"] / h, "new": d["new"] / h,
                    "burn": burn, "idle_old": d["idle_old"], "idle_new": d["idle_new"]}
    return out

def table(days, rule_name):
    f = lambda v: "?" if v is None else f"{v:.1f}"
    lines = [f"Governor replay: current rule vs {rule_name} (core plan, ready work unknown; running = the real lanes; offline, nothing changed)",
             "day         hours  running  logged  allowed-now  allowed-new  week%burned  idle-lane-h-now  idle-lane-h-new"]
    for day in sorted(days):
        d = days[day]
        lines.append(f"{day}  {d['hours']:5.1f}  {d['running']:7.1f}  {d['logged']:6.1f}  {d['old']:11.1f}  {d['new']:11.1f}  {f(d['burn']):>11}  {d['idle_old']:15.1f}  {d['idle_new']:15.1f}")
    return "\n".join(lines)

def conclusion(days, rule_name):
    """ONE neutral line for GitHub: counts of days, no per-day numbers."""
    if not days: return f"Governor replay ({rule_name}): no usable samples in the range."
    more = sum(1 for d in days.values() if d["new"] > d["old"] + 0.05); less = sum(1 for d in days.values() if d["new"] < d["old"] - 0.05)
    io, inn = sum(d["idle_old"] for d in days.values()), sum(d["idle_new"] for d in days.values())
    idle = "idle lane-hours unchanged" if abs(inn - io) < 0.05 else ("idle lane-hours lower" if inn < io else "idle lane-hours higher")
    return f"Governor replay ({rule_name}) over {len(days)} days: allows more lanes on {more} days, fewer on {less}; {idle}. Details in the private data folder."

def parse(argv):
    o = {"days": 7, "rule": {}, "name": "candidate", "from": None, "to": None}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--days", "--from", "--to", "--rule", "--set", "--runs", "--home") and i + 1 < len(argv):
            v = argv[i + 1]; i += 2
            if a == "--days": o["days"] = int(v)
            elif a in ("--from", "--to"): o[a[2:]] = v
            elif a == "--rule":
                o["rule"].update(json.loads(Path(v).read_text(encoding="utf-8"))); o["name"] = Path(v).stem
            elif a == "--set":
                k, _, x = v.partition("="); o["rule"][k] = float(x) if "." in x else int(x)
            elif a == "--runs": o["runs"] = v
            else: o["home"] = v
        else: raise ValueError(f"unknown or incomplete flag {a}")
    if o["rule"] and o["name"] == "candidate" and len(o["rule"]) <= 3: o["name"] = "candidate " + ",".join(f"{k}={v}" for k, v in o["rule"].items())
    return o

def day_ts(s, end=False):
    t = time.mktime(time.strptime(s, "%Y-%m-%d"))
    return t + 86400 if end else t

def run(argv, now=None, runs=None, home=None):
    """-> (exit code, stdout text). Writes only the report file under `home`."""
    try: o = parse(argv)
    except (ValueError, OSError) as e: return 2, f"usage: governor_replay.py [--days N | --from D --to D] [--rule file.json] [--set key=value] ({e})"
    now = now or time.time()
    lo = day_ts(o["from"]) if o["from"] else now - o["days"] * 86400
    hi = day_ts(o["to"], True) if o["to"] else now
    hist = [h for h in read_hist(o.get("runs") or runs or RUNS) if lo - HIST_S <= h["at"] <= hi]      # the lead-in only warms the fit
    old, new = replay(hist), replay(hist, o["rule"])
    keep = lambda rs: [r for r in rs if r["at"] >= lo]
    days = per_day([h for h in hist if h["at"] >= lo], keep(old), keep(new))
    body = table(days, o["name"]); concl = conclusion(days, o["name"])
    try:
        import playlog
        HOME = Path(o.get("home") or home or playlog.HOME)      # the private data folder
        (HOME / "governor_replay").mkdir(parents=True, exist_ok=True)
        f = HOME / "governor_replay" / (time.strftime("%Y-%m-%d", time.localtime(now)) + ".txt")
        (HOME / "governor_replay" / f.name).write_text(body + "\n\n" + concl + "\n", encoding="utf-8")
        where = f"report: {f}"
    except Exception as e: where = f"report not saved ({e!r})"
    return 0, body + "\n\n" + concl + "\n" + where

if __name__ == "__main__":
    rc, out = run(sys.argv[1:]); print(out); sys.exit(rc)
