"""#641 tools/playlog.py: paging, the day file, the summary. Run: python3 tools/test_playlog.py"""
import urllib.error, io, json, os, re, sys, tempfile, contextlib
from pathlib import Path
HOME = tempfile.mkdtemp(prefix="oren-home-"); os.environ["OREN_HOME"] = HOME
os.environ["OREN_ENV"] = os.path.join(HOME, "no.env")   # #675: off unless a test writes it
sys.path.insert(0, str(Path(__file__).resolve().parent))
import playlog as P

fails = []
def ok(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {info}" if info and not cond else ""))
    if not cond: fails.append(name)

frm, to = P.day_range("2026-11-27")
ok("day_range: one local day", (to - frm) // 3600000 in (23, 24, 25), str(to - frm))

T = frm + 3600000
EV = [{"sid": "s1", "i": 1, "t": T, "k": "ss", "dev": "tablet", "os": "Android", "br": "Chrome 130", "scw": 800, "sch": 1280, "vw": 800, "vh": 1200},
      {"sid": "s1", "i": 2, "t": T + 1000, "k": "mis", "m": "add-0", "tg": "#go", "via": "sMap"},
      {"sid": "s1", "i": 3, "t": T + 2000, "k": "q", "q": "x1"},
      {"sid": "s1", "i": 4, "t": T + 3000, "k": "au", "ev": "fail", "src": "google", "why": "no-audio", "sn": "abc"},
      {"sid": "s1", "i": 5, "t": T + 3100, "k": "au", "ev": "missing", "src": "google", "why": "no-audio", "sn": "abc"},
      {"sid": "s1", "i": 6, "t": T + 7000, "k": "au", "ev": "play", "src": "google"}]
EV += [{"sid": "s1", "i": 7, "t": T + 8000, "k": "ans", "q": "x1", "ok": 1},
       {"sid": "s1", "i": 8, "t": T + 9000, "k": "q", "q": "x1"},
       {"sid": "s1", "i": 9, "t": T + 61000, "k": "mis", "m": "add-0", "auto": 1},
       {"sid": "s1", "i": 10, "t": T + 91000, "k": "tap"}]

# #1677 device class from a session-start row: PC, phone, tablet, automated
def row(**k): return dict({"k": "ss", "dpr": 1, "auto": 0}, **k)
ok("#1677 desktop Windows, no touch -> PC", P.device_class(row(os="Windows", dev="desktop", scw=1920, sch=1080)) == "PC")
ok("#1677 touch Windows laptop (tpc) -> PC, not tablet", P.device_class(row(os="Windows", dev="tablet", tpc=1, scw=1366, sch=768)) == "PC")
ok("#1677 old row: wide touch Linux, no flag -> PC", P.device_class(row(os="Linux", dev="tablet", scw=1280, sch=800)) == "PC")
ok("#1677 Android phone -> phone", P.device_class(row(os="Android", dev="phone", scw=412, sch=915, dpr=2.6)) == "phone")
ok("#1677 iPhone -> phone", P.device_class(row(os="iOS", dev="phone", scw=390, sch=844, dpr=3)) == "phone")
ok("#1677 Android tablet -> tablet", P.device_class(row(os="Android", dev="tablet", scw=800, sch=1280, dpr=2)) == "tablet")
ok("#1677 iPad -> tablet", P.device_class(row(os="iOS", dev="tablet", scw=820, sch=1180, dpr=2)) == "tablet")
ok("#1677 automated session is dropped even with a phone-sized screen", P.device_class(row(os="Linux", dev="phone", scw=390, sch=844, dpr=3, auto=1)) == "automated")
ok("#1677 phone-sized with ratio 1 is not a phone", P.device_class(row(os="Android", dev="phone", scw=400, sch=800, dpr=1)) != "phone")
ok("#1677 no row -> unknown", P.device_class(None) == "unknown")

# a fake /api/log/raw: pages of 3, oldest first, cursor = index of the last event sent
calls = []
def fake(q, page=3):
    calls.append(dict(q)); start = int(q.get("after") or 0)
    sel = [e for e in EV if q["from"] <= e["t"] < q["to"]]
    part = sel[start:start + page]
    return {"ev": part, "next": str(start + page) if start + page < len(sel) else None}

got, _ = P.fetch_new(fake, frm, to, 0)
ok("paging: every event once, in order, page after page", [e["i"] for e in got] == list(range(1, 11)) and len(calls) == 4, str([e["i"] for e in got]))
ok("paging: each call asks for this day only, the next page with after=", all(c["from"] == frm and c["to"] == to for c in calls) and calls[1].get("after") == "3" and "after" not in calls[0])

L = P.summary(got); txt = "\n".join(L)
ok("summary: events and sessions", L[0] == "10 events, 1 sessions", L[0])
ok("summary: the device of the session (os, browser, screen)", "Android Chrome 130 screen 800x1280" in txt, txt)
ok("summary: missions in order with time on screen and why", "mission add-0 60 s (tap #go on sMap)" in txt and "mission add-0 30 s (auto)" in txt, txt)
ok("summary: questions right/wrong", "questions 2, right 1, wrong 0" in txt, txt)
ok("summary: a silent voice wait from the first fail to the next play", "silent voice waits 1" in txt and "sentence abc: 4.0 s until the next voice" in txt, txt)
ok("summary: repeats of a mission and a question", "repeats: add-0 x2, question x1 x2" in txt, txt)

# #5092 D1 rows_read: a day already on this machine is never read whole again: the next read asks only for the rows after the newest one it has (since)
def rows_site(rows, calls, top=True):
    def get(q):
        calls.append(dict(q)); sv = q.get("since")
        R = [r for r in rows if not top or sv is None or r[0] > sv]
        return {"ev": [e for _, L in R for e in L if q["from"] <= e["t"] < q["to"]], "next": None, **({"top": max([sv or 0] + [r[0] for r in R])} if top else {})}
    return get
D5 = "2026-11-20"; T5 = P.day_range(D5)[0] + 3600_000
rows5, c5 = [(7, [{"sid": "d5", "i": 1, "t": T5, "k": "ss"}]), (9, [{"sid": "d5", "i": 2, "t": T5 + 1000, "k": "mis", "m": "add-0"}])], []
g5 = rows_site(rows5, c5)
m1 = P.fetch_day(g5, D5)[1]; rows5.append((12, [{"sid": "d5", "i": 3, "t": T5 + 2000, "k": "tap"}])); m2 = P.fetch_day(g5, D5)[1]; m3 = P.fetch_day(g5, D5)[1]
ok("#5092 the first read of a day is whole, every later read passes since = the newest row it has", [c.get("since") for c in c5] == [0, 9, 12], str(c5))
ok("#5092 the day stays complete: the private copy and the new rows", [len(m1), len(m2), len(m3)] == [2, 3, 3] and [e["i"] for e in m3] == [1, 2, 3], str(m3))
(Path(HOME) / "playlog" / f"{D5}.json").unlink(); c5.clear(); m4 = P.fetch_day(g5, D5)[1]
ok("#5092 the private copy is gone or broken: the day is read whole again, nothing is lost", c5[0]["since"] == 0 and len(m4) == 3, str(c5))
def boom(q): raise OSError("cut")
rows5.append((15, [{"sid": "d5", "i": 4, "t": T5 + 3000, "k": "tap"}]))
try: P.fetch_day(boom, D5)
except OSError: pass
ok("#5092 a failed read moves nothing: the next one still gets the missed row", len(P.fetch_day(g5, D5)[1]) == 4)
D6 = "2026-11-19"; c6 = []; g6 = rows_site([(3, [{"sid": "d6", "i": 1, "t": P.day_range(D6)[0] + 5000, "k": "ss"}])], c6, top=False)
P.fetch_day(g6, D6); ok("#5092 an older worker without top: whole reads, no duplicates", len(P.fetch_day(g6, D6)[1]) == 1 and [c["since"] for c in c6] == [0, 0], str(c6))
# #5085 the newest row id belongs to ONE site: another site (OREN_SITE, its own database) reads the day whole
site0, P.SITE = P.SITE, "https://other.example"; c5.clear(); P.fetch_day(g5, D5); P.fetch_day(g5, D5); P.SITE = site0
ok("#5085 another site's row ids are never used as since", [c["since"] for c in c5] == [0, 15], str(c5))
P.fetch_day(g5, D5)
o5 = io.StringIO()
with contextlib.redirect_stdout(o5): P.main(["day", D5], get=g5)
ok("#5092 main reads through the private copy and does not call a small read a loss", "4 events" in o5.getvalue() and "local copy has" not in o5.getvalue(), o5.getvalue())
import parent_digest as PD
c5.clear(); r5 = PD.run(D5, get=g5, send=lambda t: 1)
ok("#5092 the parent digest shares the copy: no whole read", r5 == "sent" and [c.get("since") for c in c5] == [15], str((r5, c5)))

# #730 mission ends: done/skip/left per mission
E2 = EV + [{"sid": "s1", "i": 11, "t": T + 95000, "k": "mdone", "m": "add-0", "sec": 40},
           {"sid": "s1", "i": 12, "t": T + 96000, "k": "mskip", "m": "add-1", "sec": 5},
           {"sid": "s1", "i": 13, "t": T + 97000, "k": "mleft", "m": "add-1", "sec": 3}]
t2 = "\n".join(P.summary(E2))
ok("#730 summary: done/skip/left per mission", "add-0: done 1, skip 0, left 0" in t2 and "add-1: done 0, skip 1, left 1" in t2, t2)
ok("#730 summary: no end events = no ends block", "mission ends" not in txt)

# #1728 arcade minutes per game (two tower rounds of 17 and 3 min, one mole round): minutes, rounds, best score; a normal mission is not listed
E3 = E2 + [{"sid": "s1", "i": 14, "t": T + 98000, "k": "mdone", "m": "arc-tower", "sec": 1020, "sc": 4},
           {"sid": "s1", "i": 15, "t": T + 99000, "k": "mdone", "m": "arc-tower", "sec": 180, "sc": 6},
           {"sid": "s1", "i": 16, "t": T + 99500, "k": "mdone", "m": "arc-mole", "sec": 60, "sc": 9}]
t3 = "\n".join(P.summary(E3))
ok("#1728 summary: arcade minutes per game", "arcade minutes per game" in t3 and "arc-tower: 2 rounds, 20 min (1200 s), best score 6" in t3 and "arc-mole: 1 rounds, 1 min (60 s), best score 9" in t3 and "add-0: 1 rounds" not in t3, t3)
ok("#1728 summary: no arcade rounds = no arcade block", "arcade minutes" not in t2)

# #838 end screens in the timeline
E3 = EV + [{"sid": "s1", "i": 14, "t": T + 98000, "k": "pathend", "n": 3, "len": 4},
           {"sid": "s1", "i": 15, "t": T + 99000, "k": "timeup", "kind": "time"}]
t3 = "\n".join(P.summary(E3))
ok("#838 summary: path finished and time is up in the day's timeline", "day ends" in t3 and "path finished, 3 of 4 missions done" in t3 and "time is up (time)" in t3, t3)
ok("#838 summary: no end screens = no block", "day ends" not in txt)

# #3122 why a mission, chess game or arcade round was left: counts per reason; old events without a reason count as unknown
E5 = EV + [{"sid": "s1", "i": 20, "t": T + 100000, "k": "mleft", "m": "add-1", "sec": 3, "why": "back"},
           {"sid": "s1", "i": 21, "t": T + 100100, "k": "mleft", "m": "add-1", "sec": 3, "why": "next"},
           {"sid": "s1", "i": 22, "t": T + 100200, "k": "mleft", "m": "add-1", "sec": 3, "why": "same"},
           {"sid": "s1", "i": 23, "t": T + 100300, "k": "mleft", "m": "arc-tower", "sec": 9, "why": "back"},
           {"sid": "s1", "i": 24, "t": T + 100400, "k": "mleft", "m": "add-2", "sec": 3},
           {"sid": "s1", "i": 25, "t": T + 100500, "k": "cgame", "a": "leave", "why": "hidden", "sec": 4},
           {"sid": "s1", "i": 26, "t": T + 100600, "k": "cgame", "a": "leave", "why": "timeout", "sec": 4},
           {"sid": "s1", "i": 27, "t": T + 100700, "k": "cgame", "a": "leave", "sec": 4},
           {"sid": "s1", "i": 28, "t": T + 100800, "k": "cgame", "a": "end", "res": "win"}]
t5 = "\n".join(P.summary(E5))
ok("#3122 summary: leaves counted per reason", "leaves by reason: back 2, hidden 1, next 1, same 1, timeout 1, unknown 2" in t5, t5)
ok("#3122 summary: no leave events = no leaves line", "leaves by reason" not in txt)

# #3129 chess hints: the kind is read from hk (new rows) and counted unknown for old rows (their k was overwritten with chint)
E6 = [{"sid": "s1", "i": 1, "t": T, "k": "chint", "hk": "l", "n": 1}, {"sid": "s1", "i": 2, "t": T + 1, "k": "chint", "hk": "a", "n": 3},
      {"sid": "s1", "i": 3, "t": T + 2, "k": "chint", "hk": "u", "n": 3}, {"sid": "s1", "i": 4, "t": T + 3, "k": "chint", "hk": "g", "n": 1},
      {"sid": "s1", "i": 5, "t": T + 4, "k": "chint", "n": 1}]
t6 = "\n".join(P.summary(E6))
ok("#3129 summary: chess hints counted per kind, old rows unknown", "chess hints by kind: a 1, g 1, l 1, u 1, unknown 1" in t6, t6)
ok("#3129 summary: no chess hints = no hints line", "chess hints" not in txt)

# main: writes ~/.oren/playlog/<day>.json (outside the repo), prints the summary, never the key
out = io.StringIO()
with contextlib.redirect_stdout(out): rc = P.main(["day", "2026-11-27"], get=fake)
f = Path(HOME) / "playlog" / "2026-11-27.json"
ok("main: the day file has every event", rc == 0 and f.is_file() and len(json.loads(f.read_text())) == 10, out.getvalue())
ok("main: says how many were saved", "saved 10 events to" in out.getvalue())
out = io.StringIO()
def _401(key, by=None):
    def g(q): raise urllib.error.HTTPError("u", 401, "unauthorized", {}, None)
    return g
_hg = P.http_get; P.http_get = _401
with contextlib.redirect_stdout(out): rc = P.main(["day", "2026-11-27"])
ok("main: no key file and a 401 = a clear message, rc 2", rc == 2 and "diag.key" in out.getvalue(), out.getvalue())
P.http_get = _hg
(Path(HOME) / "diag.key").write_text("sekret-641\n")
seen = {}
P.http_get = lambda key, by=None: (seen.setdefault("key", key), fake)[1]
out = io.StringIO()
with contextlib.redirect_stdout(out): rc = P.main(["day", "2026-11-27"])
ok("main: the key comes from ~/.oren/diag.key and is never printed", rc == 0 and seen.get("key") == "sekret-641" and "sekret" not in out.getvalue())
ok("main: bad day = rc 2", P.main(["day", "27-11"]) == 2)
# #675 the automated read token: LOG_READ_KEY from the local .env (never committed, never printed) wins over the parent key
Path(os.environ["OREN_ENV"]).write_text('# local secrets\nTELEGRAM_X=1\nLOG_READ_KEY="rd-675-secret"\n', encoding="utf-8")
seen.clear(); out = io.StringIO()
with contextlib.redirect_stdout(out): rc = P.main(["day", "2026-11-27"])
ok("#675 main: the read token from .env is sent, not the parent key, and never printed", rc == 0 and seen.get("key") == "rd-675-secret" and "rd-675" not in out.getvalue(), str(seen))
Path(os.environ["OREN_ENV"]).write_text("LOG_READ_KEY=\n", encoding="utf-8"); seen.clear()
with contextlib.redirect_stdout(io.StringIO()): rc = P.main(["day", "2026-11-27"])
ok("#675 main: an empty LOG_READ_KEY falls back to ~/.oren/diag.key", rc == 0 and seen.get("key") == "sekret-641", str(seen))

# Local data jobs receive LOG_READ_KEY in their environment.
os.environ["LOG_READ_KEY"] = "env-715-secret"; seen.clear(); out = io.StringIO()
with contextlib.redirect_stdout(out): rc = P.main(["day", "2026-11-27"])
ok("#715 main: LOG_READ_KEY from the environment is sent first and never printed", rc == 0 and seen.get("key") == "env-715-secret" and "env-715" not in out.getvalue(), str(seen))
del os.environ["LOG_READ_KEY"]; (Path(HOME) / "diag.key").unlink(); seen.clear(); out = io.StringIO()
with contextlib.redirect_stdout(out): rc = P.main(["day", "2026-11-27"])
ok("#1567 main: no local key = the request is sent with NO key header (the proxy adds it) and works",
   rc == 0 and seen.get("key") == "", out.getvalue())
seen.clear(); out = io.StringIO(); P.http_get = _401
with contextlib.redirect_stdout(out): rc = P.main(["day", "2026-11-27"])
ok("#1567 main: no key and 401 = ONE line 'cloud log key missing', rc 2",
   rc == 2 and out.getvalue().startswith("cloud log key missing") and len(out.getvalue().strip().splitlines()) == 1, out.getvalue())
P.http_get = lambda key, by=None: (seen.setdefault("key", key), fake)[1]

# #1059 a non-empty local day file is never replaced by an empty or smaller fetch (merge by sid+i)
def run_day(day, evs):
    o = io.StringIO()
    with contextlib.redirect_stdout(o): rc = P.main(["day", day], get=lambda q: {"ev": [e for e in evs if q["from"] <= e["t"] < q["to"]], "next": None})
    return rc, o.getvalue()
f2 = Path(HOME) / "playlog" / "2026-11-27.json"
def n_local(): return len(json.loads(f2.read_text()))
before = n_local()
rc, o = run_day("2026-11-27", [])
ok("#1059 empty fetch keeps the local day file", rc == 0 and n_local() == before == 10, o)
ok("#1059 empty fetch says the server returned less than the local copy", "server returned 0 events, local copy has 10" in o and "kept" in o, o)
rc, o = run_day("2026-11-27", EV[:4])
ok("#1059 smaller fetch keeps every local event", n_local() == 10 and "server returned 4 events, local copy has 10" in o, o)
extra = [{"sid": "s1", "i": 11, "t": T + 100000, "k": "tap"}, {"sid": "s2", "i": 1, "t": T + 100500, "k": "tap"}]
rc, o = run_day("2026-11-27", EV + extra)
saved = json.loads(f2.read_text())
ok("#1059 larger fetch adds the new events, sorted by time, no duplicates", len(saved) == 12 and [e["t"] for e in saved] == sorted(e["t"] for e in saved) and "less than" not in o, o)
rc, o = run_day("2026-11-27", EV[:3] + extra)
ok("#1059 partly overlapping fetch is a union of both", n_local() == 12 and "less than" not in o, o)
rc, o = run_day("2026-11-26", [])
ok("#1059 no local file and an empty fetch still works, no warning", rc == 0 and "less than" not in o and (Path(HOME) / "playlog" / "2026-11-26.json").is_file(), o)

# #839 the path line and the via of a mission opened from inside another one
E4 = EV + [{"sid": "s1", "i": 16, "t": T + 100000, "k": "path", "dm": "readg", "n": 3, "p0": "read-1:first", "p1": "write-2:engine", "p2": "add-0:surprise"},
           {"sid": "s1", "i": 17, "t": T + 101000, "k": "mis", "m": "story-3", "via": "stories-list"},
           {"sid": "s1", "i": 18, "t": T + 102000, "k": "mis", "m": "mind-breath", "via": "feel", "tg": "#go"}]
t4 = "\n".join(P.summary(E4))
ok("#839 summary: the path line with each step and its source", "path readg, 3 steps: read-1:first, write-2:engine, add-0:surprise" in t4, t4)
ok("#839 summary: the via of a mission opened from inside another one", "mission story-3 " in t4 and "(via stories-list)" in t4 and "(via feel, tap #go)" in t4, t4)
ok("#839 summary: no path event = no path line", " path " not in txt)

# #1455 automated sessions: skipped by default, shown with include_auto / --all; the saved day file keeps them
AE = [{"sid": "real", "i": 1, "t": T, "k": "ss", "dev": "tablet", "auto": 0}, {"sid": "real", "i": 2, "t": T + 1, "k": "q", "q": "r1"},
      {"sid": "bot", "i": 1, "t": T, "k": "ss", "dev": "desktop", "auto": 1}, {"sid": "bot", "i": 2, "t": T + 1, "k": "q", "q": "b1"}, {"sid": "bot", "i": 3, "t": T + 2, "k": "q", "q": "b2"}]
a0 = "\n".join(P.summary(AE)); a1 = "\n".join(P.summary(AE, include_auto=True))
ok("#1455 summary skips an automated session by default and says so", "2 events, 1 sessions (1 automated skipped" in a0 and "session bot" not in a0 and "questions 1," in a0, a0)
ok("#1455 include_auto brings it back", "5 events, 2 sessions" in a1 and "session bot" in a1 and "questions 3," in a1, a1)
ok("#1455 a day with no automated session reads as before", "automated" not in "\n".join(P.summary(got)))
fa = lambda q: {"ev": [e for e in AE if q["from"] <= e["t"] < q["to"]], "next": None}
o1, o2 = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(o1): P.main(["day", "2026-11-27"], get=fa)
with contextlib.redirect_stdout(o2): P.main(["day", "2026-11-27", "--all"], get=fa)
ok("#1455 main: default skips automated sessions, --all shows them, the day file keeps all", "1 automated skipped" in o1.getvalue() and "session bot" not in o1.getvalue() and "session bot" in o2.getvalue()
   and any(e.get("sid") == "bot" for e in json.loads((Path(HOME) / "playlog" / "2026-11-27.json").read_text())), o1.getvalue() + o2.getvalue())
# #1604 every event of an automated page carries bot:1, so a lost session start cannot unmark it
BE = [{"sid": "real", "i": 1, "t": T, "k": "ss", "dev": "tablet", "auto": 0}, {"sid": "real", "i": 2, "t": T + 1, "k": "q", "q": "r1"},
      {"sid": "lost", "i": 5, "t": T + 3, "k": "q", "q": "l1", "bot": 1}, {"sid": "lost", "i": 6, "t": T + 4, "k": "q", "q": "l2", "bot": 1}]
b0 = "\n".join(P.summary(BE)); b1 = "\n".join(P.summary(BE, include_auto=True))
ok("#1604 an automated page whose first batch (the session start) is lost is still skipped", "session lost" not in b0 and "2 events, 1 sessions (1 automated skipped" in b0 and "questions 1," in b0, b0)
ok("#1604 --all brings the lost-start automated session back", "session lost" in b1 and "4 events, 2 sessions" in b1, b1)
ok("#1604 a kid's mission picked by the game (auto:1 on a mis event) is NOT an automated session", "session real" in "\n".join(P.summary([{"sid": "real", "i": 1, "t": T, "k": "ss", "auto": 0}, {"sid": "real", "i": 2, "t": T + 1, "k": "mis", "m": "m1", "auto": 1}])))

# #1187 clip events by browser: late clips (long wait) and short clips (real much shorter than exp), plus voice failures per browser
def ssr(sid, br, i=1): return {"sid": sid, "i": i, "t": T, "k": "ss", "os": "Windows", "br": br, "scw": 1366, "sch": 768}
def clip(sid, i, wait, exp, real): return {"sid": sid, "i": i, "t": T + i * 10, "k": "clip", "sn": "s%d" % i, "wait": wait, "exp": exp, "real": real, "rep": 0}
CE = [ssr("e", "Edge 130"), ssr("c", "Chrome 131"),
      clip("e", 2, 5000, 3000, 3000), clip("e", 3, 100, 3000, 900), clip("e", 4, 100, 3000, 3000),
      {"sid": "e", "i": 5, "t": T + 60, "k": "au", "ev": "fail", "src": "google", "why": "no-audio", "sn": "x"},
      clip("c", 2, 100, 3000, 3000), clip("c", 3, 200, 2000, 2000), clip("c", 4, 100, -1, 500)]
ct = "\n".join(P.clip_report(CE))
ok("#1187 clip report: one line per browser with clips, late, short and voice failures",
   "Edge: 3 clips, 1 late, 1 short, 1 voice fail" in ct and "Chrome: 3 clips, 0 late, 0 short, 0 voice fail" in ct, ct)
ok("#1187 clip report: an unknown expected length (-1) is never 'short'", "Chrome: 3 clips, 0 late, 0 short" in ct, ct)
ct2 = "\n".join(P.clip_report([ssr("e", "Edge 130"), {**clip("e", 2, 100, 3000, 900), "cut": 1}, clip("e", 3, 100, 3000, 900)]))
ok("#2710 clip report: a cut clip is not also counted short", "2 clips, 0 late, 1 short, 0 voice fail, 1 cut" in ct2, ct2)
ok("#1187 clip report: counts only, no sentence ids or session ids", "s2" not in ct and "sid" not in ct and " e " not in ct, ct)
CC = CE + [dict(clip("e", 5, 100, 3000, 400), cut=1), dict(clip("c", 6, 100, 3000, 3000), cut=1), dict(clip("c", 7, 100, 3000, 100), cut=1)]
ctc = "\n".join(P.clip_report(CC))
ok("#1715 clip report: cut clips are counted per browser", "Edge: 4 clips" in ctc and "1 voice fail, 1 cut" in ctc and "Chrome: 5 clips" in ctc and "2 cut" in ctc, ctc)
ok("#1715 clip report: no cut -> 0 cut", "0 cut" in ct, ct)
ok("#1187 clip report: no clip events = no lines", P.clip_report(EV) == [], str(P.clip_report(EV)))
ok("#1187 clip report: --all (include_auto) keeps the automated sessions",
   "Edge: 3 clips" in "\n".join(P.clip_report([dict(ssr("e", "Edge 130"), auto=1)] + CE[2:5], True)), "\n".join(P.clip_report([dict(ssr("e", "Edge 130"), auto=1)] + CE[2:5], True)))
ok("#1187 clip report: a blank browser name does not crash and is grouped as other",
   "other: 1 clips" in "\n".join(P.clip_report([ssr("b", "  "), clip("b", 2, 10, 1000, 1000)])), "\n".join(P.clip_report([ssr("b", "  "), clip("b", 2, 10, 1000, 1000)])))
ok("#1187 clip report: a wait of exactly 2 s is late", "1 late" in "\n".join(P.clip_report([ssr("x", "Chrome 1"), clip("x", 2, 2000, 1000, 1000)])), "\n".join(P.clip_report([ssr("x", "Chrome 1"), clip("x", 2, 2000, 1000, 1000)])))
ok("#1187 clip report: automated sessions are left out like in the summary",
   "Edge" not in "\n".join(P.clip_report([dict(ssr("e", "Edge 130"), auto=1)] + CE[2:5])), "\n".join(P.clip_report([dict(ssr("e", "Edge 130"), auto=1)] + CE[2:5])))
ok("#1187 clip report: a session with no session-start row is grouped as unknown", "unknown: 1 clips" in "\n".join(P.clip_report([clip("z", 2, 10, 1000, 1000)])), "\n".join(P.clip_report([clip("z", 2, 10, 1000, 1000)])))
st = "\n".join(P.summary(CE))
ok("#1187 summary ends with the clip report", "clips by browser" in st and "Edge: 3 clips" in st, st)
ok("#1187 a day with no clip events has no clip lines in the summary", "clips" not in "\n".join(P.summary(EV)), "\n".join(P.summary(EV)))


# #3130 probe sessions, parent-only sessions, sessions with no end (synthetic rows only)
ok("#3130 Android UA on Linux x86_64 -> automated", P.device_class(row(os="Android", plat="Linux x86_64", scw=412, sch=915, dpr=2.6)) == "automated")
ok("#3130 iOS UA on Linux x86_64 -> automated", P.device_class(row(os="iOS", plat="Linux x86_64", scw=390, sch=844, dpr=3)) == "automated")
ok("#3130 real Android phone (Linux armv8l) stays phone", P.device_class(row(os="Android", plat="Linux armv8l", scw=412, sch=915, dpr=2.6)) == "phone")
ok("#3130 real iPhone stays phone", P.device_class(row(os="iOS", plat="iPhone", scw=390, sch=844, dpr=3)) == "phone")
ok("#3130 real Windows PC stays PC", P.device_class(row(os="Windows", plat="Win32", scw=1920, sch=1080, vw=1900, vh=950)) == "PC")
ok("#3130 desktop viewport larger than screen (800x600) -> automated", P.device_class(row(os="Linux", plat="Linux x86_64", scw=800, sch=600, vw=1280, vh=720)) == "automated")
ok("#3130 phone with viewport equal to screen is not flagged", P.device_class(row(os="Android", plat="Linux armv8l", scw=412, sch=915, dpr=2.6, vw=412, vh=800)) == "phone")
def sess(sid, *rest, t0=T):
    base = [{"sid": sid, "i": 1, "t": t0, "k": "ss", "os": "Windows", "plat": "Win32", "br": "Edge 130", "scw": 1920, "sch": 1080, "vw": 1900, "vh": 900}]
    return base + [dict({"sid": sid, "i": 2 + n, "t": t0 + 1000 * (n + 1)}, **r) for n, r in enumerate(rest)]
PAR = sess("par", {"k": "scr", "s": "sPar"}, {"k": "vis", "v": 0})
out = "\n".join(P.summary(PAR))
ok("#3130 parent-only session is labelled parent", "parent" in out.split("session par")[1].split("\n")[0], out)
play = sess("pl", {"k": "scr", "s": "sPar"}, {"k": "mis", "m": "add-0"}, {"k": "vis", "v": 0})
out = "\n".join(P.summary(play))
ok("#3130 a session with a mission is not labelled parent", "parent" not in out.split("session pl")[1].split("\n")[0], out)
noend = sess("ne", {"k": "mis", "m": "add-0"}, {"k": "tap"})
ok("#3130 session with no end or hidden event says no end seen", "no end seen" in "\n".join(P.summary(noend)).split("session ne")[1].split("\n")[0])
ok("#3130 session with hidden event has no no-end note", "no end seen" not in "\n".join(P.summary(play)))
ok("#3130 parent sessions are not counted as play", "1 play" in P.summary(PAR + play)[0], P.summary(PAR + play)[0])

# #3176 typing lesson counts: unique opens, starts, finishes per day (run id, no typed text); synthetic fixtures only
def ty(k, rid, i, **x): return dict({"sid": "ty", "i": i, "t": T + i, "k": k, "m": "type-lessons", "rid": rid}, **x)
TY = [ty("tyopen", "a", 1), ty("tyopen", "a", 2),                                   # run a: opened twice (re-entry), nothing else
      ty("tyopen", "b", 3), ty("tystart", "b", 4), ty("tystart", "b", 5),           # run b: open + start (twice logged)
      ty("tyopen", "c", 6), ty("tystart", "c", 7), ty("tyfin", "c", 8, sec=9), ty("tyfin", "c", 9, sec=9),   # run c: full finish
      ty("tyopen", "d", 10), ty("tystart", "d", 11), ty("mleft", "d", 12, why="back")]                       # run d: early exit
cnt = P.typing_counts(TY)
ok("#3176 unique opens/starts/finishes per run id", cnt == {"open": 4, "start": 3, "finish": 1}, str(cnt))
ok("#3176 the summary says the typing counts", "typing lesson: opens 4, starts 3, finishes 1" in "\n".join(P.summary(TY)), "\n".join(P.summary(TY)))
RL = [ty("tyopen", "r", 1), ty("tystart", "r", 2), ty("tystart", "r", 3), ty("tyopen", "s", 4), ty("tystart", "s", 5), ty("tyfin", "s", 6)]   # run r: start logged before and after a reload, never finished
ok("#3176 a reload mid-run: the same run id counts one start, no finish; the next run adds one of each", P.typing_counts(RL) == {"open": 2, "start": 2, "finish": 1}, str(P.typing_counts(RL)))
ok("#3176 a day with no typing events has no typing line", "typing lesson" not in "\n".join(P.summary(sess("zz", {"k": "tap"}))))
ok("#3176 events carry only kind, time and run id (no typed text)", all(set(e) <= {"sid", "i", "t", "k", "m", "rid", "sec", "why", "gv"} for e in TY))

# #3222 (PR #692 note): playlog.py is the ONLY reader of the log read key. Any other tools/*.py that sends x-admin-key must be a writer
# with the parent key (game_health.put_page, a PUT); a new reader must go through playlog.read_token / playlog.http_get.
import glob
_hits = sorted(os.path.relpath(f, str(Path(__file__).resolve().parent)) for f in glob.glob(str(Path(__file__).resolve().parent / "**" / "*.py"), recursive=True)
               if "test_" not in os.path.basename(f) and "x-admin-key" in open(f, encoding="utf-8").read()
               and '"x-admin-key":' in open(f, encoding="utf-8").read())
ok("#3222 only playlog.py and the parent-key writer game_health.py send the x-admin-key header", _hits == ["game_health.py", "playlog.py"], str(_hits))
ok("#3222 game_health.put_page is a PUT with the parent key (diag.key), never the read token",
   'method="PUT"' in open(str(Path(__file__).resolve().parent / "game_health.py"), encoding="utf-8").read() and "read_token" not in open(str(Path(__file__).resolve().parent / "game_health.py"), encoding="utf-8").read().split("def put_page")[1].split("def ")[0])

# #3387 a zoomed-out desktop browser is a real PC; probes stay automated
for z in (0.5, 0.67, 0.8):
    for tpc in (0, 1):
        ok(f"#3387 zoom {z} touch {tpc}: page larger than screen -> PC", P.device_class(row(os="Windows", plat="Win32", scw=1280, sch=720, vw=int(1280/z*0.95), vh=int(720/z*0.9), dpr=z, tpc=tpc)) == "PC")
ok("#3387 probe row alone (dpr 1) stays automated", P.device_class(row(os="Linux", plat="Linux x86_64", scw=800, sch=600, vw=1280, vh=720)) == "automated")
ok("#3387 page larger than screen with a mission is a real PC", P.device_class(row(os="Linux", plat="Linux x86_64", scw=800, sch=600, vw=1280, vh=720), True) == "PC")
ZS = sess("zs", {"k": "mis", "m": "m1"})
ZS[0].update(scw=800, sch=600, vw=1280, vh=720, dpr=1)
ok("#3387 automated(): a played oversize session is not flagged", P.automated(ZS) == set())
ok("#3387 summary says zoomed out", "zoomed out" in "\n".join(P.summary([dict(ZS[0], dpr=0.5)] + ZS[1:])))
ok("#3387 summary says zoom normal", "zoom normal" in "\n".join(P.summary(sess("zn", {"k": "mis", "m": "m1"}))))

# #3388 adult try-outs: left out of the kid's counts (said how many); pointer share per session; synthetic rows only
AD = sess("ad", {"k": "mis", "m": "m1"}, {"k": "q", "q": "x1"}, {"k": "ans", "q": "x1", "ok": 1})
for e in AD: e["ad"] = 1
KID = sess("kd", {"k": "mis", "m": "m2"}, {"k": "q", "q": "y1"}, {"k": "ans", "q": "y1", "ok": 0}, {"k": "tap", "pt": "touch"}, {"k": "tap", "pt": "touch"}, {"k": "tap", "pt": "mouse"}, {"k": "tap", "pt": "pen"})
out3388 = "\n".join(P.summary(AD + KID))
ok("#3388 adult session is left out of the counts", "questions 1, right 0, wrong 1" in out3388, out3388)
ok("#3388 the summary says how many adult sessions were left out", "1 adult try-out skipped" in out3388, out3388)
ok("#3388 an adult session is not listed as a kid session", "session ad" not in out3388 and "session kd" in out3388)
ok("#3388 --all keeps the adult session", "session ad" in "\n".join(P.summary(AD + KID, include_auto=True)))
LATE = sess("lt", {"k": "mis", "m": "m1"}, {"k": "q", "q": "x1"}); LATE[2]["ad"] = 1   # the switch went on mid-session: the whole session is adult
ok("#3388 one marked event makes the whole session adult", P.adults(LATE) == {"lt"})
ok("#3388 no mark = no adult session", P.adults(KID) == set())
kl = [l for l in out3388.split("\n") if l.startswith("session kd")][0]
ok("#3388 pointer share per session: touch 50%, mouse 25%, pen 25%", "touch 50%" in kl and "mouse 25%" in kl and "pen 25%" in kl, kl)
ok("#3388 old taps with no pointer kind print no share", "touch" not in "\n".join(P.summary(sess("o", {"k": "tap"}, {"k": "mis", "m": "m1"}))))

ADC = [dict(e, ad=1) for e in [ssr("adc", "Edge 130")] + [clip("adc", 2, 5000, 3000, 900)]]
ok("#3388 clip report leaves adult try-out clips out (--all keeps them)", P.clip_report(ADC + CE) == P.clip_report(CE) and any("Edge" in l for l in P.clip_report(ADC, True)), "\n".join(P.clip_report(ADC + CE)))

# #4256 parent watch-along marks (pmark: w bored/lost/loved, ks activity): counts per activity and kind; synthetic rows only
def pm(i, w, ks, **x): return dict({"sid": "pm", "i": i, "t": T + i, "k": "pmark", "w": w, "ks": ks, "kt": T}, **x)
PM = [pm(1, "bored", "act-a"), pm(2, "bored", "act-a"), pm(3, "lost", "act-a"), pm(4, "loved", "act-b"), pm(5, "lost", "act-b"),
      pm(6, "weird", "act-b"), pm(7, None, "act-b"), pm(8, "bored", ""), pm(9, "bored", None), {"sid": "pm", "i": 10, "t": T + 10, "k": "pmark"}]
ok("#4256 pmark counts per activity and kind, bad rows skipped", P.pmark_counts(PM) == {"act-a": {"bored": 2, "lost": 1, "loved": 0}, "act-b": {"bored": 0, "lost": 1, "loved": 1}}, str(P.pmark_counts(PM)))
ok("#4256 no pmark -> empty counts", P.pmark_counts(sess("zz", {"k": "tap"})) == {})
out4256 = "\n".join(P.summary(PM))
ok("#4256 the summary has a marks section per activity", "parent marks (bored/lost/loved)" in out4256 and "act-a: bored 2, lost 1, loved 0" in out4256, out4256)
ok("#4256 no pmark -> the report has no marks section", "parent marks" not in "\n".join(P.summary(KID)))

# #5391 the user-agent says which script asks for the raw log and whether it has a local key (pc) or not (cloud): the server counts reads per caller
import urllib.request
P.http_get = _hg
sent = []
class _R:
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def read(s): return b'{"ev": [], "next": null}'
_uo = urllib.request.urlopen; urllib.request.urlopen = lambda req, timeout=0: (sent.append(req.get_header("User-agent")), _R())[1]
try:
    for args in (("k",), ("",), ("k", "digest"), ("", "digest"), ("k", "health-tick")): P.http_get(*args)({"n": 1})
    os.environ["LOG_READ_KEY"] = "env-k"; P.http_get("env-k", "digest")({"n": 1}); P.http_get("k")({"n": 1}); del os.environ["LOG_READ_KEY"]   # (#5260) the key of a cloud session is in its environment (#715)
finally: urllib.request.urlopen = _uo
ok("#5391 the user-agent names the script and pc / cloud",
   sent == [x + "/other" for x in ("game-playlog/pc", "game-playlog/cloud", "game-digest/pc", "game-digest/cloud", "game-health-tick/pc", "game-digest/cloud", "game-playlog/pc")], str(sent))

# #5974 the user-agent says what started the read, from the closed --by list.
def ua_of(argv, env=None):
    sent.clear(); old = os.environ.pop("OREN_READ_BY", None)
    if env is not None: os.environ["OREN_READ_BY"] = env
    urllib.request.urlopen = lambda req, timeout=0: (sent.append(req.get_header("User-agent")), _R())[1]
    try:
        with contextlib.redirect_stdout(io.StringIO()): rc = P.main(argv)
    finally:
        urllib.request.urlopen = _uo; os.environ.pop("OREN_READ_BY", None)
        if old is not None: os.environ["OREN_READ_BY"] = old
    return rc, [u.rsplit("/", 1)[1] for u in sent]
for w in ("worker", "review", "tester", "retro", "other"):
    ok(f"#5974 --by {w} is in the user-agent", ua_of(["day", "2026-11-27", "--by", w]) == (0, [w]), str(sent))
ok("#6053 the old starter override is ignored", ua_of(["day", "2026-11-27", "--all"], "tester") == (0, ["other"]), str(sent))
ok("#5974 a wrong or missing --by is refused before any read", ua_of(["day", "2026-11-27", "--by", "me"]) == (2, []) and ua_of(["day", "2026-11-27", "--by"]) == (2, []), str(sent))

worker = Path(__file__).resolve().parents[1] / "oren2" / "cf" / "tools" / "make_worker.py"  # game-tree-ok: guarded, skipped without the game tree
if worker.is_file():
    caller = re.search(r"^function rawCaller\(ua\).*?\(\?:\\\\/\(([^()]*)\)\)\?", worker.read_text(encoding="utf-8"), re.M)
    ok("#6053 the site worker and playlog accept the same starters",
       caller is not None and set(caller[1].split("|")) == set(P.STARTERS),
       f"rawCaller starters: {caller[1] if caller else 'missing'}, playlog: {P.STARTERS}")

with contextlib.redirect_stdout(io.StringIO()) as out:
    rc = P.main(["day", "2026-11-27"])
ok("#6053 the CLI displays the play-read guard message", rc == 1 and "BLOCKED (#5974)" in out.getvalue(), out.getvalue())

# #5974 a test never reads the real log: not in this process, not in a child process it starts (a local site counts the reads)
import http.server, subprocess, threading
hits = []
class _Site(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        hits.append(s.path); b = b'{"ev": [], "next": null}'
        s.send_response(200); s.send_header("content-length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site); threading.Thread(target=_srv.serve_forever, daemon=True).start()
_site = f"http://127.0.0.1:{_srv.server_port}"
_env = {k: v for k, v in os.environ.items() if k != "OREN_TEST"} | {"OREN_SITE": _site, "OREN_HOME": tempfile.mkdtemp(prefix="playlog-child-"), "no_proxy": "127.0.0.1"}
def child(env, code=None):
    c = [sys.executable, str(Path(__file__).resolve().parent / "playlog.py"), "day", "2026-11-27"]
    if code: c = [sys.executable, "-c", "import subprocess, sys; sys.exit(subprocess.run(sys.argv[1:]).returncode)"] + c   # a grandchild
    return subprocess.run(c, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
_s0 = P.SITE; P.SITE = _site
try: P.http_get("")({"n": 1}); why = "read"
except P.testguard.PlayReadBlocked as e: why = str(e)
finally: P.SITE = _s0
ok("#5974 http_get refuses to read in a test", "#5974" in why and not hits, why)
r = child(_env); ok("#5974 a child process of a test does not read", r.returncode == 1 and not hits and "#5974" in r.stdout, r.stdout + r.stderr)
r = child(_env, code=1); ok("#5974 a grandchild of a test does not read", r.returncode == 1 and not hits, r.stdout + r.stderr)
r = child({k: v for k, v in _env.items() if k != "OREN_TEST_RUN"} | {"OREN_TEST": "1"}); ok("#5974 a child with only OREN_TEST=1 does not read", r.returncode == 1 and not hits, r.stdout + r.stderr)
r = child({k: v for k, v in _env.items() if k != "OREN_TEST_RUN"}); ok("#5974 outside a test the same command reads", r.returncode == 0 and len(hits) == 1, r.stdout + r.stderr)
_srv.shutdown()
# (#5260) run both callers up to the moment they make their reader, instead of looking for their source text
import game_health_tick as GT
class _Stop(Exception): pass
who = []
def _named(key, who_="playlog", by=None): who.append((key, who_)); raise _Stop
_ot = os.environ.pop("OREN_TEST", None); os.environ["LOG_READ_KEY"] = "k5391"; P.http_get = _named
for call in (lambda: PD.run("2026-11-02"), lambda: GT.tick(now=1.8e9, force=True, home=Path(tempfile.mkdtemp(prefix="ght-", dir=HOME)))):
    try: call()
    except _Stop: pass
P.http_get = _hg; del os.environ["LOG_READ_KEY"]
if _ot is not None: os.environ["OREN_TEST"] = _ot
ok("#5391 parent_digest and game_health_tick say who they are", who == [("k5391", "digest"), ("k5391", "health-tick")], str(who))

print("RESULT playlog " + (f"{len(fails)} FAILED" if fails else "ok"))
sys.exit(1 if fails else 0)
