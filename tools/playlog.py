#!/usr/bin/env python3
"""#641 play log for debugging: download every game event of one day and print a short summary.

  python3 tools/playlog.py day 2026-11-27 [--all] [--by worker|review|tester|retro|other]

#5974 --by says what started the read; the site counts reads per starter. A test never reads (runner/testguard.py).

#1455 automated sessions (session start has auto:1: tour, preview, desktop checks) are left out of the summary unless --all; the day file keeps every event.

#730 the summary ends with one line per mission: done / skip / left (events mdone, mskip, mleft).
#839 the path line (how the path was built, each step with its source) and the via of a mission opened from inside another one.
#838 then the day's end screens in time order: path finished (pathend), time is up (timeup).
#1187 the summary ends with the clip report: the clip events (wait = time before the clip started, exp = expected length, real = played length) grouped by browser, with the late and the short ones and the voice failures counted (counts only, read-only).

#1567 cloud sessions: the read key is a network secret of the cloud environment (host oren-game.pages.dev, header x-admin-key); the proxy adds it, so no local key is needed there.
Local keys: LOG_READ_KEY from the job environment first, then LOG_READ_KEY from the local .env at the repo root, then the parent key from ~/.oren/diag.key.
The events go to ~/.oren/playlog/<day>.json: private, outside
the repo (the repo is public, never commit or post raw events). The day is the PC's local day. Paging: /api/log/raw,
5000 events a page, oldest first (from/to/after), until next is null; a day read before asks only for the newer rows (since, #5092).
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent / "runner"))
import testguard
import job_reason

SITE = os.environ.get("OREN_SITE", "https://oren-game.pages.dev")
HOME = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")
ENV = Path(os.environ.get("OREN_ENV") or Path(__file__).resolve().parents[1] / ".env")
PAGE, MAX_PAGES = 5000, 400
STARTERS = ("worker", "review", "tester", "retro", "other")   # #5974 what started a read; the same list as rawCaller in the site worker


LABEL_FROM = "2026-12-02"   # #1677 rows before this date keep their old stored label; the class below is computed on read, no row is rewritten

def zoomed_out(ss):
    """#3387 a page bigger than its screen, or a pixel ratio under 1: the browser is zoomed out (zoom normal otherwise)."""
    n = lambda k: ss.get(k) if isinstance(ss.get(k), (int, float)) else 0
    return bool((n("dpr") and n("dpr") < 1) or (n("scw") and n("vw") > n("scw")) or (n("sch") and n("vh") > n("sch")))

def played(L):
    """#3387 a session with a mission, question or answer is a real person (a probe is a handful of events with none)."""
    return any(e.get("k") in ("mis", "q", "ans") for e in L)

def spoofed(ss, real=False):
    """#2173 a session start whose user agent says Windows or Mac while navigator.platform says Linux: a scripted browser with a made-up user agent
    (no auto flag), never a family device. Android and a real Linux PC (os Linux) are not matched; an old row with no platform is not matched."""
    if not ss: return False
    plat, os_ = str(ss.get("plat") or ""), ss.get("os")
    if os_ in ("Windows", "Mac") and plat.startswith("Linux"): return True
    if os_ in ("Android", "iOS") and "x86" in plat: return True   # #3130 a monitoring probe: a phone user agent on an x86 platform (a real phone is arm, an iPhone says iPhone)
    if os_ in ("Windows", "Linux", "ChromeOS", "Mac") and not real:   # #3130 a scripted browser: the viewport is larger than the screen; #3387 not when the session played (real) or a zoom explains it (pixel ratio under 1, touch screen or not)
        dpr = ss.get("dpr")
        if isinstance(dpr, (int, float)) and 0 < dpr < 1: return False
        n = lambda k: ss.get(k) if isinstance(ss.get(k), (int, float)) else 0
        if (n("scw") and n("vw") > n("scw")) or (n("sch") and n("vh") > n("sch")): return True
    return False

def device_class(ss, real=False):
    """#1677 one rule for the device kind of a session-start row: automated | PC | phone | tablet | unknown."""
    if not ss: return "unknown"
    if ss.get("auto") or spoofed(ss, real): return "automated"
    os_ = ss.get("os", "")
    sc = [x for x in (ss.get("scw"), ss.get("sch")) if isinstance(x, (int, float)) and x > 0]
    short = min(sc) if sc else 0
    dpr = ss.get("dpr") or 1
    if os_ in ("Android", "iOS"):
        if short and short < 600 and dpr >= 2: return "phone"
        if short >= 600: return "tablet"
        return "unknown"
    if os_ in ("Windows", "Linux", "ChromeOS", "Mac"): return "PC"
    return "unknown"

def read_token():
    """LOG_READ_KEY for local jobs, from their environment or the local .env."""
    k = os.environ.get("LOG_READ_KEY", "").strip()
    if k: return k
    try: lines = ENV.read_text(encoding="utf-8").splitlines()
    except OSError: return ""
    for line in lines:
        m = re.match(r"\s*(?:export\s+)?LOG_READ_KEY\s*=\s*(.*)$", line)
        if m: return m[1].strip().strip("\"'")
    return ""


def day_read_key():
    """Prefer LOG_READ_KEY, then fall back to the private parent key file."""
    key = read_token()
    parent_key = HOME / "diag.key"
    if not key and parent_key.is_file():
        return parent_key.read_text(encoding="utf-8").strip()
    return key


def day_range(day):
    """'YYYY-MM-DD' -> (from_ms, to_ms) of that local day (DST-safe)."""
    t = time.strptime(day, "%Y-%m-%d")
    a = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
    b = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + 1, 0, 0, 0, 0, 0, -1))
    return int(a * 1000), int(b * 1000)


def fetch_new(get, frm, to, since):
    """get(params) -> {ev, next, top}. Every event from..to, page after page, oldest first, only of the rows that arrived after row id `since` (0 = all, #4886) -> (events, top). top = the newest row id read, to pass as since next time;
    None when the site does not know since (an older worker): the events are then the whole window."""
    out, cur, top = [], None, since
    for _ in range(MAX_PAGES):
        q = {"from": frm, "to": to, "n": PAGE, "since": since}
        if cur: q["after"] = cur
        j = get(q)
        out += j.get("ev") or []
        t = j.get("top")
        top = max(top, t) if isinstance(t, int) and top is not None else None
        cur = j.get("next")
        if not cur: return out, top
    raise RuntimeError(f"more than {MAX_PAGES} pages")


def starter(by=None):
    """#5974 what started this read, only ever a name of STARTERS."""
    return by if by in STARTERS else "other"


def http_get(key, who="playlog", by=None):
    ua = f"game-{who}/{'pc' if key and key != os.environ.get('LOG_READ_KEY', '').strip() else 'cloud'}/{starter(by)}"   # (#5260) a key from the environment is a cloud session's (#715). #5391 the server counts raw log reads per caller: which script, with a key saved on the machine (pc) or not (cloud)
    def get(q):
        testguard.play_read()   # #5974
        req = urllib.request.Request(SITE + "/api/log/raw?" + urllib.parse.urlencode(q),
                                     headers=({"x-admin-key": key} if key else {}) | {"user-agent": ua})   # #1567 no key: the cloud proxy adds the network-secret header
        with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read().decode("utf-8"))
    return get


VIA = ('stories-list', 'feel', 'topic-card')   # #839 missions opened from inside another one


def hm(t): return time.strftime("%H:%M:%S", time.localtime(t / 1000))


def automated(ev):
    """#1455 the session ids whose session-start event carries auto:1 (tour, PR preview, desktop checks, tests).
    #1604 also any session with an event marked bot:1 (every event of an automated page has it), so a lost session start cannot unmark it.
    (auto:1 on a mission event only means the game picked the mission, so it is not looked at here.)"""
    #2173 also a session start with a spoofed user agent (spoofed()).
    real = {sid for sid, L in sessions(ev).items() if played(L)}   # #3387
    return {e.get("sid", "?") for e in ev if (e.get("k") == "ss" and (e.get("auto") or spoofed(e, e.get("sid", "?") in real))) or e.get("bot")}


def adults(ev):
    """#3388 the session ids of an adult try-out: any event marked ad:1 (the parent switch "I am trying the game" was on; every event carries it while it is on,
    so a switch turned on mid-session marks the whole session). The mark changes only the log, never the save."""
    return {e.get("sid", "?") for e in ev if e.get("ad")}


def pointer_share(L):
    """#3388 the share of touch / mouse / pen among the taps of one session that carry a pointer kind (old taps have none): 'touch 50% mouse 25% pen 25%' or ''."""
    c = {}
    for e in L:
        if e.get("k") == "tap" and e.get("pt") in ("touch", "mouse", "pen"): c[e["pt"]] = c.get(e["pt"], 0) + 1
    n = sum(c.values())
    return " ".join(f"{k} {round(100 * c[k] / n)}%" for k in ("touch", "mouse", "pen") if k in c) if n else ""


LATE_WAIT_MS = 2000    # #1187 a clip that started this long (or longer) after it was asked for is late
SHORT_RATIO = 0.75     # #1187 a clip whose real length is under this share of the expected length was cut short (exp -1 = unknown, never short)


def clip_report(ev, include_auto=False):
    """#1187 Pure: clip events of the day -> lines, one per browser family (Edge, Chrome, ... from the session-start row):
    clips, late (wait >= LATE_WAIT_MS), short (real < SHORT_RATIO x exp) and voice failures (au fail/missing). Counts only, no ids.
    Automated sessions are left out unless include_auto (like summary). No clip event at all -> no lines.
    #1715 a clip stopped before its end (hush, error/timeout, a newer line) writes its clip event with cut:1; the line ends with the cut count."""
    skip = set() if include_auto else automated(ev) | adults(ev)   # #3388 adult try-out clips are not the kid's
    ev = [e for e in ev if e.get("sid", "?") not in skip]
    br = {}
    for e in ev:
        if e.get("k") == "ss": br[e.get("sid", "?")] = (str(e.get("br") or "").split() or ["other"])[0]
    G = {}
    for e in ev:
        k = e.get("k")
        if k not in ("clip", "au"): continue
        g = G.setdefault(br.get(e.get("sid", "?"), "unknown"), {"clips": 0, "late": 0, "short": 0, "fail": 0, "cut": 0})
        if k == "au":
            if e.get("ev") in ("fail", "missing"): g["fail"] += 1
            continue
        g["clips"] += 1
        if e.get("cut"): g["cut"] += 1   # #1715 stopped before its end
        wait, exp, real = e.get("wait"), e.get("exp"), e.get("real")
        if isinstance(wait, (int, float)) and wait >= LATE_WAIT_MS: g["late"] += 1
        if isinstance(exp, (int, float)) and isinstance(real, (int, float)) and exp > 0 and real < SHORT_RATIO * exp and not e.get("cut"): g["short"] += 1
    if not any(g["clips"] for g in G.values()): return []
    G = {b: g for b, g in G.items() if g["clips"] or g["fail"]}
    return [f"clips by browser (late = wait {LATE_WAIT_MS // 1000} s or more, short = real under {round(SHORT_RATIO * 100)}% of expected)"] + \
           [f"  {b}: {g['clips']} clips, {g['late']} late, {g['short']} short, {g['fail']} voice fail, {g['cut']} cut" for b, g in sorted(G.items())]


def sessions(ev):
    """#1069 (G3) Pure: the events grouped by session id -> {sid: [events, oldest first by (t, i)]}. summary() and the game-health analyzer share this one grouping."""
    S = {}
    for e in ev: S.setdefault(e.get("sid", "?"), []).append(e)
    for L in S.values(): L.sort(key=lambda e: (e.get("t", 0), e.get("i", 0)))
    return S


def parent_only(L):
    """#3130 a session that only showed the parent screen: it has a scr to sPar and no mission, question or answer."""
    return any(e.get("k") == "scr" and e.get("s") == "sPar" for e in L) and not any(e.get("k") in ("mis", "q", "ans") for e in L)


def has_end(L):
    """#3130 a session shows an end when it has a hidden event (vis v 0) or a day end (pathend, timeup); none = the PC may be closed or asleep."""
    return any((e.get("k") == "vis" and not e.get("v")) or e.get("k") in ("pathend", "timeup") for e in L)


def typing_counts(ev):
    """#3176 per-day typing lesson counts: UNIQUE run ids that opened, started, finished (a repeated event of one run counts once). Ids and kinds only, never typed text."""
    c = {"open": set(), "start": set(), "finish": set()}
    for e in ev:
        k = {"tyopen": "open", "tystart": "start", "tyfin": "finish"}.get(e.get("k"))
        if k and e.get("rid"): c[k].add(e["rid"])
    return {k: len(v) for k, v in c.items()}


PMARK_KINDS = ("bored", "lost", "loved")


def pmark_counts(ev):
    """#4256 parent watch-along marks (#1080): {activity (ks): {bored, lost, loved: n}}. A mark with a missing or unknown w or ks is skipped. Counts stay in the private data folder (#786)."""
    c = {}
    for e in ev:
        if e.get("k") != "pmark": continue
        w, ks = e.get("w"), e.get("ks")
        if w not in PMARK_KINDS or not ks or not isinstance(ks, str): continue
        c.setdefault(ks, dict.fromkeys(PMARK_KINDS, 0))[w] += 1
    return c


def summary(ev, include_auto=False):
    """Pure: the events of a day -> summary lines (sessions, missions in order with time on screen, questions,
    silent voice waits, repeats). Counts and ids only. #1455 automated sessions are left out (one line says how many) unless include_auto."""
    skip = set() if include_auto else automated(ev)
    ad = set() if include_auto else adults(ev) - skip   # #3388 adult try-outs are left out of the kid's counts too (one line says how many)
    n_ad = len(ad)
    n_skip = len(skip)
    skip = skip | ad
    if skip: ev = [e for e in ev if e.get("sid", "?") not in skip]
    S = sessions(ev)
    n_par = sum(1 for L in S.values() if parent_only(L))
    lines = [f"{len(ev)} events, {len(S)} sessions" + (f" ({len(S) - n_par} play, {n_par} parent only)" if n_par else "")
             + (f" ({n_skip} automated skipped, --all shows them)" if n_skip else "")
             + (f" ({n_ad} adult try-out skipped, --all shows them)" if n_ad else "")]
    waits, qn, right, wrong = [], 0, 0, 0
    for sid, L in sorted(S.items(), key=lambda x: x[1][0].get("t", 0)):
        ss = next((e for e in L if e.get("k") == "ss"), None)
        dev = (f"{device_class(ss, played(L))} {ss.get('os', '?')} {ss.get('br', '?')} screen {ss.get('scw', '?')}x{ss.get('sch', '?')} "
               f"view {ss.get('vw', '?')}x{ss.get('vh', '?')} " + ("zoomed out" if zoomed_out(ss) else "zoom normal")) if ss else "no device event"
        if parent_only(L): dev += " parent only (not play)"   # #3130
        if not has_end(L): dev += " no end seen"   # #3130
        ps = pointer_share(L)
        if ps: dev += f" taps {ps}"   # #3388
        lines.append(f"session {sid} {hm(L[0]['t'])}-{hm(L[-1]['t'])}, {len(L)} events, {dev}")
        mis = [x for x, e in enumerate(L) if e.get("k") == "mis"]
        seen, qs = {}, {}
        for x in mis:
            e, end = L[x], L[-1]["t"]
            for f in L[x + 1:]:
                if f.get("k") == "mis" or (f.get("k") == "scr" and f["t"] - e["t"] > 1000): end = f["t"]; break
            why = ("auto" if e.get("auto") else f"via {e['via']}, tap {e['tg']}" if e.get("via") in VIA and e.get("tg") else f"via {e['via']}" if e.get("via") in VIA
                   else f"tap {e.get('tg', '?')} on {e.get('via', '?')}" if e.get("tg") else "?")
            seen[e.get("m")] = seen.get(e.get("m"), 0) + 1
            lines.append(f"  {hm(e['t'])} mission {e.get('m', '?')} {round((end - e['t']) / 1000)} s ({why})")
        for e in L:   # #839 how the daily path was built: domain, then each step with the rule that put it there
            if e.get("k") == "path":
                ps = [e[f"p{i}"] for i in range(12) if f"p{i}" in e]
                lines.append(f"  {hm(e['t'])} path {e.get('dm', '?')}, {e.get('n', len(ps))} steps: " + ", ".join(ps))
        miss = None
        for e in L:
            k = e.get("k")
            if k == "q": qn += 1; qs[e.get("q")] = qs.get(e.get("q"), 0) + 1
            elif k == "ans":
                if e.get("ok"): right += 1
                else: wrong += 1
            elif k == "au" and e.get("ev") in ("fail", "missing") and miss is None: miss = e
            elif k == "au" and e.get("ev") == "play" and miss is not None:
                waits.append((sid, miss, e["t"] - miss["t"])); miss = None
        if miss is not None: waits.append((sid, miss, None))
        rep = [f"{m} x{n}" for m, n in seen.items() if n > 1] + [f"question {q} x{n}" for q, n in qs.items() if n > 1]
        if rep: lines.append("  repeats: " + ", ".join(rep))
    lines.append(f"questions {qn}, right {right}, wrong {wrong}")
    ends = {}
    for e in ev:
        k = {"mdone": 0, "mskip": 1, "mleft": 2}.get(e.get("k"))
        if k is not None: ends.setdefault(e.get("m", "?"), [0, 0, 0])[k] += 1
    if ends:
        lines.append("mission ends (done/skip/left)")
        for m, (d, s_, l) in sorted(ends.items()): lines.append(f"  {m}: done {d}, skip {s_}, left {l}")
    if any(e.get("k") in ("tyopen", "tystart", "tyfin") for e in ev):   # #3176
        t = typing_counts(ev); lines.append(f"typing lesson: opens {t['open']}, starts {t['start']}, finishes {t['finish']}")
    lv = {}   # #3122 why a mission, a chess game or an arcade round was left (mleft, cgame leave); old events with no reason = unknown
    for e in ev:
        if e.get("k") == "mleft" or (e.get("k") == "cgame" and e.get("a") == "leave"):
            w = str(e.get("why") or "unknown"); lv[w] = lv.get(w, 0) + 1
    if lv: lines.append("leaves by reason: " + ", ".join(f"{w} {n}" for w, n in sorted(lv.items())))
    hk = {}   # #3129 chess hints per kind (hk: l look, i idea, a answer, u automatic answer, g game hint); rows from before the field = unknown
    for e in ev:
        if e.get("k") == "chint":
            w = str(e.get("hk") or "unknown"); hk[w] = hk.get(w, 0) + 1
    if hk: lines.append("chess hints by kind: " + ", ".join(f"{w} {n}" for w, n in sorted(hk.items())))
    arc = {}   # #1728 arcade time per game: the seconds of every round end (mdone / mskip / mleft of an arc-* mission), the rounds and the best score
    for e in ev:
        m = str(e.get("m", ""))
        if e.get("k") in ("mdone", "mskip", "mleft") and m.startswith("arc-"):
            a = arc.setdefault(m, [0, 0, 0]); a[0] += 1; a[1] += int(e.get("sec") or 0); a[2] = max(a[2], int(e.get("sc") or 0))
    if arc:
        lines.append("arcade minutes per game")
        for m, (n, sec, best) in sorted(arc.items()): lines.append(f"  {m}: {n} rounds, {round(sec / 60)} min ({sec} s), best score {best}")
    pm = pmark_counts(ev)   # #4256
    if pm:
        lines.append("parent marks (bored/lost/loved)")
        for ks, n in sorted(pm.items()): lines.append(f"  {ks}: " + ", ".join(f"{w} {n[w]}" for w in PMARK_KINDS))
    ends2 = sorted((e for e in ev if e.get("k") in ("pathend", "timeup")), key=lambda e: (e.get("t", 0), e.get("i", 0)))
    if ends2:
        lines.append("day ends")
        for e in ends2:
            lines.append(f"  {hm(e['t'])} path finished, {e.get('n', '?')} of {e.get('len', '?')} missions done" if e["k"] == "pathend"
                         else f"  {hm(e['t'])} time is up ({e.get('kind', '?')})")
    lines.append(f"device label: one rule since {LABEL_FROM}, computed when read, stored rows unchanged")
    lines.append(f"silent voice waits {len(waits)}")
    for sid, e, ms in waits:
        lines.append(f"  {hm(e['t'])} {sid} {e.get('why', e.get('ev'))} sentence {e.get('sn', '?')}: "
                     + (f"{ms / 1000:.1f} s until the next voice" if ms is not None else "no voice after it"))
    lines += clip_report(ev, include_auto)   # #1187
    return lines


def merge(old, new):
    """#1059 union of the local and the fetched events by (sid, i), oldest first: a smaller or empty fetch never drops a local event."""
    seen, out = set(), []
    for e in list(new) + list(old):
        k = (e.get("sid"), e.get("i")) if "sid" in e and "i" in e else json.dumps(e, sort_keys=True)
        if k in seen: continue
        seen.add(k); out.append(e)
    out.sort(key=lambda e: e.get("t", 0))
    return out


def fetch_day(get, day):
    """The day's events through the private copy ~/.oren/playlog/<day>.json, merged with it (#1059) -> (path, events, fetched, local count before, whole).
    #5092 D1 rows_read: <day>.top keeps the newest row id read and its site (#5085: another site's ids mean nothing), so only the first read of a day is whole; the next ones ask for the newer rows only.
    No readable copy = a whole read. The copy is written before its .top, so a cut run reads a row again and never skips one."""
    d = HOME / "playlog"; p, tp = d / f"{day}.json", d / f"{day}.top"
    try: old = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): old = None
    try: n, site = tp.read_text(encoding="utf-8").split(); since = int(n) if isinstance(old, list) and site == SITE else 0
    except (OSError, ValueError): since = 0
    if not isinstance(old, list): old = []
    ev, top = fetch_new(get, *day_range(day), since)
    d.mkdir(parents=True, exist_ok=True)
    try: os.chmod(d, 0o700)
    except OSError: pass
    merged = merge(old, ev) if old else ev
    p.write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
    if top is not None: tp.write_text(f"{top} {SITE}", encoding="utf-8")
    return p, merged, len(ev), len(old), not since


def main(argv, get=None):
    inc = "--all" in argv; argv = [a for a in argv if a != "--all"]; by = None
    if "--by" in argv:
        i = argv.index("--by"); by = "".join(argv[i + 1:i + 2]); del argv[i:i + 2]
        if by not in STARTERS: print("--by takes one of: " + ", ".join(STARTERS)); return 2
    if len(argv) != 2 or argv[0] != "day":
        print("usage: playlog.py day YYYY-MM-DD [--all] [--by " + "|".join(STARTERS) + "]   (--all: also the automated sessions, #1455; --by: what started the read, #5974)"); return 2
    day = argv[1]
    try: day_range(day)
    except ValueError: print("bad day, use YYYY-MM-DD"); return 2
    if get is None:
        key = day_read_key()
        get = http_get(key, by=by)   # #1567 no local key: send none, the cloud proxy adds the read key (network secret for oren-game.pages.dev)
    else: key = "x"
    try: p, merged, n_new, n_old, whole = fetch_day(get, day)
    except testguard.PlayReadBlocked as e:
        print(e); job_reason.say("read failed")   # #6441
        return 1
    except (OSError, ValueError, RuntimeError) as e:   # HTTPError/URLError are OSErrors; the URL and key are not printed
        if getattr(e, "code", 0) == 401 and not key:
            print(f"cloud log key missing (no network secret for oren-game.pages.dev; on the PC: put LOG_READ_KEY in {ENV} or the admin key in {HOME / 'diag.key'})"); job_reason.say("no key"); return 2
        if getattr(e, "code", 0) == 429: job_reason.say("read failed"); print("download failed: 429, the daily limit of cloud reads of days over 3 days old is used up (#5974); do not try again today"); return 1
        job_reason.say("read failed"); print(f"download failed: {getattr(e, 'code', '') or type(e).__name__}"); return 1
    for line in summary(merged, inc): print(line)
    if whole and n_new < n_old:
        print(f"server returned {n_new} events, local copy has {n_old}: kept the local events (merged by id)")
    print(f"saved {len(merged)} events to {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
