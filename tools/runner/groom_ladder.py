"""#4345 design 9.4: the automatic ladder and the kill rules. Script only, no model, no person: every rule below is checked by evaluate() from numbers the logs hold.
Ladder (one step per 7 days per piece, down or up; a piece climbs back one step by itself when a 1-day sample passes its rule again):
  skeptic: full -> narrow (owner orders, flagged creators, big tasks) -> off;  events: full (12 a day) -> reduced (4 a day) -> off;
  groom: full (all stages) -> nightly (the nightly and weekly runs only) -> weekly;  two-key: on -> shadow (proposals and reviews, nothing applied).
Rules: over the ceiling (4 M a day: every model part off until the next Israel day, groom.model_parts_off); does not pay (7-day cost over the 7-day counted saving: the
costliest piece one step down); wrong too often (over 10 percent of at least 20 two-key actions reversed: two-key to shadow, back after 3 days); protected hit (every close
and merge off at once + one alarm, until `groom_ladder.py resume`); groomer is noise (the reviewer rejects over half for 7 days: groom to the nightly run only); observer is
a rubber stamp (rejects nothing for 14 days and confirms a decoy: two-key to shadow); skeptic is noise (skeptic to narrow); owner undoes (2 in 7 days: owner_classes.ab_check);
summary too long 3 days in a row (the two-key cap halves); waste not falling (one cause line per number in the nightly run); thrash (3 issues in 7 days with two reversed
actions each: every close, merge and text update off for 7 days); no use (14 days with fewer than 5 applied actions: event runs off, the line says "no payoff").
Already enforced by Build 2 and not repeated here: the start check runs away (start_gate), the skeptic doubts too much (task_class.owner_flags_narrowed).
State `.runs/groom_ladder.json`."""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

STEPS = {"skeptic": ("full", "narrow", "off"), "events": ("full", "reduced", "off"), "groom": ("full", "nightly", "weekly"), "two-key": ("on", "shadow")}
STEP_S, DAY = 7 * 86400, 86400
STATE = "groom_ladder.json"
CLOSE_VALUE, MERGE_VALUE = 400_000, 300_000          # design 9.4: how the saving is counted (conservative)

def _p(runs):
    if runs: return Path(runs) / STATE
    import groom; return groom._runs() / STATE
def load(runs=None):
    try:
        d = json.loads(_p(runs).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}
def save(runs, lad):
    try: _p(runs).parent.mkdir(parents=True, exist_ok=True); _p(runs).write_text(json.dumps(lad), encoding="utf-8")
    except OSError: pass

def level(lad, piece): return (lad.get("levels") or {}).get(piece, STEPS[piece][0])
def describe(lad): return ", ".join(f"{k} {level(lad, k)}" for k in STEPS) + ("; closes STOPPED" if (lad.get("stop") or {}).get("closes") else "")

def allows_stage(lad, stage):
    g = level(lad, "groom")
    return g == "full" or (g == "nightly" and stage in ("nightly", "weekly")) or (g == "weekly" and stage == "weekly")

def events_per_day(lad): return {"full": 12, "reduced": 4, "off": 0}[level(lad, "events")]

def _stopped(lad, now, kind):
    s = (lad.get("stop") or {}).get(kind)
    return bool(s) and (not s.get("until") or now < s["until"])
def closes_off(lad, now): return _stopped(lad, now, "closes")
def texts_off(lad, now): return _stopped(lad, now, "texts")

def stop_closes(runs, now, why, until=0):
    """Every close and merge off (until = 0: until `resume`). -> True when it was not stopped before."""
    lad = load(runs)
    if closes_off(lad, now): return False
    lad.setdefault("stop", {})["closes"] = {"at": now, "until": until, "why": why}; save(runs, lad); return True

def resume(runs=None):
    lad = load(runs); was = lad.pop("stop", None); save(runs, lad); return was

def _move(lad, piece, down, now, why, changes):
    """One step; at most one per 7 days per piece."""
    steps = STEPS[piece]; cur = steps.index(level(lad, piece)); nxt = cur + (1 if down else -1)
    if not 0 <= nxt < len(steps): return False
    if now - (lad.get("moved") or {}).get(piece, 0) < STEP_S: return False
    lad.setdefault("levels", {})[piece] = steps[nxt]; lad.setdefault("moved", {})[piece] = now; lad.setdefault("why", {})[piece] = why
    changes.append(f"{piece} {steps[cur]} -> {steps[nxt]}: {why}")
    return True

def evaluate(m, lad, now):
    """Pure. m = the metrics dict (see metrics()); a key that is None or missing never moves anything. -> (lad, changes, alarms)."""
    lad = json.loads(json.dumps(lad or {})); ch, al = [], []
    down = set()
    # does not pay: the costliest piece one step down
    if m.get("cost7") is not None and m.get("saving7") is not None and m["cost7"] > m["saving7"] and m.get("days_on", 0) >= 7:
        by = m.get("cost_by_piece") or {}
        for piece in sorted((p for p in ("skeptic", "events", "groom") if level(lad, p) != STEPS[p][-1]), key=lambda p: -by.get(p, 0)):
            if _move(lad, piece, True, now, "does not pay: 7-day cost above the counted saving", ch): down.add(piece); break
    # wrong too often
    if (m.get("twokey_applied") or 0) >= 20 and m.get("twokey_reversed") is not None and m["twokey_reversed"] / m["twokey_applied"] > 0.10:
        if _move(lad, "two-key", True, now, "wrong too often: over 1 in 10 reversed", ch): lad.setdefault("until", {})["two-key"] = now + 3 * DAY; down.add("two-key")
    # observer is a rubber stamp
    if (m.get("reviewed14") or 0) >= 10 and m.get("rejected14") == 0 and (m.get("decoys_confirmed") or 0) >= 1:
        if _move(lad, "two-key", True, now, "the reviewer is a rubber stamp: no reject in 14 days and a decoy confirmed", ch): down.add("two-key")
    # groomer is noise
    if (m.get("reviewed7") or 0) >= 10 and m.get("rejected7") is not None and m["rejected7"] / m["reviewed7"] > 0.5:
        if _move(lad, "groom", True, now, "the reviewer rejects over half for 7 days", ch): down.add("groom")
    # skeptic is noise
    if m.get("skeptic_noise"):
        if _move(lad, "skeptic", True, now, "skeptic flags predict nothing", ch): down.add("skeptic")
    # no use
    if m.get("days_on", 0) >= 14 and m.get("applied14") is not None and m["applied14"] < 5:
        if _move(lad, "events", True, now, "no payoff: under 5 applied actions in 14 days", ch): down.add("events")
        if level(lad, "events") != "full": lad["no_payoff"] = True
    # thrash: every close, merge and text update off for 7 days
    if (m.get("thrash_issues") or 0) >= 3 and not _stopped(lad, now, "closes"):
        lad.setdefault("stop", {})["closes"] = {"at": now, "until": now + 7 * DAY, "why": "thrash"}; lad["stop"]["texts"] = {"at": now, "until": now + 7 * DAY, "why": "thrash"}
        ch.append("thrash: closes, merges and text updates off for 7 days"); al.append("thrash")
    # protected hit: off at once, until resumed
    if m.get("protected_hit") and not _stopped(lad, now, "closes"):
        lad.setdefault("stop", {})["closes"] = {"at": now, "until": 0, "why": "protected hit"}; ch.append("protected hit: every close and merge off"); al.append("protected")
    # summary too long three days in a row: the two-key cap halves
    lad["cap_halved"] = bool(m.get("summary_long_3d"))
    # waste not falling: one cause line each in the nightly run
    lad["cause_lines"] = list(m.get("waste_not_falling") or [])[:5]
    # climb back: a piece below the top whose rule is false on the 1-day sample goes one step up (once per 7 days)
    for piece in STEPS:
        if piece in down or level(lad, piece) == STEPS[piece][0]: continue
        if piece == "two-key" and now < (lad.get("until") or {}).get("two-key", 0): continue
        if m.get("sample_ok", {}).get(piece): _move(lad, piece, False, now, "a 1-day sample passed again", ch)
    if level(lad, "events") == "full": lad.pop("no_payoff", None)
    return lad, ch, al

def metrics(now, runs):
    """The numbers evaluate() needs, from the action log, the review state, the run log and the usage log. Unreadable = None (never moves anything)."""
    import groom as G, groom_review as GR, hygiene_log as HL
    runs = Path(runs); ents = HL.read(0, runs / HL.NAME); mine = [e for e in ents if e.get("source") == "groomer" and e.get("kind")]
    m = {}
    try:
        cache = (G._io("cache") or (lambda: __import__("ghcache").load() or {}))() or {}
        iss = {i["number"]: {**i, "state": "OPEN"} for i in cache.get("open") or [] if isinstance(i, dict)}
        iss.update({i["number"]: {**i, "state": "CLOSED"} for i in cache.get("closed") or [] if isinstance(i, dict) and i["number"] not in iss})
        rev = GR.reversals(ents, iss, now)
    except Exception: rev = None
    tk = [e for e in mine if e.get("ts", 0) >= now - 30 * DAY]
    m["twokey_applied"] = len(tk); m["twokey_reversed"] = None if rev is None else len(rev)
    m["applied14"] = sum(1 for e in mine if e.get("ts", 0) >= now - 14 * DAY)
    s14, s7 = GR.stats(now, runs, 14), GR.stats(now, runs, 7)
    m.update({"reviewed14": s14["reviewed"], "rejected14": s14["rejected"], "decoys_confirmed": s14["decoys_confirmed"], "reviewed7": s7["reviewed"], "rejected7": s7["rejected"]})
    st = G._read(runs / G.STATE, {}); m["days_on"] = (now - st["since"]) / DAY if st.get("since") else 0
    try:
        import usage_entities as UE
        rows = UE.headless_rows(now - 7 * DAY)
        cb = {"skeptic": 0, "groom": 0, "events": 0}
        for r in rows:
            if r.get("entity") == "skeptic": cb["skeptic"] += int(r.get("tokens") or 0)
            elif r.get("entity") in ("groom", "groom-review"): cb["groom"] += int(r.get("tokens") or 0)
        m["cost_by_piece"] = cb; m["cost7"] = sum(cb.values())
    except Exception: m["cost7"] = None
    w7 = [e for e in mine if e.get("ts", 0) >= now - 7 * DAY]
    sav = sum(CLOSE_VALUE for e in w7 if e.get("kind") == "close") + sum(MERGE_VALUE for e in w7 if e.get("kind") == "fold")
    sav -= sum(2 * (CLOSE_VALUE if e.get("kind") == "close" else MERGE_VALUE if e.get("kind") == "fold" else 0) for e, _ in (rev or []) if e.get("ts", 0) >= now - 7 * DAY)
    m["saving7"] = sav
    per = {}
    for e, _ in (rev or []):
        if e.get("ts", 0) >= now - 7 * DAY: per[e["issue"]] = per.get(e["issue"], 0) + 1
    m["thrash_issues"] = sum(1 for v in per.values() if v >= 2)
    try:
        hs = G._read(runs / "hygiene_summary.json", {}); m["summary_long_3d"] = bool(hs.get("long_days", 0) >= 3)
    except Exception: pass
    try:
        import world_map as WM
        hist = WM.load_history(runs); before = WM.before_values(hist, now); nums = ((hist.get("days") or {}).get(G.day(now)) or {})
        m["waste_not_falling"] = [k for k in sorted(nums) if k.startswith("W") and WM.not_falling(nums.get(k), (before or {}).get(k))]
    except Exception: pass
    try: m["skeptic_noise"] = skeptic_noise(now, runs, G._events() if "events" not in G.IO else G.IO["events"]())
    except Exception: pass
    m["sample_ok"] = {"two-key": (m["twokey_reversed"] or 0) <= max(1, m["twokey_applied"]) * 0.10, "groom": not (s7["reviewed"] >= 10 and s7["rejected"] / max(1, s7["reviewed"]) > 0.5),
                      "events": m["applied14"] >= 5, "skeptic": not m.get("skeptic_noise")}
    return m

def skeptic_noise(now, runs, events, n_min=5):
    """Design 9.4 'skeptic is noise', second half (the first, over 30 percent flagged 3 days, is skeptic._guards): after 14 days its flagged tasks do not get a first
    fix (a review_fix event) at least 1.5 times as often as the passed ones. None = too few to judge."""
    import skeptic
    rows = [d for d in skeptic.read_log(runs, now - 28 * DAY) if d.get("ts", now) <= now - 14 * DAY and d.get("result") in ("FLAG", "PASS")]
    fixed = {e.get("issue") for e in events or [] if e.get("event") == "review_fix"}
    fl = {d["issue"] for d in rows if d["result"] == "FLAG"}; ps = {d["issue"] for d in rows if d["result"] == "PASS"} - fl
    if len(fl) < n_min or len(ps) < n_min: return None
    rf, rp = len(fl & fixed) / len(fl), len(ps & fixed) / len(ps)
    return rf == 0 or rf < 1.5 * rp

def tick(now, runs, alarm=None):
    """Once per Israel day (from the groomer's watchdog step). -> the changes made."""
    import groom as G
    runs = Path(runs); lad = load(runs); d = G.day(now)
    if lad.get("day") == d: return []
    lad, ch, al = evaluate(metrics(now, runs), lad, now)
    lad["day"] = d; save(runs, lad)
    if alarm:
        for k in al: alarm("groom-ladder", f"HYGIENE: {k}: {', '.join(ch)}. Owner: inspector. Action: read .runs/groom_ladder.json; `python3 tools/runner/groom_ladder.py resume` after the fix.")
    return ch

if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["resume"]: print("resumed; was:", resume())
    elif a == ["status"]: print(describe(load()))
    else: print(__doc__); sys.exit(2)
