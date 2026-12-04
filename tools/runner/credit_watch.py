"""#1773 credit review lane watch (#1870: ledger rows with a `job` field are credit-lane jobs: spend, never live reviews): deterministic (no model call), read-only on .runs/credit_review_ledger.jsonl (credit_review.py).
Two alarms to the owner (owner_push), each ONCE:
  unread2   the last two LIVE review lines (not `compare` runs) are not status ok (unread, error ...): ONE alarm with the undo
            (config.toml.bak-1669-20261202-222321, or credit_review.enabled = false). One alarm per streak: an ok line resets it.
  silent24  the lane is ON, PRs were reviewed in the last 24 h, but no live review line appeared in 24 h: ONE note per silent stretch.
Lane off (config) = nothing. State: .runs/credit_watch.json {streak, silent_since, silent_told}. Every alarm text also carries the day's cost vs the per-run cap."""
import json, os, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
DAY = 24 * 3600
UNDO = ("Undo: restore config.toml.bak-1669-20261202-222321 in tools/runner, or set enabled = false in [credit_review] of config.toml. "
        "(לבטל: להחזיר את config.toml.bak-1669-20261202-222321 או לשים enabled = false ב-[credit_review].)")

def live_rows(runs):
    rows = []
    try: lines = (Path(runs) / "credit_review_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return rows
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and not r.get("compare") and not r.get("job") and isinstance(r.get("ts"), (int, float)): rows.append(r)
    return sorted(rows, key=lambda r: r["ts"])

def cost_line(runs, now, cfg):
    """The cost of the live reviews of the last 24 h next to the per-run cap (config max_budget_usd)."""
    tot = sum(float(r.get("cost_usd") or 0) for r in live_rows(runs) if r["ts"] >= now - DAY)
    cap = float(((cfg or {}).get("credit_review") or {}).get("max_budget_usd", 3.0))
    return f"Cost of live reviews in the last 24 h: ${tot:.2f} (cap per review ${cap:.2f})."

def _state(runs):
    try: d = json.loads((Path(runs) / "credit_watch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _save(runs, st):
    try:
        p = Path(runs) / "credit_watch.json"; p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st), encoding="utf-8"); os.replace(tmp, p)
    except OSError: pass

def tick(now, send, cfg, runs=None, reviewed=None, log=print):
    """-> the list of alarms sent this tick ('unread2', 'silent24'). reviewed(since_epoch) -> number of PRs reviewed since then."""
    runs = runs or RUNS
    c = (cfg or {}).get("credit_review") or {}
    if not (c.get("enabled") and c.get("autoreload_off_confirmed")): return []
    st = _state(runs); out = []; rows = live_rows(runs)
    # 1. two unread (not ok) live lines in a row; the streak is named by the ts of its first line, so one alarm per streak
    streak = []
    for r in reversed(rows):
        if r.get("status") == "ok": break
        streak.append(r)
    if len(streak) >= 2:
        key = streak[-1]["ts"]
        if st.get("streak") != key:
            st["streak"] = key
            send(f"API credit review lane: the last {len(streak)} live reviews were not read (status {streak[0].get('status')}), so they give no verdict. "
                 f"{UNDO} {cost_line(runs, now, cfg)}")
            out.append("unread2"); log("[credit_watch] two unread live reviews in a row: alarm sent")
    elif st.get("streak") is not None and rows and rows[-1].get("status") == "ok": st.pop("streak", None)
    # 2. lane on, PRs reviewed, no live line for 24 h (the clock of a lane with no line yet starts at the first look)
    last = rows[-1]["ts"] if rows else st.setdefault("since", now)
    if rows: st.pop("since", None)
    if now - last < DAY: st.pop("silent_told", None)
    elif not st.get("silent_told") and reviewed and reviewed(now - DAY) > 0:
        st["silent_told"] = now
        send(f"API credit review lane is ON but has no live review for 24 hours while PRs were reviewed (they ran the normal way on the plan). "
             f"Check the key and credit. {UNDO} {cost_line(runs, now, cfg)}")
        out.append("silent24"); log("[credit_watch] lane on, no live review for 24 h: note sent")
    _save(runs, st)
    return out

def _snapshot_epoch(v):
    """snapshot_time of the owner's budget file -> epoch. An ISO time with an offset/Z is that instant; no offset = Israel local time (as the board reads it)."""
    from datetime import datetime
    import calendar, israel_time
    try:
        t = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        if t.tzinfo: return t.timestamp()
        u = calendar.timegm(t.timetuple()); return u - israel_time.offset_hours(u) * 3600
    except Exception: return None

def snapshot_tick(now, send, runs=None, path=None, log=print):
    """#1951 There is no live balance read (the Messages API has no balance endpoint; the Console number is not exposed), so the balance is the owner's hand snapshot
    (~/.oren/credit_budget.json) minus the ledger spend. A snapshot older than 24 h -> ONE owner alarm per snapshot (a new snapshot re-arms it). -> age in hours when alarmed, else None."""
    runs = runs or RUNS
    path = Path(path or os.environ.get("OREN_CREDIT_BUDGET_FILE") or Path.home() / ".oren" / "credit_budget.json")
    try: f = json.loads(path.read_text(encoding="utf-8")); st_t = _snapshot_epoch(f.get("snapshot_time"))
    except Exception: return None
    if st_t is None or now - st_t < DAY: return None
    st = _state(runs)
    if st.get("snapshot_told") == st_t: return None
    st["snapshot_told"] = st_t; _save(runs, st); age = int((now - st_t) // 3600)
    send(f"Credit balance snapshot is {age} hours old (more than 24): the balance on the board is an estimate from it. "
         f"Run: python3 tools/owner_scripts/1951_credit_snapshot.py <USD left on the Console billing page> (try --check first; "
         f"the money left, not 'most recent credit'). "
         f"(תמונת מצב של יתרת הקרדיט ישנה מ-24 שעות: להריץ את tools/owner_scripts/1951_credit_snapshot.py עם הסכום שנשאר.)")
    log(f"[credit_watch] balance snapshot {age} h old: alarm sent")
    return age
