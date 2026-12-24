"""#4343 part 1D: the cap and the alarm on new tasks. Run: python3 tools/runner/test_intake_cap.py
Fake clocks, injected fakes; never the real gh or the owner channel."""
import json, os, subprocess, sys, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import intake_cap as I

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))

NOW = 1_800_000_000
def iss(n, creator=None, age_h=1, title="t", labels=()):
    return {"number": n, "title": title, "created": NOW - age_h * 3600, "labels": [*(["creator:" + creator] if creator else []), *labels]}
def many(creator, k, age_h=2, start=1000): return [iss(start + j, creator, age_h) for j in range(k)]
def tmp(): return Path(tempfile.mkdtemp()) / "s.json"

# ---- constants live in the module ----
check("constants", (I.MACHINE_CAP, I.ALARM_ALL, I.LATER_ALL) == (30, 130, 180))

# ---- 1. counting: total and per class, tag first, title family when the tag is missing ----
c = I.counts([iss(1, "diagnosis"), iss(2, "owner"), iss(3, "agent"), iss(4, None, title="Deploy failed"), iss(5, None, title="Follow-up: x"),
              iss(6, None, title="something else"), iss(7, "retro", age_h=30), iss(8, "health", labels=["rolling-list"])], NOW)
check("total counts the 24 h window only", c["total"] == 6, c)
check("class split", c["class"] == {"machine": 3, "owner": 1, "agent": 2}, c["class"])
check("title family when the tag is missing", c["creator"].get("deploy") == 1 and c["creator"].get("followup") == 1, c["creator"])
check("untagged unknown title is not machine", c["creator"].get("untagged") == 1)
check("rolling list issues are not counted", "health" not in c["creator"])
check("per creator in 60 min", I.counts([iss(1, "canary", age_h=0.5), iss(2, "canary", age_h=3)], NOW)["creator_hour"] == {"canary": 1})
check("top 3 names the biggest", [k for k, _ in I.counts(many("a", 4) + many("b", 3, start=2000) + many("c", 2, start=3000) + many("d", 1, start=4000), NOW)["top3"]] == ["a", "b", "c"])

# ---- 2. machine cap: 30 in 24 h and 5 per creator per 60 min ----
under = I.counts(many("followup", 29), NOW)
over = I.counts(many("followup", 30), NOW)
check("under the cap files", I.decide("diagnosis", "x", "", [], under, "on")["action"] == "file")
d = I.decide("diagnosis", "x", "", [], over, "on")
check("at the cap goes to the list", d["action"] == "list" and d["blocks"], d)
hour = I.counts(many("health", 5, age_h=0.2), NOW)
check("5 per creator in 60 min goes to the list", I.decide("health", "x", "", [], hour, "on")["action"] == "list")
check("another creator is not held by it", I.decide("diagnosis", "x", "", [], hour, "on")["action"] == "file")
check("4 in 60 min files", I.decide("health", "x", "", [], I.counts(many("health", 4, age_h=0.2), NOW), "on")["action"] == "file")
check("a reduced cap applies", I.decide("health", "x", "", [], I.counts(many("followup", 20), NOW), "on", cap=20)["action"] == "list")

# ---- 3. never capped (one test each), even over the cap ----
for name, args in (("owner", ("owner", "do this", "", [])), ("main red", ("main-red", "Main red for 30+ minutes: x", "", [])),
                   ("failed deploy", ("deploy", "Deploy failed", "", [])), ("P0", ("diagnosis", "x", "", ["P0"])),
                   ("security", ("health", "x", "", ["security"])), ("privacy", ("followup", "leak of privacy data", "", [])),
                   ("first canary of the day", ("canary", "Canary", "", []))):
    r = I.decide(*args, over, "on")
    check(f"never capped: {name}", r["action"] == "file" and r["reason"].startswith("never capped"), r)
check("the second canary of the day is capped", I.decide("canary", "Canary", "", [], I.counts(many("followup", 29) + [iss(9, "canary")], NOW), "on")["action"] == "list")
check("a plain deploy finding is capped", I.decide("deploy", "Deploy slow", "", [], over, "on")["action"] == "list")

# ---- 4. over 180 new in 24 h: a role-session task with no evidence gets P3 (#5068: no `later` label) ----
big = I.counts(many("agent", 181), NOW)
check("181 new, no evidence: low priority", I.decide("agent", "Make the menu nicer", "just nicer", [], big, "on")["action"] == "low")
for ev in ("Fix #4300 regression", "Alarm HYGIENE fired", "Failures went from 3 to 12 runs", "incident on Monday"):
    check(f"evidence files as today ({ev})", I.decide("agent", ev, "", [], big, "on")["action"] == "file", ev)
check("180 new is not over", I.decide("agent", "Make the menu nicer", "", [], I.counts(many("agent", 180), NOW), "on")["action"] == "file")
check("owner is never later", I.decide("owner", "Make it nicer", "", [], big, "on")["action"] == "file")

# ---- 5. the switch: off / log / on; unreadable count = file as today ----
check("off files", I.decide("diagnosis", "x", "", [], over, "off")["action"] == "file")
dl = I.decide("diagnosis", "x", "", [], over, "log")
check("log says what would be but blocks nothing", dl["action"] == "list" and not dl["blocks"], dl)
check("no count files", I.decide("diagnosis", "x", "", [], None, "on")["action"] == "file")
import hygiene_flags as HF
check("default mode is log", HF.FLAGS["intake-cap"] == "log" and HF.state("intake-cap", path=tmp()) == "log")

# ---- 6. over the cap: one dated line on the creator's list, nothing dropped ----
lists, st = {}, tmp()
def append(creator, line): lists.setdefault(creator, []).append(line); return f"https://x/issues/77#{creator}"
lg = Path(tempfile.mkdtemp()) / "groom_log.jsonl"
fetch30 = lambda: [{"number": 1000 + j, "title": "t", "created": NOW - 3600, "labels": ["creator:followup"]} for j in range(30)]
TITLE, BODY = "Diagnosis: runner failure 4401", "the whole finding text 12345"
r = I.for_filing("x/y", "diagnosis", TITLE, BODY, [], None, append_line=append, now=NOW, mode="on", path=st, fetch=fetch30, log_path=lg)
check("filer gets the list back", r and r["action"] == "list" and r["ref"].startswith("https://x/issues/77"), r)
line = (lists.get("diagnosis") or [""])[0]
check("one dated line, nothing dropped", len(lists.get("diagnosis", [])) == 1 and TITLE in line and BODY in line and time.strftime("%Y-%m-%d", time.localtime(NOW)) in line and "\n" not in line, line)
import hygiene_log
acts = hygiene_log.read(path=lg)
check("one hold action logged with undo", len(acts) == 1 and acts[0]["kind"] == "hold" and acts[0]["issue"] == 77 and acts[0]["undo"].get("title") == TITLE, acts)
# the list cannot be written: file as today (nothing is lost)
check("append failure = file as today", I.for_filing("x/y", "diagnosis", TITLE, BODY, [], None, append_line=lambda c, l: None, now=NOW, mode="on", path=tmp(), fetch=fetch30, log_path=lg) is None)
check("append raising = file as today", I.for_filing("x/y", "diagnosis", TITLE, BODY, [], None, append_line=lambda c, l: 1 / 0, now=NOW, mode="on", path=tmp(), fetch=fetch30, log_path=lg) is None)
check("count unreadable = file as today", I.for_filing("x/y", "diagnosis", TITLE, BODY, [], None, append_line=append, now=NOW, mode="on", path=tmp(), fetch=lambda: 1 / 0) is None)
fetch181 = lambda: [{"number": 1000 + j, "title": "t", "created": NOW - 3600, "labels": ["creator:agent"]} for j in range(181)]
rl = I.for_filing("x/y", "agent", "Make it nicer", "", [], None, now=NOW, mode="on", path=tmp(), fetch=fetch181)
check("low priority comes back as P3", rl and rl["action"] == "low" and rl["labels"] == ["P3"], rl)
check("never-capped finding passes through for_filing", I.for_filing("x/y", "owner", "o", "", [], None, append_line=append, now=NOW, mode="on", path=tmp(), fetch=fetch30) is None)
check("off does not even count", I.for_filing("x/y", "diagnosis", "t", "", [], None, mode="off", fetch=lambda: 1 / 0) is None)

# ---- 7. log mode: blocks nothing, would_have says what would have been ----
st2, calls = tmp(), []
for k in range(3):
    r = I.for_filing("x/y", "diagnosis", f"t{k}", "", [], None, append_line=lambda c, l: calls.append(l), now=NOW + k, mode="log", path=st2, fetch=fetch30)
    check("log mode files as today", r is None)
I.for_filing("x/y", "agent", "Make it nicer", "", [], None, now=NOW + 5, mode="log", path=st2, fetch=fetch181)
w = I.would_have(now=NOW + 10, path=st2)
check("log mode wrote no list line", not calls)
check("would_have counts", w["listed"] == 3 and w["low"] == 1 and w["by_creator"] == {"diagnosis": 3, "agent": 1}, w)
check("would_have forgets after 24 h", I.would_have(now=NOW + 2 * 86400, path=st2)["listed"] == 0)
check("would_have on an empty state", I.would_have(now=NOW, path=tmp())["listed"] == 0)

# ---- 8. the gh list: one list issue per creator, a comment per line (fake gh) ----
class R:
    def __init__(s, out, rc=0): s.stdout, s.returncode, s.stderr = out, rc, ""
gh_calls = []
def fake_gh(existing):
    def run(args, **kw):
        gh_calls.append(list(args))
        if "POST" in args: return R(json.dumps({"number": 90, "html_url": "https://x/issues/90"}))
        return R(json.dumps(existing))
    return run
ap = I.gh_append_line("x/y", fake_gh([]))("health", "line one")
check("first line creates the list", ap == "https://x/issues/90" and any("title=Rolling list: health" in a for c in gh_calls for a in c) and any("labels[]=creator:health" in c for c in gh_calls), gh_calls)
gh_calls.clear()
ap = I.gh_append_line("x/y", fake_gh([{"number": 90, "title": "Rolling list: health", "html_url": "https://x/issues/90"}]))("health", "line two")
check("next line is a comment on it", ap == "https://x/issues/90" and any(c[3].endswith("/issues/90/comments") for c in gh_calls if "POST" in c), gh_calls)

# ---- 9. fetch: pages stop at the window; PRs left out ----
def pages(rows):
    def run(args, **kw): p = int(args[1].rsplit("page=", 1)[1]); return R(json.dumps(rows[(p - 1) * 100:p * 100]))
    return run
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
rows = [{"number": n, "title": "x", "created_at": iso(NOW - n * 600), "labels": [{"name": "creator:retro"}]} for n in range(1, 301)] + [{"number": 999, "created_at": iso(NOW - 60), "pull_request": {}, "title": "pr", "labels": []}]
got = I.fetch_created("x/y", pages(rows), NOW)
check("fetch keeps the last 24 h and no PRs", len(got) == 144 and all(g["number"] != 999 for g in got), len(got))
try: I.fetch_created("x/y", lambda a, **k: R("", 1), NOW); check("fetch raises on gh failure", False)
except RuntimeError: pass

# ---- 10. alarms and the hourly tick ----
def week_issues(per_day, creators=("followup",), days=7, start=5000):
    out, n = [], start
    for d in range(days):
        for j in range(per_day):
            out.append({"number": n, "title": "t", "created": NOW - (d * 24 + 1 + (j % 20) * 0.5) * 3600, "labels": ["creator:" + creators[j % len(creators)]]}); n += 1
    return out
sent = []
send = lambda s, t: sent.append((s, t))
rt = Path(tempfile.mkdtemp())
res = I.tick(NOW, rt, send=send, mode="log", fetch=lambda n: (week_issues(140, ("followup", "diagnosis", "agent", "agent")), []))
check("alarm above 130 names the top 3", res and "all-130" in res["alarms"] and "agent" in dict(sent)["all-130"] and "followup" in dict(sent)["all-130"], (res, sent))
check("no alarm at 130", not [s for s, _ in I.alarms(I.counts(many("agent", 130), NOW), 30, None, None, None)])
check("machine cap alarm", "machine-cap" in [s for s, _ in I.alarms(I.counts(many("followup", 30), NOW), 30, None, None, None)])
check("cap alarm follows the reduced cap", "machine-cap" in [s for s, _ in I.alarms(I.counts(many("followup", 20), NOW), 20, None, None, None)])
pile = lambda cn, cp, np=60, nn=40: I.alarms(I.counts(many("agent", nn), NOW), 30, np, cn, cp)
check("pile: two days in a row", "pile" in [s for s, _ in pile(10, 10)], pile(10, 10))                 # 40-10 = 30 > 20 and 60-10 = 50 > 20
check("pile: one day only is quiet", "pile" not in [s for s, _ in pile(10, 55)])
check("pile: closing keeps up is quiet", "pile" not in [s for s, _ in pile(30, 30)])
check("pile unknown is quiet", "pile" not in [s for s, _ in I.alarms(I.counts(many("agent", 40), NOW), 30, None, None, None)])
# one alarm each per day, the tick runs once an hour
sent.clear()
check("tick is once an hour", I.tick(NOW + 600, rt, send=send, mode="log", fetch=lambda n: (week_issues(140), [])) is None and not sent)
I.tick(NOW + 3700, rt, send=send, mode="log", fetch=lambda n: (week_issues(140, ("followup", "agent")), []))
check("same alarm not twice a day", not [s for s, _ in sent if s == "all-130"], sent)
sent.clear()
I.tick(NOW + 86400 + 7200, rt, send=send, mode="log", fetch=lambda n: ([{**i, "created": i["created"] + 86400 + 7200} for i in week_issues(140, ("agent",))], []))
check("next day the alarm can come again", [s for s, _ in sent if s == "all-130"], sent)
check("tick off does nothing", I.tick(NOW, Path(tempfile.mkdtemp()), send=send, mode="off", fetch=lambda n: (week_issues(200), [])) is None)
check("tick never raises", I.tick(NOW, Path(tempfile.mkdtemp()), send=send, mode="log", fetch=lambda n: 1 / 0) is None)
check("tick silent under tests without fetch", I.tick(NOW, Path(tempfile.mkdtemp())) is None)
# the pile alarm through the tick (48 h of data needed)
sent.clear()
wk = week_issues(40, ("agent",))
I.tick(NOW, Path(tempfile.mkdtemp()), send=send, mode="log", fetch=lambda n: (wk, [NOW - 3600 * k for k in range(1, 11)] + [NOW - 86400 - 3600 * k for k in range(1, 11)]))
check("tick raises the pile alarm", "pile" in [s for s, _ in sent], sent)

# ---- 11. the cap steps down by itself, never up ----
check("under 20 average: 30 -> 25", I.step_cap(15, 30, 0, NOW) == 25)
check("then 25 -> 20 (a week later)", I.step_cap(15, 25, NOW - 8 * 86400, NOW) == 20)
check("not twice in a week", I.step_cap(15, 25, NOW - 86400, NOW) == 25)
check("never below 20", I.step_cap(1, 20, 0, NOW) == 20)
check("a busy week does not step down", I.step_cap(25, 30, 0, NOW) == 30)
check("never up by itself", I.step_cap(100, 20, 0, NOW) == 20 and I.step_cap(100, 25, 0, NOW) == 25)
check("unknown average keeps it", I.step_cap(None, 30, 0, NOW) == 30)
sd = Path(tempfile.mkdtemp())
I.tick(NOW, sd, send=send, mode="log", fetch=lambda n: (week_issues(10, ("followup",)), []))
check("state file holds the stepped cap", json.loads((sd / "intake_cap.json").read_text())["cap"] == 25 and I.current_cap(sd / "intake_cap.json") == 25)
check("a bad cap in the state means 30", (lambda p: (p.write_text('{"cap": 99}'), I.current_cap(p))[1])(tmp()) == 30)
check("a broken state file means 30", (lambda p: (p.write_text("{nope"), I.current_cap(p))[1])(tmp()) == 30)

# ---- 12. the file.py hook: log mode never changes what is filed; a raising module files as today ----
os.environ["HYGIENE_INTAKE_CAP"] = "on"
import file as F
posted = []
def g_fake(machine_30):
    def g(args, **kw):
        a = " ".join(args)
        if "POST" in args: posted.append(list(args)); return R(json.dumps({"number": 56, "html_url": "https://x/issues/56"}))
        if "state=all&per_page=100&page=1" in a or "sort=created" in a: return R(json.dumps([{"number": 1000 + j, "title": "t", "state": "open", "created_at": iso(time.time() - 600), "labels": [{"name": "creator:followup"}]} for j in range(30 if machine_30 else 0)]))
        if "labels=rolling-list" in a: return R("[]")
        return R("[]")
    return g
import io, contextlib
F.gh = g_fake(True)
with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
    rc = F.main(["issue", "--title", "Diagnosis: runner failure 1", "--body", "b\n\n## Acceptance\n- x", "--creator", "diagnosis", "--path", "tools/file.py"])
creates = [c for c in posted if c[3].endswith("/issues")]
check("file.py over the cap: a rolling list instead of the issue", rc == 0 and len(creates) == 1 and any(a == "title=Rolling list: diagnosis" for a in creates[0]) and "Diagnosis: runner failure 1" in " ".join(creates[0]), (rc, posted))
posted.clear(); F.gh = g_fake(False)
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    rc = F.main(["issue", "--title", "Diagnosis: runner failure 2", "--body", "b\n\n## Acceptance\n- x", "--creator", "diagnosis", "--path", "tools/file.py"])
check("file.py under the cap files as today", rc == 0 and len(posted) == 1 and "title=Diagnosis: runner failure 2" in posted[0], posted)
posted.clear(); F.gh = g_fake(True)
os.environ["HYGIENE_INTAKE_CAP"] = "log"
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    rc = F.main(["issue", "--title", "Diagnosis: runner failure 3", "--body", "b\n\n## Acceptance\n- x", "--creator", "diagnosis", "--path", "tools/file.py"])
check("file.py in log mode files as today", rc == 0 and len(posted) == 1 and "title=Diagnosis: runner failure 3" in posted[0], posted)
posted.clear(); os.environ["HYGIENE_INTAKE_CAP"] = "on"
real = I.for_filing; I.for_filing = lambda *a, **k: 1 / 0
try:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = F.main(["issue", "--title", "Diagnosis: runner failure 4", "--body", "b\n\n## Acceptance\n- x", "--creator", "diagnosis", "--path", "tools/file.py"])
finally: I.for_filing = real
check("file.py keeps working when intake_cap raises", rc == 0 and len(posted) == 1, (rc, posted))
posted.clear()
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    F.main(["pr", "--title", "p", "--head", "x"])
check("a PR never goes through the cap", not any("rolling" in " ".join(c) for c in posted))

# a `would` line written by file.py while tick fetched is not lost (tick re-reads before it saves)
import tempfile as _t2
rd2 = Path(_t2.mkdtemp()); sp2 = rd2 / "intake_cap.json"
def fetch_race(n): I._record_would("health", "list", n, sp2); return ([], [])
I.tick(NOW, rd2, fetch=fetch_race, mode="log")
check("tick keeps a would line written while it fetched", any(x[1] == "health" for x in I.load(sp2).get("would", [])), I.load(sp2))

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")
