"""#4357: ONE shared state packet for the control roles (orchestrator, inbox, inspector, executor): `.runs/state_packet.json`, stamped with its time,
so each role reads it instead of repeating the same look-ups (lanes, ready count, merge rate). A packet older than max_age is not used: the role looks up itself.
Write: state_packet.write({...}) ; read: state_packet.read(now, max_age_s) -> {"at", "data"} | None ; CLI: `python3 tools/runner/state_packet.py` prints the stamp line."""
import atomic_io as AW
import json, os, sys, time
from pathlib import Path
RUNS = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
PATH = RUNS / "state_packet.json"
MAX_AGE_S = 600

def write(data, now=None, path=None):
    path = Path(path or PATH); path.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(path, json.dumps({"at": time.time() if now is None else now, "data": data}))

def read(now=None, max_age=MAX_AGE_S, path=None):
    try: d = json.loads(Path(path or PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    now = time.time() if now is None else now
    return d if isinstance(d, dict) and "data" in d and 0 <= now - d.get("at", 0) <= max_age else None

def stamp_line(d, now=None):
    now = time.time() if now is None else now
    return "state packet: none fresh (look up yourself)" if not d else f"state packet from {time.strftime('%Y-%m-%d %H:%M', time.localtime(d['at']))} ({int(now - d['at']) // 60} min old): " + json.dumps(d["data"], sort_keys=True)

def collect(runs=None):
    """the numbers every control role asks for: lanes the governor allows, merges per hour, ready issues are filled by the caller that has gh."""
    import eta
    import stats
    out = {"lanes_allowed": eta.allowed_lanes(runs)}
    try: out["merges_per_hour"] = round(eta.merges_per_hour(stats.read_events(), time.time()), 2)
    except Exception: pass
    try:
        import ghcache
        c = ghcache.load() or {}
        out["ready"] = sum(1 for i in c.get("open") or [] if "ready-for-agent" in [x["name"] if isinstance(x, dict) else x for x in i.get("labels", [])])
    except Exception: pass
    return out

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if "--write" in sys.argv: write(collect())
    print(stamp_line(read())); sys.exit(0)
