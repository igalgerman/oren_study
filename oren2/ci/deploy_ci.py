"""Deploy workflow helper (#192), used by .github/workflows/deploy.yml. Stdlib only.
  python3 oren2/ci/deploy_ci.py report <deploy.log>   parse deploy.sh output -> job summary + outputs ok/url/d1; exit 1 if not deployed
  python3 oren2/ci/deploy_ci.py smoke <url> [<url>..] live check (#150): page loads, save round trip (random id, then deleted), D1 bound,
                                                      /api/tts/status; exit 1 on a failure. Workers: run it on demand against
                                                      https://oren-game.pages.dev to verify a fix on the live site; it leaves no data behind.
  python3 oren2/ci/deploy_ci.py tour <tour.log>         #618: the regression tour's result (oren2/ci/tour.js output) -> outputs tour=pass|fail, repro
  python3 oren2/ci/deploy_ci.py status                #815: the deploy's result as commit statuses `deploy` + `deploy-tour` (env SHA, JOB_STATUS, TOUR,
                                                      REPRO, PREV, RUN_URL); the watchdog on the PC files `Deploy failed` / the tour bug in INFRA
  python3 oren2/ci/deploy_ci.py compare <preview> <live>  #815: the preview of main vs the live site: sentence list, voice-missing, smoke -> one line
  python3 oren2/ci/deploy_ci.py switch                #1 #815: env DEPLOY_ENABLED; not '1' -> output on=false + one summary line 'deploy off in this repo'
  python3 oren2/ci/deploy_ci.py branchguard           #1377: deploy.sh's first step (env DEPLOY_BRANCH, DEPLOY_ENABLED, PREVIEW): the production branch (main / empty)
                                                      only with the switch on or in the separate PREVIEW project; pr-<n> branch previews always; exit 1 = stop
  python3 oren2/ci/deploy_ci.py dbguard               #3 #815: deploy.sh's database check; prints '<ok|create|rebind> <id>' or one line (no id) and exit 1
  python3 oren2/ci/deploy_ci.py bind <db id>          #815: deploy.sh's Pages binding PATCH: DB; PREVIEW=1 also its own KV '<project>-saves' as SAVES
                                                      (found by exact title or created, never production's); one line (no id), exit 1 on a failure
  python3 oren2/ci/deploy_ci.py plan                  which sha to deploy (env EVENT, RUN_SHA, MAIN_SHA, GREEN_SHA) -> output sha ("" = skip)"""
import json, os, secrets, subprocess, sys, time, urllib.error, urllib.request

UA = {"user-agent": "oren-deploy-smoke"}

def scrub(text):
    """#783: the kid's name never reaches a GitHub write (here: a status description). Names from env PRIVATE_NAMES (comma list, a secret)."""
    import re
    ns = [n.strip() for n in os.environ.get("PRIVATE_NAMES", "").split(",") if n.strip()]
    if not ns: return text
    rx = re.compile("|".join(re.escape(n) for n in sorted(ns, key=len, reverse=True)), re.I)
    return rx.sub(lambda m: "הילד" if re.search("[\u0590-\u05ff]", m.group(0)) else "the kid", text)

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

def smoke(base, tries=5, wait=6, skip=()):
    """-> [(name, passed)]. Each check is retried: a brand-new deployment URL can take a few seconds to answer. skip: check names left out."""
    base = base.rstrip("/"); res = []
    for name, f in (("page loads", _page), ("save round trip", _save), ("D1 bound", _d1), ("/api/tts/status", _tts)):
        if name in skip: continue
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

def branch_guard(branch, enabled, preview=False):
    """#1377: -> (allowed?, one line). A pr-<n> branch deploy (a Pages preview of the same project) never needs the switch, so INFRA keeps
    testing its open game PRs with the production deploy off. The production branch (main or empty) deploys only with the switch on
    (DEPLOY_ENABLED=1) or in the separate PREVIEW project (its own project, never production: dbguard/bind refuse that)."""
    if (branch or "main") != "main": return True, "branch preview"
    if preview: return True, "separate preview project"
    on = switch(enabled)[0]
    return on, "deploy on in this repo" if on else "deploy off in this repo: no production deploy"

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

def _cf(path, token, method="GET", body=None, env=None):
    """The Cloudflare API (env CF_API, CLOUDFLARE_ACCOUNT_ID of the env given, else os.environ)."""
    env = os.environ if env is None else env
    h = dict(UA, **({"authorization": "Bearer " + token} if token else {}), **({"content-type": "application/json"} if body is not None else {}))
    base = env.get("CF_API", "https://api.cloudflare.com/client/v4")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}/accounts/{env.get('CLOUDFLARE_ACCOUNT_ID', '4c3b50ff49c164a76d735099e5d0e932')}{path}", data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

def _prod_config(env, tok):
    """The production Pages project's production deployment config (its bindings)."""
    return ((_cf("/pages/projects/" + env.get("PROD_PROJECT", "oren-game"), tok, env=env).get("result") or {}).get("deployment_configs") or {}).get("production") or {}

def dbguard(env):
    """Reads the Cloudflare API (env CLOUDFLARE_API_TOKEN, CF_API, PAGES_PROJECT, DB_NAME, PREVIEW=1, PROD_PROJECT, ALLOW_DB_CREATE) -> (action, id, line)."""
    tok, name, proj = env.get("CLOUDFLARE_API_TOKEN", ""), env.get("DB_NAME", "oren-game"), env.get("PAGES_PROJECT", "oren-game")
    preview = env.get("PREVIEW") == "1"
    if preview and proj == env.get("PROD_PROJECT", "oren-game"): return "stop", "", "preview project is the production project: refused, no deploy"
    try:
        r = _cf("/d1/database?name=" + name, tok, env=env).get("result") or []
        found = next((x.get("uuid", "") for x in r if x.get("name") == name), "")   # the exact name: `?name=` may be a search (a `<name>-db` also matches)
        def bound_of(pr):
            c = (_cf("/pages/projects/" + pr, tok, env=env).get("result") or {}).get("deployment_configs", {}).get("production", {})
            return ((c.get("d1_databases") or {}).get("DB") or {}).get("id", "")
        bound = "" if preview else bound_of(proj)
        prod_id = bound_of(env.get("PROD_PROJECT", "oren-game")) if preview else ""
    except Exception as e:
        return "stop", "", "Cloudflare API unreadable (%s): stopping, no deploy" % type(e).__name__
    a, line = db_decision(found, bound, prod_id, preview, env.get("ALLOW_DB_CREATE") == "1")
    return a, found, line

def bind_body(db_id, kv_id=""):
    """Pure: the Pages PATCH body. DB on production + preview; kv_id (the preview project only) adds its own KV as SAVES (the worker's
    save DELETE and a GET of a missing key use env.SAVES). The production project's SAVES binding is never touched (no kv_id there)."""
    b = {"d1_databases": {"DB": {"id": db_id}}}
    if kv_id: b["kv_namespaces"] = {"SAVES": {"namespace_id": kv_id}}
    return {"deployment_configs": {"production": b, "preview": b}}

def preview_kv(env, tok, prod_kv):
    """PREVIEW=1: -> the id of the preview project's own KV namespace '<PAGES_PROJECT>-saves' (exact title, else created) or '' when it
    would be the production KV (prod_kv)."""
    title = env.get("PAGES_PROJECT", "") + "-saves"
    kv = ""
    for page in range(1, 21):
        r = _cf(f"/storage/kv/namespaces?per_page=100&page={page}", tok, env=env).get("result") or []
        kv = next((x.get("id", "") for x in r if x.get("title") == title), "")
        if kv or len(r) < 100: break
    if not kv: kv = ((_cf("/storage/kv/namespaces", tok, "POST", {"title": title}, env).get("result") or {}).get("id") or "")
    return "" if not kv or kv == prod_kv else kv

def bind(env, db_id):
    """#815: deploy.sh's binding PATCH (only on create/rebind, or every run of the separate PREVIEW project). -> (ok, one line; never an id).
    PREVIEW=1: DB + its own KV as SAVES, both refused when equal to production's ids; the production project itself is refused."""
    tok, proj, preview = env.get("CLOUDFLARE_API_TOKEN", ""), env.get("PAGES_PROJECT", "oren-game"), env.get("PREVIEW") == "1"
    if not db_id: return False, "no database id: binding refused, no deploy"
    try:
        kv = ""
        if preview:
            if proj == env.get("PROD_PROJECT", "oren-game"): return False, "preview project is the production project: refused, no deploy"
            prod = _prod_config(env, tok)
            if db_id == ((prod.get("d1_databases") or {}).get("DB") or {}).get("id"): return False, "preview database is the production database: refused"
            kv = preview_kv(env, tok, ((prod.get("kv_namespaces") or {}).get("SAVES") or {}).get("namespace_id", ""))
            if not kv: return False, "preview KV (SAVES) not found, not created or the production one: refused, no deploy"
        d = _cf("/pages/projects/" + proj, tok, "PATCH", bind_body(db_id, kv), env)
    except Exception as e:
        return False, "Cloudflare API unreadable (%s): binding failed, no deploy" % type(e).__name__
    if not d.get("success"): return False, "binding PATCH refused by Cloudflare: no deploy"
    return True, "bound: DB" + (" + its own KV as SAVES (preview)" if kv else "")

def attempted_cache(sha):
    """A deploy of `sha` was tried: the deploy job saves the Actions cache key deploy-attempt-<sha> before deploy.sh (needs actions: read)."""
    key = "deploy-attempt-" + sha
    p = subprocess.run(["gh", "api", f"repos/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/caches?key={key}", "--jq", "[.actions_caches[].key]"],
                       capture_output=True, text=True)
    if p.returncode: raise SystemExit("could not read the Actions caches: " + p.stderr[:300])
    return key in json.loads(p.stdout or "[]")

def tour_result(log):
    """oren2/ci/tour.js prints `TOUR: PASS` or `TOUR: FAIL <id>: <repro>; ...` last -> (pass|fail, repro). No line = fail."""
    lines = [l.strip() for l in (log or "").splitlines() if l.strip().startswith("TOUR:")]
    if not lines: return "fail", "the tour did not finish (no TOUR line): " + " / ".join((log or "").strip().splitlines()[-3:])[:300]
    rest = lines[-1][len("TOUR:"):].strip()
    return ("pass", "") if rest == "PASS" else ("fail", rest[len("FAIL"):].strip() if rest.startswith("FAIL") else rest)

STATUS_DEPLOY, STATUS_TOUR = "deploy", "deploy-tour"

def statuses(job_status, tour, repro, prev):
    """#815: pure -> [(context, state, description)]. The workflow writes no issue: these commit statuses on the deployed sha are read by the
    watchdog's one batched read, which opens `Deploy failed` / the tour bug in INFRA. Tour description: 'prev=<pass|fail|->; <repro>'."""
    out = [(STATUS_DEPLOY, "success" if job_status == "success" else "failure",
            "deployed" if job_status == "success" else "deploy or live smoke check failed")]
    if tour == "pass": out.append((STATUS_TOUR, "success", "PASS"))
    elif tour == "fail": out.append((STATUS_TOUR, "failure", scrub(f"prev={prev or '-'}; {repro or '?'}")[:140]))
    return out

def post_statuses(env, run=subprocess.run):
    """Posts statuses() on env SHA of env GITHUB_REPOSITORY (gh, the workflow token with statuses: write). -> (contexts posted, contexts failed).
    A failed write is never silent: `status` prints the failed contexts and exits 1 (the run goes red)."""
    sha, repo, url = env.get("SHA", ""), env.get("GITHUB_REPOSITORY", ""), env.get("RUN_URL", "")
    if not sha or not repo: return [], []                    # nothing to post on (the deploy job always has both)
    done, bad = [], []
    for ctx, state, desc in statuses(env.get("JOB_STATUS", ""), env.get("TOUR", ""), env.get("REPRO", ""), env.get("PREV", "")):
        p = run(["gh", "api", f"repos/{repo}/statuses/{sha}", "-f", f"state={state}", "-f", f"context={ctx}", "-f", f"description={desc}", "-f", f"target_url={url}"],
                capture_output=True, text=True)
        (bad if p.returncode else done).append(ctx)
    return done, bad

def sentences(html):
    """#815: the sentence list of a served page = its Hebrew string literals (the #791 hash gate's literal reader), as a set."""
    import re
    from kidname_gate import literals
    return {x.strip() for x in literals(html or "") if x.strip() and re.search("[\u05d0-\u05ea]", x)}

def compare_line(prev, live, smoke_ok):
    """Pure: preview vs live -> (same?, one line). voice-missing is not higher when the preview says no sentence the live site lacks.
    It is worked out from the sentence difference (redundant with 'same list'), not read from /api/tts/status: the preview has no voice key."""
    import hashlib
    h = lambda s: hashlib.sha256("\n".join(sorted(s)).encode()).hexdigest()[:12]
    new, gone = len(prev - live), len(live - prev)
    same = h(prev) == h(live)
    return same, ("preview vs live: sentence list " + ("same" if same else f"differs (+{new} new, -{gone} gone)")
                  + " · voice-missing " + ("not higher" if not new else f"+{new}") + " · smoke " + ("ok" if smoke_ok else "FAILED"))

def compare(preview, live, fetch=None, smoke_ok=None, moved=None, tries=5, wait=120):
    """#815 (#796 part B): -> (exit code, line). Fails ONLY on a real difference: the preview's smoke failed, or its sentence list still
    differs after `tries` reads `wait` s apart while GAME main did not move on (moved() True = a newer main is coming: superseded, no fail).
    The live site unreadable = skipped, never a fail."""
    fetch = fetch or (lambda u: _req("GET", u.rstrip("/") + "/")[1])
    if smoke_ok is None: smoke_ok = all(ok for _, ok in smoke(preview, tries=3, skip=("/api/tts/status",)))
    if not smoke_ok: return 1, compare_line(set(), set(), False)[1]
    for i in range(tries):
        try: p, l = sentences(fetch(preview)), sentences(fetch(live))
        except Exception as e: return 0, f"preview vs live: compare skipped (a page was unreadable: {type(e).__name__})"
        same, line = compare_line(p, l, True)
        if same: return 0, line
        if moved and moved(): return 0, line + " · superseded (a newer main is on its way)"
        if i < tries - 1: time.sleep(wait)
    return 1, line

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
    if argv == ["status"]:
        done, bad = post_statuses(os.environ)
        print("statuses posted: " + (", ".join(done) or "none"))
        if bad: print("FAILED to post statuses: " + ", ".join(bad)); return 1
        return 0
    if len(argv) == 3 and argv[0] == "compare":
        sha = os.environ.get("SHA", "")
        def moved():
            p = subprocess.run(["git", "ls-remote", "origin", "refs/heads/main"], capture_output=True, text=True)
            head = (p.stdout.split() or [""])[0]
            return bool(sha and head and head != sha)
        rc, line = compare(argv[1], argv[2], moved=moved, tries=int(os.environ.get("COMPARE_TRIES", "5")), wait=int(os.environ.get("COMPARE_WAIT", "120")))
        _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return rc
    if argv == ["switch"]:
        on, line = switch(os.environ.get("DEPLOY_ENABLED", ""))
        _append("GITHUB_OUTPUT", f"on={str(on).lower()}\n"); _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return 0
    if argv == ["branchguard"]:
        ok, line = branch_guard(os.environ.get("DEPLOY_BRANCH", ""), os.environ.get("DEPLOY_ENABLED", ""), os.environ.get("PREVIEW") == "1"); print(line, file=sys.stderr if ok else sys.stdout)
        return 0 if ok else 1
    if argv == ["dbguard"]:
        a, i, line = dbguard(os.environ); print(line, file=sys.stderr)
        if a == "stop": return 1
        print(a, i); return 0
    if len(argv) == 2 and argv[0] == "bind":
        ok, line = bind(os.environ, argv[1]); print(line, file=sys.stderr); return 0 if ok else 1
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
