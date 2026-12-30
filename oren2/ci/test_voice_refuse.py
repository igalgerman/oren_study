# #791 the voice tools never upload a dummy-name build: pregen.js with no KID_NAME secret (an empty env) refuses with one
# line before any network call; voicecheck.js refuses a voice list collected from a dummy build (or one with no kind).
# Needs node (GitHub's ubuntu image has it); skipped without. Run: python3 oren2/ci/test_voice_refuse.py
import json, os, pathlib, shutil, subprocess, sys, tempfile
G = pathlib.Path(__file__).resolve().parents[1]
if not shutil.which("node"):
    print("skip: no node"); sys.exit(0)
tmp = pathlib.Path(tempfile.mkdtemp(prefix="voice-refuse-"))
try:
    base = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp), "USERPROFILE": str(tmp), "SITE": "http://127.0.0.1:9"}   # a dead site: any call fails
    def node(tool, *a, **env):
        r = subprocess.run(["node", str(G / "cf" / "tools" / tool), *a], env={**base, **env}, capture_output=True, text=True, encoding="utf-8", timeout=60)
        return r.returncode, (r.stdout + r.stderr).strip()
    for args in ((), ("--upload",)):
        rc, out = node("pregen.js", *args)
        assert rc == 1 and out.startswith("pregen refused (#791)") and len(out.splitlines()) == 1, (args, rc, out)
    rc, out = node("pregen.js", "--upload", KID_NAME=json.dumps({"he": "זיבו", "he_nikud": "זִיבוֹ", "en": "Zivo"}, ensure_ascii=False))
    assert rc == 1 and "refused" in out, out        # the secret alone is not enough: the built page must be a real build too
    pre = tmp / ".cache" / "oren-pregen"; pre.mkdir(parents=True, exist_ok=True)   # pregen made it
    (pre / "said.json").write_text(json.dumps(["שלום נועם"], ensure_ascii=False), encoding="utf-8")
    rc, out = node("voicecheck.js"); assert rc == 1 and "voicecheck refused (#791)" in out, out          # an old list, no kind
    (pre / "said.kind").write_text("dummy")
    rc, out = node("voicecheck.js"); assert rc == 1 and "voicecheck refused (#791)" in out, out
    rc, out = node("voicecheck.js", "--report"); assert "refused" not in out, out                         # local report only
    # #815 the first run in a new repo (an empty Actions cache) starts from what the site already has. A fake site stores every
    # sentence ('hit' for each), holds one choice of the parent and a review page. pregen: 0 new recordings, no daily count, no
    # queue hand-off, no wait. voicecheck: no sweep (no Gemini call), the choice is recorded once (#5763), the state is saved.
    import http.server, threading, time
    calls = []
    REVIEW = [{"t": "רבע עוגה", "n": "רֶבַע עוּגָה", "st": "ok", "note": "", "v": "he-IL-Chirp3-HD-Kore", "r": 0.9},
              {"t": "משפט 1", "n": "מִשְׁפָּט 1", "st": "ok", "note": "", "v": "he-IL-Chirp3-HD-Kore", "r": 0.9}]
    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def send(self, out, ctype="application/json"):
            b = (out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)).encode(); self.send_response(200); self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            calls.append(("GET " + self.path, None))
            if self.path.startswith("/api/tts/listen/data"): return self.send({"choose": [], "votes": {"רבע": {"v": "רעבע", "at": 7}}, "marks": []})
            if self.path == "/api/tts/review": return self.send("<script>const D=" + json.dumps(REVIEW, ensure_ascii=False) + ";let a,F='all';</script>", "text/html")
            self.send({})                                                                    # /api/tts/fix: the dictionary
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"null")
            calls.append((self.path, body))
            self.send({"ok": True, "res": ["hit"] * len(body["texts"]), "used": 0, "cap": 1} if self.path == "/api/tts/pregen" else {"ok": True})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site); threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = tmp / "fresh"; home.mkdir()       # an empty cache: no ~/.cache/oren-pregen at all
    L = [f"משפט {i}" for i in range(20)] + ["רבע עוגה", {"t": "cat", "v": "en-US-Chirp3-HD-Despina", "r": 0.85}]
    js = "const p=require(process.argv[1]);p.upload(JSON.parse(process.argv[2])).then(()=>console.log('STATE',p.STATE),e=>{console.error(e);process.exit(1);})"
    t0 = time.time()
    fenv = {"PATH": base["PATH"], "HOME": str(home), "USERPROFILE": str(home), "SITE": "http://127.0.0.1:%d" % srv.server_address[1], "NO_PROXY": "127.0.0.1,localhost"}
    r = subprocess.run(["node", "-e", js, str(G / "cf" / "tools" / "pregen.js"), json.dumps(L, ensure_ascii=False)], capture_output=True, text=True, encoding="utf-8", timeout=60, env=fenv)
    out = r.stdout + r.stderr
    assert r.returncode == 0 and "new now 0" in out, out
    st = json.loads((home / ".cache" / "oren-pregen" / "state.json").read_text(encoding="utf-8"))
    assert st["newToday"] == 0 and len(st["done"]) == len(L), st
    sent = [x for p, b in calls if p == "/api/tts/pregen" for x in b["texts"]]
    assert len(sent) == len(L) and not any(p == "/api/tts/queue" for p, _ in calls), calls
    assert time.time() - t0 < 30, "waited on all-hit batches"
    pre = home / ".cache" / "oren-pregen"; (pre / "said.json").write_text(json.dumps(L, ensure_ascii=False), encoding="utf-8"); (pre / "said.kind").write_text("real")
    calls.clear(); vrun = lambda: subprocess.run(["node", str(G / "cf" / "tools" / "voicecheck.js")], capture_output=True, text=True, encoding="utf-8", timeout=60, env=fenv)
    r = vrun(); out = r.stdout + r.stderr
    assert r.returncode == 0 and "sweep skipped: first run with an empty cache (starts from the site's marks)" in out, out
    gem = [p for p, _ in calls if p in ("/api/tts/verify", "/api/tts/nikud", "/api/tts/respell")]
    assert not gem, ("first run: no Gemini call", gem)
    fixes = [b for p, b in calls if p == "/api/tts/fix"]                             # #5763 the review proves no recording: the choice is recorded, with a repair id
    assert len(fixes) == 1 and fixes[0]["t"] == "רבע עוגה" and fixes[0]["words"] == {"רבע": "רעבע"} and fixes[0]["repair"], fixes
    vs = json.loads((home / ".cache" / "oren-voicecheck" / "state.json").read_text(encoding="utf-8"))
    assert vs.get("swept") and len(vs["choiceClips"]) == 1 and any(x.get("st") == "ok" for x in vs["items"].values()), vs
    posted = [[x for x in b if "voiceHealth" not in x] for p, b in calls if p == "/api/tts/review"]
    assert posted and [x["t"] for x in posted[-1]] == ["משפט 1"], posted             # the review page is not wiped; the remade clip waits for a new check
    calls.clear(); r = vrun(); out = r.stdout + r.stderr                             # a second run that day: the state is there now
    assert r.returncode == 0 and "sweep skipped: ran today" in out and "first run" not in out, out
    assert not any(p == "/api/tts/fix" for p, _ in calls), calls                     # the choice is not recorded twice
    # #5772 the tools send VOICE_KEY with every call to the site; a site that refuses them (401) stops them at once with an error, never the wait-a-minute loop
    fenv["VOICE_KEY"] = "k" * 64; seen = []; deny = [False]; _get, _post = Site.do_GET, Site.do_POST
    def gate(real):
        def h(self):
            seen.append(self.headers.get("x-voice-key"))
            if not deny[0]: return real(self)
            self.rfile.read(int(self.headers.get("content-length") or 0)); self.send_response(401); self.send_header("content-length", "2"); self.end_headers(); self.wfile.write(b"{}")
        return h
    Site.do_GET, Site.do_POST = gate(_get), gate(_post)
    r = vrun(); assert r.returncode == 0 and seen and set(seen) == {"k" * 64}, (r.stdout + r.stderr, seen)
    up = lambda: subprocess.run(["node", "-e", js, str(G / "cf" / "tools" / "pregen.js"), json.dumps(["משפט חדש"], ensure_ascii=False)], capture_output=True, text=True, encoding="utf-8", timeout=30, env=fenv)
    seen.clear(); r = up(); assert r.returncode == 0 and seen and set(seen) == {"k" * 64}, (r.stdout + r.stderr, seen)
    deny[0] = True; r = vrun(); out = r.stdout + r.stderr; assert r.returncode == 1 and "no valid voice key" in out, out
    r = up(); out = r.stdout + r.stderr; assert r.returncode == 1 and "no valid voice key" in out and "waiting a minute" not in out, out
    srv.shutdown()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("ok: pregen and voicecheck refuse a dummy-name build; an empty cache (new repo) starts from the site: 0 new, no sweep")
