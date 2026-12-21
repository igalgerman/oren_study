#!/usr/bin/env python3
"""#1069 game health (G1, G3-G6): the engine. ZERO tokens. It READS play data, so it may never write GitHub (STRICT in tools/test_no_playdata_to_github.py, #786).

  events -> game_health_sessions (rows, rollups) -> checks E1-E5, S4, K1-K4, C1-C4, N4 (this file) -> private files + the weekly page json + conclusions.json
Everything play-derived stays in HOME/game_health/ (outside the repo, .gitignore'd) and in the D1 page row behind the owner key.
What may cross to GitHub is `conclusions.json`: [{check, area_id, kind, since}] and nothing else; tools/game_health_file.py validates it and fills fixed templates.
Thresholds: config.toml [game_health] `K1 = [yellow, red]` (the numbers below are the initial ones; `--calibrate` prints each metric's p75/p95, privately).
Red needs BOTH an absolute floor and 2x the median of all ids of the same kind for the confusion signals, so one slow day never turns a screen red. Too little data = grey.

  python3 tools/game_health.py --calibrate [DAYS]     private p75/p95 of every rate over the stored rows
  python3 tools/game_health.py --replay YYYY-MM-DD    private: the day summary of tools/playlog.py against the analyzer's rows; prints only the differences
"""
import json, os, statistics, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import playlog, game_health_sessions as GS

HOME = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")
DAY = 86400_000
RANK = {"g": 0, "y": 1, "r": 2}

# [yellow_at, red_at]: g below the first, y below the second, r from there on (N4 is [red_below, yellow_below, yellow_above, red_above] in percent; S3 is [ttfb_green_s, total_green_s, ttfb_red_s, total_red_s])
DEFAULTS = {"E1": [0.05, 0.15], "E2": [0.05, 0.15], "E3": [1, 3], "E4": [1, 2], "E5": [200, 200], "S4": [3000, 6000],
            "S3": [0.8, 2.5, 1.5, 5.0], "K1": [0.25, 0.40], "K2": [0.15, 0.30], "K3": [0.3, 0.6], "K4": [0.20, 0.35], "C2": [3, 9], "C4": [0.15, 0.30], "N4": [35, 45, 92, 97]}
MIN_SESSIONS = {"E1": 5, "E2": 5, "E4": 5, "S4": 20, "E5": 50, "C2": 10}   # E3: 50 sentences; K*, C4: 10 visits; N4: 30 first answers
MIN_VISITS, MIN_SENTENCES, MIN_FIRST = 10, 50, 30
KIND = {"K1": "quit", "K2": "idle", "K3": "wrong", "K4": "bounce", "C4": "leave"}
LABEL = {"S1": "האתר למעלה", "S2": "גיל הפריסה", "S3": "מהירות האתר", "S5": "הליכה על כל המסכים", "P1": "ילד אמיתי שיחק", "N2": "קול חסר בתוכן", "S4": "מהירות טעינה במכשירים", "E1": "שגיאות בקוד", "E2": "כשלי שמירה וטעינה", "E3": "חסר קול", "E4": "תמונות שבורות", "E5": "פריימים איטיים",
         "C1": "מפת כיסוי", "C2": "דברים שאף אחד לא פותח", "C3": "מסכים שלא נפתחים", "C4": "מסכים שקשה לצאת מהם",
         "K1": "נשירה באמצע", "K2": "המתנה ארוכה", "K3": "לחיצות שגויות", "K4": "הלוך וחזור", "N4": "קושי המשימה"}
SECTIONS = [("site", "אתר ומהירות", ["S1", "S2", "S3", "S4", "S5", "P1"]), ("errors", "שגיאות ממכשירים אמיתיים", ["E1", "E2", "E3", "E4", "E5"]),
            ("coverage", "כיסוי", ["C1", "C2", "C3", "C4"]), ("content", "תוכן", ["N2", "N4"])]

def _localcfg():
    """#1837: tools/runner/localcfg (appended to sys.path, so tools/ modules keep their names)."""
    if str(HERE / "runner") not in sys.path: sys.path.append(str(HERE / "runner"))
    import localcfg
    return localcfg

def load_cfg(path=None):
    """config.toml [game_health]: {id: [numbers]} overrides of DEFAULTS."""
    try: t = _localcfg().load_file(path or _localcfg().CONFIG)   # #1837: + the owner's config.local.toml
    except Exception: return {}
    return {k: [float(x) for x in v] for k, v in (t.get("game_health") or {}).items() if isinstance(v, list) and all(isinstance(x, (int, float)) for x in v)}

def th(cfg, id): return (cfg or {}).get(id) or DEFAULTS[id]

def colour(v, t):
    return "g" if v < t[0] else "y" if v < t[1] else "r"

def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None

def worst(cs):
    cs = [c for c in cs if c in RANK]
    return max(cs, key=RANK.get) if cs else "n"

def R(id, c, area=None, kind=None, v=None, note=None):
    return {k: x for k, x in {"id": id, "c": c, "area": area, "kind": kind, "v": None if v is None else round(v, 4), "note": note}.items() if x is not None or k in ("id", "c")}

def within(rows, now, days, key="ts"): return [r for r in rows if r.get(key, 0) >= now - days * DAY]

# ---------- errors and site (G4) ----------
def e1(sess, roll, now, cfg, deploy_ms=None):
    s = within(sess, now, 1)
    if len(s) < MIN_SESSIONS["E1"]: return [R("E1", "n")]
    err_rows = [r for r in within(roll, now, 1) if r.get("kd") == "err" and not r.get("img")]
    share = sum(1 for x in s if x.get("errs")) / len(s)
    c = colour(share, th(cfg, "E1"))
    by_sig = {}
    for r in err_rows: by_sig.setdefault(r["sig"], []).append(r)
    allsig = {}
    for r in roll:
        if r.get("kd") == "err" and not r.get("img"): allsig[r["sig"]] = min(allsig.get(r["sig"], r["ts"]), r["ts"])
    red_screens = set()
    for sg, rows in by_sig.items():
        if len({r["sid"] for r in rows}) >= 2: c = worst([c, "r"]); red_screens |= {r["id"] for r in rows}
        elif deploy_ms and allsig.get(sg, 0) > deploy_ms: c = worst([c, "r"]); red_screens |= {r["id"] for r in rows}   # first seen after the latest deploy
        elif allsig.get(sg, 0) >= now - DAY: c = worst([c, "y"])   # a NEW signature seen once is yellow; a known old one alone stays green
    if c == "r":
        areas = sorted(red_screens or {r["id"] for r in err_rows})
        return [R("E1", "r", a, "error", share) for a in areas] or [R("E1", "r", None, None, share)]
    return [R("E1", c, v=share)]

def e2(sess, roll, now, cfg):
    s = within(sess, now, 1)
    if len(s) < MIN_SESSIONS["E2"]: return [R("E2", "n")]
    share = sum(1 for x in s if x.get("fails")) / len(s)
    c = colour(share, th(cfg, "E2"))
    if sum(1 for x in s if x.get("save_fail", 0) >= 3) >= 2: c = "r"
    area = None
    if c == "r":
        by = {}
        for x in s: by[x.get("dev", "?")] = by.get(x.get("dev", "?"), 0) + (1 if x.get("fails") else 0)
        area = max(by, key=by.get) if by else None
    return [R("E2", c, area, "save" if c == "r" and area else None, share)]

def e3(sess, roll, now, cfg):
    s = within(sess, now, 1)
    played = sum(x.get("played", 0) for x in s)
    if played < MIN_SENTENCES: return [R("E3", "n")]
    silent = sum(x.get("silent_waits", 0) for x in s)
    v = 100 * silent / played
    c = colour(v, th(cfg, "E3"))
    if c == "r":
        by = {}
        for r in within(roll, now, 1):
            if r.get("kd") == "voice": by[r.get("s", "?")] = by.get(r.get("s", "?"), 0) + r.get("n", 0)
        if by: return [R("E3", "r", max(by, key=by.get), "voice", v)]
    return [R("E3", c, v=v)]

def e4(sess, roll, now, cfg):
    s = within(sess, now, 1)
    if len(s) < MIN_SESSIONS["E4"]: return [R("E4", "n")]
    n = sum(1 for x in s if x.get("img_errs"))
    c = colour(n, th(cfg, "E4"))
    if c == "r":
        areas = sorted({r["id"] for r in within(roll, now, 1) if r.get("kd") == "err" and r.get("img")})
        return [R("E4", "r", a, "image", n) for a in areas] or [R("E4", "r", None, None, n)]
    return [R("E4", c, v=n)]

def e5(sess, roll, now, cfg):
    lf = [ms for x in within(sess, now, 7) for ms in x.get("lf") or []]
    if len(lf) < MIN_SESSIONS["E5"]: return [R("E5", "n")]
    p = pct(lf, 0.95)
    return [R("E5", "y" if p >= th(cfg, "E5")[0] else "g", v=p)]   # shown only: never red (a slow phone is not a defect to alarm on)

def s4(sess, roll, now, cfg):
    out = []
    for dev in ("phone", "tablet"):
        xs = [x["load"] for x in within(sess, now, 7) if x.get("dev") == dev and isinstance(x.get("load"), (int, float))]
        if not xs: continue
        if len(xs) < MIN_SESSIONS["S4"]: out.append(R("S4", "n", dev)); continue
        p = pct(xs, 0.75); c = colour(p, th(cfg, "S4"))
        out.append(R("S4", c, dev, "slow" if c == "r" else None, p))
    return out or [R("S4", "n")]

# ---------- site checks (G7): S3 from the #1068 probe, S1 / S2 / N2 read from #1068, never measured again ----------
SITE_MIN = 5   # fewer than 5 probes with a timing = grey

def s3(probes, cfg):
    """Median of the last 12 probes' time to first byte and full download of the site root (the SAME request the #1068 probe already makes, one per 5 min).
    Green below both green limits, red at or over either red limit, else yellow. The site has no play data in it: area `site`."""
    xs = [p for p in (probes or [])[-12:] if p.get("ok") and isinstance(p.get("ttfb"), (int, float)) and isinstance(p.get("ms"), (int, float))]
    if len(xs) < SITE_MIN: return [R("S3", "n")]
    ttfb, total = statistics.median(p["ttfb"] for p in xs), statistics.median(p["ms"] for p in xs)
    g_t, g_m, r_t, r_m = th(cfg, "S3")
    c = "r" if ttfb >= r_t or total >= r_m else "g" if ttfb < g_t and total < g_m else "y"
    return [R("S3", c, "site" if c == "r" else None, "slow" if c == "r" else None, total)]

MIRROR = {"S1": "G1", "S2": "G2", "N2": "G3"}   # game-health id -> the #1068 metric it shows

def mirror(metrics):
    """S1 (site up), S2 (deploy age), N2 (voice missing) are the #1068 metrics G1 / G2 / G3: read from its state (`.runs/health/state.json` metrics), never measured here.
    They carry no area or kind: #1068's own ladder acts on them, so game health files and alarms nothing for them."""
    return [R(i, ((metrics or {}).get(g) or {}).get("c") if ((metrics or {}).get(g) or {}).get("c") in ("g", "y", "r") else "n") for i, g in MIRROR.items()]

def s5(failed):
    """The every-screen walk (the game CI script screens.js): failed = the screen ids that failed twice, [] = all passed, None = the walk has not reported (grey, never a guess)."""
    if failed is None: return [R("S5", "n")]
    return [R("S5", "r", i, "broken") for i in sorted(set(failed))] or [R("S5", "g")]

# ---------- confusion, dead ends, difficulty (G4) ----------
def totals(roll, kd, now, days=28):
    T = {}
    for r in within(roll, now, days):
        if r.get("kd") != kd: continue
        t = T.setdefault(r["id"], {k: 0 for k in ("n", "q", "wrong", "idle", "dead_taps", "first_n", "first_ok", "done", "skip", "left", "dead", "bounce", "rows")})
        for k in t:
            if k == "dead_taps" and r.get("dtv") != GS.DEAD_TAP_RULE: continue   # #4185 counts made with the old rule are not used
            if k != "rows": t[k] += r.get(k, 0)
        t["rows"] += 1 if r.get("n", 0) > 0 else 0
    return T

def rate_check(id, kd, T, fn, cfg, now_unused=None):
    """-> results for one signal over the ids of one kind. Yellow = the absolute floor; red = the red floor AND >= 2x the median of all qualifying ids."""
    t = th(cfg, id)
    rates = {i: fn(x) for i, x in T.items() if x["n"] >= MIN_VISITS and fn(x) is not None}
    if not rates: return [R(id, "n")]
    med = statistics.median(rates.values())
    out = []
    for i, v in sorted(rates.items()):
        c = colour(v, t)
        if c == "r" and v < 2 * med: c = "y"
        out.append(R(id, c, i, KIND[id] if c == "r" else None, v))
    return out

def _div(a, b): return a / b if b else 0.0
RATE = {   # the confusion checks' rate per area (one definition for the weekly run and for judge_since)
    "K1": lambda x: _div(x["left"], x["done"] + x["skip"] + x["left"]) if x["done"] + x["skip"] + x["left"] else None,
    "K2": lambda x: _div(x["idle"], x["q"]) if x["q"] else None,
    "K3": lambda x: _div(x["wrong"] + x["dead_taps"], x["n"]),
    "K4": lambda x: _div(x["bounce"], x["rows"]),
    "C4": lambda x: _div(x["dead"], x["n"])}

def confusion(roll, now, cfg):
    S, M = totals(roll, "scr", now), totals(roll, "mis", now)
    out = rate_check("K1", "mis", M, RATE["K1"], cfg)
    for kd, T in (("scr", S), ("mis", M)):
        out += [x for x in rate_check("K2", kd, T, RATE["K2"], cfg) if x["c"] != "n"]
        out += [x for x in rate_check("K3", kd, T, RATE["K3"], cfg) if x["c"] != "n"]
    out += rate_check("K4", "scr", S, RATE["K4"], cfg)
    out += rate_check("C4", "scr", S, RATE["C4"], cfg)
    for id in ("K2", "K3"):
        if not any(x["id"] == id for x in out): out.append(R(id, "n"))
    return out

def judge_since(roll, check, area, since_ms, now_ms, cfg=None):
    """#3757: the confusion check `check` on `area`, judged ONLY from play after `since_ms` (when the earlier issue for it closed; its fix was played from then on).
    -> "none" (no play on the area since), "few" (under MIN_VISITS visits since: too little to judge, the same minimum as the weekly check), "red" or "ok".
    The 2x-median rule still compares with the other areas' last 28 days. Reads rows only; returns a word, never a number (#786)."""
    if check not in ("K1", "K2", "K3", "K4"): return "none"
    kd = {"K1": "mis", "K4": "scr"}.get(check) or next((r.get("kd") for r in roll if r.get("id") == area and r.get("kd")), None)
    after = [r for r in roll if r.get("id") == area and r.get("kd") == kd and r.get("ts", 0) >= since_ms]
    if kd is None or not any(r.get("n", 0) > 0 for r in after): return "none"
    T, Tp = totals(roll, kd, now_ms), totals(after, kd, now_ms)
    if area not in Tp or Tp[area]["n"] < MIN_VISITS: return "few"
    T[area] = Tp[area]
    r = next((x for x in rate_check(check, kd, T, RATE[check], cfg) if x.get("area") == area), None)
    return "red" if r and r["c"] == "r" else "ok"

def n4(roll, now, cfg):
    t = th(cfg, "N4"); out = []
    for i, x in sorted(totals(roll, "mis", now).items()):
        if x["first_n"] < MIN_FIRST: continue
        v = 100 * x["first_ok"] / x["first_n"]
        c = "r" if v < t[0] or v > t[3] else "y" if v < t[1] or v > t[2] else "g"
        out.append(R("N4", c, i, ("hard" if v < t[0] else "easy") if c == "r" else None, v))
    return out or [R("N4", "n")]

# ---------- coverage (G5) ----------
def reached_ids(sess, roll, now, days):
    ids = {r["id"] for r in within(roll, now, days) if (r.get("kd") == "scr" and r.get("n", 0) > 0) or
           (r.get("kd") == "mis" and (r.get("n", 0) + r.get("done", 0) + r.get("skip", 0) + r.get("left", 0)) > 0)}
    for x in within(sess, now, days): ids |= set(x.get("lvs") or [])
    return ids

def item_reached(item_id, reached, uni):
    if item_id in reached: return True
    if item_id.startswith("w:"):
        w = item_id[2:]
        levels = next((set(x.get("levels") or []) for x in uni.get("worlds") or [] if isinstance(x, dict) and x.get("id") == w), set())
        return any(r.startswith(w + "-") or r in levels for r in reached)
    return False

def coverage(sess, roll, uni, now):
    """C1: reached / all `always` items per area over 28 days; `unlock` items are listed apart and never counted against."""
    r28, r56 = reached_ids(sess, roll, now, 28), reached_ids(sess, roll, now, 56)
    items = [x for x in uni.get("items") or [] if isinstance(x, dict) and x.get("id")]
    always = [x for x in items if x.get("gate", "always") == "always"]
    areas = {}
    for x in always:
        a = areas.setdefault(str(x.get("area", "?")), {"reached": 0, "total": 0}); a["total"] += 1
        a["reached"] += 1 if item_reached(x["id"], r28, uni) else 0
    first = min((x.get("ts", now) for x in sess), default=now)
    return {"areas": areas, "never": [x["id"] for x in always if not item_reached(x["id"], r28, uni)],
            "never56": [x["id"] for x in always if not item_reached(x["id"], r56, uni)],
            "not_open_yet": [x["id"] for x in items if x.get("gate") == "unlock"], "history_days": round((now - first) / DAY, 1), "sessions": len(sess)}

def c1(cov): return [R("C1", "g", note=", ".join(f"{a} {v['reached']}/{v['total']}" for a, v in sorted(cov["areas"].items())))]

def c2(cov, cfg):
    """Never visited: green 0-2 items, yellow 3-8, red only when there are more than 8 AND an item has zero reaches for 56 days (needs 56 days of history); else yellow at most."""
    if cov["history_days"] < 28 or cov["sessions"] < MIN_SESSIONS["C2"]: return [R("C2", "n")]
    c = colour(len(cov["never"]), th(cfg, "C2"))
    if c == "r":
        if cov["history_days"] >= 56 and cov["never56"]: return [R("C2", "r", i, "hidden") for i in cov["never56"]]
        c = "y"
    return [R("C2", c, v=len(cov["never"]))]

def c3(failed):
    if failed is None: return [R("C3", "n")]
    return [R("C3", "r", i, "broken") for i in sorted(set(failed))] or [R("C3", "g")]

def run_checks(sess, roll, uni, now, cfg=None, deploy_ms=None, s5_failed=None, site=None):
    """Pure: stored rows + the universe -> a list of results {id, c, area?, kind?, v?}. c = g / y / r / n (n = too little data, never an alarm)."""
    cov = coverage(sess, roll, uni, now)
    out = e1(sess, roll, now, cfg, deploy_ms) + e2(sess, roll, now, cfg) + e3(sess, roll, now, cfg) + e4(sess, roll, now, cfg) + e5(sess, roll, now, cfg) + s4(sess, roll, now, cfg)
    site = site or {}
    out = out + mirror(site.get("metrics")) + s3(site.get("probes"), cfg) + s5(s5_failed)
    return out + confusion(roll, now, cfg) + n4(roll, now, cfg) + c1(cov) + c2(cov, cfg) + c3(s5_failed)

# ---------- calibration and replay (G4, private output) ----------
def calibrate(roll, sess, now=None, days=28):
    """{id: {p75, p95}} of every rate over the ids with enough visits. Private: printed on the PC, never posted."""
    now = now or max([r.get("ts", 0) for r in roll] + [x.get("ts", 0) for x in sess] + [0])
    S, M = totals(roll, "scr", now, days), totals(roll, "mis", now, days)
    div = lambda a, b: a / b if b else 0.0
    sets = {"K1": [div(x["left"], x["done"] + x["skip"] + x["left"]) for x in M.values() if x["n"] >= MIN_VISITS and x["done"] + x["skip"] + x["left"]],
            "K2": [div(x["idle"], x["q"]) for T in (S, M) for x in T.values() if x["n"] >= MIN_VISITS and x["q"]],
            "K3": [div(x["wrong"] + x["dead_taps"], x["n"]) for T in (S, M) for x in T.values() if x["n"] >= MIN_VISITS],
            "K4": [div(x["bounce"], x["rows"]) for x in S.values() if x["n"] >= MIN_VISITS],
            "C4": [div(x["dead"], x["n"]) for x in S.values() if x["n"] >= MIN_VISITS],
            "N4": [100 * x["first_ok"] / x["first_n"] for x in M.values() if x["first_n"] >= MIN_FIRST],
            "E1": [sum(1 for x in sess if x.get("day") == d and x.get("errs")) / max(1, sum(1 for x in sess if x.get("day") == d)) for d in {x.get("day") for x in sess}]}
    return {k: {"p75": round(pct(v, 0.75), 4), "p95": round(pct(v, 0.95), 4)} for k, v in sets.items() if v}

def replay(ev, now):
    """Private: the day summary of playlog.summary() against the analyzer's rows. -> the differences (an empty list = the same). Counts only."""
    lines = playlog.summary(ev)
    want, got = {}, GS.analyze(ev, now)
    for l in lines:
        if l.startswith("questions "):
            p = [int(x.strip().split()[-1]) for x in l.split(",")]; want["q"], want["right"], want["wrong"] = p
        elif l.startswith("silent voice waits "): want["silent"] = int(l.split()[-1])
        elif " events, " in l and l.endswith("sessions") or " sessions" in l.split(",")[-1] and l[0].isdigit(): want["sessions"] = int(l.split(",")[1].split()[0])
    rows = got["sessions"]
    have = {"sessions": len(rows), "q": sum(r["q"] for r in rows), "right": sum(r["ans_ok"] for r in rows), "wrong": sum(r["ans_wrong"] for r in rows), "silent": sum(r["silent_waits"] for r in rows)}
    return [f"{k}: summary {want[k]}, engine {have[k]}" for k in sorted(want) if k in have and want[k] != have[k]]

# ---------- the run: store, checks, private files, the page, conclusions ----------
def week_of(ms): return time.strftime("%G-W%V", time.localtime(ms / 1000))

def quiet_red(r):
    """#3835: P1 red with verdict no_play (probes arrive, nobody played) has no action for anyone: it shows on the health page but raises no alarm. logging_broken does."""
    return r.get("id") == "P1" and r.get("note") == "no_play"

def alarm_text(r):
    """The text a red alarm would carry (G11 sends it): the check id and the area id, never a number or a word from play."""
    return f"game health {r['id']} red" + (f" on {r['area']}" if r.get("area") else "")

def build_page(results, cov, state, now):
    """The weekly page json (contract of PUT /api/log/health, #1069 G6): the red list first, then the sections, then better / worse than last week."""
    by = {}
    for r in results: by.setdefault(r["id"], []).append(r)
    reds = [{"id": r["id"], "area": r.get("area") or "-", "action": "filed" if r.get("area") and r.get("kind") else "owner"} for r in results if r["c"] == "r"]
    sections = []
    for key, title, ids in SECTIONS:
        rows = []
        for id in ids:
            rs = by.get(id, [])
            if not rs: continue
            bad = sorted({r["area"] for r in rs if r["c"] in ("y", "r") and r.get("area")})
            row = {"id": id, "label": LABEL[id], "c": worst([r["c"] for r in rs])}
            note = ", ".join(r["note"] for r in rs if r.get("note")) if id == "C1" else ", ".join(bad[:6])
            if note: row["note"] = note
            rows.append(row)
        sections.append({"key": key, "title": title, "rows": rows})
    conf = {}
    for r in results:
        if r["id"] in ("K1", "K2", "K3", "K4", "C4") and r["c"] in ("y", "r") and r.get("area"):
            x = conf.setdefault(r["area"], {"ids": [], "c": "y"}); x["ids"].append(r["id"]); x["c"] = worst([x["c"], r["c"]])
    top = sorted(conf.items(), key=lambda kv: (-RANK[kv[1]["c"]], -len(kv[1]["ids"]), kv[0]))[:5]
    sections.insert(3, {"key": "confusion", "title": "המקומות עם הכי הרבה בלבול", "rows": [{"id": ",".join(sorted(set(v["ids"]))), "label": a, "c": v["c"]} for a, v in top]})
    ranks = {id: RANK.get(worst([r["c"] for r in rs]), None) for id, rs in by.items()}
    prev = state.get("prev") or {}
    trend = [{"area": LABEL.get(id, id), "dir": "better" if rk < prev[id] else "worse" if rk > prev[id] else "same"} for id, rk in sorted(ranks.items()) if rk is not None and prev.get(id) is not None]
    cs = [r["c"] for r in results]
    return {"v": 1, "ts": now, "week": week_of(now), "overall": worst(cs), "red": reds, "sections": sections, "trend": trend}

def conclusions_of(results, state, now):
    since = state.setdefault("since", {})
    out, seen = [], set()
    s5_red = {r.get("area") for r in results if r["id"] == "S5" and r["c"] == "r"}
    for r in results:
        if r["id"] == "C3" and r.get("area") in s5_red: continue   # C3 is S5's twin ("same as S5"): ONE issue per screen, filed under S5
        key = f"{r['id']}|{r.get('area')}"
        if r["c"] != "r": since.pop(key, None); continue
        since.setdefault(key, week_of(now))
        if r.get("area") and r.get("kind") and key not in seen:
            seen.add(key); out.append({"check": r["id"], "area_id": r["area"], "kind": r["kind"], "since": since[key]})
    return out

def jload(p, default):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default

def jsave(p, obj): Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")

def analyze(ev, uni, home=None, now=None, cfg=None, deploy_ms=None, s5_failed=None, site=None, extra=()):
    """The whole engine on one batch of events. Writes ONLY into HOME/game_health/. -> {results, conclusions, page, alarms, new_sessions}."""
    home = home or HOME; now = now or int(time.time() * 1000)
    d = GS.folder(home)
    state = jload(d / "state.json", {})
    cfg = load_cfg() if cfg is None else cfg
    new = GS.update_store(home, ev, now, set(state.get("dead_screens") or []))["new"]
    sess, roll = GS.read_rows(d / "sessions.jsonl"), GS.read_rows(d / "rollup.jsonl")
    results = run_checks(sess, roll, uni or {}, now, cfg, deploy_ms, s5_failed, site)
    results = results + list(extra)   # #3123 P1 (a real session lately), computed by the tick from the events it fetched
    cov = coverage(sess, roll, uni or {}, now)
    wk = week_of(now)
    if state.get("week") != wk: state["prev"] = state.get("ranks") or {}; state["week"] = wk
    conclusions = conclusions_of(results, state, now)
    page = build_page(results, cov, state, now)
    state["ranks"] = {id: max(RANK[r["c"]] for r in results if r["id"] == id and r["c"] in RANK) for id in {r["id"] for r in results if r["c"] in RANK}}
    state["dead_screens"] = sorted({r["area"] for r in results if r["id"] == "C4" and r["c"] == "r" and r.get("area")})
    state["reds"] = [{k: r[k] for k in ("id", "area", "kind") if r.get(k)} for r in results if r["c"] == "r" and not quiet_red(r)]   # #3835: a quiet red (P1 no_play) is on the page, not an alarm input; ids only, no value: the input of the red ladder (G11)
    state["checks"] = {id: worst([r["c"] for r in results if r["id"] == id]) for id in {r["id"] for r in results}}
    jsave(d / "state.json", state); jsave(d / "coverage.json", cov); jsave(d / "conclusions.json", conclusions); jsave(d / "page.json", page)
    return {"results": results, "conclusions": conclusions, "page": page, "alarms": [alarm_text(r) for r in results if r["c"] == "r" and not quiet_red(r)], "new_sessions": new}

def put_page(page, week=None, key=None, site=None, home=None):
    """PUT the page json to the Worker with the PARENT key (the read token cannot write). -> http status or 0. Never raises, never prints the key."""
    key = key or ((Path(home or HOME) / "diag.key").read_text(encoding="utf-8").strip() if (Path(home or HOME) / "diag.key").is_file() else "")
    if not key: return 0
    url = (site or playlog.SITE) + "/api/log/health" + (f"?week={week}" if week else "")
    req = urllib.request.Request(url, data=json.dumps(page, ensure_ascii=False).encode("utf-8"), method="PUT",
                                 headers={"x-admin-key": key, "content-type": "application/json", "user-agent": "oren-game-health"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status
    except OSError as e: return getattr(e, "code", 0) or 0

def main(argv):
    if argv[:1] == ["--calibrate"]:
        d = GS.folder(HOME)
        for k, v in sorted(calibrate(GS.read_rows(d / "rollup.jsonl"), GS.read_rows(d / "sessions.jsonl")).items()): print(k, v)
        return 0
    if argv[:1] == ["--replay"] and len(argv) == 2:
        try: ev = json.loads((HOME / "playlog" / f"{argv[1]}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): print("no stored day (run tools/playlog.py day first)"); return 2
        diff = replay(ev, int(time.time() * 1000)); print("\n".join(diff) or "no difference"); return 1 if diff else 0
    print(__doc__); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
