# Unit test for scrub.py (#783: one central scrub of the kid's real name in every GitHub write): python tools/runner/test_scrub.py
# The names below are invented for this test; the real name is never in the repo.
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: never the live .runs
import json, stat, sys, time
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="scrub-test-"))
os.environ["OREN_HOME"] = str(T / "home"); os.environ.pop("PRIVATE_NAMES", None); os.environ.pop("PRIVATE_NAMES_FILE", None)
import scrub as S
sys.argv.append("--dry-run")
import runner as R

LAT, HEB = "Zorvak", "זורבק"
NS = [LAT, HEB]

# ---------- 1: replacement ----------
assert S.scrub(f"{LAT} finished the quest", NS) == "the kid finished the quest"
assert S.scrub(f"{LAT}-recommended", NS) == "the kid-recommended"
assert S.scrub(f"ל{HEB}-מומלץ", NS) == "לילד-מומלץ"
assert S.scrub(f"{LAT.lower()} and {LAT.upper()}", NS) == "the kid and the kid", "case-insensitive"
assert S.scrub(f"{LAT}'s game, {LAT}\u2019s turn", NS) == "the kid's game, the kid's turn"
assert S.scrub(f"המשחק של {HEB} מוכן", NS) == "המשחק של הילד מוכן"
assert S.scrub(f"{HEB} שיחק", NS) == "הילד שיחק"
assert S.scrub(f"נתנו ל{HEB} משימה", NS) == "נתנו לילד משימה", "ל prefix"
assert S.scrub(f"של{HEB} ו{HEB} ב{HEB}", NS) == "של הילד והילד בילד", "של / ו / ב prefixes"
assert S.scrub(f"{HEB}, {LAT}: ok ({LAT}).", NS) == "הילד, the kid: ok (the kid)."
mixed = f"Issue: {LAT} asked; {HEB} שאל. ל{HEB} ו {LAT}."
assert S.scrub(mixed, NS) == "Issue: the kid asked; הילד שאל. לילד ו the kid.", S.scrub(mixed, NS)
clean = "Fix the back button on the map screen (P1) לילד אין בעיה"
assert S.scrub(clean, NS) == clean and S.scrub("", NS) == "" and S.scrub(None, NS) is None
assert S.scrub(f"{LAT} x", []) == f"{LAT} x", "no names: nothing changes"
R_SECRET = "tok-123456789"; R.SECRETS.append(R_SECRET)
assert R.redact(f"key {R_SECRET} for {LAT}") == f"key *** for {LAT}", "redact still hides secrets (the scrub is separate)"
assert S.scrub(R.redact(f"key {R_SECRET} for {LAT}"), NS) == "key *** for the kid"
print("ok replacement")

# ---------- 2: protected tokens ----------
for t in (f"igalgerman/{LAT.lower()}-game", f"https://example.com/{LAT.lower()}/page", f"https://{LAT.lower()}.example.com/x", f"see tools/{LAT.lower()}/notes.md",
          f"~/.{LAT.lower()}/playlog/day.json", f"C:\\Users\\{LAT}\\x.txt", f"branch lane/{LAT.lower()}-fix", f"label {LAT.lower()}_pack", f"{LAT}Land", f"x{LAT}",
          f"{LAT.lower()}-game.example.com", f"{LAT.lower()}-the-game/index.html", f"{LAT.lower()}-pack_a",
          f"{LAT.lower()}.md", f"/home/user/{HEB}/x", f"@{LAT.lower()}"):
    assert S.scrub(t, NS) == t, f"protected: {t!r} -> {S.scrub(t, NS)!r}"
assert S.scrub(f"{LAT} in oren/{LAT}-x.", NS) == f"the kid in oren/{LAT}-x.", "a protected token does not stop a real match next to it"
print("ok protected tokens")

# ---------- 5 (part): names loading, status ----------
assert S.names() == [] and "ALARM" in S.status_line() and "no names file" in S.status_line()
(T / "home").mkdir(); (T / "home" / "private_names.txt").write_text(f"{LAT}\n\n{HEB}\n", encoding="utf-8")
assert S.names() == NS and S.status_line() == "privacy scrub: on (2 names)", S.status_line()
assert LAT not in S.status_line() and HEB not in S.status_line()
os.environ["PRIVATE_NAMES_FILE"] = str(T / "other.txt"); os.environ["PRIVATE_NAMES"] = "Qux, זוזו"
assert S.names() == ["Qux", "זוזו"], "env file override + env list"
os.environ.pop("PRIVATE_NAMES_FILE"); os.environ.pop("PRIVATE_NAMES")
print("ok names + status line")

# ---------- 3: R.run with a fake gh ----------
import fakegh   # #1161: works on Windows too; the guard in runner.run refuses the real gh
rec = T / "calls.jsonl"
bin_ = fakegh.install(rec)
R.CFG["extra_path"] = str(bin_)
def last():
    return json.loads(rec.read_text(encoding="utf-8").splitlines()[-1])

body = f"{LAT} and ל{HEB} played https://x.org/{LAT.lower()}"
rc, _ = R.gh("issue", "create", "--title", f"{LAT}'s map", "--body", body)
c = last(); a = c["argv"]
assert rc == 0 and a[a.index("--title") + 1] == "the kid's map" and a[a.index("--body") + 1] == f"the kid and לילד played https://x.org/{LAT.lower()}", a
R.gh("issue", "comment", "5", "--body-file", "-", input=f"{HEB} שאל את {LAT}")
c = last(); assert c["stdin"] == "הילד שאל את the kid" and "-" in c["argv"], c
R.gh("pr", "edit", "7", "--title", f"fix for {LAT}")
assert last()["argv"][last()["argv"].index("--title") + 1] == "fix for the kid"
R.gh("pr", "comment", "7", f"--body={LAT} ok")
assert f"--body=the kid ok" in last()["argv"]
bf = T / "b.md"; bf.write_text(f"file text {LAT}", encoding="utf-8")
R.gh("issue", "comment", "5", "--body-file", str(bf))
a = last()["argv"]; assert Path(a[a.index("--body-file") + 1]).read_text(encoding="utf-8") == "file text the kid" and bf.read_text(encoding="utf-8") == f"file text {LAT}"
R.run(["gh", "api", "-X", "POST", "repos/o/r/issues", "-f", f"title=About {LAT}", "-f", f"body={HEB} here", "-f", f"labels[]={LAT.lower()}-x"])
a = last()["argv"]
assert "title=About the kid" in a and "body=הילד here" in a and f"labels[]={LAT.lower()}-x" in a, a
R.run(["gh", "label", "create", "pack", "--description", f"for {LAT}"])
assert any("for the kid" in x for x in last()["argv"]) and not any(LAT in x for x in last()["argv"]), last()   # #2290: the label goes by REST now (description=...), still scrubbed
n = len(rec.read_text(encoding="utf-8").splitlines())
rc, _ = R.gh("issue", "list", "--search", f"{LAT} in:title", "--json", "number")
c = last(); assert len(rec.read_text(encoding="utf-8").splitlines()) == n + 1 and f"{LAT} in:title" in c["argv"], "a read is not scrubbed"
os.environ["PRIVATE_NAMES"] = ""; (T / "home" / "private_names.txt").unlink()
R.gh("issue", "comment", "9", "--body", f"{LAT} x")
assert f"{LAT} x" in last()["argv"], "no names file: nothing changes, no crash"
(T / "home" / "private_names.txt").write_text(f"{LAT}\n{HEB}\n", encoding="utf-8")
print("ok R.run with a fake gh")

# ---------- 5: no names file: ONE warning per day ----------
(T / "home" / "private_names.txt").unlink()
said = []; t0 = 1_800_000_000
assert S.warn_once(t0, said.append) and not S.warn_once(t0 + 1800, said.append) and said == ["privacy scrub: no names file"]
assert S.warn_once(t0 + 86400 * 2, said.append) and len(said) == 2, "an hour later it warns again"
assert "no names file" in (Path(os.environ["RUNNER_RUNS"]) / "privacy_scrub.log").read_text(encoding="utf-8")
(T / "home" / "private_names.txt").write_text(f"{LAT}\n{HEB}\n", encoding="utf-8")
print("ok warning once a day")

# #5925 the other spellings gh accepts for a text argument are scrubbed too
bf = T / "b5925.md"; bf.write_text(f"{LAT} won", encoding="utf-8")
def cmd_of(*a, input=None): return S.scrub_cmd(["gh", *a], input, ns=NS, tmpdir=T / "tmp5925", pns=[])
def body_of(path): return Path(path).read_text(encoding="utf-8")
assert body_of(cmd_of("issue", "comment", "1", "-F", str(bf))[0][-1]) == "the kid won", "-F is --body-file for gh issue"
assert body_of(cmd_of("pr", "create", f"--body-file={bf}")[0][-1].split("=", 1)[1]) == "the kid won"
assert cmd_of("api", "repos/o/r/issues", f"--field=body={LAT} won")[0][-1] == "--field=body=the kid won"
assert cmd_of("api", "repos/o/r/issues", f"-fbody={LAT} won")[0][-1] == "-fbody=the kid won"
assert cmd_of("api", "repos/o/r/pulls/1/reviews", "-f", f"comments[][body]={LAT} won")[0][-1] == "comments[][body]=the kid won"
esc = json.dumps({"body": f"{HEB} שיחק", "labels": ["P1"]})
_, out = cmd_of("api", "repos/o/r/issues", "--input", "-", input=esc)
assert json.loads(out) == {"body": "הילד שיחק", "labels": ["P1"]}, "escaped JSON is read as text"
jf = T / "in5925.json"; jf.write_text(esc, encoding="utf-8")
assert json.loads(body_of(cmd_of("api", "repos/o/r/issues", f"--input={jf}")[0][-1].split("=", 1)[1]))["body"] == "הילד שיחק"
# a body file that is not UTF-8 is never posted unscrubbed: the write stops
for raw in (f"{LAT} won ".encode() + b"\xff", f"{LAT} won".encode("utf-16")):
    bf.write_bytes(raw)
    for a in (("issue", "comment", "1", "--body-file", str(bf)), ("issue", "comment", "1", "-F", str(bf)), ("api", "repos/o/r/issues", "--input", str(bf)), ("api", "repos/o/r/issues", "-F", f"body=@{bf}")):
        try: cmd_of(*a); assert False, a
        except UnicodeDecodeError: pass
assert cmd_of("api", "repos/o/r/issues/1", "-XGET")[0][-1] == "-XGET"

# #5925 the sweep also reads the game repo's PRs, and edits them there
import watchdog as W, ghcache as GC
said = []; W.tell = lambda text, *a, **k: said.append(text)      # never a real message from a test
# #5710: no private project names: one warning a day
keep_p = os.environ.pop("PRIVATE_PROJECT_NAMES", None)
assert S.project_names() == []
assert S.warn_projects_once(1e9, W.tell) and not S.warn_projects_once(1e9 + 3600, W.tell) and S.warn_projects_once(1e9 + 90000, W.tell) and said == [S.NO_PROJECTS] * 2, said
if keep_p is not None: os.environ["PRIVATE_PROJECT_NAMES"] = keep_p
got = []; before5 = S._load()
keep = (S.require, S.sweep_due, GC.GAME, S.names, os.environ.get("PRIVATE_NAMES"))
S.require = lambda *a: 1; S.sweep_due = lambda *a: True; GC.GAME = "o/game"; os.environ["PRIVATE_NAMES"] = LAT
try:
    now5 = time.time(); iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now5))
    cache5 = {"open": [], "closed": [], "prs": [], "game": {"prs": [{"number": 3, "title": f"{LAT} PR", "body": f"for {LAT}", "updatedAt": iso,
              "comments": [{"body": f"{LAT}!", "url": "https://x#issuecomment-55", "createdAt": iso}]}]}}
    assert W.privacy_tick(now5, cache5, lambda *a: (got.append(a) or (0, ""))) == 3, got
finally:
    S.require, S.sweep_due, GC.GAME = keep[:3]
    os.environ.pop("PRIVATE_NAMES") if keep[4] is None else os.environ.__setitem__("PRIVATE_NAMES", keep[4])
S._save(before5)      # the fix counter of this file is checked below
assert all("o/game" in " ".join(map(str, a)) for a in got) and ("api", "-X", "PATCH", "repos/o/game/issues/comments/55", "-f", "body=the kid!") in got, got

# ---------- 6: the watchdog sweep ----------
import watchdog as W
os.environ["TZ"] = "Asia/Jerusalem"; time.tzset()                      # a DST zone: _epoch must still be exact UTC
assert S._epoch("2026-07-01T12:00:00Z") == 1782907200 and S._epoch("2026-01-01T12:00:00Z") == 1767268800, S._epoch("2026-07-01T12:00:00Z")
now = time.time()
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
cache = {"ts": now,
         "open": [{"number": 1, "title": f"Fix {LAT}'s screen", "updatedAt": iso(now - 60), "comments": [
                      {"body": f"{HEB} did it", "createdAt": iso(now - 120), "url": "https://github.com/o/r/issues/1#issuecomment-111"},
                      {"body": "clean comment", "createdAt": iso(now - 100), "url": "https://github.com/o/r/issues/1#issuecomment-112"},
                      {"body": f"old {LAT}", "createdAt": iso(now - 3 * 3600), "url": "https://github.com/o/r/issues/1#issuecomment-113"}]},
                 {"number": 2, "title": "Clean title", "updatedAt": iso(now - 60), "comments": []},
                 {"number": 3, "title": f"{LAT} old issue", "updatedAt": iso(now - 5 * 3600), "comments": []}],
         "closed": [], "prs": [{"number": 4, "title": f"PR for {LAT}", "updatedAt": iso(now - 60), "comments": []}]}
edits, fail = [], {"on": True}
def title(kind, n, text): edits.append(("title", kind, n, text)); return not (fail["on"] and n == 4)
def comment(cid, text): edits.append(("comment", cid, text)); return True
assert S.sweep(cache, title, comment, now, NS) == 2          # issue 1 title + comment 111; the PR edit failed
assert ("title", "issue", 1, "Fix the kid's screen") in edits and ("comment", "111", "הילד did it") in edits
assert not any(e[1:2] == ("112",) or e[2:3] == (2,) or e[2:3] == (3,) or e[1:2] == ("113",) for e in edits), "clean / old items untouched"
edits.clear(); fail["on"] = False
cache["open"][0]["title"] = "Fix the kid's screen"; cache["open"][0]["comments"][0]["body"] = "הילד did it"   # what GitHub holds after the first edits
assert S.sweep(cache, title, comment, now, NS) == 1 and edits == [("title", "pr", 4, "PR for the kid")], edits    # the failed one is retried, the fixed ones are not edited twice
edits.clear(); cache["prs"][0]["title"] = "PR for the kid"
assert S.sweep(cache, title, comment, now, NS) == 0 and not edits, "all clean: nothing to do"
# the watchdog step: through R.gh (scrubbed again), count kept, once per 10 min, a warning when no names
calls = []
def fake_gh(*a): calls.append(a); return 0, ""
cache2 = {"open": [{"number": 8, "title": f"{LAT} here", "updatedAt": iso(now), "comments": [{"body": f"{LAT}!", "createdAt": iso(now), "url": "x#issuecomment-55"}]}], "closed": [], "prs": []}
assert W.privacy_tick(now, cache2, fake_gh) == 2
assert ("issue", "edit", "8", "--title", "the kid here") in calls and any(c[:3] == ("api", "-X", "PATCH") and "body=the kid!" in c for c in calls), calls
assert W.privacy_tick(now + 60, cache2, fake_gh) == 0, "once per 10 min"
assert "sweep fixed 2" in S.status_line()
# #1568: bodies (issue and PR) and edited comments; a body holding a dummy name is rewritten
bodies = []
def body(kind, n, text): bodies.append((kind, n, text)); return True
cache3 = {"open": [{"number": 21, "title": "ok", "body": f"text about {LAT} here", "updatedAt": iso(now - 60), "comments": [
                       {"body": f"{LAT} edited", "createdAt": iso(now - 5 * 3600), "updatedAt": iso(now - 60), "url": "x#issuecomment-77"}]},
                   {"number": 22, "title": "ok", "body": f"{LAT} but stale", "updatedAt": iso(now - 5 * 3600), "comments": []}],
          "closed": [], "prs": [{"number": 23, "title": "ok", "body": f"Fixes #1, {HEB}", "updatedAt": iso(now - 60), "comments": []}]}
edits.clear()
assert S.sweep(cache3, title, comment, now, NS, edit_body=body) == 3, (bodies, edits)
assert bodies == [("issue", 21, "text about the kid here"), ("pr", 23, "Fixes #1, הילד")] or bodies[0][:2] == ("issue", 21), bodies
assert ("comment", "77", "the kid edited") in edits, "an edited old comment is caught"
cache4 = {"open": [{"number": 31, "title": "ok", "body": f"{LAT} body", "updatedAt": iso(now + 7200), "comments": []}], "closed": [], "prs": []}
calls.clear(); S._save({}); assert W.privacy_tick(now + 7200, cache4, fake_gh) == 1 and ("issue", "edit", "31", "--body", "the kid body") in calls, calls
print("ok sweep")
# #876: require() is loud when the list is empty and never shows names
import subprocess
try: S.require([]); raise SystemExit("require([]) must raise")
except RuntimeError as e: assert "PRIVATE_NAMES" in str(e)
assert S.require(["Secretname"]) == 1
env = {k: v for k, v in os.environ.items() if k not in ("PRIVATE_NAMES", "PRIVATE_NAMES_FILE")}
nofile = str(T / "none.txt")
r = subprocess.run([sys.executable, str(Path(S.__file__)), "require"], env={**env, "PRIVATE_NAMES_FILE": nofile}, capture_output=True, text=True)
assert r.returncode != 0 and "PRIVATE_NAMES" in r.stderr, r
r = subprocess.run([sys.executable, str(Path(S.__file__)), "require"], env={**env, "PRIVATE_NAMES_FILE": nofile, "PRIVATE_NAMES": "Secretname,שםסודי"}, capture_output=True, text=True)
assert r.returncode == 0 and "Secretname" not in r.stdout + r.stderr and "שםסודי" not in r.stdout + r.stderr, r
print("ok require")
# ---------- #1161: the shared guard refuses the real gh under tests ----------
import subprocess as _sp
assert not R.real_gh_blocked(["gh", "issue", "list"], {"PATH": str(bin_) + os.pathsep + os.environ["PATH"]}), "a fake gh in a temp dir is fine"
assert "BLOCKED" in R.real_gh_blocked(["gh", "issue", "list"], {"PATH": ""}), "no gh in PATH / a real one: refused"
assert not R.real_gh_blocked(["git", "status"], {"PATH": ""}), "only gh is guarded"
_real_run = _sp.run
try:
    _sp.run = lambda *a, **k: None
    assert not R.real_gh_blocked(["gh", "x"], {"PATH": ""}), "a test that patches subprocess.run cannot reach gh"
finally: _sp.run = _real_run
os.environ["PATH"] = os.environ["PATH"].replace(str(bin_) + os.pathsep, ""); R.CFG["extra_path"] = ""
try: R.run(["gh", "issue", "list"]); raise SystemExit("the real gh must be refused")
except RuntimeError as e: assert "#1161" in str(e)
print("ok real gh guard")

# the fake is what RUNS: a temp dir holding only the fake gh (gh.cmd on Windows), a real gh further down PATH (outside the temp dir)
import shutil as _sh
real_dir = Path(tempfile.mkdtemp(prefix="real-gh-", dir=str(Path(__file__).parent)))
try:
    if os.name == "nt": _sh.copy(sys.executable, real_dir / "gh.exe")     # CreateProcess would pick this gh.exe over gh.cmd
    else:
        (real_dir / "gh").write_text("#!/bin/sh\necho REAL\n"); (real_dir / "gh").chmod(0o755)
    rec2 = T / "calls2.jsonl"
    fake_dir = fakegh.install(rec2)
    assert sorted(p.suffix for p in fake_dir.glob("gh.*")) in ([".cmd"], []) and (os.name != "nt" or (fake_dir / "gh.cmd").exists())
    os.environ["PATH"] = str(fake_dir) + os.pathsep + str(real_dir) + os.pathsep + os.environ["PATH"].replace(str(fake_dir) + os.pathsep, "")
    assert R.test_gh_path(["gh"], os.environ).startswith(str(fake_dir)), "the guard resolves the temp-dir fake"
    rc, out = R.run(["gh", "issue", "comment", "1161", "--body", "guard-1161"])
    assert rc == 0 and out.strip() == "ok", (rc, out)
    assert "guard-1161" in rec2.read_text(encoding="utf-8"), "the fake got the call: the real gh did not run"
finally: _sh.rmtree(real_dir, ignore_errors=True)
print("ok fake gh runs, not the real one further down PATH")
print("all scrub tests ok")
