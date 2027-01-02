"""Deploy workflow helper (#192), used by .github/workflows/deploy.yml. Stdlib only.
  python3 oren2/ci/deploy_ci.py report <deploy.log>   parse deploy.sh output -> job summary + outputs ok/d1; exit 1 if not deployed
  python3 oren2/ci/deploy_ci.py smoke <url> [<url>..] live check (#150): page loads, static files (#6242), save round trip (random id, then deleted), D1 bound,
                                                      /api/tts/status; exit 1 on a failure. Workers: run it on demand against
                                                      https://oren-game.pages.dev to verify a fix on the live site; it leaves no data behind.
  python3 oren2/ci/deploy_ci.py tour <tour.log>         #618: the regression tour's result (oren2/ci/tour.js output) -> outputs tour=pass|fail, repro
  python3 oren2/ci/deploy_ci.py status                #815: the deploy's result as commit statuses `deploy` + `deploy-tour` (env SHA, JOB_STATUS, TOUR,
                                                      REPRO, PREV, RUN_URL); the watchdog on the PC files `Deploy failed` / the tour bug in INFRA
  python3 oren2/ci/deploy_ci.py compare <preview> <live>  #815: the preview of main vs the live site: sentence list, voice-missing, smoke -> one line
  python3 oren2/ci/deploy_ci.py switch                #1 #815: env DEPLOY_ENABLED; not '1' -> output on=false + one summary line 'deploy off in this repo'
  python3 oren2/ci/deploy_ci.py branchguard           #1377: deploy.sh's first step (env DEPLOY_BRANCH, DEPLOY_ENABLED, PREVIEW): the production branch (main / empty)
                                                      only with the switch on or in the separate PREVIEW project; another branch never (#6163: a PR is tested on local_preview.js); exit 1 = stop
  python3 oren2/ci/deploy_ci.py dbguard               #3 #815: deploy.sh's database check; prints '<ok|create|rebind> <id>' or one line (no id) and exit 1
  python3 oren2/ci/deploy_ci.py bind <db id>          #815: deploy.sh's Pages binding PATCH: DB; PREVIEW=1 also its own KV '<project>-saves' as SAVES
                                                      (found by exact title or created, never production's); one line (no id), exit 1 on a failure
  python3 oren2/ci/deploy_ci.py voice <db id>         #5789: deploy.sh, production: the voice clip databases, created once and bound as VOICE1 / VOICE2
  python3 oren2/ci/deploy_ci.py voicemove <url>       #5789: move the old voice clips into them (POST <url>/api/tts/move until done, the daily limit or 38 minutes)
  python3 oren2/ci/deploy_ci.py upload <folder>       #6242: deploy.sh's last step: the folder (cf/dist/site) to the Pages project (wrangler, pinned); prints 'ok <url>'
  python3 oren2/ci/deploy_ci.py plan                  which sha to deploy (env EVENT, MAIN_SHA, GREEN_SHA) -> output sha ("" = skip)"""
import json, os, re, secrets, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

UA = {"user-agent": "oren-deploy-smoke"}

def scrub(text):
    """#783: the kid's name never reaches a GitHub write (here: a status description). Names from env PRIVATE_NAMES (comma list, a secret)
    and the forms of env KID_NAME (#5710)."""
    ns = os.environ.get("PRIVATE_NAMES", "").split(",")
    if os.environ.get("KID_NAME"):
        import kidname_ci
        ns += kidname_ci.forms().values()
    ns = [n.strip() for n in ns if n.strip()]
    if not ns: return text
    rx = re.compile("|".join(re.escape(n) for n in sorted(ns, key=len, reverse=True)), re.I)
    return rx.sub(lambda m: "הילד" if re.search("[\u0590-\u05ff]", m.group(0)) else "the kid", text)

def parse(out):
    """deploy.sh prints progress lines first and 'ok <url>' last (#50); it warns 'D1 not bound' (#109)."""
    last = (out.strip().splitlines() or [""])[-1].split()
    url = last[-1] if len(last) > 1 and last[-1].startswith("http") else ""
    return {"ok": bool(last) and last[0] == "ok" and bool(url), "url": url, "d1": "D1 not bound" not in out}

def hide(text):
    """Public logs, summaries and statuses carry no deployment address (only the main one): '<id>.<project>.pages.dev' -> '(deployment address)'."""
    return re.sub(r"(?:https?://)?[a-z0-9-]+\.[a-z0-9-]+\.pages\.dev", "(deployment address)", text or "")

def summary(r):
    return (f"## Deploy: {'ok' if r['ok'] else 'FAILED'}\n\n"
            f"- D1 bound: {'yes' if r['d1'] else 'no'}\n")

HDRS = {}      # the headers of the last answer (names in lower case)
LAST = [""]    # #2675: why the last request failed: "HTTP 404" or the error type. Never a body, never a save id.

def _req(method, url, body=None, headers=None):
    HDRS.clear(); data = body.encode() if body is not None else None
    h = dict(UA, **({"content-type": "application/json"} if data else {}), **(headers or {}))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h), timeout=30) as r:
            LAST[0] = f"HTTP {r.status}"; HDRS.update((k.lower(), v) for k, v in r.headers.items()); return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        LAST[0] = f"HTTP {e.code}"; return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        LAST[0] = type(e).__name__ + (f" ({type(e.reason).__name__})" if isinstance(getattr(e, "reason", None), Exception) else ""); raise

def _page(base):
    s, t = _req("GET", base + "/"); return s == 200 and "<html" in t.lower()

# #6242 the static files and the headers the live site must send: the same values as STATIC in cf/tools/make_worker.py
FILES = {"/": {"content-type": "text/html; charset=utf-8", "cache-control": "no-cache", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "x-robots-tag": "noindex, nofollow"},
         "/sw.js": {"content-type": "text/javascript; charset=utf-8", "cache-control": "no-cache"},
         "/sfx/tap.mp3": {"content-type": "audio/mpeg", "cache-control": "public, max-age=86400"}}
NO_FILE = "/sfx/no-such-file.mp3"    # under /sfx/ no worker answers: the 404 comes from the uploaded 404.html (without it: 200 with the game page)

def _files(base):
    for p, want in FILES.items():
        if _req("GET", base + p)[0] != 200: LAST[0] = f"{p}: {LAST[0]}"; return False
        for k, v in want.items():
            if HDRS.get(k, "").lower() != v: LAST[0] = f"{p}: wrong {k}"; return False
    if _req("GET", base + NO_FILE)[0] != 404: LAST[0] = f"unknown path: {LAST[0]}, not 404"; return False
    return True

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

SMOKE_TRIES, SMOKE_WAIT = 16, 6    # #2675: 15 waits x 6 s = 90 s before a check fails (a new deployment URL can be slow)

# #5772: routes that must refuse a caller without a key. Each request is harmless if a route is open by mistake: a read, or a write with an empty
# body that the route itself turns down (POST review would store it, so only its GET is here; test_site_routes.py checks the rest). Only the status is looked at, never the answer.
CLOSED = (("GET", "/api/tts/stats"), ("GET", "/api/tts/review"), ("GET", "/api/tts/fix"), ("POST", "/api/tts/fix"), ("GET", "/api/tts/try"), ("GET", "/api/tts/queue"), ("POST", "/api/tts/queue"),
          ("GET", "/api/tts/pregen"), ("POST", "/api/tts/pregen"), ("POST", "/api/tts/list"), ("GET", "/api/tts/move"), ("GET", "/api/tts/listen"), ("GET", "/api/tts/listen/data"),
          ("POST", "/api/tts/listen/q"), ("POST", "/api/tts/listen/vote"), ("POST", "/api/tts/listen/marks"), ("GET", "/api/tts/ver"),
          ("GET", "/api/tts/verify"), ("GET", "/api/tts/nikud"), ("GET", "/api/tts/respell"),
          ("GET", "/api/tts/candidate"), ("POST", "/api/tts/publish"), ("POST", "/api/tts/rollback"),
          ("POST", "/api/tts/ver"), ("POST", "/api/tts/verify"), ("POST", "/api/tts/nikud"), ("POST", "/api/tts/respell"), ("GET", "/api/log/summary"), ("GET", "/api/diag"))

def _closed(base):
    for m, p in CLOSED:
        s, _ = _req(m, base + p, "" if m == "POST" else None)
        if s != 401: LAST[0] = f"{m} {p}: HTTP {s}, must be 401"; return False
    return True

def smoke(base, tries=SMOKE_TRIES, wait=SMOKE_WAIT, skip=(), why=None):
    """-> [(name, passed)]. Each check is retried for ~90 s: a brand-new deployment URL can take a while to answer. skip: check names left out.
    why: optional dict, filled with name -> the HTTP status or error type of the last try of a failed check (#2675)."""
    base = base.rstrip("/"); res = []
    for name, f in (("page loads", _page), ("static files", _files), ("save round trip", _save), ("D1 bound", _d1), ("/api/tts/status", _tts), ("closed routes refuse", _closed)):
        if name in skip: continue
        ok = False
        for i in range(tries):
            LAST[0] = ""
            try: ok = f(base)
            except Exception: ok = False
            if ok: break
            if why is not None: why[name] = LAST[0] or "check failed"
            if i < tries - 1: time.sleep(wait)
        res.append((name, ok))
    return res

RECOVER_TIMEOUT = 900   # #4122: seconds the one recovery redeploy may take

def smoke_recover(urls, check, redeploy=None):
    """#4122: -> (ok, line). check(urls) -> bool runs the smoke on the urls. When it fails and `redeploy` is given, redeploy ONCE
    (redeploy() -> the new deployment url or ""), then smoke again (the new url replaces the first one; none = production only).
    line is "" for a healthy deploy; else the truth about whether production answers now. No second redeploy, ever."""
    if check(urls): return True, ""
    if redeploy is None: return False, "production answers now: NO (smoke failed, no recovery configured)"
    note = ""
    try: new = redeploy()
    except Exception as e: new, note = "", f" (the recovery redeploy {'timed out' if isinstance(e, subprocess.TimeoutExpired) else 'crashed: ' + type(e).__name__})"   # rechecks production below either way
    if check([new] + urls[1:] if new else urls[1:]):
        return True, "Smoke failed, one recovery redeploy ran and the smoke passes now: recovered; production answers now: yes" + note
    return False, "ALARM: smoke failed, the one recovery redeploy did not help; production answers now: NO. Check the site by hand" + note

def plan(event, main_sha, green_sha, attempted, shipped_changed, older, rerun=False):
    """Pure: -> (sha to deploy or "", why). After green tests and every 15 min: the newest green commit on main, also while a newer one still
    tests (#6376). Skipped: a sha whose deploy was already tried (no double deploy, no failing again every 15 min; #6561 a re-run of the
    workflow run may try it again) and one older than the last tried deploy. Manual run: always the newest main."""
    if event == "workflow_dispatch": return main_sha, "manual run: newest main"
    if not green_sha: return "", "no green commit on main yet"
    if not rerun and attempted(green_sha): return "", f"{green_sha} was already deployed (or tried)"
    if older(green_sha): return "", f"{green_sha} is older than the last deploy"
    if not shipped_changed(green_sha): return "", "shipped files match the last successful production deploy"
    return green_sha, "newest green commit on main"

def is_rerun(env):
    """#6561: a re-run of a workflow run (GitHub sets GITHUB_RUN_ATTEMPT in every step: 1 = the first run), e.g. the watchdog's one re-run of a flaky deploy."""
    return int(env.get("GITHUB_RUN_ATTEMPT") or 1) > 1

def guard(event, sha, green_sha, attempted, older, rerun=False):
    """Pure: -> (still current?, why). Run in the deploy job right before anything goes live: a run that waited (or was planned long ago)
    must not put an older sha over a newer one, and two runs that picked the same sha deploy it once. sha must be the newest green commit,
    not tried (a re-run may: its own first attempt is the try) and not older than the last tried deploy. Manual: always deploys."""
    if event == "workflow_dispatch": return True, "manual run"
    if sha != green_sha: return False, f"{sha} is no longer the newest green commit ({green_sha} is); not deploying it"
    if not rerun and attempted(sha): return False, f"{sha} was already deployed (or tried)"
    if older(sha): return False, f"{sha} is older than the last deploy; not deploying it"
    return True, "still the newest green commit"

def switch(enabled):
    """#815: the one on/off switch (repo Actions variable DEPLOY_ENABLED). -> (on?, summary line). Off = a green no-op, never a failure."""
    on = (enabled or "").strip() == "1"
    return on, "deploy on in this repo" if on else "deploy off in this repo"

def branch_guard(branch, enabled, preview=False):
    """#1377: -> (allowed?, one line). The production branch (main or empty) deploys only with the switch on (DEPLOY_ENABLED=1) or in the separate
    PREVIEW project (its own project, never production: dbguard/bind refuse that). #6163: any other branch is refused: a PR is tested on
    oren2/ci/local_preview.js with a temporary local database, so no PR writes to a Cloudflare database (the daily write limit is the account's)."""
    if (branch or "main") != "main": return False, "no branch deploys: a PR preview runs locally (node oren2/ci/local_preview.js --pr <n>)"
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

def bind_body(db_id, kv_id="", only=""):
    """Pure: the Pages PATCH body. DB on production + preview (the separate PREVIEW project, where both are its own); kv_id (the preview
    project only) adds its own KV as SAVES (the worker's save DELETE and a GET of a missing key use env.SAVES). The production project's
    SAVES binding is never touched (no kv_id there). #1682: the production project binds `production` ONLY (only="production"):
    its preview config is never the production database."""
    b = {"d1_databases": {"DB": {"id": db_id}}}
    if kv_id: b["kv_namespaces"] = {"SAVES": {"namespace_id": kv_id}}
    return {"deployment_configs": {only: b}} if only else {"deployment_configs": {"production": b, "preview": b}}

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
        d = _cf("/pages/projects/" + proj, tok, "PATCH", bind_body(db_id, kv, "" if preview else "production"), env)
    except Exception as e:
        return False, "Cloudflare API unreadable (%s): binding failed, no deploy" % type(e).__name__
    if not d.get("success"): return False, "binding PATCH refused by Cloudflare: no deploy"
    return True, "bound: DB" + (" + its own KV as SAVES (preview)" if kv else "")

VOICE_BINDINGS = ("VOICE1", "VOICE2")   # #5789 the worker's voice clip databases, '<database name>-voice1' / '-voice2'

def voice(env, db_id):
    """#5789 deploy.sh, production only: both voice databases bound to the Pages project. A bound one is KEPT (the clips live there); else it is found
    by exact name or created, then bound together with DB. Never the game database, never twice the same one. -> (ok, one line; never an id)."""
    tok, proj, name = env.get("CLOUDFLARE_API_TOKEN", ""), env.get("PAGES_PROJECT", "oren-game"), env.get("DB_NAME", "oren-game")
    if env.get("PREVIEW") == "1": return True, "a preview has no voice databases"
    if not db_id: return False, "no database id: voice binding refused, no deploy"
    try:
        cfg = ((_cf("/pages/projects/" + proj, tok, env=env).get("result") or {}).get("deployment_configs") or {}).get("production") or {}
        have = {b: (((cfg.get("d1_databases") or {}).get(b) or {}).get("id", "")) for b in VOICE_BINDINGS}
        ids = {}
        for i, b in enumerate(VOICE_BINDINGS, 1):
            uid = have[b]
            if not uid:
                n = "%s-voice%d" % (name, i)
                r = _cf("/d1/database?name=" + n, tok, env=env).get("result") or []
                uid = next((x.get("uuid", "") for x in r if x.get("name") == n), "") or ((_cf("/d1/database", tok, "POST", {"name": n}, env).get("result") or {}).get("uuid") or "")
            if not uid or uid == db_id or uid in ids.values(): return False, "voice database %d not found, not created or not a database of its own: refused, no deploy" % i
            ids[b] = uid
        if ids == have: return True, "voice databases: bound already"
        d1 = dict({"DB": {"id": db_id}}, **{b: {"id": u} for b, u in ids.items()})
        d = _cf("/pages/projects/" + proj, tok, "PATCH", {"deployment_configs": {"production": {"d1_databases": d1}}}, env)
    except Exception as e:
        return False, "Cloudflare API unreadable (%s): voice binding failed, no deploy" % type(e).__name__
    if not d.get("success"): return False, "voice binding PATCH refused by Cloudflare: no deploy"
    return True, "bound: VOICE1 + VOICE2"

MOVE_S = 38 * 60      # the move stops itself here: deploy.yml ends the voice-move job at 45 minutes, and a cancelled job prints no result
WRANGLER = "4.177.0"   # Cloudflare's upload tool, pinned; npx fetches it

def upload(env, folder, run=subprocess.run):
    """#6242: the upload folder (static files + _worker.js, _headers, _routes.json) to the Pages project, as its production deployment. -> (ok, last line for parse()).
    --no-bundle: the worker goes up as built. The commit message is fixed (Cloudflare refuses some texts). Runs inside dist/, so wrangler sees no other project file."""
    folder = os.path.abspath(folder)
    e = {k: v for k, v in env.items() if not k.startswith("KID_NAME")}
    e.update(CLOUDFLARE_ACCOUNT_ID=env.get("CLOUDFLARE_ACCOUNT_ID") or "4c3b50ff49c164a76d735099e5d0e932", WRANGLER_SEND_METRICS="false", CI="true",
             CLOUDFLARE_API_TOKEN=env.get("CLOUDFLARE_API_TOKEN") or "none")   # wrangler does not start without one (a cloud session's proxy puts in the real one)
    try:
        p = run(["npx", "--yes", "wrangler@" + WRANGLER, "pages", "deploy", folder, "--project-name", env.get("PAGES_PROJECT") or "oren-game", "--branch", "main",
                 "--no-bundle", "--commit-dirty", "--commit-message", "deploy"], cwd=os.path.dirname(folder), env=e, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    except (OSError, subprocess.TimeoutExpired) as x: return False, f"STOPPED: upload failed ({type(x).__name__})"
    out = p.stdout + p.stderr
    m = re.search(r"Deployment complete!.*?(https://[a-z0-9.-]+\.pages\.dev)", out, re.S)
    if p.returncode == 0 and m: return True, "ok " + m.group(1)
    why = " / ".join(l.strip() for l in re.sub(r"\x1b\[[0-9;]*m", "", out).splitlines() if "ERROR" in l or "[code:" in l)[:300]
    return False, f"STOPPED: upload failed (exit {p.returncode}) {why}".rstrip()

def voicemove(base, req=None, sleep=time.sleep, max_calls=3000, clock=time.monotonic):
    """#5789 the voice-move job (after a deploy, and daily): POST /api/tts/move until nothing is left, the worker's daily limit or MOVE_S -> (ok, one line:
    clip counts only). Prints "moved, left" after each batch.
    A failed call is tried again with smaller batches (the free plan's CPU limit per call); 5 in a row = failed. #5772 the route needs VOICE_KEY
    (cf/tools/voicekey.js); refused (401) = failed at once."""
    key = os.environ.get("VOICE_KEY", "")
    req = req or (lambda m, u: _req(m, u, headers={"x-voice-key": key} if key else None))
    after, n, moved, bad, fails, why = "", 8, 0, 0, 0, "call limit"
    left, start_left, had_failure = None, None, False
    end = clock() + MOVE_S
    no_databases, daily = "the site has no voice databases", "daily limit, the rest on the next run"
    refused = "the site refused the voice key (VOICE_KEY, made by cf/tools/voicekey.js)"

    def move_batch(size, ask):
        try:
            s, t = req("POST", "%s/api/tts/move?n=%d&after=%s%s" % (base.rstrip("/"), size, urllib.parse.quote(after), "&left=1" if ask else ""))
            if s == 401: return {"refused": True}
            return json.loads(t) if s == 200 else {}
        except Exception:
            return {}

    # Each count reads every clip row. Ask on the first batch and once at
    # the end if a call failed or we still have no number for clips left.
    for i in range(max_calls):
        if clock() >= end: why = "time limit, the rest on the next run"; break
        j = move_batch(n, ask=i == 0)
        if j.get("refused"): why = refused; break
        if j.get("why") == "no voice databases": why = no_databases; break
        if not j.get("ok"):
            fails += 1; n = 2; left = None; had_failure = True
            if fails >= 5: why = "the move call failed 5 times"; break
            sleep(5); continue
        batch_moved = j.get("moved", 0)
        fails = 0; moved += batch_moved; bad += j.get("bad", 0); after = j.get("last") or after
        if i == 0:
            left = j.get("left")
            # The worker counts after moving the first batch.
            if left is not None: start_left = left + batch_moved
        elif left is not None:
            left -= batch_moved
        print("voice move: %d moved, %s left" % (moved, "?" if left is None else left), flush=True)
        if not j.get("more"): why = daily if j.get("why") == "daily" else "done"; break

    if why not in (no_databases, refused, daily) and (had_failure or left is None):      # #6561 at the daily limit the worker does not count
        j = move_batch(1, ask=True)
        if j.get("refused"): why = refused
        if j.get("why") == "no voice databases": why = no_databases
        if j.get("ok"):
            moved += j.get("moved", 0)
            bad += j.get("bad", 0)
            left = j.get("left")

    exact = start_left is not None and left is not None
    if exact and had_failure:
        moved = start_left - left
    ok = not bad and why in ("done", daily, "time limit, the rest on the next run", "call limit")
    return ok, "voice move: %s%d moved, %s left, %d not verified (kept in the game database): %s" % ("" if exact else "at least ", moved, "?" if left is None else left, bad, why)

def attempted_cache(sha):
    """A deploy of `sha` was tried: the deploy job saves the Actions cache key deploy-attempt-<sha> before deploy.sh (needs actions: read)."""
    key = "deploy-attempt-" + sha
    p = subprocess.run(["gh", "api", f"repos/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/caches?key={key}", "--jq", "[.actions_caches[].key]"],
                       capture_output=True, text=True)
    if p.returncode: raise SystemExit("could not read the Actions caches: " + p.stderr[:300])
    return key in json.loads(p.stdout or "[]")

def repo_api(route):
    p = subprocess.run(["gh", "api", f"repos/{os.environ.get('GITHUB_REPOSITORY', '')}/{route}"], capture_output=True, text=True, encoding="utf-8", timeout=30)
    p.check_returncode()
    return json.loads(p.stdout)

def latest_cache(key, api):
    """The newest Actions cache on main whose key starts with `key`; {} = none."""
    rows = api(f"actions/caches?key={key}&ref=refs%2Fheads%2Fmain&sort=created_at&direction=desc&per_page=1")["actions_caches"]
    return rows[0] if rows else {}

def last_tried(api):
    """-> (the commit of the last deploy try or "", its newest deploy-attempt cache on main)."""
    cache = latest_cache("deploy-attempt-", api)
    m = re.fullmatch(r"deploy-attempt-([0-9a-f]{40})", cache.get("key", ""))
    return (m[1] if m else ""), cache

def older_than_deployed(sha, api=repo_api):
    """True = `sha` is behind the commit of the last deploy try, e.g. after a manual run of an untested main. An unreadable answer stops the run."""
    try:
        last = last_tried(api)[0]
        return bool(last) and api(f"compare/{last}...{sha}")["status"] == "behind"
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError) as e:
        raise SystemExit(f"could not check against the last deploy: {type(e).__name__} {(getattr(e, 'stderr', '') or '')[:300]}")

def shipped_file(path):
    """Source inputs to the production workers and their database migrations."""
    directory, _, name = path.rpartition("/")
    if directory == "oren2":
        return name.endswith((".js", ".css")) or name in {
            "core.html", "build_talents.py", "kidname.py", "kidname.json",
            "pa_catalog.py", "parent_actions.json", "trials.json", "voice-words.json",
        }
    if directory == "oren2/cf/tools":
        return name in {"make_worker.py", "deploy.sh", "fam_part.js", "mcp_part.js", "parentpush_part.js"}
    if directory == "oren2/cf/public":
        return name in {"sw.js", "icon-192.png", "icon-512.png"}
    if directory == "oren2/cf/public/sfx":
        return name.endswith(".mp3")
    if directory in {"oren2/cf/migrations", "tools/console/migrations"}:
        return name.endswith(".sql")
    if directory == "tools/console":
        return name in {"console_page.html", "console_part.js", "console_sw.js", "deploy.py",
                        "ghhook_part.js", "make_console_worker.py", "worker_part.js"}
    return path == "oren2/cf/manifest.webmanifest"

def shipped_changed_since_deploy(sha, api=repo_api):
    """Compare only when the latest production attempt is confirmed successful."""
    from datetime import datetime

    try:
        previous, attempt = last_tried(api)
        if not previous:
            return True

        # The existing workflow saves this cache after smoke and tour. Confirm that
        # its production job succeeded and that it owns the latest attempt marker.
        tour = re.fullmatch(r"tour-last-(\d+)-(\d+)", latest_cache("tour-last-", api).get("key", ""))
        if not tour:
            return True
        run_id, run_attempt = tour.groups()
        jobs = api(f"actions/runs/{run_id}/attempts/{run_attempt}/jobs")["jobs"]
        created = datetime.fromisoformat(attempt["created_at"])
        for job in jobs:
            if job["name"] != "deploy" or job["conclusion"] != "success":
                continue
            started = datetime.fromisoformat(job["started_at"])
            completed = datetime.fromisoformat(job["completed_at"])
            if started <= created < completed:
                break
            if int(run_attempt) > 1 and created < started:
                # The per-SHA cache is immutable. A fresh deploy status ties the
                # successful retry to this SHA even when its marker predates the job.
                server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
                repo = os.environ.get("GITHUB_REPOSITORY", "")
                run_url = f"{server}/{repo}/actions/runs/{run_id}"
                statuses = api(f"commits/{previous}/statuses?per_page=100")
                if any(status["context"] == STATUS_DEPLOY and status["state"] == "success"
                       and status["target_url"] == run_url
                       and started <= datetime.fromisoformat(status["created_at"]) <= completed
                       for status in statuses):
                    break
        else:
            return True
        comparison = api(f"compare/{previous}...{sha}")
        files = comparison.get("files")
        if comparison.get("status") == "identical":    # #6561: a full re-run of a run whose deploy is live already
            return False
        # GitHub caps this list at 300 files. A non-ancestor base or incomplete diff cannot prove a no-op.
        if comparison.get("status") != "ahead" or files is None or len(files) >= 300:
            return True
        return any(shipped_file(file["filename"]) or shipped_file(file.get("previous_filename", "")) for file in files)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError) as error:
        print(f"Could not compare shipped files ({type(error).__name__}); keeping the deploy.")
        return True

def tour_result(log):
    """oren2/ci/tour.js prints `TOUR: PASS` or `TOUR: FAIL <id>: <repro>; ...` last -> (pass|fail, repro). No line = fail."""
    lines = [l.strip() for l in (log or "").splitlines() if l.strip().startswith("TOUR:")]
    if not lines: return "fail", "the tour did not finish (no TOUR line): " + " / ".join((log or "").strip().splitlines()[-3:])[:300]
    rest = lines[-1][len("TOUR:"):].strip()
    return ("pass", "") if rest == "PASS" else ("fail", rest[len("FAIL"):].strip() if rest.startswith("FAIL") else rest)

STATUS_DEPLOY, STATUS_TOUR = "deploy", "deploy-tour"
STATUS_SCREENS = "game-screens"

def screens_result(log):
    """#1226 (G8): oren2/ci/screens.js prints `SCREENS: PASS`, `SCREENS: FAIL id,id` or `SCREENS: ERROR` (a crash, or the page did not load) last
    -> (pass, []) | (fail, [ids]) | (error, []) when it did not finish (ERROR, no line, or ids that are not screen ids such as `sKing`)."""
    import re
    lines = [l.strip() for l in (log or "").splitlines() if l.strip().startswith("SCREENS:")]
    if not lines: return "error", []
    rest = lines[-1][len("SCREENS:"):].strip()
    if rest == "PASS": return "pass", []
    m = re.fullmatch(r"FAIL ([A-Za-z][A-Za-z0-9]{0,39}(?:,[A-Za-z][A-Za-z0-9]{0,39})*)", rest)
    return ("fail", sorted(set(m[1].split(",")))) if m else ("error", [])

def screens_status(res, ids):
    """The commit status of the every-screen walk (the game-health engine reads it: description `PASS` or `FAIL id,id`, ids only; `error` = the walk did not finish, so no verdict)."""
    if res == "pass": return (STATUS_SCREENS, "success", "PASS")
    if res == "fail": return (STATUS_SCREENS, "failure", ("FAIL " + ",".join(ids))[:140])
    return (STATUS_SCREENS, "error", "the walk did not finish")

def post_screens(env, run=subprocess.run):
    """Posts screens_status() from env SCREENS / SCREEN_IDS on env SHA of env GITHUB_REPOSITORY. -> True when it was written (or there is nothing to post on)."""
    sha, repo = env.get("SHA", ""), env.get("GITHUB_REPOSITORY", "")
    if not sha or not repo: return True
    ctx, state, desc = screens_status(env.get("SCREENS", ""), [i for i in env.get("SCREEN_IDS", "").split(",") if i])
    p = run(["gh", "api", f"repos/{repo}/statuses/{sha}", "-f", f"state={state}", "-f", f"context={ctx}", "-f", f"description={desc}", "-f", f"target_url={env.get('RUN_URL', '')}"], capture_output=True, text=True)
    return not p.returncode

BUILD_RE = __import__("re").compile(r"const B0='([0-9a-f]{7})'")

def build_id(html):
    """#1827 (2): the build id (#1456) a served page carries: 7 hex in `const B0='...'`; '' = none (a page without the id, e.g. a dummy build)."""
    m = BUILD_RE.search(html or ""); return m[1] if m else ""

def deployed_build(env, fetch=None):
    """#1827 (2): the build id of the DEPLOYMENT this job just made (its own unique URL from deploy.log, not the production alias), so the `deploy`
    status says what was deployed and tools/runner/live_check.py can later compare it with the live site. '' when unknown (never an error)."""
    try:
        r = parse(open(os.path.join(env.get("RUNNER_TEMP", ""), "deploy.log"), encoding="utf-8", errors="replace").read())
        if not r["url"]: return ""
        code, text = (fetch or _req)("GET", r["url"] + "/"); return build_id(text) if code == 200 else ""
    except Exception: return ""

def statuses(job_status, tour, repro, prev, build=""):
    """#815: pure -> [(context, state, description)]. The workflow writes no issue: these commit statuses on the deployed sha are read by the
    watchdog's one batched read, which opens `Deploy failed` / the tour bug in INFRA. Tour description: 'prev=<pass|fail|->; <repro>'."""
    out = [(STATUS_DEPLOY, "success" if job_status == "success" else "failure",
            ("deployed" + (f" build={build}" if build else "")) if job_status == "success" else "deploy or live smoke check failed")]
    if tour == "pass": out.append((STATUS_TOUR, "success", "PASS"))
    elif tour == "fail": out.append((STATUS_TOUR, "failure", scrub(f"prev={prev or '-'}; {repro or '?'}")[:140]))
    return out

def post_statuses(env, run=subprocess.run):
    """Posts statuses() on env SHA of env GITHUB_REPOSITORY (gh, the workflow token with statuses: write). -> (contexts posted, contexts failed).
    A failed write is never silent: `status` prints the failed contexts and exits 1 (the run goes red)."""
    sha, repo, url = env.get("SHA", ""), env.get("GITHUB_REPOSITORY", ""), env.get("RUN_URL", "")
    if not sha or not repo: return [], []                    # nothing to post on (the deploy job always has both)
    done, bad = [], []
    build = deployed_build(env) if env.get("JOB_STATUS") == "success" else ""      # #1827 (2)
    for ctx, state, desc in statuses(env.get("JOB_STATUS", ""), env.get("TOUR", ""), env.get("REPRO", ""), env.get("PREV", ""), build):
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
    why = {}; failed = []
    if smoke_ok is None:   # #2069: both skipped checks read the voice-key route; the save round trip proves the bound database. #4078: the full bounded wait (~90 s) for a new preview URL
        failed = [n for n, ok in smoke(preview, why=why, skip=("/api/tts/status", "D1 bound")) if not ok]; smoke_ok = not failed
    if not smoke_ok:
        line = compare_line(set(), set(), False)[1]
        if failed: line += " (failed: " + ", ".join(f"{n}, last try: {why.get(n, '?')}" for n in failed) + ")"   # #4078: which check failed
        return 1, line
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
        _append("GITHUB_OUTPUT", f"ok={str(r['ok']).lower()}\nd1={'yes' if r['d1'] else 'no'}\n")
        print(summary(r)); return 0 if r["ok"] else 1
    if len(argv) >= 2 and argv[0] == "smoke":
        def check(urls):
            good = True
            for url in urls:
                why = {}; res = smoke(url, tries=int(os.environ.get("SMOKE_TRIES", SMOKE_TRIES)), why=why); good = good and all(ok for _, ok in res)
                text = f"\n## Live smoke check: {url}\n\n" + "".join(f"- {'ok' if ok else 'FAILED'}: {n}" + ("" if ok else f" (last try: {why.get(n, '?')})") + "\n" for n, ok in res); text = hide(text)
                _append("GITHUB_STEP_SUMMARY", text); print(text)
            return good
        def redeploy():
            try: p = subprocess.run(["bash", "-c", os.environ["RECOVER_CMD"]], capture_output=True, text=True, timeout=int(os.environ.get("RECOVER_TIMEOUT", RECOVER_TIMEOUT)))
            except subprocess.TimeoutExpired:
                text = "\n## Smoke failed: recovery redeploy TIMED OUT; production is rechecked now\n"; _append("GITHUB_STEP_SUMMARY", text); print(text); raise
            r = parse(p.stdout + p.stderr); text = f"\n## Smoke failed: recovery redeploy ran once ({'ok' if r['ok'] else 'FAILED'})\n"
            _append("GITHUB_STEP_SUMMARY", text); print(text); return r["url"] if r["ok"] else ""
        good, line = smoke_recover(argv[1:], check, redeploy if os.environ.get("RECOVER_CMD") else None)
        if line: _append("GITHUB_STEP_SUMMARY", "\n" + line + "\n"); print(line)
        _append("GITHUB_OUTPUT", f"smoke={str(good).lower()}\n")
        return 0 if good else 1
    if len(argv) == 2 and argv[0] == "tour":
        res, repro = tour_result(open(argv[1], encoding="utf-8", errors="replace").read())
        repro = scrub(repro)
        _append("GITHUB_OUTPUT", f"tour={res}\nrepro={repro.replace(chr(10), ' ')[:500]}\n")
        text = f"\n## Regression tour on production: {'ok' if res == 'pass' else 'FAILED'}\n\n{repro}\n"; _append("GITHUB_STEP_SUMMARY", text); print(text)
        return 0
    if len(argv) == 2 and argv[0] == "screens":
        res, ids = screens_result(open(argv[1], encoding="utf-8", errors="replace").read())
        _append("GITHUB_OUTPUT", f"screens={res}\nscreen_ids={','.join(ids)}\n")
        text = f"\n## Every screen on production: {'ok' if res == 'pass' else 'FAILED: ' + ', '.join(ids) if res == 'fail' else 'did not finish'}\n"; _append("GITHUB_STEP_SUMMARY", text); print(text)
        return 0
    if argv == ["screens-status"]:
        ok = post_screens(os.environ); print("game-screens status " + ("posted" if ok else "FAILED to post")); return 0 if ok else 1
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
        line = hide(line); _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return rc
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
    if len(argv) == 2 and argv[0] == "voice":
        ok, line = voice(os.environ, argv[1]); print(line, file=sys.stderr if ok else sys.stdout); return 0 if ok else 1
    if len(argv) == 2 and argv[0] == "upload":
        ok, line = upload(os.environ, argv[1]); print(line); return 0 if ok else 1
    if len(argv) == 2 and argv[0] == "voicemove":
        ok, line = voicemove(argv[1]); _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return 0 if ok else 1
    if argv == ["plan"]:
        e = os.environ.get; read = {}
        def api(route):      # both checks read the last deploy and the compare: one request each
            if route not in read: read[route] = repo_api(route)
            return read[route]
        sha, why = plan(e("EVENT", ""), e("MAIN_SHA", ""), e("GREEN_SHA", ""), attempted,
                        lambda s: shipped_changed_since_deploy(s, api), lambda s: older_than_deployed(s, api), is_rerun(os.environ))
        _append("GITHUB_OUTPUT", f"sha={sha}\n")
        text = (f"Deploy {sha}: {why}\n" if sha else f"Skipped: {why}\n"); _append("GITHUB_STEP_SUMMARY", text); print(text)
        return 0
    if argv == ["guard"]:
        e = os.environ.get
        ok, why = guard(e("EVENT", ""), e("PLAN_SHA", ""), e("GREEN_SHA", ""), attempted, older_than_deployed, is_rerun(os.environ))
        _append("GITHUB_OUTPUT", f"current={str(ok).lower()}\n")
        text = f"Guard: {why}\n"; _append("GITHUB_STEP_SUMMARY", text); print(text)
        return 0
    print(__doc__); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
