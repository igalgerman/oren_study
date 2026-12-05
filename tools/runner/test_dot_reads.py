#!/usr/bin/env python3
"""#2189 dot read ops ci_state / open_bugs / owner_questions_open: T0 allow-list + audit, stale/missing cache -> one line and no gh, no play data/secret/kid name in output,
no way to open a gate or merge. Fakes only. Run: python3 tools/runner/test_dot_reads.py"""
import inspect, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNS = tempfile.mkdtemp(prefix="dotreads-"); os.environ["RUNNER_RUNS"] = RUNS
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dot_ops as D, dot_reads as DR, ghcache, tiers as TI

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

# any gh / subprocess call in this module is a failure
ran = []
real = subprocess.run
subprocess.run = lambda *a, **k: ran.append(a) or (_ for _ in ()).throw(AssertionError("no subprocess"))
now = time.time()
def put(ts, **extra):
    ghcache.CACHE.write_text(json.dumps({"ts": ts, "open": [], "closed": [], "prs": [], **extra}), encoding="utf-8")

# 1. allow-list: T0 and an audit line
H = tempfile.mkdtemp(prefix="dotreads-home-")
for op in ("ci_state", "open_bugs", "owner_questions_open"):
    check(TI.rules()["dot_ops"][op]["tier"] == "T0", f"{op} is T0")
    calls = []
    r = D.call(op, {"number": 0} if op == "ci_state" else {}, home=H, run=lambda c: calls.append(c) or (0, "x"), alarm=lambda m: None, repo="o/r", rules=None)
    check(r["ok"] and calls and calls[0][1].endswith("dot_reads.py") and calls[0][2] == op, f"{op} runs dot_reads.py")
audit = [json.loads(l) for l in (Path(H) / "audit" / "dot_ops.jsonl").read_text().splitlines()]
check([a["op"] for a in audit] == ["ci_state", "open_bugs", "owner_questions_open"] and all(a["result"] == "done" for a in audit), "one audit line per op")

# 2. missing / stale cache: one line, no gh
if ghcache.CACHE.exists(): ghcache.CACHE.unlink()
for op in ("ci_state", "open_bugs", "owner_questions_open"):
    t = DR.answer(op, now=now); check("missing" in t and "\n" not in t, f"{op} missing cache: one line: {t!r}")
put(now - 3600)
for op in ("ci_state", "open_bugs", "owner_questions_open"):
    t = DR.answer(op, now=now); check("stale" in t and "\n" not in t, f"{op} stale cache: one line: {t!r}")
check(not ran, "no subprocess (no gh) was started")

# 3. fresh cache answers; output has no play data, secret or kid name
q = {"number": 7, "title": OQ_T if (OQ_T := __import__("owner_q").TITLE) else "", "comments": [
     {"body": "<!-- owner-q:abcd12345678 -->\n**שאלה:** Which colour?\n", "author": {"login": "igalgerman"}, "createdAt": "2026-12-01T00:00:00Z", "url": "u"}]}
bad = {"number": 9, "title": "bug", "labels": [{"name": "P1"}, {"name": "bug"}], "createdAt": "2026-12-01T00:00:00Z", "body": "Blocked by: #10", "state": "OPEN"}
put(now, open=[q, bad, {"number": 10, "title": "x", "labels": [], "state": "OPEN", "body": ""}],
    prs=[{"number": 3, "state": "OPEN", "title": "t", "statusCheckRollup": [{"state": "SUCCESS"}], "comments": [{"body": "VERDICT: GREEN"}]}],
    deploys={ghcache.REPO: [{"oid": "a", "title": "deploy", "ctx": {"d": {"state": "success"}}}]})
t = DR.answer("ci_state", now=now); check("PR t (#3): CI SUCCESS, review GREEN" in t and "last deploy: success" in t, "ci_state text: " + t)
t = DR.answer("ci_state", "9", now=now); check("#9" in t, "ci_state names the ETA of an issue: " + t)
t = DR.answer("open_bugs", now=now); check("bug (#9) P1" in t and "blocked by x (#10)" in t, "open_bugs: " + t)
t = DR.answer("owner_questions_open", now=now); check("abcd12345678 class A" in t, "owner_questions_open: " + t)
OQ = __import__("owner_q")
OQ._state = lambda: {"texts": {"abcd12345678": {"text": "use the api key sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA and playlog numbers"}}}
put(now, open=[q])
t = DR.answer("owner_questions_open", now=now); check("withheld" in t and "playlog" not in t and "sk-ant" not in t, "secret / play data replaced: " + t)

# 3b. the kid's name (a dummy one from the names file) in a question text and in a bug title: withheld
import dot_request
dot_request._names = lambda: ["Dummykid"]
OQ._state = lambda: {"texts": {"abcd12345678": {"text": "Does Dummykid like this?"}}}
put(now, open=[q, {"number": 11, "title": "Dummykid crash", "labels": [{"name": "P1"}, {"name": "bug"}], "createdAt": "2026-12-01T00:00:00Z", "body": "", "state": "OPEN"}])
t = DR.answer("owner_questions_open", now=now); check("withheld" in t and "Dummykid" not in t, "kid name in question text withheld: " + t)
check(DR._line("Dummykid crash") .startswith("withheld"), "kid name in an issue title withheld")

# 5. #2190 usage_line: T0 + audit, the same line as usage_report.py, no secret; missing data -> one honest line
import usage_report as UR
check(TI.rules()["dot_ops"]["usage_line"]["tier"] == "T0", "usage_line is T0")
calls = []
r = D.call("usage_line", {}, home=H, run=lambda c: calls.append(c) or (0, "x"), alarm=lambda m: None, repo="o/r")
check(r["ok"] and calls[0][1].endswith("dot_reads.py") and calls[0][2] == "usage_line", "usage_line runs dot_reads.py")
audit = [json.loads(l) for l in (Path(H) / "audit" / "dot_ops.jsonl").read_text().splitlines()]
check(audit[-1]["op"] == "usage_line" and audit[-1]["result"] == "done", "usage_line has an audit line")
rep = Path(RUNS) / "usage_report.txt"
if rep.exists(): rep.unlink()
t = DR.answer("usage_line", now=now); check("unavailable" in t and "\n" not in t and "USAGE" not in t, "no report: one honest line: " + t)
rep.write_text("", encoding="utf-8"); t = DR.answer("usage_line", now=now); check("unavailable" in t, "empty report file: one honest line: " + t)
want = UR.line({"week_pts": 7.5, "window": "last 24 h", "pts_per_busy_h": 1.25, "control_share": 40.0, "inspector_share": 5.0, "prompt_size": 30000, "local_per_pt": 12.0}, now)
rep.write_text("USAGE old line\n" + want + "\n", encoding="utf-8")
t = DR.answer("usage_line", now=now); check(t == " ".join(want.split()), "output equals the usage_report.py line: " + t)
rep.write_text(want + " sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA\n", encoding="utf-8")
t = DR.answer("usage_line", now=now); check("withheld" in t and "sk-ant" not in t, "a secret in the line is replaced: " + t)

# 6. #2191 throughput + cutover_state: T0 + audit, from caches only, honest when data is missing, no title/name/secret
import stats as ST
for op in ("throughput", "cutover_state"):
    check(TI.rules()["dot_ops"][op]["tier"] == "T0", f"{op} is T0")
    calls = []
    r = D.call(op, {}, home=H, run=lambda c: calls.append(c) or (0, "x"), alarm=lambda m: None, repo="o/r")
    check(r["ok"] and calls[0][1].endswith("dot_reads.py") and calls[0][2] == op, f"{op} runs dot_reads.py")
    audit = [json.loads(l) for l in (Path(H) / "audit" / "dot_ops.jsonl").read_text().splitlines()]
    check(audit[-1]["op"] == op and audit[-1]["result"] == "done", f"{op} has an audit line")
ev = Path(RUNS) / "stats.jsonl"; ST.LOG = ev
if ev.exists(): ev.unlink()
log = Path(RUNS) / "runner.log"
if log.exists(): log.unlink()
t = DR.answer("throughput", now=now); check("no events" in t and "\n" not in t, "throughput without data: one honest line: " + t)
ev.write_text("".join(json.dumps(e) + "\n" for e in [
    {"ts": now - 600, "issue": 1, "event": "merged"}, {"ts": now - 7200, "issue": 2, "event": "merged"},
    {"ts": now - 30 * 3600, "issue": 3, "event": "merged"},
    {"ts": now - 100, "issue": 1, "event": "review_pass"}, {"ts": now - 90, "issue": 2, "event": "review_fix"}]), encoding="utf-8")
lt = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - 60))
log.write_text(f"{lt} #5: BLOCKED: merge conflict\n{lt} #6: BLOCKED: merge conflict\n", encoding="utf-8")
t = DR.answer("throughput", now=now)
check("merges/h" in t and "reviews 1 pass / 1 fix" in t and "blocked" in t and "idle lane" in t, "throughput lines: " + t)
check("not recorded" in t, "no idle samples: said plainly: " + t)
(Path(RUNS) / "idle_lanes.jsonl").write_text("".join(json.dumps({"ts": now - 600 * k, "idle": 2}) + "\n" for k in range(6)) + json.dumps({"ts": now - 90000, "idle": 9}) + "\n", encoding="utf-8")
t = DR.answer("throughput", now=now); check("idle lane-hours (24 h): 2.0" in t, "#2329 idle lane-hours from the samples: " + t)
check("2 merges in 6 h" in t, "merge count of the last 6 h: " + t)
check("#5" not in t and "merge conflict x2" in t, "blocked by cause counts, no issue numbers: " + t)
log.write_text(f"{lt} #5: BLOCKED: crash of Dummykid file\n", encoding="utf-8")
t = DR.answer("throughput", now=now); check("Dummykid" not in t and "withheld" in t, "kid name in a blocked reason is withheld: " + t)
put(now)
t = DR.answer("cutover_state", now=now); check("three repos" in t and "owner to-do" in t, "cutover_state text: " + t)
check(not ran, "still no subprocess (no gh)")

# 7. #2191 digest: counts only, once a day, never in quiet hours
import dot_digest as DG
put(now, open=[{"number": 4242, "title": "Dummykid secret sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA playlog", "labels": [{"name": "P1"}, {"name": "bug"}, {"name": "blocked"}], "state": "OPEN"}],
    prs=[{"number": 77, "state": "OPEN", "title": "Dummykid PR"}])
d = DG.text(now)
check(d.startswith("Morning digest:") and "1 open PRs" in d and "1 open P0/P1 bugs" in d and "1 blocked" in d, "digest counts: " + d)
check(not any(w in d for w in ("Dummykid", "4242", "77", "sk-ant", "playlog", "secret")), "digest holds no title, number, name, play data or secret: " + d)
check(not DG.B.scan(d, ["Dummykid"]), "digest passes the bridge privacy scan")
check(DG.text(now + 7200) == "", "stale cache -> no digest (nothing guessed)")
lt = time.localtime(now); noon = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 12, 0, 0, 0, 0, -1))
put(noon)
sp = Path(RUNS) / "digest_state.json"
if sp.exists(): sp.unlink()
posts = []
check(DG.tick(noon - 5 * 3600, posts.append, sp, {}) == "quiet" and not posts and not sp.exists(), "inside quiet hours (default 22-8): nothing posted, day not marked")
check(DG.tick(noon, posts.append, sp, {"digest_quiet_hours": "11-13"}) == "quiet" and not posts, "configured quiet hours respected")
check(DG.tick(noon, posts.append, sp, {}) == "posted" and len(posts) == 1, "first call in daytime posts")
check(DG.tick(noon + 600, posts.append, sp, {}) == "done today" and DG.tick(noon + 3 * 3600, posts.append, sp, {}) == "done today" and len(posts) == 1, "posted once a day")
put(noon + 86400); check(DG.tick(noon + 86400, posts.append, sp, {}) == "posted" and len(posts) == 2, "next day posts again")
sp.unlink(); check(DG.tick(noon, lambda t: False, sp, {}) == "failed" and not sp.exists(), "a failed post does not mark the day")

# 8. the real post command: --as inspector, topic dot; exit 3 (NOT VERIFIED) counts as posted
cmds = []
check(DG.slack_post(lambda c, timeout=0: cmds.append(c) or (0, ""), "t") and "--as" in cmds[0] and cmds[0][cmds[0].index("--as") + 1] == "inspector" and cmds[0][cmds[0].index("--topic") + 1] == "dot", "post command has --as inspector and --topic dot")
check(DG.slack_post(lambda c, timeout=0: (3, ""), "t") is True and DG.slack_post(lambda c, timeout=0: (2, ""), "t") is False, "exit 3 counts as posted, exit 2 as failed")
if sp.exists(): sp.unlink()
check(DG.tick(noon, lambda t: DG.slack_post(lambda c, timeout=0: (3, ""), t), sp, {}) == "posted" and DG.tick(noon + 900, posts.append, sp, {}) == "done today", "after exit 3 the day is marked: no second digest")

# 4. no power over gates or merges: the module has no write path at all
src = inspect.getsource(DR)
check(not any(w in src for w in ("subprocess", "os.system", "Popen", "gh(", "owner_q.gate", "record_answer", "write_text", "merge(")), "dot_reads has no subprocess, write, gate or merge call")
check(D.hard_stop("ci_state", {"number": 0}) is None and D.main(["ci_state", "--sender", "x"]) == 2, "no sender flag")
rc = D.call("ci_state", {"number": 5, "x": 1}, home=H, run=lambda c: (0, ""), alarm=lambda m: None, repo="o/r")
check(not rc["ok"], "extra args refused")

# 2413: no row of these lists is a bare number; a missing title says "name not cached"
put(now, open=[bad, {"number": 10, "labels": [], "state": "OPEN", "body": ""}],
    prs=[{"number": 3, "state": "OPEN", "statusCheckRollup": [{"state": "SUCCESS"}], "comments": []}])
for op, arg in (("ci_state", None), ("open_bugs", None), ("task_card", 9)):
    for ln in DR.answer(op, arg, now=now).split("\n"):
        if re.search(r"#\d", ln) and not ln.startswith(("blocker: none", "result:")):
            check(re.search(r"\(#\d+\)", ln) and not re.match(r"(PR )?#\d", ln), f"{op}: name first, number after: {ln!r}")
check("name not cached (#3)" in DR.answer("ci_state", now=now) and "name not cached (#10)" in DR.answer("open_bugs", now=now), "missing titles say so")

subprocess.run = real
print("FAILED" if fails else "OK", len(fails)); sys.exit(1 if fails else 0)
