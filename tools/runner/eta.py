"""#951 ETA from measured speed, never a guess. `python3 tools/runner/eta.py <issue...>` prints the ETA and its basis.
ETA = now + (ready issues ahead / merges per hour, last 6 h) + (open chain incl. itself x median cycle of the last 20 merged of its kind).
Owner OKs / preview days are named separately (not counted: nobody can measure them). Every ETA given is logged to .runs/eta.jsonl;
`eta.py --check` (and the nightly retro) report hit / miss / pending against the merged events."""
import json, os, re, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stats
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import startable      # #4687: the labels that keep an issue from starting
import no_lane as NL
import prio_ladder
import projects as _P   # #956: the repo name lives only in projects.toml
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

RUNS = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
LOG = RUNS / "eta.jsonl"
WINDOW_H, LAST_N = 6, 20
H = 3600
_BLOCK = re.compile(r"^\s*Blocked by:\s*(.+)$", re.I | re.M)

def _labels(i): return [x["name"] if isinstance(x, dict) else x for x in i.get("labels", [])]
def _rank(i):
    l = _labels(i)
    if "owner-order" in l: return -2      # #1860: first in the runner queue
    if "express" in l: return -1
    for p in range(4):
        if f"P{p}" in l: return p
    return 2
def queue_rank(i):
    """The place in the runner queue (#5720): the ladder rung first, then P0..P3."""
    return prio_ladder.rung_of(_labels(i)), max(_rank(i), 0)
def kind(i): return "core" if "core" in _labels(i) else "pack"
def _open(i): return bool(i) and str(i.get("state", "open")).lower() == "open"

def merged_events(events):
    """distinct merged issues -> time of the latest merged event."""
    m = {}
    for e in events:
        if e.get("event") == "merged": m[e["issue"]] = max(m.get(e["issue"], 0), e["ts"])
    return m

def merges_per_hour(events, now):
    n = sum(1 for t in merged_events(events).values() if now - WINDOW_H * H < t <= now)
    return n / WINDOW_H

def _cycle_rows(events, issues, now=None):
    """{kind: [(merged_at, start -> merge seconds)]} of the merged issues. #4587: the start lanes are indexed in ONE walk of the events
    (it was one walk per merged issue: 12-43 s per topics_tick on the PC, holding the GIL the other watchdog steps need)."""
    lanes = {}
    for e in events:
        if e["event"] == "start": lanes.setdefault((e["issue"], e["ts"]), e.get("lane"))     # the first start event at that time, as before
    rows = {}
    for p in stats.compute(events, now)["issues"]:
        if "merge" not in p: continue
        lane = lanes.get((p["issue"], p["start"]))
        kk = lane if lane in ("core", "pack") else (kind(issues[p["issue"]]) if p["issue"] in issues else "pack")
        rows.setdefault(kk, []).append((p["merged_at"], p["merge"]))
    return rows

def _median_cycle(rows):
    xs = sorted(m for _, m in sorted(rows)[-LAST_N:])
    if not xs: return None
    return (xs[len(xs) // 2] + xs[(len(xs) - 1) // 2]) / 2

def cycle_time(events, issues, k, now=None):
    """median start -> merge seconds of the last LAST_N merged issues of kind k (core / pack); None without data."""
    return _median_cycle(_cycle_rows(events, issues, now).get(k, []))

def blockers(i):
    return [int(n) for m in _BLOCK.findall(i.get("body") or "") for n in re.findall(r"#(\d+)", m)]

def chain(n, issues):
    """open issues in the 'Blocked by' chain of n (not n itself), in discovery order."""
    out, todo = [], blockers(issues.get(n, {}))
    while todo:
        b = todo.pop(0)
        if b in out or b == n or not _open(issues.get(b)): continue
        out.append(b); todo += blockers(issues[b])
    return out

def speed(issues, events, now=None):
    """#949: the measured speed once (merges per hour + cycle per kind), so a table of many ETAs does not recompute it per issue."""
    now = time.time() if now is None else now
    rows = _cycle_rows(events, issues, now)      # #4587: one pass for both kinds
    return {"per_hour": merges_per_hour(events, now), "cycle": {k: _median_cycle(rows.get(k, [])) for k in ("core", "pack")}}

def allowed_lanes(runs=None):
    """#4357: the lanes the governor allows now = `allowed` of the last tick line in .runs/governor.log; None when nothing is logged."""
    try:
        rows = [x for x in (json.loads(l) for l in (Path(runs or RUNS) / "governor.log").read_text(encoding="utf-8").splitlines() if l.strip().startswith("{")) if x.get("kind") == "tick" and "allowed" in x]
    except (OSError, ValueError): return None
    return int(rows[-1]["allowed"]) if rows else None

def eta(n, issues, events, now=None, pre=None, lanes=None):
    """lanes (#4357): the lanes the governor really allows. One lane merges at most once per cycle, so the merge rate is capped at lanes / cycle hours
    (the measured rate of a busier hour must not promise more than the budget gives). None = no cap (as before)."""
    now = time.time() if now is None else now
    i = issues.get(n)
    if not i: return {"issue": n, "ts": None, "why": "unknown issue", "waits": []}
    if not _open(i): return {"issue": n, "ts": None, "why": "closed", "waits": []}
    k, ch = kind(i), chain(n, issues)
    per_hour, cyc = (pre["per_hour"], pre["cycle"][k]) if pre else (merges_per_hour(events, now), cycle_time(events, issues, k, now))
    if lanes is not None and per_hour is not None:
        per_hour = min(per_hour, lanes * H / cyc) if cyc else per_hour
    ahead = [j["number"] for j in issues.values() if j["number"] != n and j["number"] not in ch and _open(j)
             and {"ready-for-agent", "in-progress"} & set(_labels(j)) and kind(j) == k and queue_rank(j) <= queue_rank(i) and not [b for b in blockers(j) if _open(issues.get(b))]]
    l = _labels(i)
    running = "owner-worker" in l and "in-progress" in l and not (NL.HELD | {"ready-for-human"}) & set(l)      # #4089: its own owner worker already runs: it does not wait in the lane queue
    if running: ahead = []
    waits = (["owner OK (merge)"] if "owner-merge" in l or "ready-for-human" in l else []) + (["preview day"] if "preview" in l else [])
    nw = None if waits else startable.label_reason(l)      # #4687: an owner wait is named below; any other issue the runner would not pick gets no time
    r = {"issue": n, "lanes": lanes, "kind": k, "ahead": len(ahead), "chain": len(ch), "per_hour": per_hour, "cycle": cyc, "waits": waits, "ts": None, **({"running": True} if running else {})}
    if nw: r["why"] = f"not startable: {nw}"      # #4687
    elif lanes == 0: r["why"] = "the governor allows 0 lanes"
    elif not per_hour and ahead: r["why"] = "no merges in the last 6 h"
    elif cyc is None: r["why"] = "no merged issue of this kind yet"
    else: r["ts"] = now + int((len(ahead) / per_hour if per_hour else 0) * H) + int((len(ch) + 1) * cyc)
    return r

def _hm(s): return f"{s / H:.1f} h"

def format_eta(r, now=None):
    now = time.time() if now is None else now
    n = f"#{r['issue']}"
    if r.get("why") == "closed": return f"{n}: already closed"
    if r.get("why") == "unknown issue": return f"{n}: unknown issue"
    ln = f"{r['lanes']} lane(s) allowed, " if r.get("lanes") is not None else ""
    ln = ln.replace("(s)", "" if r.get("lanes") == 1 else "s")
    basis = ln + ("owner worker already running, queue skipped, " if r.get("running") else f"{r['ahead']} ahead, ") + f"{r['per_hour']:.1f} merges/h, {r['chain']} blocker(s) open + itself x cycle " + (_hm(r["cycle"]) if r["cycle"] else "-")
    w = ("; separately (not counted): " + ", ".join(r["waits"])) if r["waits"] else ""
    if str(r.get("why", "")).startswith("not startable"): return f"{n}: {r['why']} -> no time given (the runner would not pick it){w}"      # #4687
    if r["ts"] is None: return f"{n}: no data ({r.get('why')}) -> no time given [{basis}]{w}"
    d = "today" if time.strftime("%Y%m%d", time.localtime(r["ts"])) == time.strftime("%Y%m%d", time.localtime(now)) else time.strftime("%a %d %b", time.localtime(r["ts"]))
    return f"{n}: {d} ~{time.strftime('%H:%M', time.localtime(r['ts']))} ({basis}){w}"

def log_eta(r, now=None, path=LOG):
    if r.get("ts") is None: return
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": now or time.time(), "issue": r["issue"], "eta": r["ts"], "ahead": r["ahead"], "chain": r["chain"]}) + "\n")
    except OSError: pass

def read_log(path=LOG):
    out = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try: out.append(json.loads(line))
            except ValueError: pass
    except OSError: pass
    return out

def hit_miss(log, events, now=None):
    """-> (hit, miss, pending): merged by the ETA = hit; merged later = miss; not merged since = pending (a pending ETA already in the past counts as miss)."""
    m, now, h, x, p = merged_events(events), time.time() if now is None else now, 0, 0, 0
    for e in log:
        t = m.get(e["issue"])
        if t is not None and t >= e["at"]:
            if t <= e["eta"]: h += 1
            else: x += 1
        elif e["eta"] < now: x += 1
        else: p += 1
    return h, x, p

def summary_line(events=None, path=LOG):
    h, x, p = hit_miss(read_log(path), stats.read_events() if events is None else events)
    return f"ETA: {h} hit, {x} miss, {p} pending" if h + x + p else "ETA: none given"

def load_issues():
    """issue number -> {number, state, labels, body}; REST (GraphQL is off in cloud sessions), PRs left out.
    #1111: gh is read as UTF-8 (utf8run). A gh call that fails or cannot be read raises RuntimeError with the reason (never partial data)."""
    try:
        p = utf8run.run(["gh", "api", "-X", "GET", f"repos/{_P.repo_for('infra')}/issues", "-f", "state=all", "-f", "per_page=100", "--paginate", "--jq",
                         '.[] | select(has("pull_request")|not) | {number, state, labels, body}'], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e: raise RuntimeError(f"gh did not run: {e!r}")
    if p.returncode: raise RuntimeError(f"gh failed (exit {p.returncode}): {(p.stderr or p.stdout or '').strip()[:200]}")
    try: return {i["number"]: i for i in map(json.loads, p.stdout.splitlines()) if i}
    except (ValueError, KeyError, TypeError) as e: raise RuntimeError(f"cannot read the gh answer: {e!r}")

def main(argv):
    try: sys.stdout.reconfigure(errors="replace")   # #1111: never crash on the console code page
    except (AttributeError, ValueError): pass
    if "--check" in argv: print(summary_line()); return 0
    nums = [int(a.lstrip("#")) for a in argv if a.lstrip("#").isdigit()]
    if not nums: print(__doc__.splitlines()[0]); return 2
    try: issues = load_issues()
    except RuntimeError as e: print(f"cannot read the issues (gh): {e}", file=sys.stderr); return 1
    if not issues: print("cannot read the issues (gh): no issues returned", file=sys.stderr); return 1
    events, now = stats.read_events(), time.time()
    for n in nums:
        r = eta(n, issues, events, now, lanes=allowed_lanes()); print(format_eta(r, now)); log_eta(r, now)
    return 0

if __name__ == "__main__":
    __import__("israel_time").use_il_clock()      # #5688
    sys.exit(main(sys.argv[1:]))
