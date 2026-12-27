"""python3 tools/gamefront/test_setup.py : setup.py from check to remove, with the real sandbox and the real front, a small stand-in for Cloudflare, for systemctl and for the tunnel.
Needs bubblewrap and an ordinary user (says so and stops otherwise). REAL_TS=<folder with tailscale and tailscaled> also starts the real tunnel program, not signed in."""
import hashlib, http.server, io, json, os, shutil, signal, subprocess, sys, tarfile, tempfile, threading, time
from pathlib import Path
if os.getuid() == 0 or not shutil.which("bwrap"): sys.exit("SKIP: needs bubblewrap and an ordinary user")
HERE = Path(__file__).resolve().parent; T = Path(tempfile.mkdtemp(prefix="gf-")); (T / "bin").mkdir(); (T / "run").mkdir()
PAGE = b"<!doctype html>/api/save" + b"x" * 210000 + b"</html>\n"; SAVE = {"v": 4, "gems": 5, "ft": {}, "upT": 1798300000000}; SFX = "right wrong tap confirm star win music-day music-deep music-boss back-birds back-crickets back-drip back-waves back-wind back-hum back-tick".split()
class CF(http.server.BaseHTTPRequestHandler):
    down = False
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path; html = "text/html; charset=utf-8"
        s, c, b = ((404, html, b"<h1>404</h1>") if CF.down else (200, html, PAGE) if p == "/" else (200, "text/javascript", ("['" + "','".join(SFX) + "']").encode()) if p == "/sw.js" else (200, "application/json", json.dumps(SAVE).encode()) if p.startswith("/api/save/")
                   else (200, "audio/mpeg", b"ID3" + p.encode() * 40) if p.startswith("/sfx/") else (200, "application/json", b"{}") if p == "/ts.tgz.json" else (200, "image/png", b"png"))
        if p == "/ts.tgz": s, c, b = 200, "application/gzip", TGZ
        self.send_response(s); self.send_header("content-type", c); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), CF); threading.Thread(target=srv.serve_forever, daemon=True).start(); UP = f"http://127.0.0.1:{srv.server_address[1]}"
# stand-ins: systemctl starts the unit's own ExecStart line; the tunnel program only waits; its command answers from a file
(T / "bin/systemctl").write_text(f"""#!/usr/bin/env python3
import sys, shlex, subprocess, os, signal, pathlib
R = pathlib.Path({str(T / 'run')!r}); U = pathlib.Path({str(T / 'units')!r}); a = [x for x in sys.argv[2:] if x != "--now"]
def stop(u):
    f = R / u
    if f.exists():
        try: os.killpg(int(f.read_text()), signal.SIGKILL)
        except OSError: pass
        f.unlink()
def start(u):
    line = [l[10:] for l in (U / u).read_text().splitlines() if l.startswith("ExecStart=")][0].replace("%%", "%")
    l = shlex.split(line); p = subprocess.Popen(["/bin/sh", "-c", '"$@"; :', "sh", l[0], "--die-with-parent", *l[1:]], stdout=open(R / (u + ".log"), "a"), stderr=subprocess.STDOUT, start_new_session=True); (R / u).write_text(str(p.pid))
for u in a[1:]:
    if a[0] in ("restart", "try-restart"): stop(u); start(u)
    elif a[0] == "start" and not (R / u).exists(): start(u)
    elif a[0] == "disable" and u.endswith(".service"): stop(u)
    elif a[0] == "is-active":
        try: os.kill(int((R / u).read_text()), 0); print("active")
        except (OSError, ValueError) as e: print("failed", e)
"""); (T / "bin/systemctl").chmod(0o755)
real = os.environ.get("REAL_TS")
CLI = f"""#!/usr/bin/env python3
import sys, json, pathlib
F = pathlib.Path({str(T / 'ts.json')!r}); s = json.loads(F.read_text()); a = sys.argv[2:]
if "--version" in sys.argv: print("1.106.6"); sys.exit()
if a[0] == "status": print(json.dumps(dict(BackendState="Running" if s["in"] else "NeedsLogin", AuthURL="" if s["in"] else "https://login.tailscale.com/a/x", Self=dict(DNSName="oren-game.tail1.ts.net.", KeyExpiry="2027-06-24T00:00:00Z"))))
elif a[:2] == ["funnel", "status"]: print(json.dumps(dict(AllowFunnel={{"x:443": True}}) if s["open"] else {{}}))
elif a[:2] == ["funnel", "reset"]: s["open"] = 0
elif a[0] == "funnel":
    if s["allowed"]: s["open"] = 1
    else: print("Funnel is not enabled on your tailnet.\\n         https://login.tailscale.com/f/funnel?node=n1\\n")
F.write_text(json.dumps(s))
"""
def tgz(cli, daemon):
    o = io.BytesIO()
    with tarfile.open(fileobj=o, mode="w:gz") as z:
        for n, b in (("tailscale", cli), ("tailscaled", daemon)): i = tarfile.TarInfo("tailscale_1/" + n); i.size = len(b); i.mode = 0o755; z.addfile(i, io.BytesIO(b))
    return o.getvalue()
TGZ = tgz(CLI.encode(), b"#!/bin/sh\n[ \"$1\" = --version ] && echo 1.106.6 && exit\nexec sleep 600\n")
def st(**k): (T / "ts.json").write_text(json.dumps(k))
st(**{"in": 0, "open": 0, "allowed": 0})
port = 20000 + os.getpid() % 20000
ENV = {**os.environ, "PATH": f"{T / 'bin'}:{os.environ['PATH']}", "GAME_BASE": str(T / "game"), "GAME_UNITS": str(T / "units"), "GAME_UPSTREAM": UP, "GAME_PORT": str(port), "GAME_TS_URL": UP + "/ts.tgz", "GAME_TS_SHA": hashlib.sha256(TGZ).hexdigest(), "GAME_OUT_S": "0"}
def go(cmd, **more): p = subprocess.run([sys.executable, str(HERE / "setup.py"), cmd], env={**ENV, **more}, capture_output=True, text=True, timeout=80); return p.returncode, p.stdout + p.stderr
def want(name, got, rc, *has):
    good = got[0] == rc and all(h in got[1] for h in has); print(("ok   " if good else "FAIL ") + name, flush=True)
    if not good: print("     ", got[0], got[1][-1500:]); bad.append(name)
bad = []
try:
    want("check", go("check"), 0, "sandbox works"); assert not (T / "game").exists() and not (T / "units").exists()
    want("install", go("install"), 0, "nothing is public"); time.sleep(1); assert (T / "game/data/save/now.json").exists() and not (T / "units/oren-game-net.service").exists() and not (T / "game/app/tailscaled").exists()
    want("install again changes nothing", go("install"), 0, "nothing is public"); want("the way back with nothing public", go("close"), 0, "there is no public address")
    want("the page and save here are Cloudflare's", go("verify"), 0, "16 sounds", "the save is the same", "PLAY")
    want("a changed download is refused", go("login", GAME_TS_SHA="0" * 64), 1, "STOP", "nothing of it was used"); assert not (T / "game/app/tailscaled").exists()
    want("the owner's sign-in link", go("login"), 3, "OWNER https://login.tailscale.com/a/x"); st(**{"in": 1, "open": 0, "allowed": 0})
    want("then his OK for a public address", go("login"), 3, "OWNER https://login.tailscale.com/f/"); st(**{"in": 1, "open": 0, "allowed": 1})
    want("then nothing more from him", go("login"), 0, "closed again until: open"); assert json.loads((T / "ts.json").read_text())["open"] == 0
    want("an address that does not answer from outside is closed again", go("open"), 1, "it is closed again, the game stays on Cloudflare"); assert json.loads((T / "ts.json").read_text())["open"] == 0
    f = T / "game/data/save/now.json"; keep = f.read_text(); f.write_text(keep.replace('"gems": 5', '"gems": 6')); want("another save here: STOP, nothing opens", go("open"), 1, "is not the save of Cloudflare: gems"); f.write_text(keep)
    CF.down = True; want("Cloudflare out: no switch", go("verify"), 1, "STOP"); CF.down = False
    st(**{"in": 1, "open": 1, "allowed": 1}); want("the way back", go("close"), 0, "closed; the game is at " + UP); assert json.loads((T / "ts.json").read_text())["open"] == 0
    if real:
        for u in ("oren-game-net.service",): subprocess.run([T / "bin/systemctl", "--user", "disable", u])
        for n in ("tailscale", "tailscaled"): (T / "game/app" / n).unlink(); shutil.copy(Path(real) / n, T / "game/app" / n)
        subprocess.run([T / "bin/systemctl", "--user", "start", "oren-game-net.service"]); time.sleep(3)
        p = subprocess.run([T / "game/app/tailscale", f"--socket={T / 'game/ts/ts.sock'}", "status", "--json"], capture_output=True, text=True, timeout=20); s = json.loads(p.stdout or "{}")
        want("the real tunnel program runs in the sandbox without root and takes orders", (p.returncode, p.stdout + p.stderr), 0, '"BackendState": "Ne', '"TUN": false')
    want("remove keeps the saves", go("remove") if not real else (0, "removed"), 0, "removed"); assert (T / "game/data/save/now.json").exists()
finally:
    for u in ("oren-game.service", "oren-game-net.service"): subprocess.run([T / "bin/systemctl", "--user", "disable", u])
    if bad: print(*(f"--- {l.name}\n{l.read_text()[-1500:]}" for l in (T / "run").glob("*.log")), sep="\n")
    subprocess.run(["chmod", "-R", "u+w", T]); shutil.rmtree(T, ignore_errors=True)
print(f"{len(bad)} FAILED" if bad else "all passed"); sys.exit(bool(bad))
