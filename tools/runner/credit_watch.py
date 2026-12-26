"""#1773 credit review lane watch (#1870: ledger rows with a `job` field are credit-lane jobs: spend, never live reviews): deterministic (no model call), read-only on .runs/credit_review_ledger.jsonl (credit_review.py).
Two alarms to the owner (owner_push), each ONCE:
  unread2   the last two LIVE review lines (not `compare` runs) are not status ok (unread, error ...): ONE alarm with the undo
            (config.toml.bak-1669-20261202-222321, or credit_review.enabled = false). One alarm per streak: an ok line resets it.
  silent24  the lane is ON, PRs were reviewed in the last 24 h, but no live review line appeared in 24 h: ONE note per silent stretch.
  err5      #1952: the last five credit runs (live reviews AND jobs, not `compare`) all ended status error: ONE alarm per streak, with the last error text.
  nospend6  #1952: lane ON, work is due (a PR was reviewed in the last 6 h, or the credit pace is behind so jobs are due) and no credit run with a cost
            was recorded for 6 h: ONE note per stretch (the cause may be a failure that leaves no row).
  missing   #5699: credit is left this cycle and the lane is OFF on this machine (switch or key file), or ON but idle (no spend for 48 h): ONE alarm per cycle.
Lane off (config) = only `missing`. No [credit_review] table = nothing. State: .runs/credit_watch.json {streak, silent_since, silent_told, missing_told, idle_since}. Every alarm text also carries the day's cost vs the per-run cap."""
import atomic_io as AW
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

SIX = 6 * 3600

def credit_rows(runs):
    """#1952: every credit run of the lane: live reviews and jobs (not `compare`)."""
    rows = []
    try: lines = (Path(runs) / "credit_review_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return rows
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and not r.get("compare") and isinstance(r.get("ts"), (int, float)): rows.append(r)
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
        AW.write_text(p, json.dumps(st))
    except OSError: pass

def _tell(send, text):
    """#1952: False only when the push was NOT delivered (owner_push.send returns 0): then the alarm is not recorded and the next tick tries again."""
    try: return send(text) != 0
    except Exception: return False

def stale_credit_stop(now, cfg, runs, today=None):
    """#3968: a 'credit used up' stop from an OLDER credit period is over (the credit renewed): close it, so it mutes no alarm; the lane retries by itself.
    -> True when it was closed. A stop of the current period, or of another cause, is left alone."""
    import credit_review as CR, credit_pace as CP
    from datetime import date
    st = CR.load_state(runs); ua = st.get("used_up_at")
    if not ua: return False
    try:
        day = int(CP.settings(cfg)["credit_day"])
        if day <= 0: return False
        start, _ = CP.cycle(today or date.fromtimestamp(now), day)
    except Exception: return False
    if float(ua) >= CP._ts(start): return False
    cause = st.get("stop_sent") or st.get("stop_cause")
    for k in ("used_up_at", "stop_sent", "stop_parts", "stop_cause"):
        if k != "used_up_at" and cause not in ("credit", None): continue
        st.pop(k, None)
    CR.save_state(st, runs)
    if cause in ("credit", None): CR.close_stop("credit", now, runs)
    return True

def tick(now, send, cfg, runs=None, reviewed=None, log=print, behind=None, phone=None, today=None):
    """-> the list of alarms sent this tick ('missing', 'unread2', 'silent24', 'err5', 'nospend6'). reviewed(since_epoch) -> number of PRs reviewed since then;
    behind() -> True while the credit pace says 'behind' (extra jobs are due)."""
    runs = runs or RUNS
    c = (cfg or {}).get("credit_review") or {}
    if not c: return []
    st = _state(runs); out = []; rows = live_rows(runs)
    if not (c.get("enabled") and c.get("autoreload_off_confirmed")):
        if missing_credit(now, send, cfg, runs, st, today): out.append("missing"); log("[credit_watch] lane off and credit left: alarm sent")
        _save(runs, st); return out
    import credit_review as CR
    try: CR.stop_tick(now, runs, phone or send)                                         # #3447: retry an undelivered stop alert
    except Exception: pass
    try: stale_credit_stop(now, cfg, runs, today)
    except Exception: pass
    stopped = CR.stop_open(runs)                                              # an open stop: the two silence notes below say the same, so they stay quiet
    if missing_credit(now, send, cfg, runs, st, today, stopped): out.append("missing"); log("[credit_watch] credit left and the lane is off or idle: alarm sent")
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
    elif not stopped and not st.get("silent_told") and reviewed and reviewed(now - DAY) > 0:
        st["silent_told"] = now
        send(f"API credit review lane is ON but has no live review for 24 hours while PRs were reviewed (they ran the normal way on the plan). "
             f"Check the key and credit. {UNDO} {cost_line(runs, now, cfg)}")
        out.append("silent24"); log("[credit_watch] lane on, no live review for 24 h: note sent")
    # 3. #1952: five credit runs in a row (reviews and jobs) ended 'error'; one alarm per streak, named by the ts of its first row
    allr = credit_rows(runs); errs = []
    for r in reversed(allr):
        if r.get("status") != "error": break
        errs.append(r)
    if len(errs) >= 5:
        key = errs[-1]["ts"]
        if st.get("err5") != key:
            note = next((r["note"] for r in errs if r.get("note")), "no error text recorded: see .runs/credit_errors.log")
            if _tell(send, f"API credit lane: the last {len(errs)} credit runs (reviews and jobs) all ended in error (none ended ok). Last error: {note} "
                           f"{UNDO} {cost_line(runs, now, cfg)}"):
                st["err5"] = key; out.append("err5"); log("[credit_watch] five credit runs in a row ended error: alarm sent")
    elif allr and allr[-1].get("status") != "error": st.pop("err5", None)
    # 4. #1952: no credit spend for 6 h while work is due; the clock of a lane with no spend row starts at the first look
    spent = [r["ts"] for r in allr if float(r.get("cost_usd") or 0) > 0 or r.get("status") == "ok"]   # an ok run always spent
    lastspend = spent[-1] if spent else st.setdefault("spend_since", now)
    if spent: st.pop("spend_since", None)
    if now - lastspend < SIX: st.pop("nospend_told", None)
    elif "silent24" in out: st["nospend_told"] = now                          # the 24 h note was just sent and says the same: no second note for this stretch
    elif not stopped and not st.get("nospend_told"):
        due = bool(reviewed and reviewed(now - SIX) > 0)
        try: due = due or bool(behind and behind())
        except Exception: pass
        if due and _tell(send, "API credit lane is ON and work is due, but no credit was spent for 6 hours (every run failed or none started). "
                               f"Check .runs/credit_errors.log and the key. {UNDO} {cost_line(runs, now, cfg)}"):
            st["nospend_told"] = now; out.append("nospend6"); log("[credit_watch] lane on, no credit spend for 6 h: note sent")
    _save(runs, st)
    return out

IDLE = 2 * DAY

def missing_credit(now, send, cfg, runs, st, today=None, stopped=False):
    """#5699 -> True when the alarm was sent: credit is left this cycle and the lane does not use it on this machine. ONE per cycle. No amounts."""
    import credit_review as CR, credit_pace as CP
    from datetime import date
    try: info = CP.compute(cfg, runs, now, today or date.fromtimestamp(now))
    except Exception: return False
    if info["status"] in ("unknown", "expired") or info["balance"] <= 0: return False
    why = CR.off_reason(cfg)
    if why: what = f"is OFF on this machine ({why})"
    else:
        spent = [r["ts"] for r in credit_rows(runs) if float(r.get("cost_usd") or 0) > 0 or r.get("status") == "ok"]
        last = spent[-1] if spent else st.setdefault("idle_since", now)
        if stopped or now - max(last, CP._ts(info["start"])) < IDLE: return False
        what = "is ON but idle on this machine (no spend for 48 hours)"
    if st.get("missing_told") == str(info["start"]): return False
    if not _tell(send, f"API credit lane {what} and credit is left this cycle (it ends {info['expires']}): the reviews use the plan week meanwhile. "
                       "The key step: python3 tools/owner_run.py --cmd 5699 (on the PC). (יש קרדיט שלא מנוצל: מסלול הקרדיט כבוי או לא פועל.)"): return False
    st["missing_told"] = str(info["start"]); return True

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
