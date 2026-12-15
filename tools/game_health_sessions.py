#!/usr/bin/env python3
"""#1069 game health (G3): the per-session analyzer. ZERO tokens. READS play data, so it may never write GitHub (STRICT in tools/test_no_playdata_to_github.py, #786).

A session is FINISHED when it has an `se` event, or 30 minutes passed with no event. Every newly finished (and not automated) session gives
  * ONE row in HOME/game_health/sessions.jsonl   {sid, day, ts, dev, os, br, net, dur_s, screens, mis_*, q, ans_*, help, idle, silent_waits, errs, retries, ..., flags}
  * rollup rows in HOME/game_health/rollup.jsonl one per (sid, kind, id): kd 'scr' (screen), 'mis' (mission), 'err' (error signature), 'voice' (sentence id)
    with the counters the checks need (K1-K4, C4, N4, E1-E3): see `bucket`.
Both files are private (the folder is `.gitignore`d, outside the repo by default) and keep 400 days. Re-running on the same events adds nothing (a sid is written once).
The grouping of events into sessions is playlog.sessions(), the same code summary() uses (docs/design/1069-game-health.md section 7)."""
import hashlib, json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import playlog

FINISH_GAP_MS = 30 * 60 * 1000       # a session with no event for this long is over
BOUNCE_MS = 10_000                   # A -> B -> A within this long counts as a bounce
DEAD_TAP_MS = 1_500                  # a tap with no screen / answer / voice / mission event this soon did nothing
EXIT_MS = 60_000                     # an exit (next screen) within this long after entering is not a dead end
SHORT_S = 60                         # a session shorter than this with no mission is `short`
KEEP_MS = 400 * 86400 * 1000
RESPONSES = ("scr", "ans", "au", "mis")
DEAD_TAP_RULE = 2                    # #4185 version of the dead-tap rule; rollup rows carry it (`dtv`), older rows' dead_taps are not used (game_health.totals)
CHOICE_ONLY = ("button.sdp", "button.sw", "button.tbtn", "button.lg")   # #4185 taps that only change a choice (sound only, nothing logged): sudoku pictures, pixel colours and tools, logic-grid legend

def sig(e):
    """E1 signature: hash(at + first 60 chars of msg)."""
    return hashlib.sha1((str(e.get("at", "")) + str(e.get("msg", ""))[:60]).encode("utf-8")).hexdigest()[:8]

def day_of(ms): return time.strftime("%Y-%m-%d", time.localtime(ms / 1000))

def finished(L, now):
    return any(e.get("k") == "se" for e in L) or now - L[-1].get("t", 0) >= FINISH_GAP_MS

def silent(L):
    """Voice waits that never got a voice: a fail / missing that no later `play` answered. -> [(sentence id, screen id), ...] one per silent wait."""
    out, pend = [], None
    for e in L:
        if e.get("k") != "au": continue
        if e.get("ev") in ("fail", "missing"):
            if pend is not None: out.append(pend)
            pend = (str(e.get("sn", "?")), str(e.get("s", "?")))
        elif e.get("ev") == "play": pend = None
    if pend is not None: out.append(pend)
    return out

def bucket(b, kd, id):
    return b.setdefault((kd, id), {"kd": kd, "id": id, "n": 0, "q": 0, "wrong": 0, "idle": 0, "dead_taps": 0, "first_n": 0, "first_ok": 0,
                                   "done": 0, "skip": 0, "left": 0, "dead": 0, "bounce": 0, "dtv": DEAD_TAP_RULE})

def analyze_session(sid, L, dead_ends=()):
    """One session's events (oldest first) -> (row, rollup rows). Pure."""
    ss = next((e for e in L if e.get("k") == "ss"), None)
    count = lambda k: sum(1 for e in L if e.get("k") == k)
    se = next((e for e in L if e.get("k") == "se"), None)
    t0, t1 = L[0].get("t", 0), L[-1].get("t", 0)
    ans = [e for e in L if e.get("k") == "ans"]
    scrs = [e for e in L if e.get("k") == "scr"]
    B = {}
    flags = []
    # per question: wrong answers beyond the 2nd in a row, the first answer, idle runs
    run, first, q_seen, idle_run, stuck = {}, set(), set(), {}, False
    for e in L:
        k, s, m = e.get("k"), e.get("s"), e.get("m")
        targets = [x for x in (("scr", s) if s else None, ("mis", m) if m else None) if x]
        if k == "q":
            q_seen.add(e.get("q"))
            for kd, id in targets: bucket(B, kd, id)["q"] += 1
        elif k == "ans":
            q = e.get("q")
            for kd, id in targets:
                if q not in first: b = bucket(B, kd, id); b["first_n"] += 1; b["first_ok"] += 1 if e.get("ok") else 0
            first.add(q)
            run[q] = 0 if e.get("ok") else run.get(q, 0) + 1
            idle_run[q] = 0
            if not e.get("ok") and run[q] > 2:
                for kd, id in targets: bucket(B, kd, id)["wrong"] += 1
        elif k == "idle":
            q = e.get("q"); idle_run[q] = idle_run.get(q, 0) + 1
            if idle_run[q] >= 2: stuck = True
            for kd, id in targets: bucket(B, kd, id)["idle"] += 1
        elif k == "mis" and m: bucket(B, "mis", m)["n"] += 1
        elif k == "mleft" and m.startswith("arc-"): pass   # #3122 an arcade round left early is no mission left
        elif k in ("mdone", "mskip", "mleft") and m: bucket(B, "mis", m)[{"mdone": "done", "mskip": "skip", "mleft": "left"}[k]] += 1
        elif k == "scr" and s: bucket(B, "scr", s)["n"] += 1
    for x, e in enumerate(L):
        if e.get("k") != "tap" or e.get("tg") in CHOICE_ONLY: continue
        # #4185 a response logged in the same millisecond AFTER the tap (later in the list) counts; one logged before it does not
        if not any(f.get("k") in RESPONSES and (f.get("t", 0) > e.get("t", 0) or (f.get("t", 0) == e.get("t", 0) and y > x)) and f.get("t", 0) - e.get("t", 0) <= DEAD_TAP_MS
                   for y, f in enumerate(L)):
            for kd, id in [x for x in (("scr", e.get("s")) if e.get("s") else None, ("mis", e.get("m")) if e.get("m") else None) if x]: bucket(B, kd, id)["dead_taps"] += 1
    # dead ends (C4): no exit within 60 s and (the session ended there, or two idles with no exit)
    for x, e in enumerate(scrs):
        nxt = scrs[x + 1] if x + 1 < len(scrs) else None
        seg_end = nxt["t"] if nxt else float("inf")
        idles = sum(1 for f in L if f.get("k") == "idle" and e["t"] < f.get("t", 0) < seg_end)
        exited = nxt is not None and nxt["t"] - e["t"] <= EXIT_MS
        if not exited and (nxt is None or idles >= 2): bucket(B, "scr", e.get("s", "?"))["dead"] += 1
    # bounce (K4): A -> B -> A within 10 s, at least twice in the session
    pats = {}
    for x in range(len(scrs) - 2):
        a, b, c = scrs[x], scrs[x + 1], scrs[x + 2]
        if a.get("s") == c.get("s") and a.get("s") != b.get("s") and c["t"] - a["t"] <= BOUNCE_MS: pats[a.get("s")] = pats.get(a.get("s"), 0) + 1
    for s_, n in pats.items():
        if n >= 2: bucket(B, "scr", s_)["bounce"] = 1
    # errors (E1, E4): one row per (screen, signature)
    for e in L:
        if e.get("k") != "err": continue
        id_ = e.get("s") or "?"; sg = sig(e)
        b = B.setdefault(("err", id_, sg), {"kd": "err", "id": id_, "sig": sg, "n": 0, "img": 1 if e.get("rs") == "img" else 0}); b["n"] += 1
    wait_ids = silent(L)
    for sn, sc in wait_ids:
        b = B.setdefault(("voice", sn), {"kd": "voice", "id": sn, "s": sc, "n": 0}); b["n"] += 1
    errs = count("err")
    if errs: flags.append("error")
    if wait_ids: flags.append("silent_voice")
    if stuck: flags.append("stuck")
    if any(n >= 2 for n in pats.values()): flags.append("bounce")
    last_scr = scrs[-1].get("s") if scrs else None
    if last_scr is not None and last_scr in set(dead_ends): flags.append("dead_end")
    dur = int(se.get("dur", 0)) if se and se.get("dur") else round((t1 - t0) / 1000)
    if dur < SHORT_S and not count("mis"): flags.append("short")
    plays = sum(1 for e in L if e.get("k") == "au" and e.get("ev") == "play")
    fails = sum(1 for e in L if e.get("k") == "retry" and e.get("what") in ("save", "voice")) + \
            sum(1 for e in L if e.get("k") == "sync" and (e.get("n") or 0) > 0) + \
            sum(1 for e in L if e.get("k") == "au" and e.get("ev") == "http" and isinstance(e.get("st"), (int, float)) and e["st"] >= 400)
    perf = next((e for e in L if e.get("k") == "perf"), {})
    row = {"sid": sid, "day": day_of(t0), "ts": t0, "dev": playlog.device_class(ss, playlog.played(L)), "os": (ss or {}).get("os", "?"), "br": (ss or {}).get("br", "?"), "net": (ss or {}).get("net", ""),
           "dur_s": dur, "screens": len(scrs), "mis_started": count("mis"), "mis_done": count("mdone"), "mis_skip": count("mskip"), "mis_left": sum(1 for e in L if e.get("k") == "mleft" and not str(e.get("m", "")).startswith("arc-")),
           "q": count("q"), "ans_ok": sum(1 for e in ans if e.get("ok")), "ans_wrong": sum(1 for e in ans if not e.get("ok")), "help": count("help"), "idle": count("idle"),
           "silent_waits": len(wait_ids), "errs": errs, "retries": count("retry"), "played": plays, "fails": fails,
           "save_fail": max([e.get("n", 0) for e in L if e.get("k") == "retry" and e.get("what") == "save"] or [0]),
           "img_errs": sum(1 for e in L if e.get("k") == "err" and e.get("rs") == "img"), "load": perf.get("load"), "ttfb": perf.get("ttfb"),
           "lvs": sorted({str(e["lv"]) for e in L if e.get("k") == "mis" and e.get("lv")})[:80],
           "lf": [e["ms"] for e in L if e.get("k") == "lf" and isinstance(e.get("ms"), (int, float))][:50], "flags": flags}
    roll = [{"sid": sid, "day": row["day"], "ts": t0, "dev": row["dev"], **b} for b in B.values()]
    return row, roll

def analyze(ev, now, dead_ends=()):
    """Pure: events -> {sessions: [row], rollup: [row]} for every FINISHED, non-automated session."""
    skip = playlog.automated(ev) | playlog.adults(ev)   # #3388 adult try-outs are not the kid's
    out = {"sessions": [], "rollup": []}
    for sid, L in sorted(playlog.sessions(ev).items(), key=lambda x: x[1][0].get("t", 0)):
        if sid in skip or not finished(L, now): continue
        row, roll = analyze_session(sid, L, dead_ends)
        out["sessions"].append(row); out["rollup"] += roll
    return out

# ---------- the private store ----------
def folder(home):
    d = Path(home) / "game_health"; d.mkdir(parents=True, exist_ok=True)
    try: os.chmod(d, 0o700)
    except OSError: pass
    return d

def read_rows(p):
    out = []
    try: lines = Path(p).read_text(encoding="utf-8").splitlines()
    except OSError: return out
    for l in lines:
        try: out.append(json.loads(l))
        except ValueError: continue
    return out

def write_rows(p, rows): Path(p).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")

def update_store(home, ev, now, dead_ends=()):
    """Appends the rows of the sessions that finished since the last run (a sid is written once) and prunes both files to 400 days. -> {new: n}."""
    d = folder(home)
    old = read_rows(d / "sessions.jsonl"); have = {r.get("sid") for r in old}
    res = analyze(ev, now, dead_ends)
    new = [r for r in res["sessions"] if r["sid"] not in have]
    fresh = {r["sid"] for r in new}
    roll = read_rows(d / "rollup.jsonl")
    keep = lambda rows: [r for r in rows if r.get("ts", now) >= now - KEEP_MS]
    write_rows(d / "sessions.jsonl", keep(old + new))
    write_rows(d / "rollup.jsonl", keep(roll + [r for r in res["rollup"] if r["sid"] in fresh]))
    return {"new": len(new)}
