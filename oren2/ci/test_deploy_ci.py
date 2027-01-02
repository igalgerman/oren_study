# Unit test for the deploy workflow helper (#192): python3 oren2/ci/test_deploy_ci.py
import shutil
import subprocess, json, os, re, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_ci as d

NL = chr(10)
# parse: "ok <url>" is the LAST line of deploy.sh; D1 is bound unless deploy.sh warned
ok = d.parse("injected 1 2" + NL + "worker 3" + NL + "ok https://ab12.oren-game.pages.dev" + NL)
assert ok == {"ok": True, "url": "https://ab12.oren-game.pages.dev", "d1": True}, ok
bad = d.parse("WARNING: D1 not bound (token lacks 'D1: Edit'?): family saves stay on KV (#109)" + NL + "[{'code': 10000, 'message': 'Authentication error'}] None" + NL)
assert bad["ok"] is False and bad["d1"] is False and bad["url"] == "", bad
assert d.parse("")["ok"] is False
assert d.parse("ok None")["ok"] is False                      # success without a deployment url is not a deploy
print("ok parse")

# summary text: ok/fail, D1 yes/no
s = d.summary(ok); assert "ok" in s and "pages.dev" not in s and "D1 bound: yes" in s, s
s = d.summary(bad); assert "FAILED" in s and "D1 bound: no" in s, s
print("ok summary")

# smoke (#150): page loads, save round trip (random id, then deleted), D1 bound, /api/tts/status - against a fake site
STORE = {}
class H(BaseHTTPRequestHandler):
    broken = set()
    def log_message(self, *a): pass
    def _send(self, code, body, ct="application/json", h={}):
        b = body.encode(); self.send_response(code); self.send_header("content-type", ct); [self.send_header(k, v) for k, v in h.items()]; self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        page = "<html><body><div id=app>game</div></body></html>"      # #6242 the static files, with the headers of the live site
        if self.path == "/" and "page" not in H.broken: return self._send(200, page, "text/html; charset=utf-8", {"Cache-Control": "public, max-age=60" if "pagecache" in H.broken else "no-cache",
            "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex, nofollow", **({} if "referrer" in H.broken else {"Referrer-Policy": "no-referrer"})})
        if self.path == "/sw.js" and "sw" not in H.broken: return self._send(200, "sw", "text/javascript; charset=utf-8", {"Cache-Control": "no-cache"})
        if self.path == "/sfx/tap.mp3" and "sound" not in H.broken: return self._send(200, "mp3", "text/html" if "soundtype" in H.broken else "audio/mpeg", {"Cache-Control": "public, max-age=86400"})
        if self.path.startswith("/sfx/") and "no404" in H.broken: return self._send(200, page, "text/html; charset=utf-8")   # Pages with no 404.html
        if self.path.startswith("/api/save/") and self.path in STORE and "save" not in H.broken: return self._send(200, STORE[self.path])
        if self.path == "/api/tts/status": return self._send(200, json.dumps({"ok": "tts" not in H.broken, "ver": 3, "d1": "d1" not in H.broken}))
        if ("GET", self.path) in d.CLOSED: return self._closed()
        self._send(404, "{}")
    def _closed(self): self._send(200 if "open " + self.path in H.broken else 401, "{}")
    def do_POST(self): self._closed()
    def do_PUT(self):
        t = self.rfile.read(int(self.headers["content-length"])).decode()
        STORE[self.path] = t; self._send(200, '{"ok":true}')
    def do_DELETE(self):                                     # like the worker: only a save marked smoke can be deleted
        if "delete" in H.broken or "smoke" not in json.loads(STORE.get(self.path, "{}")): return self._send(403, "{}")
        del STORE[self.path]; self._send(200, '{"ok":true}')
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
res = d.smoke(URL, tries=1)
assert all(r[1] for r in res) and [r[0] for r in res] == ["page loads", "static files", "save round trip", "D1 bound", "/api/tts/status", "closed routes refuse"], res
assert STORE == {}, STORE                                    # no test data left behind
STORE["/api/save/" + "ab" * 16] = json.dumps({"v": 4, "gems": 7})      # a family save is never touched
for part, name in (("sw", "static files"), ("sound", "static files"), ("soundtype", "static files"), ("pagecache", "static files"), ("referrer", "static files"), ("no404", "static files"), ("save", "save round trip"), ("delete", "save round trip"), ("d1", "D1 bound"), ("tts", "/api/tts/status"), *(("open " + p, "closed routes refuse") for _, p in d.CLOSED)):   # #5772 any one route that answers an unknown caller fails the smoke
    H.broken = {part}; [STORE.pop(k) for k in list(STORE) if "smoke" in STORE[k]]
    res = dict(d.smoke(URL, tries=1)); assert res[name] is False and sum(not v for v in res.values()) == 1, (part, res)
    assert ("delete" in H.broken) or list(STORE) == ["/api/save/" + "ab" * 16], (part, STORE)   # cleaned up even when a check fails
H.broken = set(); STORE.clear()
ids = set()
_orig = d._req
def _spy(m, u, b=None):
    if "/api/save/" in u: ids.add(u.rsplit("/", 1)[1])
    return _orig(m, u, b)
d._req = _spy; d.smoke(URL, tries=1); d.smoke(URL, tries=1); d._req = _orig
assert len(ids) == 2 and all(len(i) == 32 for i in ids), ids    # a fresh random test id each run
H.broken = set()
assert [n for n, _ in d.smoke(URL, tries=1, skip=("/api/tts/status",))] == ["page loads", "static files", "save round trip", "D1 bound", "closed routes refuse"]
# the page down: both its checks fail; #6242 the reason names the path and the header, and a failed static check fails the deploy job (exit 1)
H.broken = {"page"}; assert [n for n, o in d.smoke(URL, tries=1) if not o] == ["page loads", "static files"]
for part, want in (("no404", "unknown path: HTTP 200, not 404"), ("pagecache", "/: wrong cache-control"), ("sound", "/sfx/tap.mp3: HTTP 404")):
    H.broken = {part}; why = {}; d.smoke(URL, tries=1, why=why); assert why == {"static files": want}, why
os.environ["SMOKE_TRIES"] = "1"; assert d.main(["smoke", URL]) == 1; H.broken = set(); assert d.main(["smoke", URL]) == 0; del os.environ["SMOKE_TRIES"]
print("ok smoke")
# #2675: reasons, 90 s of retries, no sleep when healthy
_rs, _rq = d.time.sleep, d._req
slept = []; d.time.sleep = slept.append
H.broken = set(); d.smoke(URL); assert slept == [], slept                    # healthy: no wait
H.broken = {"page"}; why = {}; res = dict(d.smoke(URL, why=why)); assert res["page loads"] is False
assert sum(slept) >= 90, sum(slept)                                           # a broken check retries for at least 90 s
assert why["page loads"] == "HTTP 404" and "D1 bound" not in why, why
H.broken = set()
seq = iter([404] * 8 + [200])                                                # slow new URL: 404 for longer than the old 5 tries, then ok
_page_orig = d._page
d._page = lambda b: next(seq) == 200
slept.clear(); assert dict(d.smoke(URL))["page loads"] is True and len(slept) == 8; d._page = _page_orig
def _seq_req(codes):
    it = iter(codes)
    def f(m, u, b=None):
        c = next(it)
        if c == "refused": d.LAST[0] = "ConnectionRefusedError"; raise ConnectionRefusedError("secret-body-xyz")
        d.LAST[0] = f"HTTP {c}"; return c, "secret-body-xyz"
    return f
for codes, want in (([404] * 3, "HTTP 404"), ([500] * 3, "HTTP 500"), (["refused"] * 3, "ConnectionRefusedError")):
    d._req = _seq_req(codes); why = {}; d.smoke(URL, tries=3, wait=0, skip=("static files", "save round trip", "D1 bound", "/api/tts/status", "closed routes refuse"), why=why)
    assert why == {"page loads": want}, (why, want)
d._req = _rq; d.time.sleep = _rs
print("ok smoke reasons")

# main: writes the step summary + outputs, exit code 1 on a failed deploy or a failed smoke
tmp = tempfile.mkdtemp(); log = os.path.join(tmp, "deploy.log"); summ = os.path.join(tmp, "summary.md"); outp = os.path.join(tmp, "out")
os.environ["GITHUB_STEP_SUMMARY"], os.environ["GITHUB_OUTPUT"], os.environ["SMOKE_TRIES"] = summ, outp, "1"
open(log, "w").write("ok " + URL + NL)
assert d.main(["report", log]) == 0 and "ok=true" in open(outp).read() and URL not in open(outp).read() + open(summ).read() and "D1 bound: yes" in open(summ).read()
open(outp, "w").close(); open(summ, "w").close()
assert d.main(["smoke", URL, URL + "/"]) == 0 and "save round trip" in open(summ).read() and "smoke=true" in open(outp).read()
assert open(summ).read().count("D1 bound") == 2               # both the deployment URL and production are checked
open(log, "w").write("[{'code': 10000}] None" + NL)
assert d.main(["report", log]) == 1 and "ok=false" in open(outp).read()
# forced failure (D1 not bound on the live site): exit 1 -> the deploy job fails (GitHub deployment = failed, dashboard deploy event ok=false)
# and the `deploy` commit status = failure (#815: the watchdog opens/comments the P0 issue "Deploy failed" in INFRA)
H.broken = {"d1"}; open(outp, "w").close()
assert d.main(["smoke", URL]) == 1 and "smoke=false" in open(outp).read() and "FAILED: D1 bound (last try:" in open(summ).read()
assert "secret" not in open(summ).read()
H.broken = set()
# #4122: smoke fails -> ONE redeploy -> smoke again. Recovery passes: ok + says so. Recovery also fails: one loud alarm, exit 1, truthful line.
def _fake(results, new="https://new.pages.dev"):
    seq, calls = list(results), []
    def sm(urls): calls.append(list(urls)); return seq.pop(0)
    def rd(): calls.append("redeploy"); return new
    return sm, rd, calls
sm, rd, calls = _fake([False, True]); ok_, line = d.smoke_recover(["D", "P"], sm, rd)
assert ok_ and calls == [["D", "P"], "redeploy", ["https://new.pages.dev", "P"]] and "recovered" in line and "production answers now: yes" in line, (calls, line)
sm, rd, calls = _fake([False, False]); ok_, line = d.smoke_recover(["D", "P"], sm, rd)
assert not ok_ and calls.count("redeploy") == 1 and "production answers now: NO" in line and "ALARM" in line, (calls, line)
sm, rd, calls = _fake([False, True], new=""); ok_, line = d.smoke_recover(["D", "P"], sm, rd)
assert ok_ and calls[2] == ["P"], calls                                   # redeploy gave no url: only production is re-checked
sm, rd, calls = _fake([True]); ok_, line = d.smoke_recover(["D", "P"], sm, rd)
assert ok_ and calls == [["D", "P"]] and line == "", (calls, line)        # healthy deploy: no redeploy, no change
sm, rd, calls = _fake([False]); ok_, line = d.smoke_recover(["D", "P"], sm, None)
assert not ok_ and calls == [["D", "P"]], calls                           # no recovery configured: the old behaviour
# #4122: a redeploy that times out or crashes is caught, production is rechecked, and the line says what happened
def _boom(exc):
    seq, calls = [False, True], []
    def sm(urls): calls.append(list(urls)); return seq.pop(0)
    def rd(): raise exc
    return sm, rd, calls
sm, rd, calls = _boom(subprocess.TimeoutExpired("x", 1)); ok_, line = d.smoke_recover(["D", "P"], sm, rd)
assert ok_ and calls == [["D", "P"], ["P"]] and "timed out" in line and "production answers now: yes" in line, (calls, line)
sm, rd, calls = _boom(subprocess.TimeoutExpired("x", 1)); seq2 = [False, False]; sm2 = lambda u: seq2.pop(0)
ok_, line = d.smoke_recover(["D", "P"], sm2, rd); assert not ok_ and "timed out" in line and "production answers now: NO" in line, line
os.environ["RECOVER_CMD"] = "sleep 5"; os.environ["RECOVER_TIMEOUT"] = "1"; H.broken = {"d1"}; open(summ, "w").close()
assert d.main(["smoke", URL, URL]) == 1 and "TIMED OUT" in open(summ).read() and "production answers now: NO" in open(summ).read()
os.environ.pop("RECOVER_TIMEOUT"); os.environ.pop("RECOVER_CMD"); H.broken = set()
# main: RECOVER_CMD runs once after a failed smoke
H.broken = {"d1"}; open(outp, "w").close(); open(summ, "w").close(); os.environ["RECOVER_CMD"] = "echo ok " + URL
assert d.main(["smoke", URL]) == 1 and open(summ).read().count("recovery redeploy") >= 1 and "ALARM" in open(summ).read()
os.environ.pop("RECOVER_CMD"); H.broken = set()
print("ok smoke recovery (#4122)")
wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "deploy.yml"), encoding="utf-8").read()
LAST = "\"$(awk 'END{print $NF}' \"$RUNNER_TEMP/deploy.log\")\" https://oren-game.pages.dev"
assert "deploy_ci.py smoke " + LAST in wf and "deploy_ci.py compare " + LAST in wf, "smoke must check the deployment URL and production"
# public logs, summaries and deployments carry no deployment address: the main one only, and deploy.sh's output always passes the filter
assert "outputs.url" not in wf and "      url: https://oren-game.pages.dev " in wf
FILT = re.findall(r"cf/tools/deploy\.sh 2>&1 \| tee \S+ \| sed -uE '([^']+)'", wf); assert len(FILT) == 2 == wf.count('deploy.sh 2>&1 | tee'), FILT
for f in FILT:
    got = subprocess.run(["sed", "-uE", f], input="see https://ab12.oren-game.pages.dev/x\nok https://ab12.oren-game.pages.dev\nlive https://oren-game.pages.dev\n", capture_output=True, text=True).stdout
    assert got == "see (deployment address)/x\nok (deployment address)\nlive https://oren-game.pages.dev\n", got
assert d.hide("a https://ab12.oren-game.pages.dev b ab12.x.pages.dev c https://oren-game.pages.dev") == "a (deployment address) b (deployment address) c https://oren-game.pages.dev"
assert "RECOVER_CMD" in wf.split("Live smoke check")[1].split("# #618")[0], "the smoke step must carry the one-redeploy recovery (#4122)"
# #815: the workflow writes no issue: no issues: write, no gh issue, no tools/runner checkout; the result goes out as commit statuses
assert "issues: write" not in wf and "gh issue" not in wf and "tools/runner" not in wf and "tour-issue" not in wf, "deploy.yml must not write issues (#815)"
dj = wf.split("\n  deploy:")[1].split("\n  preview-main:")[0]
assert "statuses: write" in dj and "deploy_ci.py status" in dj and "always() && steps.guard.outputs.current == 'true'" in dj and "JOB_STATUS: ${{ job.status }}" in dj
# #400: after pregen, the read-only missing-voice report runs (also when pregen failed) and its line becomes the dashboard's status
pg = wf.split("\n  pregen:")[1]
assert pg.index("node oren2/cf/tools/pregen.js") < pg.index("node oren2/cf/tools/voicemissing.js") and "context=voice-missing" in pg and "statuses: write" in pg
assert "state=success" in pg and "state=failure" not in pg                     # a missing count is never a failure
srv.shutdown()
print("ok main")

# plan: which sha this run deploys ("" = skip). attempted(sha) = a deploy of that sha was already tried (cache marker); older(sha) = behind the last tried one
never, always = (lambda s: False), (lambda s: True)
# #6376 (seen 27 Dec 17:45-18:07 and 16:38-17:02): tests of "b" are green, main already moved to "c" (still testing): "b" deploys now, not after a lull
sha, why = d.plan("workflow_run", "c", "b", never, always, never); assert sha == "b", why
assert d.plan("workflow_run", "b", "b", never, always, never)[0] == "b"
sha, why = d.plan("workflow_run", "b", "b", always, always, never); assert sha == "" and "already" in why, why
assert d.plan("schedule", "c", "b", never, always, never)[0] == "b"              # the newest green main, even while main's newest tests run
sha, why = d.plan("schedule", "c", "b", always, always, never); assert sha == "" and "already" in why, why
sha, why = d.plan("schedule", "c", "", never, always, never); assert sha == "" and "no green" in why, why
for ev in ("workflow_run", "schedule"):                                       # never an older commit over a newer one (e.g. after a manual run of an untested main)
    sha, why = d.plan(ev, "c", "b", never, always, always); assert sha == "" and "older" in why, why
assert d.plan("workflow_dispatch", "c", "b", always, never, always)[0] == "c"    # manual run: always the newest main
os.environ.update(GITHUB_OUTPUT=outp, EVENT="schedule", MAIN_SHA="c", GREEN_SHA="b", GITHUB_RUN_ATTEMPT="1")   # the attempt is set: this test may itself run in a re-run
open(outp, "w").close()
with patch.object(d.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '{"actions_caches": []}', "")):
    assert d.main(["plan"], attempted=never) == 0 and "sha=b" in open(outp).read() and "Deploy b" in open(summ).read()
open(outp, "w").close()
assert d.main(["plan"], attempted=always) == 0 and "sha=\n" in open(outp).read() and "Skipped" in open(summ).read()
print("ok plan")

# The workflow's production deploy job (including both live walks) runs only with a nonempty plan SHA.
def plan_for_changes(files, event="workflow_run", status="ahead", last_attempt_failed=False, main_sha="", previous="a" * 40, run_attempt="1", retry_status=None):
    candidate, routes = "b" * 40, []
    os.environ.update(EVENT=event, MAIN_SHA=main_sha or candidate, GREEN_SHA=candidate, GITHUB_RUN_ATTEMPT=run_attempt)
    open(outp, "w").close()

    def api(args, **kwargs):
        assert args[:2] == ["gh", "api"], args
        route = args[2]
        assert route not in routes, f"asked GitHub twice: {route}"                  # #6561: one lookup of the last deploy, shared
        routes.append(route)
        if "key=tour-last-" in route:
            tour_attempt = 2 if retry_status is not None else 1
            data = {"actions_caches": [{"key": f"tour-last-123-{tour_attempt}"}]}
        elif "/actions/caches?" in route and "sort=created_at" in route:
            created = "2026-12-26T15:00:00Z" if last_attempt_failed else "2026-12-26T14:01:00Z"
            data = {"actions_caches": [{"key": f"deploy-attempt-{previous}", "created_at": created}]}
        elif "/actions/caches?" in route:
            key = route.rsplit("key=", 1)[1]
            data = [f"deploy-attempt-{previous}"] if key == f"deploy-attempt-{previous}" else []
        elif route.endswith(f"/commits/{previous}/statuses?per_page=100"):
            data = retry_status
        elif "/actions/runs/" in route:
            if retry_status is not None:
                assert route.endswith("/runs/123/attempts/2/jobs"), route
            hour = 15 if retry_status is not None else 14
            data = {"jobs": [{"name": "deploy", "conclusion": "success",
                              "started_at": f"2026-12-26T{hour}:00:00Z", "completed_at": f"2026-12-26T{hour}:10:00Z"}]}
        else:
            assert route.endswith(f"/compare/{previous}...{candidate}"), route
            data = {"status": status, "files": files}
        return subprocess.CompletedProcess(args, 0, json.dumps(data), "")

    with patch.dict(os.environ, GITHUB_SERVER_URL="https://github.com", GITHUB_REPOSITORY="example/repo"):
        with patch.object(d.subprocess, "run", side_effect=api):
            assert d.main(["plan"]) == 0
    os.environ["GITHUB_RUN_ATTEMPT"] = "1"
    return open(outp).read().strip().split("=", 1)[1]

production = wf.split("\n  deploy:")[1].split("\n  voice-move:")[0]
assert "if: needs.plan.outputs.sha != ''" in production
assert all(command in production for command in ("bash cf/tools/deploy.sh", "deploy_ci.py smoke", "node oren2/ci/tour.js", "node oren2/ci/screens.js"))
for event in ("workflow_run", "schedule"):
    assert plan_for_changes([{"filename": "README.md"}], event, last_attempt_failed=True) == "b" * 40
    assert plan_for_changes([{"filename": name} for name in (
        "tools/runner/runner.py", "oren2/tests/walk.js", "oren2/ci/tour.js",
        "tools/console/tests/test_console.py", "oren2/docs/manual.md",
    )], event) == ""
    for path in ("oren2/core.html", "oren2/cf/public/sfx/tap.mp3", "oren2/cf/migrations/0001.sql",
                 "tools/console/console_page.html", "tools/console/migrations/0001.sql"):
        assert plan_for_changes([{"filename": path}], event) == "b" * 40
    assert plan_for_changes([{"filename": "docs/old.js", "previous_filename": "oren2/arcade.js"}], event) == "b" * 40
assert plan_for_changes([], "workflow_dispatch") == "b" * 40
assert plan_for_changes([{"filename": "oren2/core.html"}], main_sha="c" * 40) == "b" * 40     # #6376: main moved on: still deploys
for ev in ("workflow_run", "schedule"):                                                      # #6376: behind the last tried deploy = never deployed
    for failed in (False, True):
        assert plan_for_changes([{"filename": "oren2/core.html"}], ev, status="behind", last_attempt_failed=failed) == ""
assert plan_for_changes([{"filename": "README.md"}], status="diverged") == "b" * 40
assert plan_for_changes([{"filename": f"docs/{i}.md"} for i in range(300)]) == "b" * 40
# #6561 "Re-run all jobs" plans again: the tried sha is planned again when its deploy failed, not when it is live; a first run never
for ev in ("workflow_run", "schedule"):
    for failed, want in ((True, "b" * 40), (False, "")):
        assert plan_for_changes([], ev, status="identical", previous="b" * 40, last_attempt_failed=failed, run_attempt="2") == want, (ev, failed)
        assert plan_for_changes([], ev, status="identical", previous="b" * 40, last_attempt_failed=failed) == ""

# A successful retry keeps the original marker, but posts a fresh deploy status on the planned SHA.
retry_deploy = {"context": "deploy", "state": "success",
                "target_url": "https://github.com/example/repo/actions/runs/123",
                "created_at": "2026-12-26T15:09:00Z"}
for statuses, want in (
    ([retry_deploy], ""),
    ([], "b" * 40),
    ([dict(retry_deploy, state="failure")], "b" * 40),
    ([dict(retry_deploy, target_url=retry_deploy["target_url"] + "4")], "b" * 40),
    ([dict(retry_deploy, created_at="2026-12-26T14:09:00Z")], "b" * 40),
):
    assert plan_for_changes([], status="identical", previous="b" * 40,
                            run_attempt="3", retry_status=statuses) == want

# Fixed-name sound updates need a service worker update so installed clients refresh the shell.
sfx_generator = os.path.join(os.path.dirname(__file__), "..", "cf", "tools", "make_sfx.py")
with open(sfx_generator, encoding="utf-8") as source:
    assert any(line.startswith("#") and "bump" in line and "public/sw.js" in line for line in source), (
        "make_sfx.py must say to bump the service worker cache when regenerating sounds"
    )

# guard (deploy job, before the marker/deploy): an older planned sha never overwrites a newer one, and two runs never deploy the same one twice
assert d.guard("workflow_run", "b", "b", never, never)[0] is True                   # #6376: also when main moved on, "b" is still the newest green
assert d.guard("schedule", "b", "b", never, never)[0] is True
for ev in ("workflow_run", "schedule"):
    ok, why = d.guard(ev, "a", "b", never, never); assert not ok and "no longer" in why, why     # a newer green commit appeared while this run waited
    ok, why = d.guard(ev, "b", "b", always, never); assert not ok and "already" in why, why
    ok, why = d.guard(ev, "b", "b", never, always); assert not ok and "older" in why, why
assert d.guard("workflow_dispatch", "c", "b", always, always)[0] is True
with patch.object(d.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '{"actions_caches": []}', "")):
    assert d.older_than_deployed("b" * 40) is False                                  # no earlier deploy try
with patch.object(d.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "HTTP 502")):
    try: d.older_than_deployed("b" * 40); raise AssertionError("an unreadable answer must stop the run")
    except SystemExit as e: assert "last deploy" in str(e), e
never_older = patch.object(d, "older_than_deployed", never)
never_older.start()
def guarded(sha, attempted, run_attempt="1"):
    os.environ.update(EVENT="schedule", PLAN_SHA=sha, GREEN_SHA="b", GITHUB_RUN_ATTEMPT=run_attempt); open(outp, "w").close()
    assert d.main(["guard"], attempted=attempted) == 0
    os.environ["GITHUB_RUN_ATTEMPT"] = "1"
    return open(outp).read().strip()
assert guarded("a", never) == "current=false" and guarded("b", never) == "current=true"
# #6561 the watchdog re-runs a flaky deploy (rerun-failed-jobs: the same run, attempt 2, the sha is marked as tried): it deploys; a first run never twice
assert guarded("b", always) == "current=false" and guarded("b", always, "2") == "current=true" and guarded("b", always, "3") == "current=true"
assert guarded("a", always, "2") == "current=false", "a re-run never puts a sha live that is no longer the newest green one"
never_older.stop()
with patch.object(d, "older_than_deployed", always): assert guarded("b", always, "2") == "current=false", "nor one older than the last deploy"
gs = wf.split("        id: guard\n")[1].split("      - name:")[0]
assert "deploy_ci.py guard" in gs and "MAIN_SHA" not in gs, "the guard step sets only what the guard reads"
print("ok guard")

# #618: the post-deploy regression tour: its TOUR line -> pass/fail + repro; a fail opens ONE P0 bug (+ the undo only after a passing tour)
assert d.tour_result("PASS daily-path desktop\nTOUR: PASS\n") == ("pass", "")
assert d.tour_result("FAIL story phone no question\nTOUR: FAIL story: open a story -> no question") == ("fail", "story: open a story -> no question")
res, why = d.tour_result("Error: browser crashed\n"); assert res == "fail" and "did not finish" in why and "crashed" in why, why
tl = os.path.join(tempfile.mkdtemp(), "tour.log"); open(tl, "w").write("TOUR: FAIL time-limit: +10 min did nothing\n"); open(outp, "w").close()
assert d.main(["tour", tl]) == 0 and "tour=fail" in open(outp).read() and "repro=time-limit: +10 min did nothing" in open(outp).read()
# #815: the tour / deploy result as commit statuses (the watchdog in INFRA opens the issues from them)
assert d.statuses("success", "pass", "", "") == [("deploy", "success", "deployed"), ("deploy-tour", "success", "PASS")]
st = d.statuses("success", "fail", "help -> read is silent", "pass")
assert st[1] == ("deploy-tour", "failure", "prev=pass; help -> read is silent"), st
assert d.statuses("failure", "", "", "") == [("deploy", "failure", "deploy or live smoke check failed")]   # smoke failed: no tour ran
assert len(d.statuses("success", "fail", "x" * 500, "")[1][2]) == 140                                   # GitHub's description limit
os.environ["PRIVATE_NAMES"] = "Zorbo"; assert "Zorbo" not in d.statuses("success", "fail", "Zorbo said nothing", "")[1][2]; del os.environ["PRIVATE_NAMES"]
# #1827 (2): the `deploy` status carries the build id of the deployment, so the live site can be compared with it later (tools/runner/live_check.py)
assert d.build_id("x<script>const B0='1a2b3c4',BUILD=B0.includes('@')?'dev':B0;</script>") == "1a2b3c4" and d.build_id("const B0='@@BUILD@@'") == "" and d.build_id("") == ""
assert d.statuses("success", "pass", "", "", "1a2b3c4")[0] == ("deploy", "success", "deployed build=1a2b3c4")
assert d.statuses("failure", "", "", "", "1a2b3c4")[0][2] == "deploy or live smoke check failed", "no build text on a failed deploy"
_t = tempfile.mkdtemp(); open(os.path.join(_t, "deploy.log"), "w").write("worker 3" + NL + "ok https://ab12.oren-game.pages.dev" + NL)
_got = []
assert d.deployed_build({"RUNNER_TEMP": _t}, fetch=lambda m, u: (_got.append(u) or (200, "const B0='1a2b3c4'"))) == "1a2b3c4" and _got == ["https://ab12.oren-game.pages.dev/"], _got
assert d.deployed_build({"RUNNER_TEMP": _t}, fetch=lambda m, u: (500, "")) == "" and d.deployed_build({"RUNNER_TEMP": tempfile.mkdtemp()}) == ""   # unreadable: no build text, never an error
calls = []
class P:
    def __init__(self, rc): self.returncode = rc
SENV = {"SHA": "abc", "GITHUB_REPOSITORY": "o/g", "JOB_STATUS": "success", "TOUR": "fail", "REPRO": "r", "PREV": "fail", "RUN_URL": "u"}
done = d.post_statuses(SENV, run=lambda c, **k: calls.append(c) or P(0))
assert done == (["deploy", "deploy-tour"], []) and calls[0][:3] == ["gh", "api", "repos/o/g/statuses/abc"] and "context=deploy-tour" in calls[1] and "target_url=u" in calls[1]
assert not any("issue" in x for c in calls for x in c)
# a failed status write is never silent: the failed context is named and `status` exits 1 (BLUE #815 review)
assert d.post_statuses(SENV, run=lambda c, **k: P(1 if "context=deploy-tour" in c else 0)) == (["deploy"], ["deploy-tour"])
assert d.post_statuses({}, run=lambda c, **k: P(1)) == ([], [])
real_post = d.post_statuses
d.post_statuses = lambda env: (["deploy"], ["deploy-tour"]); assert d.main(["status"]) == 1
d.post_statuses = lambda env: (["deploy", "deploy-tour"], []); assert d.main(["status"]) == 0
d.post_statuses = real_post
print("ok tour (#618) + statuses (#815)")
# #1226 (G8): the every-screen walk -> the `game-screens` commit status the game-health engine reads (description `PASS` or `FAIL id,id`, ids only)
assert d.screens_result("PASS every screen opens desktop (12 screens)\nSCREENS: PASS\n") == ("pass", [])
assert d.screens_result("FAIL x\nSCREENS: FAIL sKing,sTal,sKing") == ("fail", ["sKing", "sTal"])
assert d.screens_result("Error: browser crashed\n") == ("error", []) and d.screens_result("SCREENS: FAIL the page did not load") == ("error", [])
# a crash or a page that did not load is `error` (grey), never a list of broken screens: screens.js prints `SCREENS: ERROR`; an old-style crash line with `_` is no id either
assert d.screens_result("ERROR every screen opens phone: the page did not load (timeout)\nSCREENS: ERROR\n") == ("error", [])
assert d.screens_result("SCREENS: FAIL page.goto:_net::ERR_NAME_NOT_RESOLVED") == ("error", []) and d.screens_result("SCREENS: FAIL sKing,no_way") == ("error", [])
js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "screens.js"), encoding="utf-8").read()
assert "'SCREENS: ERROR'" in js and "SCREENS: FAIL ' + String(e" not in js and "the page did not load (' + String(e.message || e).split('\\n')[0].slice(0, 60) + ')') }" not in js
assert d.screens_status("pass", []) == ("game-screens", "success", "PASS") and d.screens_status("fail", ["sKing", "sTal"]) == ("game-screens", "failure", "FAIL sKing,sTal")
assert d.screens_status("error", [])[1] == "error" and len(d.screens_status("fail", ["s" + "x" * 50] * 9)[2]) <= 140
sc = []
assert d.post_screens({"SHA": "abc", "GITHUB_REPOSITORY": "o/g", "SCREENS": "fail", "SCREEN_IDS": "sKing,sTal", "RUN_URL": "u"}, run=lambda c, **k: sc.append(c) or P(0)) is True
assert sc[0][:3] == ["gh", "api", "repos/o/g/statuses/abc"] and "context=game-screens" in sc[0] and "description=FAIL sKing,sTal" in sc[0] and "state=failure" in sc[0]
assert d.post_screens({"SHA": "abc", "GITHUB_REPOSITORY": "o/g", "SCREENS": "pass"}, run=lambda c, **k: P(1)) is False and d.post_screens({}, run=lambda c, **k: P(1)) is True
sl = os.path.join(tempfile.mkdtemp(), "screens.log"); open(sl, "w").write("SCREENS: FAIL sKing\n"); open(outp, "w").close()
assert d.main(["screens", sl]) == 0 and "screens=fail" in open(outp).read() and "screen_ids=sKing" in open(outp).read()
wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "deploy.yml"), encoding="utf-8").read()
assert "oren2/ci/screens.js" in wf and "deploy_ci.py screens" in wf
print("ok every-screen walk status (#1226)")

# #815: one switch + the save database is never created or rebound by itself
assert d.switch("1") == (True, "deploy on in this repo") and d.switch("")[0] is False and d.switch("0") == (False, "deploy off in this repo") and d.switch(None)[0] is False
for val, want in (("1", "on=true"), ("", "on=false"), ("0", "on=false")):
    os.environ["DEPLOY_ENABLED"] = val; open(outp, "w").close()
    assert d.main(["switch"]) == 0 and want in open(outp).read(), val
assert "deploy off in this repo" not in d.switch("1")[1]
WFDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows")
t = open(os.path.join(WFDIR, "deploy.yml")).read()     # the production deploy reads the variable and skips the work when off
assert "vars.DEPLOY_ENABLED" in t and "deploy_ci.py switch" in t and "steps.switch.outputs.on == 'true'" in t
print("ok switch")

# #1377: no production deploy can run while the switch is off: deploy.sh refuses the production branch (main / empty) unless the switch is on or it is
# the separate PREVIEW project. #6163: any other branch (a PR) is never deployed, whatever the switch or PREVIEW says: its preview is local.
for en in ("", "0", "1"):
    for pv_ in (False, True): assert not d.branch_guard("pr-5", en, pv_)[0] and "local_preview.js" in d.branch_guard("pr-5", en, pv_)[1]
for br in ("main", "", None):
    assert not d.branch_guard(br, "", False)[0] and not d.branch_guard(br, "0", False)[0] and not d.branch_guard(br, "off", False)[0], br
    assert d.branch_guard(br, "1", False)[0]                       # switch on: production deploy as before
    assert d.branch_guard(br, "", True)[0]                         # PREVIEW=1: its own project, never production (dbguard refuses that)
assert "deploy off" in d.branch_guard("main", "", False)[1]
for val, rc in (("", 1), ("0", 1), ("1", 0)):
    os.environ.update(DEPLOY_ENABLED=val, DEPLOY_BRANCH="main"); os.environ.pop("PREVIEW", None)
    assert d.main(["branchguard"]) == rc, val
os.environ.update(DEPLOY_ENABLED="1", DEPLOY_BRANCH="pr-7"); assert d.main(["branchguard"]) == 1
del os.environ["DEPLOY_BRANCH"], os.environ["DEPLOY_ENABLED"]
pv = "\n".join(l for l in open(os.path.join(WFDIR, "preview.yml")).read().splitlines() if not l.lstrip().startswith("#"))
# #6163 no PR test writes to a Cloudflare database: the preview workflow starts the PR's worker on localhost, with no secret and no deploy, and the deploy
# secret is in no other workflow a pull request starts
assert "secrets." not in pv and "deploy.sh" not in pv and "pages.dev" not in pv and "CLOUDFLARE" not in pv, "preview.yml must stay local (#6163)"
assert "node oren2/ci/local_preview.js" in pv and "deploy_ci.py smoke http://localhost:8788" in pv
for w in sorted(os.listdir(WFDIR)):
    x = "\n".join(l for l in open(os.path.join(WFDIR, w), encoding="utf-8").read().splitlines() if not l.lstrip().startswith("#"))
    if "pull_request" in x.split("\njobs:")[0]: assert "CLOUDFLARE_API_TOKEN" not in x and "deploy.sh" not in x, f"{w}: a pull request run can reach Cloudflare (#6163)"
dsh = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cf", "tools", "deploy.sh")).read()
assert "deploy_ci.py branchguard" in dsh and dsh.index("deploy_ci.py branchguard") < dsh.index("build_talents.py"), "deploy.sh guards before it builds"
assert "DEPLOY_ENABLED: ${{ vars.DEPLOY_ENABLED }}" in t.split("- name: Deploy (build + deploy.sh)")[1].split("- name: Summary")[0], "deploy.yml passes the switch to deploy.sh"
# the proof run: deploy.sh itself, switch off, production branch -> stops at once (no build, no network), nothing deployed
import subprocess
sh = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cf", "tools", "deploy.sh")
for env_extra in ({"DEPLOY_BRANCH": "main"}, {}, {"DEPLOY_BRANCH": "pr-7", "DEPLOY_ENABLED": "1", "CLOUDFLARE_API_TOKEN": "t"}):
    r = subprocess.run([shutil.which("bash") or "bash", sh], capture_output=True, text=True, env={k: v for k, v in dict({**os.environ, "DEPLOY_ENABLED": "0"}, **env_extra).items() if k != "DEPLOY_BRANCH" or env_extra})
    assert r.returncode == 1 and "STOPPED" in r.stdout and ("deploy off" if env_extra.get("DEPLOY_BRANCH") != "pr-7" else "local_preview.js") in r.stdout, (env_extra, r.stdout[-300:], r.stderr[-300:])
print("ok no production deploy while off (#1377), a PR is never deployed (#6163)")

assert d.db_decision("id1", "id1")[0] == "ok"                                  # found + same id = deploy
for f, b in (("", "id1"), ("id2", "id1"), ("id1", "")):                       # not found / different id / nothing bound = stop
    a, line = d.db_decision(f, b); assert a == "stop" and "id1" not in line and "id2" not in line, (f, b, line)
assert d.db_decision("", "id1", allow_create=True)[0] == "create" and d.db_decision("id2", "id1", allow_create=True)[0] == "rebind"
assert d.db_decision("prod", "", "prod", preview=True)[0] == "stop"            # preview refuses the production id
assert d.db_decision("pv", "", "prod", preview=True)[0] == "ok" and d.db_decision("", "", "prod", preview=True)[0] == "stop"
CF = {"dbs": [], "projects": {}, "kv": [], "patch": [], "kvpost": 0}
class C(BaseHTTPRequestHandler):
    """Fake Cloudflare API. `?name=` is a SEARCH here (a name that contains the query matches), like the docs leave open."""
    def log_message(self, *a): pass
    def _send(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _body(self): return json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
    def do_GET(self):
        if "/d1/database" in self.path:
            q = self.path.split("name=", 1)[1]; return self._send({"success": True, "result": [x for x in CF["dbs"] if q in x["name"]]})
        if "/storage/kv/namespaces" in self.path:
            pg = int(self.path.split("&page=", 1)[1].split("&")[0]); return self._send({"success": True, "result": CF["kv"][(pg - 1) * 100:pg * 100]})
        self._send({"success": True, "result": CF["projects"].get(self.path.rsplit("/", 1)[1])})
    def do_POST(self):
        b = self._body()
        if self.path.endswith("/query"):                     # #1682: D1 query: count(*) of evlog rows of one sid in that database
            db = self.path.split("/d1/database/")[1].split("/")[0]
            CF.setdefault("sqls", []).append((b["sql"], b["params"]))        # #3419: the count is filtered by at as well as sid (the evlog_at index, no full scan)
            return self._send({"success": True, "result": [{"success": True, "results": [{"n": CF.setdefault("d1", {}).get(db, []).count(b["params"][0])}]}]})
        if self.path.endswith("/d1/database"):              # #5789: create a D1 database
            x = {"uuid": "new-" + b["name"], "name": b["name"]}; CF["dbs"].append(x); return self._send({"success": True, "result": x})
        CF["kvpost"] += 1; x = {"id": "kv-new-%d" % CF["kvpost"], "title": b["title"]}; CF["kv"].append(x)
        self._send({"success": True, "result": x})
    def do_PATCH(self):
        CF["patch"].append((self.path.rsplit("/", 1)[1], self._body())); self._send({"success": True, "result": {}})
csrv = ThreadingHTTPServer(("127.0.0.1", 0), C); threading.Thread(target=csrv.serve_forever, daemon=True).start()
def bound(i): return {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": i}}}}}
env = {"CF_API": f"http://127.0.0.1:{csrv.server_address[1]}/client", "CLOUDFLARE_ACCOUNT_ID": "x", "CLOUDFLARE_API_TOKEN": "t"}
os.environ["CF_API"] = env["CF_API"]; os.environ["CLOUDFLARE_ACCOUNT_ID"] = "x"
CF["dbs"] = [{"name": "oren-game", "uuid": "id1"}]; CF["projects"] = {"oren-game": bound("id1")}
assert d.dbguard(env)[:2] == ("ok", "id1")                                     # found + same id
CF["projects"]["oren-game"] = bound("other"); a, i, line = d.dbguard(env)
assert a == "stop" and "id1" not in line and "other" not in line, line         # different id
CF["dbs"] = []; assert d.dbguard(env)[0] == "stop"                             # not found
assert d.dbguard(dict(env, ALLOW_DB_CREATE="1"))[0] == "create"
a, i, line = d.dbguard(dict(env, CF_API="http://127.0.0.1:1/x", ALLOW_DB_CREATE="1"))
assert a == "stop" and "unreadable" in line, line                              # unreadable API = stop, never create (even with ALLOW_DB_CREATE)
CF["dbs"] = [{"name": "oren-game", "uuid": "id1"}, {"name": "pv", "uuid": "id1"}]; CF["projects"] = {"oren-game": bound("id1")}
assert d.dbguard(dict(env, PREVIEW="1", DB_NAME="pv", PAGES_PROJECT="pv-proj"))[0] == "stop"     # preview database = production id: refused
CF["dbs"][1]["uuid"] = "id9"; assert d.dbguard(dict(env, PREVIEW="1", DB_NAME="pv", PAGES_PROJECT="pv-proj"))[:2] == ("ok", "id9")
# BLUE #815 review: the EXACT name wins, a search hit like `oren-game-preview-db` (listed first) never decides the production lookup
CF["dbs"] = [{"name": "oren-game-preview-db", "uuid": "idP"}, {"name": "oren-game", "uuid": "id1"}]; CF["projects"] = {"oren-game": bound("id1")}
assert d.dbguard(env)[:2] == ("ok", "id1"), d.dbguard(env)
CF["dbs"] = [{"name": "oren-game-preview-db", "uuid": "idP"}]; assert d.dbguard(env)[0] == "stop"          # only a partial hit = not found
sh = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cf", "tools", "deploy.sh")).read()
assert "ci/deploy_ci.py dbguard" in sh and 'ALLOW_DB_CREATE' in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "deploy_ci.py")).read() and '{"name":"oren-game"}' not in sh.replace("DB_NAME:-oren-game", "")
print("ok db guard (#815)")

# #815 RED 2: the preview project's PATCH binds DB AND its own KV as SAVES (the worker's save DELETE calls env.SAVES.delete), never
# production's ids; the production PATCH binds DB only (its SAVES binding is never touched)
def prodcfg(db, kv): return {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": db}}, "kv_namespaces": {"SAVES": {"namespace_id": kv}}}}}
CF.update(kv=[{"id": "kvprod", "title": "oren-game-saves"}] + [{"id": f"o{i}", "title": f"other-{i}"} for i in range(120)], patch=[], kvpost=0)
CF["projects"] = {"oren-game": prodcfg("id1", "kvprod"), "pv-proj": {}}
pv = dict(env, PREVIEW="1", PAGES_PROJECT="pv-proj")
ok_, line = d.bind(pv, "id9"); assert ok_ and "SAVES" in line and "id9" not in line and "kv-new" not in line, line
(proj, body), = CF["patch"]
for side in ("production", "preview"):
    c = body["deployment_configs"][side]
    assert c["d1_databases"]["DB"]["id"] == "id9" and c["kv_namespaces"]["SAVES"]["namespace_id"] == "kv-new-1", body
assert proj == "pv-proj" and "kvprod" not in json.dumps(body) and "id1" not in json.dumps(body) and CF["kvpost"] == 1
assert d.bind(pv, "id9")[0] and CF["kvpost"] == 1 and CF["patch"][-1][1]["deployment_configs"]["production"]["kv_namespaces"]["SAVES"]["namespace_id"] == "kv-new-1"   # found again, by exact title (page 2), not a second one
CF["kv"].insert(0, {"id": "x", "title": "pv-proj-saves-old"}); assert d.bind(pv, "id9")[0] and CF["kvpost"] == 1 and "kv-new-1" in json.dumps(CF["patch"][-1][1])
n = len(CF["patch"])
CF["kv"] = [{"id": "kvprod", "title": "pv-proj-saves"}]; assert d.bind(pv, "id9")[0] is False and len(CF["patch"]) == n   # it would be production's KV: refused
CF["kv"] = []; assert d.bind(pv, "id1")[0] is False and len(CF["patch"]) == n                                          # production's database: refused
assert d.bind(dict(pv, PAGES_PROJECT="oren-game"), "id9")[0] is False and len(CF["patch"]) == n                        # production project: refused
assert d.bind(dict(pv, CF_API="http://127.0.0.1:1/x"), "id9")[0] is False                                              # unreadable API: stop
ok_, line = d.bind(env, "id1"); assert ok_ and "SAVES" not in line                                                     # production create/rebind
assert CF["patch"][-1] == ("oren-game", {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": "id1"}}}}})   # #1682: production binds production only; its preview config is never the production database
assert d.main(["bind", ""]) == 1
assert 'ci/deploy_ci.py bind "$DBID"' in sh and "-X PATCH" not in sh, "deploy.sh binds only through deploy_ci.py bind"
print("ok preview binding DB + own SAVES KV (#815)")

# #815 preview project: never the production project; the compare of the preview with the live site
assert d.dbguard(dict(env, PREVIEW="1", DB_NAME="pv", PAGES_PROJECT="oren-game"))[0] == "stop"            # preview project = production: refused
page = lambda *xs: "<script>" + ";".join(f"say('{x}')" for x in xs) + "</script>"
assert d.sentences(page("שלום", "abc", "יום טוב")) == {"שלום", "יום טוב"}
same, line = d.compare_line({"א"}, {"א"}, True); assert same and line.count("·") == 2 and "same" in line and "not higher" in line, line
same, line = d.compare_line({"א", "ב"}, {"א"}, True); assert not same and "+1 new" in line and "voice-missing +1" in line, line
pages = {"P": page("שלום", "חדש"), "L": page("שלום")}
assert d.compare("P", "L", fetch=pages.get, smoke_ok=True, tries=2, wait=0)[0] == 1                       # a real difference: fails
assert d.compare("P", "L", fetch=pages.get, smoke_ok=True, moved=lambda: True, tries=2, wait=0)[0] == 0   # GAME main moved on: superseded
rc, line = d.compare("P", "P", fetch=pages.get, smoke_ok=True, wait=0); assert rc == 0 and "same" in line
assert d.compare("P", "P", fetch=pages.get, smoke_ok=False, wait=0)[0] == 1                               # preview smoke failed
def boom(u): raise OSError("down")
rc, line = d.compare("P", "L", fetch=boom, smoke_ok=True, wait=0); assert rc == 0 and "skipped" in line, line   # live unreadable: no fail
seq = iter([pages["P"], pages["L"], pages["P"], pages["P"]])
assert d.compare("P", "L", fetch=lambda u: next(seq), smoke_ok=True, tries=2, wait=0)[0] == 0                # the live site caught up
wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "deploy.yml"), encoding="utf-8").read()
pm = "\n".join(l for l in wf.split("\n  preview-main:")[1].split("\n  pregen:")[0].splitlines() if not l.lstrip().startswith("#"))
assert "vars.PREVIEW_PROJECT != ''" in pm and "DEPLOY_ENABLED" not in pm and "needs:" not in pm.split("steps:")[0], "preview of main runs with the switch off"
assert "PREVIEW: '1'" in pm and "PAGES_PROJECT: ${{ vars.PREVIEW_PROJECT }}" in pm and "deploy_ci.py compare" in pm and "oren-game\n" not in pm
assert "statuses: write" in pm and "context=preview-compare" in pm and "steps.cmp.outcome" in pm and "always() && steps.pv.outputs.ran == 'true'" in pm   # #1372: the switch reads this status
assert "state=success" in pm and "state=failure" in pm and "$OUTCOME\" = success" in pm                                    # only a green compare is success
# #6803: the preview skips the production-only steps of deploy.sh, so the same job walks the whole production path (fake network) and posts it
assert "python3 oren2/ci/deploy_path.py" in pm and "context=deploy-path" in pm and "steps.path.outcome" in pm, "the switch reads the status deploy-path"
assert pm.index("deploy_path.py") < pm.index("Deploy the preview of main"), "the walk runs first: a red preview never hides it"
# #2069: a preview has no voice key (/api/tts/status answers 503): compare must not need it (D1 bound included), yet a real save failure still fails
def _fake(save_ok):
    store = {}
    def req(method, url, body=None, headers=None):
        if url.endswith("/api/tts/status"): return 503, "no key"
        if "/api/save/" in url:
            if not save_ok: return 500, "boom"
            if method == "PUT": store[url] = body; return 200, "{}"
            if method == "GET": return (200, store[url]) if url in store else (404, "")
            store.pop(url, None); return 200, "{}"
        if (method, url[1:]) in d.CLOSED: return 401, "{}"
        return 200, "<html>"
    return req
_real_req, _real_sleep, _real_files = d._req, d.time.sleep, d._files
d.time.sleep = lambda s: None; d._files = lambda base: True   # these fakes send no headers; the static check has its own test above
try:
    d._req = _fake(True)
    assert d.compare("P", "P", fetch=pages.get, wait=0)[0] == 0                       # 503 no key on the preview: passes
    assert all(ok for _, ok in d.smoke("P", tries=1, skip=("/api/tts/status", "D1 bound")))
    assert dict(d.smoke("P", tries=1))["D1 bound"] is False                           # production smoke (no skip) still checks D1 bound
    d._req = _fake(False)
    assert d.compare("P", "P", fetch=pages.get, wait=0)[0] == 1                       # a real save failure still fails
finally:
    d._req, d.time.sleep, d._files = _real_req, _real_sleep, _real_files
print("ok preview of main + compare (#815)")
# #4078: a preview URL that is not ready yet is waited for (bounded), and a failed smoke names the check + last try
def _late(ready_after):
    n = {"i": 0}; inner = _fake(True)
    def req(method, url, body=None, headers=None):
        n["i"] += 1
        if n["i"] <= ready_after: d.LAST[0] = "HTTP 404"; return 404, "not ready"
        return inner(method, url, body, headers)
    return req
_real_req, _real_sleep, _real_files = d._req, d.time.sleep, d._files
d.time.sleep = lambda s: None; d._files = lambda base: True   # these fakes send no headers; the static check has its own test above
try:
    d._req = _late(12)                                                                  # 404 for the first calls: more than the old 3 tries
    assert d.compare("P", "P", fetch=pages.get, wait=0)[0] == 0, "a slow preview URL must be waited for"
    d._req = _late(10**6)                                                               # never ready: bounded, still fails
    rc, line = d.compare("P", "P", fetch=pages.get, wait=0)
    assert rc == 1 and "FAILED" in line and "page loads" in line and "404" in line, line
    d._req = _fake(False)
    rc, line = d.compare("P", "P", fetch=pages.get, wait=0); assert rc == 1 and "save round trip" in line, line
    d._req = _fake(True); assert d.compare("P", "L", fetch=pages.get, wait=0, tries=2)[0] == 1   # a real sentence difference still fails
finally:
    d._req, d.time.sleep, d._files = _real_req, _real_sleep, _real_files
print("ok preview not ready + failed check named (#4078)")



def test_tour_voice_check_waits_for_slow_clips():
    """#1540: the voice-question check must wait for on-demand clips right after a deploy and retry the help tap once."""
    import os
    src = open(os.path.join(os.path.dirname(__file__), 'tour.js'), encoding='utf-8').read()
    v = src[src.index("check('voice-question'"):src.index("check('sound-button'")]
    assert 'null, 20000)' in v and 'noAuto:' in v and 'autoRead:' in v   # #1588: the fail names its cause
    assert 'OREN.autoAgain' in v and v.count('window.__spk.length > 0') == 2   # #1922: one retry of the question's auto-read before it fails
    assert v.count("helpbtn:visible').first().click()") == 2
    assert 'sleep(90000)' in src and 'sleep(180000)' not in src   # 12 checks x 90 s stay under the tour step's 20 min
    assert "Object.defineProperty(q, 'cur'" in src   # #1588: every line is caught when it becomes SQ.cur, not sampled every 30 ms


test_tour_voice_check_waits_for_slow_clips()
print('ok tour voice-question waits (#1540)')


def test_tour_sound_button_waits_for_the_fade():
    """#3020: the music-off step waits for the fade (slow runner), and music that keeps playing (gain stays high) still fails."""
    import os
    src = open(os.path.join(os.path.dirname(__file__), 'tour.js'), encoding='utf-8').read()
    v = src[src.index("check('sound-button'"):src.index("check('story'")]
    assert "null, 30000)) return 'music did not stop" in v
    assert 'gain.value < 0.02, null, 30000)' in v   # the fade has 30 s; #3020 again: the gain settled at 0.0054 (above 0.005) on 3 deploys, so the "off" limit is 0.02
    assert 'gain.value < 0.005' not in v
    # real music is never that low: MV .45, ducked while speaking .45*.35 = .16 (core.html)


test_tour_sound_button_waits_for_the_fade()
print('ok tour sound-button waits for the fade (#3020)')


# #5789: the voice clip databases: created once, bound with DB, a bound one kept; never on a preview, never the game database
def bound3(**more): return {"deployment_configs": {"production": {"d1_databases": dict({"DB": {"id": "id1"}}, **{k: {"id": v} for k, v in more.items()})}}}
CF.update(dbs=[{"name": "oren-game", "uuid": "id1"}, {"name": "oren-game-voice1-old", "uuid": "idX"}], patch=[], projects={"oren-game": bound3()})
ok_, line = d.voice(env, "id1"); assert ok_ and "new-" not in line and "id1" not in line, line
assert CF["patch"] == [("oren-game", {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": "id1"}, "VOICE1": {"id": "new-oren-game-voice1"}, "VOICE2": {"id": "new-oren-game-voice2"}}}}})], CF["patch"]
CF["patch"] = []; assert d.voice(env, "id1")[0] and len(CF["dbs"]) == 4 and CF["patch"][-1][1]["deployment_configs"]["production"]["d1_databases"]["VOICE1"] == {"id": "new-oren-game-voice1"}   # found by name, not made again
CF["projects"] = {"oren-game": bound3(VOICE1="kept1", VOICE2="kept2")}; CF["patch"] = []
assert d.voice(env, "id1")[0] and not CF["patch"] and len(CF["dbs"]) == 4                  # bound = kept, nothing sent
CF["projects"] = {"oren-game": bound3(VOICE1="id1")}; assert d.voice(env, "id1")[0] is False and not CF["patch"]   # the game database is never a voice database
assert d.voice(dict(env, PREVIEW="1"), "id1")[0] and not CF["patch"]
assert d.voice(dict(env, CF_API="http://127.0.0.1:1/x"), "id1")[0] is False
dsh = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cf", "tools", "deploy.sh"), encoding="utf-8").read()
assert dsh.index('deploy_ci.py voice "$DBID"') < dsh.index("deploy_ci.py upload cf/dist/site"), "deploy.sh binds the voice databases before the deployment"
# voicemove: calls until done; a failing call is retried with smaller batches; an unverified clip = failed
def mover(answers, seen):
    def req(method, url): seen.append((method, url)); a = answers.pop(0); return (a, "") if isinstance(a, int) else (200, json.dumps(a))
    return req
ok_, line = d.voicemove("https://x", mover([401], [])); assert not ok_ and "voice key" in line, line   # #5772 refused = stop at once
wfy = open(os.path.join(WFDIR, "deploy.yml"), encoding="utf-8").read()
vm = wfy.split("  voice-move:")[1].split("  preview-main:")[0]
assert vm.index("voicekey.js") < vm.index("deploy_ci.py voicemove") and "oren2/cf/tools" in vm, "#5772 the move job makes a voice key first"
assert "deploy_ci.py voicemove https://oren-game.pages.dev" in wfy and "needs.deploy.outputs.deployed == 'true'" in wfy.split("  voice-move:")[1].split("  preview-main:")[0]
# the move stops by itself before the job's timeout, and prints (moved, left) after each batch
import contextlib, io, re
def run_move(answers, **k):
    seen, out = [], io.StringIO()
    with contextlib.redirect_stdout(out): r = d.voicemove("https://x", mover(answers, seen), sleep=lambda s: None, **k)
    return r, out.getvalue().splitlines(), seen
more = lambda **k: dict({"ok": True, "moved": 8, "bad": 0, "last": "tts:a", "more": True}, **k)
now = [0]
def clock(): now[0] += 600; return now[0]             # every look at the clock is 10 minutes later
(ok_, line), prog, seen = run_move([more(left=92)] + [more() for _ in range(50)], clock=clock)
assert ok_ and "time limit, the rest on the next run" in line and len(seen) == 3 and "24 moved, 76 left" in line, (line, len(seen))
assert prog == ["voice move: 8 moved, 92 left", "voice move: 16 moved, 84 left", "voice move: 24 moved, 76 left"], prog
assert [u.endswith("&left=1") for _, u in seen] == [True, False, False], "the clips are counted once, not on every call (a count reads every row)"
(ok_, line), prog, seen = run_move([
    more(left=92), 503, more(moved=2), 503, more(moved=1, more=False),
    more(moved=1, bad=1, left=79),
])
assert not ok_ and "21 moved, 79 left, 1 not verified" in line and line.endswith("done"), line
assert prog[-1] == "voice move: 11 moved, ? left", prog
assert [u.endswith("&left=1") for _, u in seen] == [True, False, False, False, False, True], seen
assert seen[0] == ("POST", "https://x/api/tts/move?n=8&after=&left=1"), seen
assert seen[2] == ("POST", "https://x/api/tts/move?n=2&after=tts%3Aa"), seen
assert seen[-1] == ("POST", "https://x/api/tts/move?n=1&after=tts%3Aa&left=1"), seen

(ok_, line), _, seen = run_move([more(left=92)] + [503] * 5 + [more(moved=1, left=87)])
assert not ok_ and "13 moved, 87 left, 0 not verified" in line and line.endswith("failed 5 times"), line
assert [u.endswith("&left=1") for _, u in seen] == [True] + [False] * 5 + [True], seen
(ok_, line), _, _ = run_move([more(left=92)] + [503] * 6)
assert not ok_ and "at least 8 moved, ? left, 0 not verified" in line, line
(ok_, line), _, seen = run_move([503, more(more=False), more(moved=1, left=50)])
assert ok_ and "at least 9 moved, 50 left, 0 not verified" in line, line
assert [u.endswith("&left=1") for _, u in seen] == [True, False, True], seen
(ok_, line), _, seen = run_move([more(moved=0, more=False, why="daily")])          # #6561 at the daily limit the worker does not count, and is not asked again
assert ok_ and "0 moved, ? left, 0 not verified" in line and "daily limit" in line, line
assert len(seen) == 1 and seen[0][1].endswith("&left=1"), seen
(ok_, line), _, seen = run_move([more(left=92), more(moved=0, more=False, why="daily")])
assert ok_ and "voice move: 8 moved, 92 left" in line and len(seen) == 2, (line, seen)   # a limit reached on the way keeps the count of the first call
(ok_, line), _, seen = run_move([more(moved=0, more=False), more(moved=0)])
assert ok_ and "at least 0 moved, ? left, 0 not verified" in line and len(seen) == 2, (line, seen)
(ok_, line), _, seen = run_move([503, {"ok": False, "why": "no voice databases"}])
assert not ok_ and "no voice databases" in line and len(seen) == 2, (line, seen)
(ok_, line), _, seen = run_move([more(left=92), 503, more(more=False), 401])
assert not ok_ and "voice key" in line and len(seen) == 4, (line, seen)   # #5772 the closing count is refused too
vm = wfy.split("  voice-move:")[1].split("  preview-main:")[0]
job_s = int(re.search(r"timeout-minutes: (\d+)", vm)[1]) * 60
assert d.MOVE_S + 5 * (30 + 5) + 30 + 120 <= job_s, "the move must end before the job's timeout (room for the checkout and slow last calls)"
# it also runs once a day without a game deploy: its cron is in the workflow's schedule, and a skipped deploy job does not skip it
cron = re.search(r"github\.event\.schedule == '([^']+)'", vm)[1]
assert "- cron: '%s'" % cron in wfy.split("jobs:")[0] and re.fullmatch(r"\d+ \d+ \* \* \*", cron) and "!cancelled()" in vm and "vars.DEPLOY_ENABLED == '1'" in vm, cron
# #6052 the job's own `if`, evaluated: no move after a deploy whose smoke check failed, on the daily run too
def runs(deployed, smoke, daily=False, on="1", cancelled=False):
    e = re.search(r"^    if: \$\{\{ (.+?) \}\}", vm, re.M)[1]
    for a, b in (("!cancelled()", str(not cancelled)), ("needs.deploy.outputs.deployed", repr(deployed)), ("needs.deploy.outputs.smoke", repr(smoke)), ("github.event.schedule", repr(cron if daily else "")), ("vars.DEPLOY_ENABLED", repr(on)), ("&&", "and"), ("||", "or")): e = e.replace(a, b)
    return eval(e)
assert runs("true", "true") and runs("", "", daily=True) and runs("true", "true", daily=True), "after a good deploy, and on the daily run"
assert not runs("true", "false") and not runs("true", "false", daily=True), "the smoke check failed"
assert not runs("true", "") and not runs("true", "", daily=True), "the smoke check never finished"
assert not runs("", "") and not runs("", "", daily=True, on="0") and not runs("true", "true", cancelled=True)
dep = wfy.split("\n  deploy:")[1].split("  voice-move:")[0]
assert "smoke: ${{ steps.smoke.outputs.smoke }}" in dep.split("    steps:")[0] and "id: smoke" in dep.split("- name: Live smoke check")[1].split("- name:")[0], "the deploy job hands the smoke result on"
print("ok voice clip databases + move (#5789)")

# #6242 upload: the folder goes up with the pinned wrangler; its real answer lines -> 'ok <url>' as the last line; anything else = not deployed
class R:
    def __init__(self, code, out="", err=""): self.returncode, self.stdout, self.stderr = code, out, err
def wr(answer, seen):
    def run(cmd, **k): seen.append((cmd, k)); return answer
    return run
DONE = "\u2728 Success! Uploaded 22 files (0.41 sec)\n\n\u2728 Uploading _headers\n\u2728 Uploading _routes.json\n\U0001f30e Deploying...\n\u2728 Deployment complete! Take a peek over at https://abc123.oren-game.pages.dev\n"
seen = []; ok_, line = d.upload({"CLOUDFLARE_API_TOKEN": "tok", "KID_NAME": "secret", "PATH": "x"}, "cf/dist/site", wr(R(0, DONE), seen)); cmd, k = seen[0]
assert ok_ and line == "ok https://abc123.oren-game.pages.dev" and d.parse("save history: 7" + NL + line)["ok"], line
import re
assert re.fullmatch(r"wrangler@\d+\.\d+\.\d+", cmd[2]) and cmd[3:5] == ["pages", "deploy"] and cmd[5].endswith("/cf/dist/site") and k["cwd"].endswith("/cf/dist"), (cmd, k["cwd"])
assert cmd[cmd.index("--project-name") + 1] == "oren-game" and cmd[cmd.index("--branch") + 1] == "main" and "tok" not in cmd and k["env"]["CLOUDFLARE_API_TOKEN"] == "tok" and "KID_NAME" not in k["env"]
seen = []; d.upload({"PAGES_PROJECT": "pv"}, "x", wr(R(0, DONE), seen)); assert seen[0][0][seen[0][0].index("--project-name") + 1] == "pv", "the preview goes to its own project"
for ans in (R(1, "", "\x1b[31mX [ERROR] A request to the Cloudflare API failed.\x1b[0m\n  Project not found. [code: 8000007]\n"), R(1, DONE), R(0, "nothing")):
    ok_, line = d.upload({}, "x", wr(ans, [])); assert not ok_ and line.startswith("STOPPED: upload failed") and not d.parse(line)["ok"], line
assert "8000007" in d.upload({}, "x", wr(R(1, "", "Project not found. [code: 8000007]"), []))[1]
def gone(cmd, **k): raise FileNotFoundError("npx")
assert d.upload({}, "x", gone) == (False, "STOPPED: upload failed (FileNotFoundError)")
assert dsh.rstrip().endswith('python3 ci/deploy_ci.py upload cf/dist/site') and 'PAGES_PROJECT="$PROJECT"' in dsh and "manifest={}" not in dsh, "the upload is deploy.sh's last line (its answer is the result)"
for job in (wfy.split("\n  deploy:")[1].split("\n  voice-move:")[0], wfy.split("\n  preview-main:")[1].split("\n  pregen:")[0]):
    assert job.index("actions/setup-node@") < job.index("bash cf/tools/deploy.sh"), "deploy.sh needs node (npx) before it runs"
print("ok static files upload (#6242)")
