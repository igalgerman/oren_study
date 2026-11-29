"""Deploy workflow helper (#192), used by .github/workflows/deploy.yml. Stdlib only.
  python3 oren2/ci/deploy_ci.py report <deploy.log>   parse deploy.sh output -> job summary + outputs ok/url/d1; exit 1 if not deployed
  python3 oren2/ci/deploy_ci.py smoke <url> [<url>..] live check (#150): page loads, save round trip (random id, then deleted), D1 bound,
                                                      /api/tts/status; exit 1 on a failure. Workers: run it on demand against
                                                      https://oren-game.pages.dev to verify a fix on the live site; it leaves no data behind.
  python3 oren2/ci/deploy_ci.py tour <tour.log>         #618: the regression tour's result (oren2/ci/tour.js output) -> outputs tour=pass|fail, repro
  python3 oren2/ci/deploy_ci.py tour-issue            #618: a failed tour on production -> one P0 bug issue (env REPRO, SHA, TITLE, PREV);
                                                      PREV=pass (the tour passed on the previous deploy) -> also the express undo (revert) Acceptance
  python3 oren2/ci/deploy_ci.py switch                #1 #815: env DEPLOY_ENABLED; not '1' -> output on=false + one summary line 'deploy off in this repo'
  python3 oren2/ci/deploy_ci.py dbguard               #3 #815: deploy.sh's database check; prints '<ok|create|rebind> <id>' or one line (no id) and exit 1
  python3 oren2/ci/deploy_ci.py plan                  which sha to deploy (env EVENT, RUN_SHA, MAIN_SHA, GREEN_SHA) -> output sha ("" = skip)"""
import json, os, secrets, subprocess, sys, time, urllib.error, urllib.request

UA = {"user-agent": "oren-deploy-smoke"}
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "runner"))
try:
    import scrub   # #783: the kid's name never reaches a GitHub write; in Actions the names come from env PRIVATE_NAMES (a secret)
except ImportError:   # game-only checkout (#794): no tools/ tree; same rule, stdlib only: env PRIVATE_NAMES (comma list) -> the kid
    import re
    class scrub:
        @staticmethod
        def scrub_cmd(cmd):
            ns = [n.strip() for n in os.environ.get("PRIVATE_NAMES", "").split(",") if n.strip()]
            if not ns: return list(cmd), 0
            rx = re.compile("|".join(re.escape(n) for n in sorted(ns, key=len, reverse=True)), re.I)
            out = [rx.sub(lambda m: "הילד" if re.search("[\u0590-\u05ff]", m.group(0)) else "the kid", c) for c in cmd]
            return out, sum(a != b for a, b in zip(cmd, out))

def parse(out):
    """deploy.sh prints progress lines first and 'ok <url>' last (#50); it warns 'D1 not bound' (#109)."""
    last = (out.strip().splitlines() or [""])[-1].split()
    url = last[-1] if len(last) > 1 and last[-1].startswith("http") else ""
    return {"ok": bool(last) and last[0] == "ok" and bool(url), "url": url, "d1": "D1 not bound" not in out}

def summary(r):
    return (f"## Deploy: {'ok' if r['ok'] else 'FAILED'}\n\n"
            f"- deployment URL: {r['url'] or '-'}\n- D1 bound: {'yes' if r['d1'] else 'no'}\n")

def _req(method, url, body=None):
    data = body.encode() if body is not None else None
    h = dict(UA, **({"content-type": "application/json"} if data else {}))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h), timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")

def _page(base):
    s, t = _req("GET", base + "/"); return s == 200 and "<html" in t.lower()

def _save(base):
    """A fresh random save id each run: PUT, read back, DELETE (the worker deletes only saves marked smoke), then it must be gone."""
    u, mark = f"{base}/api/save/{secrets.token_hex(16)}", str(time.time())
    try:
        if _req("PUT", u, json.dumps({"v": 4, "smoke": mark}))[0] != 200: return False
        s, t = _req("GET", u); back = s == 200 and json.loads(t).get("smoke") == mark
    finally:
        gone = _req("DELETE", u)[0] in (200, 404)             # cleaned up even when the read back failed
    return back and gone and _req("GET", u)[0] == 404

def _status(base):
    s, t = _req("GET", base + "/api/tts/status"); return json.loads(t) if s == 200 else {}

def _d1(base): return _status(base).get("d1") is True       # the live worker sees its D1 binding (deploys said ok while it was broken)

def _tts(base): return _status(base).get("ok") is True

def smoke(base, tries=5, wait=6):
    """-> [(name, passed)]. Each check is retried: a brand-new deployment URL can take a few seconds to answer."""
    base = base.rstrip("/"); res = []
    for name, f in (("page loads", _page), ("save round trip", _save), ("D1 bound", _d1), ("/api/tts/status", _tts)):
        ok = False
        for i in range(tries):
            try: ok = f(base)
            except Exception: ok = False
            if ok: break
            if i < tries - 1: time.sleep(wait)
        res.append((name, ok))
    return res

def plan(event, run_sha, main_sha, green_sha, attempted):
    """Pure: -> (sha to deploy or "", why). workflow_run: the commit whose tests just went green, only if it is still the newest main.
    schedule (every 15 min): the newest green main, so a skipped/cancelled run never leaves merged work off the site.
    Both skip a sha whose deploy was already tried (no double deploy, no failing again every 15 min). Manual run: always the newest main."""
    if event == "workflow_dispatch": return main_sha, "manual run: newest main"
    sha = run_sha if event == "workflow_run" else green_sha
    if not sha: return "", "no green commit on main yet"
    if event == "workflow_run" and sha != main_sha: return "", f"main moved on to {main_sha}; that commit deploys after its tests"
    if attempted(sha): return "", f"{sha} was already deployed (or tried)"
    return sha, "newest green main" if event == "schedule" else "tests green on the newest main"

def guard(event, sha, main_sha, green_sha):
    """Pure: -> (still current?, why). Run in the deploy job right before anything goes live: a run that waited (or was planned long ago)
    must not put an older sha over a newer one. workflow_run: sha must still be the newest main; schedule: the newest green main. Manual: always deploys."""
    if event == "workflow_dispatch": return True, "manual run"
    want = main_sha if event == "workflow_run" else green_sha
    return sha == want, "still the newest" if sha == want else f"{sha} is no longer the newest ({want} is); not deploying it"

def switch(enabled):
    """#815: the one on/off switch (repo Actions variable DEPLOY_ENABLED). -> (on?, summary line). Off = a green no-op, never a failure."""
    on = (enabled or "").strip() == "1"
    return on, "deploy on in this repo" if on else "deploy off in this repo"

def db_decision(found, bound, prod_id="", preview=False, allow_create=False):
    """#815: the save database is never created or rebound by itself. found = id of the database found by name ('' = none), bound = id the Pages
    project has bound today. -> (action ok|create|rebind|stop, one line; never an id). Preview mode (own project + own database) refuses the
    production id (prod_id)."""
    if preview:
        if found and found == prod_id: return "stop", "preview database is the production database: refused"
        if not found: return ("create", "preview database not found: creating (ALLOW_DB_CREATE=1)") if allow_create else ("stop", "preview database not found: stopping")
        return "ok", "preview database found"
    if not found: return ("create", "database not found: creating (ALLOW_DB_CREATE=1)") if allow_create else ("stop", "database not found: stopping, no deploy (set ALLOW_DB_CREATE=1 only on purpose)")
    if found != bound: return ("rebind", "database id differs from the Pages binding: rebinding (ALLOW_DB_CREATE=1)") if allow_create else ("stop", "database id differs from the one bound to the Pages project: stopping, no deploy (set ALLOW_DB_CREATE=1 only on purpose)")
    return "ok", "database found, same id as the Pages binding"

def _cf(path, token):
    h = dict(UA, **({"authorization": "Bearer " + token} if token else {}))
    base = os.environ.get("CF_API", "https://api.cloudflare.com/client/v4")
    with urllib.request.urlopen(urllib.request.Request(f"{base}/accounts/{os.environ.get('CLOUDFLARE_ACCOUNT_ID', '4c3b50ff49c164a76d735099e5d0e932')}{path}", headers=h), timeout=30) as r:
        return json.loads(r.read().decode())

def dbguard(env):
    """Reads the Cloudflare API (env CLOUDFLARE_API_TOKEN, CF_API, PAGES_PROJECT, DB_NAME, PREVIEW=1, PROD_PROJECT, ALLOW_DB_CREATE) -> (action, id, line)."""
    tok, name, proj = env.get("CLOUDFLARE_API_TOKEN", ""), env.get("DB_NAME", "oren-game"), env.get("PAGES_PROJECT", "oren-game")
    preview = env.get("PREVIEW") == "1"
    try:
        r = _cf("/d1/database?name=" + name, tok).get("result") or []
        found = r[0]["uuid"] if r else ""
        def bound_of(pr):
            c = (_cf("/pages/projects/" + pr, tok).get("result") or {}).get("deployment_configs", {}).get("production", {})
            return ((c.get("d1_databases") or {}).get("DB") or {}).get("id", "")
        bound = "" if preview else bound_of(proj)
        prod_id = bound_of(env.get("PROD_PROJECT", "oren-game")) if preview else ""
    except Exception as e:
        return "stop", "", "Cloudflare API unreadable (%s): stopping, no deploy" % type(e).__name__
    a, line = db_decision(found, bound, prod_id, preview, env.get("ALLOW_DB_CREATE") == "1")
    return a, found, line

def attempted_cache(sha):
    """A deploy of `sha` was tried: the deploy job saves the Actions cache key deploy-attempt-<sha> before deploy.sh (needs actions: read)."""
    key = "deploy-attempt-" + sha
    p = subprocess.run(["gh", "api", f"repos/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/caches?key={key}", "--jq", "[.actions_caches[].key]"],
                       capture_output=True, text=True)
    if p.returncode: raise SystemExit("could not read the Actions caches: " + p.stderr[:300])
    return key in json.loads(p.stdout or "[]")

TESTER_MARK = "<!-- found-by: tester -->"   # #618: in every bug the tester / the post-deploy tour opens (dashboard count)

def tour_result(log):
    """oren2/ci/tour.js prints `TOUR: PASS` or `TOUR: FAIL <id>: <repro>; ...` last -> (pass|fail, repro). No line = fail."""
    lines = [l.strip() for l in (log or "").splitlines() if l.strip().startswith("TOUR:")]
    if not lines: return "fail", "the tour did not finish (no TOUR line): " + " / ".join((log or "").strip().splitlines()[-3:])[:300]
    rest = lines[-1][len("TOUR:"):].strip()
    return ("pass", "") if rest == "PASS" else ("fail", rest[len("FAIL"):].strip() if rest.startswith("FAIL") else rest)

def tour_fail_actions(repro, sha, merge_title, prev):
    """Post-deploy tour failed on production -> the P0 bug issue to open. undo (an express revert of the last merge,
    the /undo of .claude/commands/undo.md through the normal flow) only when the tour passed on the previous deploy
    (prev = 'pass'); otherwise the bug was there before, a revert would not fix it."""
    undo = prev == "pass"
    title = f"Live tour failed after deploy {sha[:7]}"
    body = (f"The post-deploy regression tour (oren2/ci/tour.js) failed on https://oren-game.pages.dev after deploy {sha[:7]} ({merge_title}).\n\n"
            f"Repro: {repro}\n\n")
    if undo:
        body += ("The tour passed on the previous deploy, so the last merge is undone (/undo):\n\n## Acceptance\n"
                 f"- [ ] `git revert --no-edit {sha}` on a lane branch, PR to main with `Fixes` this issue, normal tests -> merge -> deploy\n"
                 "- [ ] reopen the issue of that merge with a comment linking this one\n\nOut of scope: fixing the bug itself (the reopened issue does that).\n")
    else:
        body += "The tour also failed (or did not run) on the previous deploy, so no undo: fix forward.\n"
    labels = ["P0", "bug"] + (["express", "ready-for-agent", "pack"] if undo else [])
    return {"title": title, "body": body + "\n" + TESTER_MARK, "labels": labels, "undo": undo}

def tour_issue(env, run=subprocess.run):
    """Open the P0 bug once per deploy sha (a rerun of the job finds the open one and comments instead)."""
    a = tour_fail_actions(env.get("REPRO", "?"), env.get("SHA", "?"), env.get("TITLE", ""), env.get("PREV", ""))
    found = run(["gh", "issue", "list", "--state", "open", "--search", f'in:title "{a["title"]}"', "--json", "number", "--jq", ".[0].number"],
                capture_output=True, text=True).stdout.strip()
    if found:
        run(scrub.scrub_cmd(["gh", "issue", "comment", found, "--body", "The tour failed again on a rerun: " + env.get("REPRO", "?")])[0]); return a, found
    cmd = ["gh", "issue", "create", "--title", a["title"], "--body", a["body"]]
    for l in a["labels"]: cmd += ["--label", l]
    run(scrub.scrub_cmd(cmd)[0]); return a, ""

def _append(var, text):
    p = os.environ.get(var)
    if p:
        with open(p, "a", encoding="utf-8") as f: f.write(text)

def main(argv, attempted=attempted_cache):
    if len(argv) == 2 and argv[0] == "report":
        r = parse(open(argv[1], encoding="utf-8", errors="replace").read())
        _append("GITHUB_STEP_SUMMARY", summary(r))
        _append("GITHUB_OUTPUT", f"ok={str(r['ok']).lower()}\nurl={r['url']}\nd1={'yes' if r['d1'] else 'no'}\n")
        print(summary(r)); return 0 if r["ok"] else 1
    if len(argv) >= 2 and argv[0] == "smoke":
        good = True
        for url in argv[1:]:
            res = smoke(url, tries=int(os.environ.get("SMOKE_TRIES", "5"))); good = good and all(ok for _, ok in res)
            text = f"\n## Live smoke check: {url}\n\n" + "".join(f"- {'ok' if ok else 'FAILED'}: {n}\n" for n, ok in res)
            _append("GITHUB_STEP_SUMMARY", text); print(text)
        _append("GITHUB_OUTPUT", f"smoke={str(good).lower()}\n")
        return 0 if good else 1
    if len(argv) == 2 and argv[0] == "tour":
        res, repro = tour_result(open(argv[1], encoding="utf-8", errors="replace").read())
        _append("GITHUB_OUTPUT", f"tour={res}\nrepro={repro.replace(chr(10), ' ')[:500]}\n")
        text = f"\n## Regression tour on production: {'ok' if res == 'pass' else 'FAILED'}\n\n{repro}\n"; _append("GITHUB_STEP_SUMMARY", text); print(text)
        return 0
    if argv == ["tour-issue"]:
        a, found = tour_issue(os.environ)
        print(("commented on #" + found) if found else ("opened: " + a["title"] + (" (+ undo)" if a["undo"] else ""))); return 0
    if argv == ["switch"]:
        on, line = switch(os.environ.get("DEPLOY_ENABLED", ""))
        _append("GITHUB_OUTPUT", f"on={str(on).lower()}\n"); _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return 0
    if argv == ["dbguard"]:
        a, i, line = dbguard(os.environ); print(line, file=sys.stderr)
        if a == "stop": return 1
        print(a, i); return 0
    if argv == ["plan"]:
        e = os.environ.get
        sha, why = plan(e("EVENT", ""), e("RUN_SHA", ""), e("MAIN_SHA", ""), e("GREEN_SHA", ""), attempted)
        _append("GITHUB_OUTPUT", f"sha={sha}\n")
        text = (f"Deploy {sha}: {why}\n" if sha else f"Skipped: {why}\n"); _append("GITHUB_STEP_SUMMARY", text); print(text)
        return 0
    if argv == ["guard"]:
        e = os.environ.get
        ok, why = guard(e("EVENT", ""), e("PLAN_SHA", ""), e("MAIN_SHA", ""), e("GREEN_SHA", ""))
        _append("GITHUB_OUTPUT", f"current={str(ok).lower()}\n")
        text = f"Guard: {why}\n"; _append("GITHUB_STEP_SUMMARY", text); print(text)
        return 0
    print(__doc__); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
