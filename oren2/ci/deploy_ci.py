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
  python3 oren2/ci/deploy_ci.py voice <db id>         #5789: deploy.sh, production: the voice clip databases, created once and bound as VOICE1 / VOICE2
  python3 oren2/ci/deploy_ci.py voicemove <url>       #5789: move the old voice clips into them (POST <url>/api/tts/move until done, the daily limit or 38 minutes)
  python3 oren2/ci/deploy_ci.py previewguard          #1682: deploy.sh's last check before a pr-<n> deployment: the Pages project's PREVIEW config has its own
                                                      database + KV, never the production ones (empty / unreadable = refused); exit 1 = stop
  python3 oren2/ci/deploy_ci.py isolation <deploy.log|preview url> <live>  #1682: after a preview deploy (the deployment URL from deploy.log, writes retried
                                                      ~90 s): a save (then deleted) must not be on the live site, a log write must be in the preview D1 and not in
                                                      the production D1 (counted with env CLOUDFLARE_API_TOKEN); exit 1 = leak or no proof
  python3 oren2/ci/deploy_ci.py plan                  which sha to deploy (env EVENT, RUN_SHA, MAIN_SHA, GREEN_SHA) -> output sha ("" = skip)"""
import json, os, secrets, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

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

LAST = [""]    # #2675: why the last request failed: "HTTP 404" or the error type. Never a body, never a save id.

def _req(method, url, body=None, headers=None):
    data = body.encode() if body is not None else None
    h = dict(UA, **({"content-type": "application/json"} if data else {}), **(headers or {}))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h), timeout=30) as r:
            LAST[0] = f"HTTP {r.status}"; return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        LAST[0] = f"HTTP {e.code}"; return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        LAST[0] = type(e).__name__ + (f" ({type(e.reason).__name__})" if isinstance(getattr(e, "reason", None), Exception) else ""); raise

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

SMOKE_TRIES, SMOKE_WAIT = 16, 6    # #2675: 15 waits x 6 s = 90 s before a check fails (a new deployment URL can be slow)

def smoke(base, tries=SMOKE_TRIES, wait=SMOKE_WAIT, skip=(), why=None):
    """-> [(name, passed)]. Each check is retried for ~90 s: a brand-new deployment URL can take a while to answer. skip: check names left out.
    why: optional dict, filled with name -> the HTTP status or error type of the last try of a failed check (#2675)."""
    base = base.rstrip("/"); res = []
    for name, f in (("page loads", _page), ("save round trip", _save), ("D1 bound", _d1), ("/api/tts/status", _tts)):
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

def plan(event, run_sha, main_sha, green_sha, attempted, shipped_changed):
    """Pure: -> (sha to deploy or "", why). workflow_run: the commit whose tests just went green, only if it is still the newest main.
    schedule (every 15 min): the newest green main, so a skipped/cancelled run never leaves merged work off the site.
    Both skip a sha whose deploy was already tried (no double deploy, no failing again every 15 min). Manual run: always the newest main."""
    if event == "workflow_dispatch": return main_sha, "manual run: newest main"
    sha = run_sha if event == "workflow_run" else green_sha
    if not sha: return "", "no green commit on main yet"
    if event == "workflow_run" and sha != main_sha: return "", f"main moved on to {main_sha}; that commit deploys after its tests"
    if attempted(sha): return "", f"{sha} was already deployed (or tried)"
    if not shipped_changed(sha): return "", "shipped files match the last successful production deploy"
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

def branch_mode(env):
    """#1682: a pr-<n> branch preview of the production Pages project (DEPLOY_BRANCH set and not main, not the separate PREVIEW project).
    It runs on the project's `preview` config, which gets its own database + KV; the production config is never touched."""
    return (env.get("DEPLOY_BRANCH") or "main") != "main" and env.get("PREVIEW") != "1"

BRANCH_DB = "oren-game-pr-preview"      # the one database of all pr-<n> previews (never the production one)

def db_decision(found, bound, prod_id="", preview=False, allow_create=False, branch=False):
    """#815: the save database is never created or rebound by itself. found = id of the database found by name ('' = none), bound = id the Pages
    project has bound today. -> (action ok|create|rebind|stop, one line; never an id). Preview mode (own project + own database) refuses the
    production id (prod_id). branch (#1682, a pr-<n> preview): the same refusal, but a missing database is created (a new empty one, nothing live)."""
    if branch:
        if found and found == prod_id: return "stop", "branch preview database is the production database: refused"
        return ("ok", "branch preview database found") if found else ("create", "branch preview database not found: creating")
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
    preview, branch = env.get("PREVIEW") == "1", branch_mode(env)
    if branch: name = env.get("BRANCH_DB_NAME", BRANCH_DB)         # #1682: a pr-<n> preview looks for its OWN database by name
    if preview and proj == env.get("PROD_PROJECT", "oren-game"): return "stop", "", "preview project is the production project: refused, no deploy"
    try:
        r = _cf("/d1/database?name=" + name, tok, env=env).get("result") or []
        found = next((x.get("uuid", "") for x in r if x.get("name") == name), "")   # the exact name: `?name=` may be a search (a `<name>-db` also matches)
        def bound_of(pr):
            c = (_cf("/pages/projects/" + pr, tok, env=env).get("result") or {}).get("deployment_configs", {}).get("production", {})
            return ((c.get("d1_databases") or {}).get("DB") or {}).get("id", "")
        bound = "" if preview or branch else bound_of(proj)
        prod_id = bound_of(env.get("PROD_PROJECT", "oren-game")) if preview or branch else ""
    except Exception as e:
        return "stop", "", "Cloudflare API unreadable (%s): stopping, no deploy" % type(e).__name__
    a, line = db_decision(found, bound, prod_id, preview, env.get("ALLOW_DB_CREATE") == "1", branch)
    return a, found, line

def bind_body(db_id, kv_id="", only=""):
    """Pure: the Pages PATCH body. DB on production + preview (the separate PREVIEW project, where both are its own); kv_id (the preview
    project only) adds its own KV as SAVES (the worker's save DELETE and a GET of a missing key use env.SAVES). The production project's
    SAVES binding is never touched (no kv_id there). #1682: the production project binds `production` ONLY (only="production"), and a pr-<n>
    branch preview binds `preview` ONLY (only="preview"): a preview config is never the production database."""
    b = {"d1_databases": {"DB": {"id": db_id}}}
    if kv_id: b["kv_namespaces"] = {"SAVES": {"namespace_id": kv_id}}
    return {"deployment_configs": {only: b}} if only else {"deployment_configs": {"production": b, "preview": b}}

def preview_kv(env, tok, prod_kv, suffix="-saves"):
    """PREVIEW=1: -> the id of the preview project's own KV namespace '<PAGES_PROJECT>-saves' (exact title, else created) or '' when it
    would be the production KV (prod_kv). #1682: a pr-<n> preview uses '<PAGES_PROJECT>-pr-saves'."""
    title = env.get("PAGES_PROJECT", "") + suffix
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
    branch = branch_mode(env)
    if not db_id: return False, "no database id: binding refused, no deploy"
    try:
        kv = ""
        if branch:                                          # #1682: only the project's `preview` config, its own DB + KV, never production's
            prod = _prod_config(env, tok)
            if db_id == ((prod.get("d1_databases") or {}).get("DB") or {}).get("id"): return False, "branch preview database is the production database: refused"
            kv = preview_kv(env, tok, ((prod.get("kv_namespaces") or {}).get("SAVES") or {}).get("namespace_id", ""), "-pr-saves")
            if not kv: return False, "branch preview KV (SAVES) not found, not created or the production one: refused, no deploy"
        elif preview:
            if proj == env.get("PROD_PROJECT", "oren-game"): return False, "preview project is the production project: refused, no deploy"
            prod = _prod_config(env, tok)
            if db_id == ((prod.get("d1_databases") or {}).get("DB") or {}).get("id"): return False, "preview database is the production database: refused"
            kv = preview_kv(env, tok, ((prod.get("kv_namespaces") or {}).get("SAVES") or {}).get("namespace_id", ""))
            if not kv: return False, "preview KV (SAVES) not found, not created or the production one: refused, no deploy"
        d = _cf("/pages/projects/" + proj, tok, "PATCH", bind_body(db_id, kv, "preview" if branch else "" if preview else "production"), env)
    except Exception as e:
        return False, "Cloudflare API unreadable (%s): binding failed, no deploy" % type(e).__name__
    if not d.get("success"): return False, "binding PATCH refused by Cloudflare: no deploy"
    return True, "bound: DB" + (" + its own KV as SAVES (" + ("pr preview config only" if branch else "preview") + ")" if kv else "")

VOICE_BINDINGS = ("VOICE1", "VOICE2")   # #5789 the worker's voice clip databases, '<database name>-voice1' / '-voice2'

def voice(env, db_id):
    """#5789 deploy.sh, production only: both voice databases bound to the Pages project. A bound one is KEPT (the clips live there); else it is found
    by exact name or created, then bound together with DB. Never the game database, never twice the same one. -> (ok, one line; never an id)."""
    tok, proj, name = env.get("CLOUDFLARE_API_TOKEN", ""), env.get("PAGES_PROJECT", "oren-game"), env.get("DB_NAME", "oren-game")
    if env.get("PREVIEW") == "1" or branch_mode(env): return True, "a preview has no voice databases"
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
MOVE_COUNTS = 20      # `left=1` reads every clip row (5M rows read a day are free): asked at the start and after a failed call only, at most this often
def voicemove(base, req=None, sleep=time.sleep, max_calls=3000, clock=time.monotonic):
    """#5789 the voice-move job (after a deploy, and daily): POST /api/tts/move until nothing is left, the worker's daily limit or MOVE_S -> (ok, one line:
    clip counts only). Prints "moved, left" after each batch.
    A failed call is tried again with smaller batches (the free plan's CPU limit per call); 5 in a row = failed."""
    req = req or _req
    after, n, moved, bad, fails, why = "", 8, 0, 0, 0, "call limit"
    left, counts, end = None, 0, clock() + MOVE_S
    known, unsure = None, False      # #6052 the last count of clips left; a call failed since then: the next count tells how many it moved, they join the total ("at least" when no count could tell)
    for _ in range(max_calls):
        if clock() >= end: why = "time limit, the rest on the next run"; break
        ask = left is None and counts < MOVE_COUNTS; counts += ask
        try:
            s, t = req("POST", "%s/api/tts/move?n=%d&after=%s%s" % (base.rstrip("/"), n, urllib.parse.quote(after), "&left=1" if ask else ""))
            j = json.loads(t) if s == 200 else {}
        except Exception: j = {}
        if j.get("why") == "no voice databases": why = "the site has no voice databases"; break
        if not j.get("ok"):
            fails += 1; n = 2; left = None; unsure = True      # it may have moved clips before it failed: count again
            if fails >= 5: why = "the move call failed 5 times"; break
            sleep(5); continue
        fails = 0; moved += j.get("moved", 0); bad += j.get("bad", 0); after = j.get("last") or after
        known = None if known is None else known - j.get("moved", 0)      # what must be left if the failed calls moved nothing
        left = j["left"] if "left" in j else None if left is None else known
        if left is not None:
            if unsure and known is not None: moved += max(0, known - left); unsure = False
            known = left
        print("voice move: %d moved, %s left" % (moved, "?" if left is None else left), flush=True)
        if not j.get("more"): why = "daily limit, the rest on the next run" if j.get("why") == "daily" else "done"; break
    ok = not bad and why in ("done", "daily limit, the rest on the next run", "time limit, the rest on the next run", "call limit")
    return ok, "voice move: %s%d moved, %s left, %d not verified (kept in the game database): %s" % ("at least " if unsure else "", moved, "?" if left is None else left, bad, why)

def preview_bound(cfgs):
    """#1682: pure -> (ok, one line; never an id). cfgs = the Pages project's deployment_configs. A pr-<n> preview runs on the `preview` config:
    it must have its own DB and its own KV (SAVES), neither the production one. Missing or equal = refused (a failed PATCH never deploys on a guess)."""
    def ids(c): return (((c.get("d1_databases") or {}).get("DB") or {}).get("id", ""), ((c.get("kv_namespaces") or {}).get("SAVES") or {}).get("namespace_id", ""))
    pdb, pkv = ids((cfgs or {}).get("production") or {}); vdb, vkv = ids((cfgs or {}).get("preview") or {})
    if not vdb: return False, "preview config has no database: refused, no deploy"
    if not vkv: return False, "preview config has no KV (SAVES): refused, no deploy"
    if vdb == pdb: return False, "preview config is bound to the production database: refused, no deploy"
    if vkv == pkv: return False, "preview config is bound to the production KV: refused, no deploy"
    def all_d1(c): return {(v or {}).get("id") for v in (((cfgs or {}).get(c) or {}).get("d1_databases") or {}).values() if (v or {}).get("id")}
    if all_d1("production") & all_d1("preview"): return False, "preview config is bound to a production database: refused, no deploy"   # #5789 also the voice databases
    return True, "preview config has its own database + KV"

def previewguard(env):
    """#1682: deploy.sh's check right before a deployment (env CLOUDFLARE_API_TOKEN, CF_API, PAGES_PROJECT). -> (ok, line).
    #2268: two PR previews that start together both PATCH the shared `preview` config, and a read right after can see it half-written
    (no database). So it reads again every 3 s for up to PREVIEWGUARD_WAIT s (default 30); it still only passes on a config with its own DB + KV."""
    def once():
        try: cfgs = (_cf("/pages/projects/" + env.get("PAGES_PROJECT", "oren-game"), env.get("CLOUDFLARE_API_TOKEN", ""), env=env).get("result") or {}).get("deployment_configs")
        except Exception as e: return False, "Cloudflare API unreadable (%s): no deploy" % type(e).__name__
        return preview_bound(cfgs)
    last = []
    def attempt():
        r = once(); last[:] = [r]; return r if r[0] else None
    _retry(attempt, float(env.get("PREVIEWGUARD_WAIT", "30")), 3)
    return last[0]

def _retry(fn, budget, step):
    """#1682: fn() -> truthy result or None; tried again every `step` s until it gives one or `budget` s passed (a new deployment can answer 404 at first)."""
    t0 = time.monotonic()
    while True:
        r = fn()
        if r or time.monotonic() - t0 + step > budget: return r
        time.sleep(step)

def _d1_count(env, tok, db, sid):
    """#1682: the number of play-log rows of this (random, test-only) session written in the last hour in database `db` (#3419: filtered by `at` too, so the evlog_at index is used and not a full scan) (the Cloudflare D1 API, the job's token)."""
    r = _cf("/d1/database/%s/query" % db, tok, "POST", {"sql": "SELECT count(*) AS n FROM evlog WHERE sid=? AND at>=?", "params": [sid, int((time.time() - 3600) * 1000)]}, env)
    return int(((r.get("result") or [{}])[0].get("results") or [{}])[0].get("n", 0))

LIMIT_HIT = "limit"      # #5818 a write answered "the account's daily D1 write limit is used up": trying again before 00:00 UTC is no use
LIMIT_LINE = "the daily write limit is used up (Cloudflare D1, the whole account): the preview takes no writes until 00:00 UTC, run this check again after that"

def _limit_hit(status, text): return status == 503 and "daily row write limit" in text

def _save_took(url, mark):
    """The save written at `url` reads back with this run's mark (a named helper, like `_retry`) -> True or None."""
    s, t = _req("GET", url)
    return s == 200 and json.loads(t).get("smoke") == mark or None

def isolation(preview, live, env=None, budget=90, step=5):
    """#1682: the check after a preview deploy -> (ok, lines). `preview` is the deployment's own URL (deploy.log's 'ok <url>', not the pr-<n> alias,
    which can still point at the old deployment for a while). A save (random id, marked smoke) and a one-event log batch (a random session, an automated
    session start k:'ss' auto:1, #1455) are written on the PREVIEW; the writes are retried for up to `budget` s. The save must not be readable on the
    LIVE address (and is removed again). The log row is counted by session id in the production database and in the preview config's database through the
    Cloudflare D1 API (env CLOUDFLARE_API_TOKEN, no new secret): live 0, preview 1+ (else the check proves nothing). A preview that answers "the daily write limit is used up" is a FAIL with that reason, at once (#5818).
    Only ok/FAIL lines, never an id."""
    env = os.environ if env is None else env
    preview, live = preview.rstrip("/"), live.rstrip("/"); lines, ok = [], True
    sid, fam, mark = "iso" + secrets.token_hex(6), secrets.token_hex(16), str(time.time())
    u = "/api/save/" + secrets.token_hex(16)
    def took_save():
        try:
            s, t = _req("PUT", preview + u, json.dumps({"v": 4, "smoke": mark}))
            if _limit_hit(s, t): return LIMIT_HIT
            if s != 200: return None
            return _save_took(preview + u, mark)
        except Exception: return None
    try:
        took = _retry(took_save, budget, step)
        if took == LIMIT_HIT: ok = False; lines.append("FAIL save: " + LIMIT_LINE)
        elif not took: ok = False; lines.append("FAIL save: the preview did not take its own test save (tried %d s)" % budget)
        else:
            s = _req("GET", live + u)[0]
            if s == 200: ok = False; lines.append("FAIL save: a save written on the preview is readable on the live site")
            elif s != 404: ok = False; lines.append("FAIL save: the live site answered %s (expected 404)" % s)
            else: lines.append("ok save: not on the live site")
    except Exception as e: ok = False; lines.append("FAIL save: check could not run (%s)" % type(e).__name__)
    finally:
        try: _req("DELETE", preview + u)
        except Exception: pass
    batch = json.dumps({"fam": fam, "sid": sid, "tz": 0, "ev": [{"i": 1, "t": 0, "k": "ss", "auto": 1}]})
    def took_log():
        try:
            s, t = _req("POST", preview + "/api/log", batch)
            return LIMIT_HIT if _limit_hit(s, t) else s == 200 or None
        except Exception: return None
    tok = env.get("CLOUDFLARE_API_TOKEN", "")
    try:
        took = _retry(took_log, budget, step)
        if took == LIMIT_HIT: ok = False; lines.append("FAIL log: " + LIMIT_LINE)
        elif not took: ok = False; lines.append("FAIL log: the preview did not take its own test log batch (tried %d s)" % budget)
        elif not tok: lines.append("skipped log: no Cloudflare token, the databases were not read")
        else:
            def bound_databases():
                # As in previewguard, another PR's PATCH can briefly leave the config incomplete.
                cfgs = (_cf("/pages/projects/" + env.get("PROD_PROJECT", "oren-game"), tok, env=env).get("result") or {}).get("deployment_configs") or {}
                def db(config):
                    return (((cfgs.get(config) or {}).get("d1_databases") or {}).get("DB") or {}).get("id", "")
                prod_db, preview_db = db("production"), db("preview")
                return (prod_db, preview_db) if prod_db and preview_db else None
            databases = _retry(bound_databases, budget, step)
            if not databases: ok = False; lines.append("FAIL log: the production or preview database id could not be read")
            elif _d1_count(env, tok, databases[0], sid): ok = False; lines.append("FAIL log: a log batch written on the preview is in the live log")
            elif not _d1_count(env, tok, databases[1], sid): ok = False; lines.append("FAIL log: the preview's test log batch is not in the preview database either (the check proves nothing)")
            else: lines.append("ok log: in the preview database, not in the live log")
    except Exception as e: ok = False; lines.append("FAIL log: check could not run (%s)" % type(e).__name__)
    return ok, lines

def attempted_cache(sha):
    """A deploy of `sha` was tried: the deploy job saves the Actions cache key deploy-attempt-<sha> before deploy.sh (needs actions: read)."""
    key = "deploy-attempt-" + sha
    p = subprocess.run(["gh", "api", f"repos/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/caches?key={key}", "--jq", "[.actions_caches[].key]"],
                       capture_output=True, text=True)
    if p.returncode: raise SystemExit("could not read the Actions caches: " + p.stderr[:300])
    return key in json.loads(p.stdout or "[]")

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

def shipped_changed_since_deploy(sha):
    """Compare only when the latest production attempt is confirmed successful."""
    from datetime import datetime
    import re

    repo = os.environ.get("GITHUB_REPOSITORY", "")
    prefix = "deploy-attempt-"

    def api(route):
        response = subprocess.run(["gh", "api", f"repos/{repo}/{route}"],
                                  capture_output=True, text=True, check=True, timeout=30)
        return json.loads(response.stdout)

    try:
        def latest_cache(key):
            rows = api(f"actions/caches?key={key}&ref=refs%2Fheads%2Fmain&sort=created_at&direction=desc&per_page=1")
            return next(iter(rows["actions_caches"]), {})

        attempt = latest_cache(prefix)
        key = attempt.get("key", "")
        if not re.fullmatch(prefix + r"[0-9a-f]{40}", key):
            return True

        # The existing workflow saves this cache after smoke and tour. Confirm that
        # its production job succeeded and that it owns the latest attempt marker.
        tour = re.fullmatch(r"tour-last-(\d+)-(\d+)", latest_cache("tour-last-").get("key", ""))
        if not tour:
            return True
        run_id, run_attempt = tour.groups()
        jobs = api(f"actions/runs/{run_id}/attempts/{run_attempt}/jobs")["jobs"]
        created = datetime.fromisoformat(attempt["created_at"])
        if not any(job["name"] == "deploy" and job["conclusion"] == "success"
                   and datetime.fromisoformat(job["started_at"]) <= created < datetime.fromisoformat(job["completed_at"])
                   for job in jobs):
            return True
        previous = key[len(prefix):]
        comparison = api(f"compare/{previous}...{sha}")
        files = comparison.get("files")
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
        _append("GITHUB_OUTPUT", f"ok={str(r['ok']).lower()}\nurl={r['url']}\nd1={'yes' if r['d1'] else 'no'}\n")
        print(summary(r)); return 0 if r["ok"] else 1
    if len(argv) >= 2 and argv[0] == "smoke":
        def check(urls):
            good = True
            for url in urls:
                why = {}; res = smoke(url, tries=int(os.environ.get("SMOKE_TRIES", SMOKE_TRIES)), why=why); good = good and all(ok for _, ok in res)
                text = f"\n## Live smoke check: {url}\n\n" + "".join(f"- {'ok' if ok else 'FAILED'}: {n}" + ("" if ok else f" (last try: {why.get(n, '?')})") + "\n" for n, ok in res)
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
        _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return rc
    if argv == ["switch"]:
        on, line = switch(os.environ.get("DEPLOY_ENABLED", ""))
        _append("GITHUB_OUTPUT", f"on={str(on).lower()}\n"); _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return 0
    if argv == ["branchguard"]:
        ok, line = branch_guard(os.environ.get("DEPLOY_BRANCH", ""), os.environ.get("DEPLOY_ENABLED", ""), os.environ.get("PREVIEW") == "1"); print(line, file=sys.stderr if ok else sys.stdout)
        return 0 if ok else 1
    if argv == ["previewguard"]:
        ok, line = previewguard(os.environ); print(line, file=sys.stderr if ok else sys.stdout); return 0 if ok else 1
    if len(argv) == 3 and argv[0] == "isolation":
        pv = argv[1]
        if os.path.isfile(pv): r = parse(open(pv, encoding="utf-8", errors="replace").read()); pv = r["url"] if r["ok"] else ""   # deploy.log -> the deployment's own URL
        if pv: ok, lines = isolation(pv, argv[2], budget=int(os.environ.get("ISOLATION_BUDGET", "90")), step=int(os.environ.get("ISOLATION_STEP", "5")))
        else: ok, lines = False, ["FAIL: no deployment URL in the deploy log (the deploy did not end with 'ok <url>')"]
        text = "\n## Preview isolation (#1682)\n\n" + "".join("- %s\n" % l for l in lines); _append("GITHUB_STEP_SUMMARY", text); print(text); return 0 if ok else 1
    if argv == ["dbguard"]:
        a, i, line = dbguard(os.environ); print(line, file=sys.stderr)
        if a == "stop": return 1
        print(a, i); return 0
    if len(argv) == 2 and argv[0] == "bind":
        ok, line = bind(os.environ, argv[1]); print(line, file=sys.stderr); return 0 if ok else 1
    if len(argv) == 2 and argv[0] == "voice":
        ok, line = voice(os.environ, argv[1]); print(line, file=sys.stderr if ok else sys.stdout); return 0 if ok else 1
    if len(argv) == 2 and argv[0] == "voicemove":
        ok, line = voicemove(argv[1]); _append("GITHUB_STEP_SUMMARY", line + "\n"); print(line); return 0 if ok else 1
    if argv == ["plan"]:
        e = os.environ.get
        sha, why = plan(e("EVENT", ""), e("RUN_SHA", ""), e("MAIN_SHA", ""), e("GREEN_SHA", ""),
                        attempted, shipped_changed_since_deploy)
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
