"""#5283: file.py and msg.py queue the write and return at once; the watchdog posts the queue in order. Fakes only, no gh, no herdr.
Run: python3 tools/runner/test_jobq_5283.py"""
import contextlib, io, json, os, subprocess, sys, tempfile, time
from pathlib import Path
RUNS = Path(tempfile.mkdtemp(prefix="runs-jobq-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-jobq-"); os.environ["HYGIENE_MEASURED"] = "off"
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import jobq as Q
import msg as M
import file as F

def fresh():
    for p in sorted((RUNS / "jobq").glob("*")) if (RUNS / "jobq").exists() else []: p.unlink()
    for n in ("jobq.beat", "msg_open.json"): (RUNS / n).unlink(missing_ok=True)

def call(fn, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = fn(argv)
    return rc, out.getvalue(), err.getvalue()

posts, reads = [], []
LIST = []
def fake_gh(args, **kw):
    if args[:3] == ["api", "-X", "POST"]:
        posts.append(args); return subprocess.CompletedProcess(args, 0, json.dumps({"number": 900 + len(posts), "html_url": f"https://x/issues/{900 + len(posts)}"}), "")
    reads.append(args); return subprocess.CompletedProcess(args, 0, json.dumps(LIST), "")
F.gh = fake_gh
BODY = "text\n\n## Acceptance\n- x"
ISSUE = ["issue", "--title", "Alpha thing", "--body", BODY, "--creator", "owner"]

# 1 no watchdog (no beat): as before, posted at once
fresh(); rc, out, _ = call(F.main, ISSUE)
assert rc == 0 and "https://x/issues/901" in out and len(posts) == 1, (rc, out)
assert len(reads) == 1, ("the issue list is read once", reads)

# 2 watchdog alive: queued, nothing posted, the list read at most once
fresh(); Q.beat(); posts.clear(); reads.clear()
rc, out, _ = call(F.main, ["issue", "--title", "Beta thing", "--body", BODY, "--creator", "owner"])
assert rc == 0 and out.startswith("queued ") and not posts and len(reads) == 1, (rc, out, reads)
assert "runner" not in sys.modules, "filing does not import the runner module"
# 2b a second filing of the same title is refused at once, although the first is still in the queue
rc, _, err = call(F.main, ["issue", "--title", "Beta thing", "--body", BODY, "--creator", "owner"])
assert rc == 2 and "duplicate" in err and len(Q.jobs()) == 1, (rc, err)
# 2c refusals are told at once
rc, _, err = call(F.main, ["issue", "--title", "No list", "--body", "x"])
assert rc == 2 and "Acceptance" in err and len(Q.jobs()) == 1, err
# 2d --wait keeps the old behaviour
rc, out, _ = call(F.main, ["issue", "--title", "Gamma thing", "--body", BODY, "--creator", "owner", "--wait"])
assert rc == 0 and "https://x/issues/" in out and len(posts) == 1, out

# 3 a fresh cache: no read of the issue list at all, and its titles are duplicates
import ghcache
fresh(); reads.clear(); posts.clear()
now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 99999))
cache = {"ts": time.time(), "open_complete": True, "open": [{"number": 5, "title": "Cached title", "body": "", "labels": [], "createdAt": now_iso}], "closed": [], "closed_total": 0}
real_usable, ghcache._usable = ghcache._usable, lambda now, max_age=None: cache
real_repo, ghcache.REPO = ghcache.REPO, F.P.get(F.P.load()["default"])["repo"]
rc, out, _ = call(F.main, ["issue", "--title", "Delta thing", "--body", BODY, "--creator", "owner", "--wait"])
assert rc == 0 and not reads, (out, reads)
rc, _, err = call(F.main, ["issue", "--title", "Cached title", "--body", BODY, "--creator", "owner"])
assert rc == 2 and "duplicate of #5" in err and not reads, err
ghcache._usable, ghcache.REPO = real_usable, real_repo

# 4 plain comments and PRs are queued too
fresh(); Q.beat(); posts.clear()
rc, out, _ = call(F.main, ["comment", "--issue", "7", "--body", "hello"])
assert rc == 0 and out.startswith("queued ") and not posts, out
rc, out, _ = call(F.main, ["pr", "--title", "P", "--body", "b", "--head", "lane/1", "--label", "pack"])
assert rc == 0 and out.startswith("queued ") and not posts, out

# 5 the watchdog posts in order; a PR's labels follow it
assert len(Q.drain(Q.post, lambda j: True)) == 3, Q.jobs()      # comment, pr, its labels
assert [p[3].split("/")[-1] for p in posts] == ["comments", "pulls", "labels"] and not Q.jobs(), posts
assert Q.drain(Q.post, lambda j: True) == [] and len(posts) == 3

# 6 a job that fails twice: ONE alarm with its id, it stays; order is kept until then
fresh(); alarms, ran = [], []
a = Q.enqueue("x", {}); b = Q.enqueue("x", {})
def run(job): ran.append(job["id"]); return job["id"] != a, "boom"
al = lambda job: (alarms.append(job["id"]), True)[1]
assert Q.drain(run, al, now=1000) == [] and ran == [a] and not alarms, "first failure: wait, the later job waits too"
assert Q.drain(run, al, now=1001) == [] and ran == [a], "not retried at once"
assert Q.drain(run, al, now=2000) == [b] and ran == [a, a, b] and alarms == [a], (ran, alarms)
assert Q.drain(run, al, now=9000) == [] and ran == [a, a, b] and alarms == [a], "one alarm, no third try"
assert [j["id"] for _, j in Q.jobs()] == [a], "it stays in the queue"
# 6b an alarm that was not delivered is tried again
fresh(); alarms.clear(); c = Q.enqueue("x", {})
Q.drain(lambda j: (False, "n"), lambda j: False, now=1000); Q.drain(lambda j: (False, "n"), lambda j: False, now=2000)
Q.drain(run, al, now=3000); Q.drain(run, al, now=4000)
assert alarms == [c], alarms

# 7 a restart in the middle of a post: never posted again, one alarm
fresh(); ran.clear(); alarms.clear(); d = Q.enqueue("x", {})
class Kill(BaseException): pass
def die(job): raise Kill()
try: Q.drain(die, al)
except Kill: pass
assert Q.drain(run, al) == [] and ran == [] and alarms == [d], (ran, alarms)
Q.drain(run, al); assert alarms == [d] and ran == []
# 7b retry puts it back
assert Q.retry(d) and Q.drain(run, al) == [d]

# 8 a retried issue or comment that did reach GitHub is not posted again
fresh(); posts.clear()
LIST[:] = [{"number": 44, "title": "Eps", "state": "open", "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "body": "hello"}]
for payload in ({"args": ["api", "-X", "POST", "repos/o/r/issues", "-f", "title=Eps"], "repo": "o/r", "title": "Eps"},
                {"args": ["api", "-X", "POST", "repos/o/r/issues/7/comments", "-f", "body=hello"], "repo": "o/r", "comment": {"n": 7, "body": "hello"}}):
    ok, _ = Q.post({"id": "j", "kind": "gh", "payload": payload, "fails": 1, "at": time.time()})
    assert ok and not posts, posts
LIST[:] = []

# 8b two issues queued back to back on the same file: both are posted as written, no `Blocked by` line (#5268: the start rule keeps them apart)
fresh(); Q.beat(); posts.clear()
for t in ("Zeta one", "Zeta two"):
    rc, out, _ = call(F.main, ["issue", "--title", t, "--body", f"change tools/runner/jobq.py for {t}\n\n## Acceptance\n- x", "--creator", "owner"])
    assert rc == 0 and out.startswith("queued "), out
Q.drain(Q.post, al)
bodies = [next(a for a in p if a.startswith("body=")) for p in posts]
assert len(bodies) == 2 and not any("Blocked by" in b for b in bodies), bodies

# 9 msg.py send: queued with its id, posted later with the same header; a wrong receiver is refused at once; no runner import
fresh(); Q.beat(); sent = []
rc, out, _ = call(M.main, ["send", "orchestrator", "ASK", "q", "--from", "executor"])
assert rc == 0 and out.startswith("queued m"), out
mid = out.split()[1]; assert f"ASK {mid} " in out
rc, _, err = call(M.main, ["send", "inspector", "TASK", "do", "--from", "executor"])
assert rc == 2 and "refused" in err and len(Q.jobs()) == 1, err
M._real_hc = lambda *a, **k: (sent.append(a), (0, ""))[1]
os.environ["OREN_TEST"] = "0"      # the send itself goes to the fake above
assert Q.drain(Q.post, al) == [mid]
os.environ["OREN_TEST"] = "1"
assert sent[0][1] == "orchestrator" and f"ASK {mid} " in sent[0][2] and mid in M.load()["open"], sent
# 9b the real send path never imports the runner
code = ("import sys, msg\nimport term_adapter as TA\nTA.gated = lambda a, raw, runs, timeout=300: (0, '')\nmsg._real_hc('send', 'x', 't', timeout=1)\n"
        "sys.exit(1 if 'runner' in sys.modules else 0)")
assert subprocess.run([sys.executable, "-c", code], cwd=HERE).returncode == 0

# 10 journal notes: queued; a refused one is told at once
import journal_events as E
fresh(); Q.beat()
rc, out, _ = call(E.main, ["note", "executor", "all", "good"])
assert rc == 0 and out.startswith("queued ") and len(Q.jobs()) == 1, out
rc, out, _ = call(E.main, ["note", "executor", "mail", "someone@example.com"])
assert rc == 1 and "refused" in out and len(Q.jobs()) == 1, out
assert len(Q.drain(Q.post, al)) == 1 and any((e.get("detail") or {}).get("note") == "all good" for e in E.J.read(event="note", runs=RUNS))

# 11 the watchdog drains from its fast pass and keeps the queue's beat
import watchdog as W
assert "jobq_kick" in [n for n, _ in W.FAST_STEPS]
fresh(); assert not Q.alive()
W.R.RUNS = RUNS; W.jobq_kick(); W.join_bg()
assert Q.alive()
# 12 a herdr timeout: the next message is not sent, so it stays queued with no failure and no alarm, and the pass ends
import ghcache, term_adapter as TA
fresh(); alarms.clear(); calls = []
class Hung:
    def call(self, args, timeout=300): calls.append(args); return 124, "timed out after 30 s"
M._real_hc = lambda *a, timeout=30: TA.raw(a, Hung(), RUNS, timeout=timeout)
ids = [Q.enqueue("msg", {"from": "executor", "to": "orchestrator", "kind": "ASK", "text": t}) for t in ("one", "two", "three")]
os.environ["OREN_TEST"] = "0"; ghcache._TICK.cap = 30; ghcache._TICK.hc_down = False
assert Q.drain(Q.post, al) == []
os.environ["OREN_TEST"] = "1"; ghcache._TICK.cap = None; ghcache._TICK.hc_down = False
left = [j for _, j in Q.jobs()]
assert len(calls) == 1 and [j["state"] for j in left] == ["stuck", "queued", "queued"], (calls, left)
assert [j["fails"] for j in left[1:]] == [0, 0] and alarms == [ids[0]], (left, alarms)

# 13 the drain lock survives a reload: a second pass does nothing while the first one runs
import importlib, threading
fresh(); ran.clear(); Q.enqueue("x", {}); inside, go = threading.Event(), threading.Event()
def slow(job): inside.set(); go.wait(10); return True, ""
t = threading.Thread(target=Q.drain, args=(slow, al)); t.start(); assert inside.wait(10)
importlib.reload(Q)
assert Q.drain(run, al) == [] and ran == [] and [j["state"] for _, j in Q.jobs()] == ["running"], Q.jobs()
go.set(); t.join(10); assert not Q.jobs()

# 14 a retried title or comment is compared as it was posted: names and project names scrubbed
fresh(); posts.clear()
real_all, F.scrub.scrub_all = F.scrub.scrub_all, lambda text, *a: text.replace("hidden", "x")
LIST[:] = [{"number": 45, "title": "x title", "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "body": "x body"}]
for payload in ({"args": [], "repo": "o/r", "title": "hidden title"}, {"args": [], "repo": "o/r", "comment": {"n": 7, "body": "hidden body"}}):
    assert Q.post({"id": "j", "kind": "gh", "payload": payload, "fails": 1, "at": time.time()}) == (True, "already posted") and not posts
F.scrub.scrub_all = real_all; LIST[:] = []

# 15 an unknown receiver is never queued: sent at once, exit 1
fresh(); Q.beat(); M._real_hc = lambda *a, **k: (1, "no such terminal")
os.environ["OREN_TEST"] = "0"
rc, out, _ = call(M.main, ["send", "nobody", "ASK", "q", "--from", "executor"])
os.environ["OREN_TEST"] = "1"
assert rc == 1 and not out.startswith("queued") and not Q.jobs(), (rc, out)
# 16 #5309: gh reported an error although the PR was created: the retry finds the open PR of the branch, adds its labels, counts as posted
fresh(); Q.beat(); posts.clear(); reads.clear(); alarms.clear()
def gh_pr_err(args, **kw):
    if args[:3] == ["api", "-X", "POST"]:
        posts.append(args); return subprocess.CompletedProcess(args, 1 if args[3].endswith("/pulls") else 0, "{}", "502")
    reads.append(args)
    return subprocess.CompletedProcess(args, 0, json.dumps([{"number": 55, "html_url": "https://x/pull/55"}] if "head=o:lane/9" in args[1] else []), "")
F.gh = gh_pr_err
pr = {"args": ["api", "-X", "POST", "repos/o/r/pulls", "-f", "title=P", "-f", "head=lane/9"], "repo": "o/r", "title": "P", "labels": ["pack"], "pr": True}
Q.enqueue("gh", pr)
assert Q.drain(Q.post, al, now=1000) == [] and len(posts) == 1 and not reads, (posts, reads)
assert len(Q.drain(Q.post, al, now=2000)) == 2 and not Q.jobs() and not alarms, (Q.jobs(), alarms)
assert [p[3] for p in posts] == ["repos/o/r/pulls", "repos/o/r/issues/55/labels"] and "labels[]=pack" in posts[1], posts
assert "state=open" in reads[0][1], reads
# 16b no open PR of the branch: it is posted again, as before
fresh(); posts.clear()
Q.post({"id": "j", "kind": "gh", "payload": {**pr, "args": [*pr["args"][:-1], "head=lane/8"]}, "fails": 1, "at": time.time()})
assert [p[3] for p in posts] == ["repos/o/r/pulls"], posts

# 17 #5309: a queued post has a time limit; a post cut by it may have been posted (never again by itself) and the queue goes on
fresh(); Q.beat(); posts.clear(); alarms.clear(); limits = []
def gh_hung(args, **kw):
    limits.append(kw.get("timeout"))
    if "repos/o/r/issues/1/comments" in args: raise subprocess.TimeoutExpired(args, kw.get("timeout"))
    posts.append(args); return subprocess.CompletedProcess(args, 0, "{}", "")
F.gh = gh_hung
hung, ok_job = [Q.enqueue("gh", {"args": ["api", "-X", "POST", f"repos/o/r/issues/{n}/comments"], "repo": "o/r"}) for n in (1, 2)]
assert Q.drain(Q.post, al) == [ok_job] and alarms == [hung], (Q.jobs(), alarms)
left = Q.jobs()[0][1]
assert left["state"] == "stuck" and "may have" in left["why"], left
assert limits == [F.QUEUED_POST_S] * 2 and 0 < F.QUEUED_POST_S < 900, limits
F.gh = fake_gh

# 18 #5309: one helper finds the run folder without the runner; the five readers use it
import rundir
assert rundir.runs() == RUNS
for name in ("task_hygiene", "hygiene_flags", "hygiene_log", "intake_cap", "churn"):
    src = (HERE / f"{name}.py").read_text(encoding="utf-8")
    assert "rundir.runs()" in src and 'sys.modules.get("runner")' not in src, name
print("test_jobq_5283: ok")

# #6348: retry a list comment after its response and the verification read fail.
# The same marker can also be found in the initial body of a new rolling list.
for existing, timeout in ((True, False), (False, False), (True, True)):
    list_runs = tempfile.mkdtemp(prefix="rolling-list-retry-")
    item = {"number": 7, "title": "Rolling list: agent", "body": ""}
    issues = [item] if existing else []
    comments, writes = [], []
    def list_gh(args, **kw):
        if "-X" in args:
            writes.append(args)
            body = next(a[5:] for a in args if a.startswith("body="))
            if existing:
                comments.append({"body": body})
            else:
                item["body"] = body
                issues.append(item)
            if timeout: raise subprocess.TimeoutExpired(args, 60)
            return subprocess.CompletedProcess(args, 1, "", "lost response")
        url = args[1]
        if "state=all&labels=" in url and len(writes) == 1 and not read_failed:
            read_failed.append(True)
            return subprocess.CompletedProcess(args, 0 if timeout else 1, "[]", "failed verification")
        if "/comments?" in url:
            out = comments
        elif "labels=" in url:
            out = issues
        else:
            assert "state=all" in url, args
            out = []
        return subprocess.CompletedProcess(args, 0, json.dumps(out), "")

    payload = {"repo": "test/repo", "title": "Fallback task", "body": "Full finding",
               "args": ["api", "-X", "POST", "repos/test/repo/issues",
                        "title=Fallback task", "body=Full finding"],
               "rolling_list": {"creator": "agent", "line": "Finding summary", "cap_reason": "daily cap" if timeout else None}}
    read_failed = []
    jid = Q.enqueue("gh", payload, runs=list_runs)
    F.gh = list_gh
    run_list_job = lambda job: Q.post(job, runs=list_runs)
    assert Q.drain(run_list_job, lambda job: False, runs=list_runs, now=10) == []
    assert len(writes) == 1 and Q.jobs(list_runs)[0][1]["fails"] == 1
    assert Q.drain(run_list_job, lambda job: False, runs=list_runs, now=10 + Q.RETRY_S) == [jid]
    assert len(writes) == 1 and not Q.jobs(list_runs)

# Exercise the fallback issue generated by the filer, including the ready label removal.
fallback_runs = tempfile.mkdtemp(prefix="rolling-list-fallback-")
os.environ["RUNNER_RUNS"] = fallback_runs
os.environ["HYGIENE_VALUE_GATE"] = "on"
os.environ["HYGIENE_INTAKE_RULES"] = "off"
Q.beat()
writes = []
def broken_list(args, **kw):
    if "-X" not in args:
        if "state=open&labels=" in args[1]:
            return subprocess.CompletedProcess(args, 0, '[{"number":7,"title":"Rolling list: agent"}]', "")
        return subprocess.CompletedProcess(args, 0, "[]", "")
    writes.append(args)
    if args[3].endswith("/comments"):
        return subprocess.CompletedProcess(args, 1, "", "write rejected")
    return subprocess.CompletedProcess(args, 0, '{"number":17}', "")

F.gh = broken_list
body = "Problem: the watchdog restarts lanes\nGain: speed, fewer lost runs\nMeasured: 4 failed runs in the log\n" + BODY
rc, out, _ = call(F.main, ["issue", "--title", "Lanes restart twice", "--body", body,
                          "--area", "factory", "--label", "P2", "--label", "ready-for-agent"])
assert rc == 0 and out.startswith("parked: queued ") and not writes, (rc, out, writes)
assert Q.drain(Q.post, lambda job: False) == [out.split()[-1]]
assert len(writes) == 2 and writes[0][3].endswith("/comments") and "title=Lanes restart twice" in writes[1], writes
assert "labels[]=ready-for-agent" not in writes[1], writes
assert any(a.startswith("body=") and "Measured: 4 failed runs" in a for a in writes[1]), writes
print("ok: #6348 rolling list retries and non-ready fallback")
