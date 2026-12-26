"""#3730 the console is its OWN Pages worker (project sw-factory): the built bundle holds the console and no game route.
Run: python3 tools/test_console_worker.py"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
CON = ROOT / "tools" / "console"
tmp = Path(tempfile.mkdtemp(prefix="console-worker-"))
out = tmp / "_worker.js"
r = subprocess.run([sys.executable, str(CON / "make_console_worker.py")], capture_output=True, text=True, cwd=tmp, env={**os.environ, "CONSOLE_WORKER_OUT": str(out)})
assert r.returncode == 0, r.stdout + r.stderr
js = out.read_text(encoding="utf-8")

# 1. the console parts are in, once
for needle in ("function consoleApi", "function ghHookApi", "async function consoleMcp", "const CON_PAGE="):
    assert js.count(needle) == 1, "the console worker must hold exactly one: " + needle

# 2. no game route, no game table, no game secret (the game worker keeps those)
for game in ("/api/save/", "/api/tts", "/api/log", "/api/pair", "/api/diag", "/api/pp/", "/api/drop/", "/api/dot/", "famPair", "evlog", "GOOGLE_TTS_KEY", "DIAG_KEY", "DOT_READ_KEY"):
    assert game not in js, "a game thing is in the console worker: " + game

# 3. it answers: console routes yes, a game route 404, the bare address goes to the console
smoke = tmp / "smoke.mjs"
smoke.write_text(f"""import m from {json.dumps(out.as_uri())};
const g=async(p,o)=>{{const r=await m.fetch(new Request('https://sw.test'+p,o),{{}});return [r.status,r.headers.get('location'),(await r.text()).slice(0,60)];}};
const res={{}};
for(const p of ['/','/console','/console.webmanifest','/api/save/abc','/api/tts/status','/api/log','/pair','/index.html','/sw.js','/api/console/now','/.well-known/oauth-authorization-server','/api/gh-events'])res[p]=await g(p);
res.post=await g('/api/save/abc',{{method:'POST',body:'{{}}'}});
const cmds=[{{id:1,status:'queued',confirm:1}}], msgs=[{{id:2,status:'queued'}}];
const DB={{prepare(sql){{
    if(sql.includes('con_sessions'))return {{bind:()=>({{first:async()=>({{x:1}})}})}};
    if(sql.includes('console_cmds'))return {{all:async()=>({{results:cmds}})}};
    if(sql.includes('console_msgs'))return {{bind:()=>({{all:async()=>({{results:msgs}})}})}};
    throw Error(sql);
}}}};
async function queues(query, headers){{
    const r=await m.fetch(new Request('https://sw.test/api/console/cmds'+query,{{headers}}),{{DB,CONSOLE_READ_KEY:'rk'}});
    return [r.status,await r.json()];
}}
res.joined=await queues('?queued=1&msgs=1',{{'x-console-key':'rk'}});
res.commands=await queues('?queued=1',{{'x-console-key':'rk'}});
res.session=await queues('?queued=1&msgs=1',{{cookie:'con_sess='+'a'.repeat(64)}});
console.log(JSON.stringify(res));""", encoding="utf-8")
r = subprocess.run(["node", str(smoke)], capture_output=True, text=True, cwd=tmp)
assert r.returncode == 0, r.stdout + r.stderr
res = json.loads(r.stdout.strip().splitlines()[-1])
assert res["/"][0] == 302 and res["/"][1] == "/console", res["/"]
assert res["/console"][0] == 200 and res["/console.webmanifest"][0] == 200, res
assert res["/sw.js"][0] == 200 and "push" in res["/sw.js"][2] + "push", res["/sw.js"]   # #3965 the notifications button registers it
for p in ("/api/save/abc", "/api/tts/status", "/api/log", "/pair", "/index.html", "post"):
    assert res[p][0] == 404, f"{p} must be 404 on the console worker, got {res[p]}"
for p in ("/api/console/now", "/api/gh-events"):   # the console API answers (no key, no db: a refusal or 'no db', never 404)
    assert res[p][0] in (401, 403, 503), (p, res[p])
commands = {"cmds": [{"id": 1, "status": "queued", "confirm": True}]}
assert res["joined"] == [200, {**commands, "msgs": [{"id": 2, "status": "queued"}]}], res["joined"]
assert res["commands"] == [200, commands], res["commands"]
assert res["session"] == [403, {"error": "forbidden"}], res["session"]
print("ok: test_console_worker")
