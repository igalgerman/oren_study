# #5770 the voice tools' CI output (log, job summary, step output -> commit status) holds counts and short ids only.
# Each tool runs on a sample with a fake site that echoes sentence text in every answer; any sentence or word in the output fails.
# Needs node; skipped without. Run: python3 oren2/ci/test_voice_compact.py
import hashlib, http.server, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time
G = pathlib.Path(__file__).resolve().parents[1]
if not shutil.which("node"):
    print("skip: no node"); sys.exit(0)
tmp = pathlib.Path(tempfile.mkdtemp(prefix="voice-compact-"))
S = ["רבע עוגה לדני", "חלק שוה בשווה", "יש 5 גלידות על הכסא", "שלום Zebra", "כלב גדול"]
L = S + [{"t": "Purple elephant", "v": "en-US-Chirp3-HD-Despina", "r": 0.85}]
ECHO = "שגיאה Zebra elephant " + S[0]
sid = lambda t: hashlib.sha1(t.encode()).hexdigest()[:8]
MODE = {"pregen": "hit"}

vowel = lambda t, v: re.sub("([\u05d0-\u05ea])", lambda m: m.group(1) + v, t)

class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, out, status=200, ctype="application/json"):
        b = (out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)).encode(); self.send_response(status); self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_HEAD(self): self.send("", 404 if self.path.startswith("/api/tts/candidate") else 200)
    def do_GET(self):
        if self.path.startswith("/api/tts/candidate"): return self.send({}, 404)      # no recording waits for review
        if self.path.startswith("/api/tts/listen/data"):
            return self.send({"choose": [{"id": "רבע", "w": "רבע", "s": S[0], "want": "רֶבַע", "vars": ["רעבע"]}, {"id": "כלב", "w": "כלב", "s": S[4], "want": "כֶּלֶב", "vars": []}],
                              "votes": {"רבע": {"v": "רעבע", "at": 7}, "כלב": {"v": "", "half": ["קלב"], "note": ECHO, "at": 8}, "עוגה": {"v": "עוגה", "at": 9}, "דני": {"v": "", "at": 9}},
                              "marks": [{"t": S[4], "w": ["גדול"], "ok": False, "note": ECHO}]})
        self.send({"גדול": "גאדול"} if self.path == "/api/tts/fix" else {"ver": 3})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"null"); p = self.path
        if p == "/api/tts/pregen":
            n = len(body["texts"]); m = MODE["pregen"]
            return self.send({"ok": True, "res": ([ECHO] if m == "odd" else ["hit"]) + ["hit"] * (n - 1), "used": 2, "cap": 9})
        if p in ("/api/tts/list", "/api/tts/queue"): return self.send({"ok": True, "n": 6, "echo": ECHO})
        if p == "/api/tts/fix": return self.send({"ok": True, "changed": 1, "sent": ECHO}) if "רבע" in body["t"] else self.send({"ok": False, "why": ECHO}, 400)
        if p == "/api/tts/respell": return self.send({"res": ["קאלב"]})
        if p == "/api/tts/nikud": return self.send({"res": [vowel(t, "\u05b7") for t in body["texts"]]})
        if p == "/api/tts/verify":
            if "Zebra" in body["t"]: return self.send({"err": ECHO}, 400)
            return self.send({"res": {"heard": vowel(body["t"], "\u05b4")}})       # the same words, another sound
        if p == "/api/tts/review": posted.append(body)
        self.send({"ok": True})

posted = []
def check(name, out):
    bad = [l for l in out.splitlines() if re.search("[\u05d0-\u05ea]", l) or re.search("Zebra|elephant|Purple", l, re.I)]
    assert not bad, (name, "sentence text in the output", bad[:8])

try:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site); threading.Thread(target=srv.serve_forever, daemon=True).start()
    pre = tmp / ".cache" / "oren-pregen"; pre.mkdir(parents=True); vcd = tmp / ".cache" / "oren-voicecheck"; vcd.mkdir()
    (pre / "said.json").write_text(json.dumps(L, ensure_ascii=False), encoding="utf-8"); (pre / "said.kind").write_text("real")
    old = {"t": S[1], "v": "he-IL-Chirp3-HD-Kore", "r": 0.9, "st": "ok", "n": S[1], "note": "", "at": 1}   # checked before the pause (#6806: nothing is heard now)
    (vcd / "state.json").write_text(json.dumps({"items": {"he-IL-Chirp3-HD-Kore|0.90|" + S[1]: old}}))       # not the first run
    summary, output = tmp / "summary.md", tmp / "output.txt"
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp), "USERPROFILE": str(tmp), "SITE": "http://127.0.0.1:%d" % srv.server_address[1],
           "NO_PROXY": "127.0.0.1,localhost", "PER_MIN": "100000", "DAILY": "1000", "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_OUTPUT": str(output)}
    def run(name, *cmd):
        summary.write_text(""); output.write_text("")
        r = subprocess.run(["node", *cmd], env=env, capture_output=True, text=True, encoding="utf-8", timeout=150)
        out = "\n".join([r.stdout, r.stderr, summary.read_text(encoding="utf-8"), output.read_text(encoding="utf-8")])
        assert r.returncode == 0, (name, r.returncode, out[-2000:]); check(name, out); return out

    out = run("voicemissing", str(G / "cf" / "tools" / "voicemissing.js"))
    assert "6 of 6 " in out and sid(S[0]) in out and sid("Purple elephant") in out, out

    pg = str(G / "cf" / "tools" / "pregen.js")
    up = "const p=require(process.argv[1]);p.upload(JSON.parse(process.argv[2])).catch(e=>{console.log(e.message);process.exit(1);})"
    for mode in ("odd", "hit"):
        (pre / "state.json").write_text("{}"); MODE["pregen"] = mode
        out = run("pregen " + mode, "-e", up, pg, json.dumps(L, ensure_ascii=False)); assert "6/6 checked" in out, out
        if mode == "odd":
            assert f"problems 1: {sid(S[0])} other" in out, out
    (pre / "state.json").write_text(json.dumps({"day": time.strftime("%Y-%m-%d", time.gmtime()), "newToday": 400}))
    out = run("pregen daily limit", "-e", up, pg, json.dumps(L, ensure_ascii=False)); assert "daily limit reached" in out, out

    vc = str(G / "cf" / "tools" / "voicecheck.js")
    out = run("voicecheck --report", vc, "--report")
    assert "6 sentences" in out and sid(S[2]) in out, out
    out = run("voicecheck", vc)
    assert "Gemini check is paused" in out and sid(S[4]) in out and "heard wrong" in out, out   # #6806 no sweep
    text = json.dumps(posted, ensure_ascii=False)
    assert S[1] in text and "שוה → שווה" in text, ("the full findings are on the parent review page", text[:600])
    check("voicecheck log file", (vcd / "log.txt").read_text(encoding="utf-8"))
    srv.shutdown()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("ok: voicemissing, pregen and voicecheck print counts and short ids only")
