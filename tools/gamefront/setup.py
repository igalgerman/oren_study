#!/usr/bin/env python3
"""Puts the game on this server and opens it on a public https address. Runs as the ordinary user of the factory: no root, no sudo, no key, no Cloudflare token.

  python3 setup.py check      looks only: load, memory, disk, sandbox, the two services          (changes nothing)
  python3 setup.py install    copies the front and starts its service. Nothing is public; from now on the server holds a full copy of the save, renewed every six hours
  python3 setup.py login      only for a public address: downloads the tunnel program (fixed version and checksum), starts it, and prints the link the owner opens: first to sign the server in to his own free Tailscale account, then (run it again) to allow a public address
  python3 setup.py verify     compares page and save here with Cloudflare, line by line OK or STOP (changes nothing)
  python3 setup.py open       verify, then the public address; checks it from outside and prints it. Any STOP leaves the game on Cloudflare only
  python3 setup.py pair       only before the family devices switch is turned on: connects this server like a family device (asks for the family code, keeps only the connection it gets)
  python3 setup.py close      THE WAY BACK: closes the public address. What was saved here still goes up to Cloudflare; the old address never stopped working
  python3 setup.py remove     close, then removes both services and the programs; the folder with the copies of the saves stays

The front (front.js) and the tunnel each run in a sandbox (bubblewrap) that shows them the system's own programs and one folder of their own: not the home folder of this
user, not its keys, not its processes. Without a working sandbox nothing is installed. The saves stay in Cloudflare's database, with a full copy here (data/save).
Exit code 0 = fine, 1 = STOP (the last line says why), 3 = waits for the owner's link."""
import getpass, hashlib, json, os, re, shutil, subprocess, sys, tarfile, time, urllib.error, urllib.request
from pathlib import Path

VERSION, SHA = "1.106.6", "c5913f5e0ffe507759df6bdc318c6668b808dd798dd48ccdb085403c3b702eb7"
URL = f"https://pkgs.tailscale.com/stable/tailscale_{VERSION}_amd64.tgz"
E = os.environ
BASE = Path(E.get("GAME_BASE") or Path.home() / "oren-game")
UNITS = Path(E.get("GAME_UNITS") or Path.home() / ".config/systemd/user")
UPSTREAM = E.get("GAME_UPSTREAM", "https://oren-game.pages.dev")
PORT, NAME, FAM = int(E.get("GAME_PORT", "8790")), "oren-game", "a0" * 16
FRONT, NET = "oren-game.service", "oren-game-net.service"
SOCK = BASE / "ts" / "ts.sock"

class Stop(Exception): pass
def run(argv, timeout=60, check=True):
    try: p = subprocess.run([str(a) for a in argv], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); rc, out = p.returncode, p.stdout + p.stderr
    except FileNotFoundError: rc, out = 127, "not found: " + str(argv[0])
    except subprocess.TimeoutExpired as e: rc, out = 124, "".join(x.decode() if isinstance(x, bytes) else x or "" for x in (e.stdout, e.stderr))
    if check and rc: raise Stop(f"{Path(str(argv[0])).name} {' '.join(map(str, argv[1:4]))}: {out.strip()[-300:] or rc}")
    return rc, out
def ok(s): print("OK    " + s, flush=True)
def get(url, headers=None, timeout=20):
    r = urllib.request.Request(url, headers={"user-agent": "game-front-setup", **(headers or {})})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as f: return f.status, f.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
    except OSError as e: return 0, str(e).encode()

# ---------------------------------------------------------------- sandbox and services
def box(kind):
    """The full command line of one service. `kind`: front or net."""
    a = ["/usr/bin/bwrap", "--unshare-all", "--share-net", "--new-session", "--clearenv", "--cap-drop", "ALL", "--ro-bind", "/usr", "/usr",
         "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
         "--ro-bind-try", "/etc/resolv.conf", "/etc/resolv.conf", "--ro-bind-try", "/etc/hosts", "/etc/hosts", "--ro-bind-try", "/etc/nsswitch.conf", "/etc/nsswitch.conf",
         "--ro-bind-try", "/etc/ssl/certs", "/etc/ssl/certs", "--ro-bind", str(BASE / "app"), "/app", "--setenv", "HOME", "/tmp", "--setenv", "PATH", "/usr/bin"]
    if kind == "front":
        host = (BASE / "host").read_text().strip() if (BASE / "host").exists() else ""
        a += ["--bind", str(BASE / "data"), "/data", "--setenv", "DATA", "/data", "--setenv", "PORT", str(PORT), "--setenv", "UPSTREAM", UPSTREAM] + (["--setenv", "PUBLIC_HOST", host] if host else [])
        return a + ["--chdir", "/data", "/app/node", "/app/front.js"]
    # the socket keeps its real path, so the command below finds it at the same place
    return a + ["--bind", str(BASE / "ts"), str(BASE / "ts"), "/app/tailscaled", "--tun=userspace-networking", "--no-logs-no-support", "--port=0", f"--statedir={BASE / 'ts'}", f"--socket={SOCK}"]
def unit(kind):
    line = " ".join('"' + x.replace("%", "%%") + '"' if re.search(r"[^\w/.:=,@-]", x) else x for x in box(kind))
    mem, what = ("500M", "the game's page and saves on this server") if kind == "front" else ("300M", "the public address of the game")
    return (f"[Unit]\nDescription={what} (tools/gamefront/setup.py)\nStartLimitIntervalSec=0\n\n[Service]\nExecStart={line}\nRestart=always\nRestartSec=3\n"
            f"MemoryMax={mem}\nCPUQuota=70%\nCPUWeight=200\nTasksMax=80\nUMask=0077\n\n[Install]\nWantedBy=default.target\n")
def units(kinds):
    UNITS.mkdir(parents=True, exist_ok=True); changed = []
    for f, k in kinds:
        new = unit(k)
        if not (UNITS / f).exists() or (UNITS / f).read_text() != new: (UNITS / f).write_text(new); changed.append(f)
    ctl("daemon-reload"); names = [f for f, _ in kinds]; ctl("enable", *names)
    if changed: ctl("restart", *changed)
    ctl("start", *names); time.sleep(3)
    for f in names:
        up = ctl("is-active", f, check=False)[1].strip()
        if up != "active": raise Stop(f"{f} does not stay up ({up}): " + run(["journalctl", "--user", "-u", f, "-n", "5", "--no-pager", "-o", "cat"], check=False)[1].strip()[-400:])
def ctl(*a, check=True):
    E.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"); return run(["systemctl", "--user", *a], 90, check)
def ts(*a, timeout=30, check=True): return run([BASE / "app/tailscale", f"--socket={SOCK}", *a], timeout, check)
def ts_state():
    rc, out = ts("status", "--json", check=False)
    try: return json.loads(out[out.index("{"):])
    except ValueError: return {}

# ---------------------------------------------------------------- check
def check():
    if os.getuid() == 0: raise Stop("this runs as the factory's ordinary user, not as root")
    if os.uname().machine != "x86_64": raise Stop("only made for x86_64")
    node = shutil.which("node"); ver = run([node, "--version"])[1].strip() if node else ""
    if not ver or int(ver[1:].split(".")[0]) < 20: raise Stop(f"node 20 or newer is needed, found {ver or 'none'}")
    ok("node " + ver)
    mem = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) / 1e6; load = os.getloadavg()[2] / (os.cpu_count() or 1); disk = shutil.disk_usage(BASE if BASE.exists() else BASE.parent).free / 1e9
    print(f"      memory free {mem:.1f} GB, load of the last 15 minutes {load:.0%} of the processors, disk free {disk:.0f} GB")
    if mem < 1 or load > .85 or disk < 3: raise Stop("the server is too busy or too full for the game (needs 1 GB memory, load under 85%, 3 GB disk)")
    ok("room for the game (it may use at most 0.8 GB)")
    secret = str(Path.home())
    rc, out = run(["/usr/bin/bwrap", "--unshare-all", "--share-net", "--clearenv", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin", "--proc", "/proc", "--dev", "/dev",
                   "/bin/sh", "-c", 'ls "$1" >/dev/null 2>&1 && echo SEES-HOME; ls /proc | grep -c "^[0-9]"', "sh", secret], check=False)
    if rc or "SEES-HOME" in out or not out.strip().splitlines()[-1].isdigit() or int(out.strip().splitlines()[-1]) > 6:
        raise Stop("no working sandbox (bubblewrap), so the game could reach the factory's keys: " + out.strip()[-200:])
    ok("sandbox works: it sees neither this home folder nor other programs")
    ctl("list-units", "--no-pager", "-q"); ok("services of this user can run")
    if not Path(f"/var/lib/systemd/linger/{os.environ.get('USER') or run(['id', '-un'])[1].strip()}").exists(): raise Stop("services would stop when nobody is logged in (loginctl enable-linger is missing)")
    ok("they start again by themselves after a restart of the server")

# ---------------------------------------------------------------- install
def install():
    check()
    for d in ("", "app", "data", "ts"): (BASE / d).mkdir(parents=True, exist_ok=True); (BASE / d).chmod(0o700)
    app = BASE / "app"; put(Path(shutil.which("node")).resolve().read_bytes(), app / "node", 0o500); put((Path(__file__).resolve().parent / "front.js").read_bytes(), app / "front.js", 0o400)
    ok("the front is in place"); units([(FRONT, "front")])
    ok("its service runs; nothing is public"); h = health(); print("      page here: %s, save here: %s, Cloudflare answers: %s" % tuple("yes" if h.get(k) else "not yet" for k in ("page", "save", "up")))
def tunnel():
    app = BASE / "app"
    if not (app / "front.js").exists(): raise Stop("install first")
    if not (app / "tailscaled").exists() or VERSION not in run([app / "tailscaled", "--version"], check=False)[1]:
        s, b = get(E.get("GAME_TS_URL", URL), timeout=180)
        if s != 200 or hashlib.sha256(b).hexdigest() != E.get("GAME_TS_SHA", SHA): raise Stop(f"the tunnel program did not arrive as expected (answer {s}, {len(b)} bytes): nothing of it was used")
        t = BASE / "ts.tgz"; t.write_bytes(b)
        with tarfile.open(t) as z:
            for m in z.getmembers():
                if m.isfile() and Path(m.name).name in ("tailscale", "tailscaled"): put(z.extractfile(m).read(), app / Path(m.name).name, 0o500)
        t.unlink()
    units([(NET, "net")])
def put(b, f, mode):
    if f.exists() and f.read_bytes() == b: return
    t = f.with_suffix(".new"); t.unlink(missing_ok=True); t.write_bytes(b); t.chmod(mode); t.replace(f)
    for u in (FRONT, NET):      # a changed program: that service starts again
        if (UNITS / u).exists() and (f.name in ("node", "front.js")) == (u == FRONT): ctl("try-restart", u, check=False)
def health():
    s, b = get(f"http://localhost:{PORT}/healthz", timeout=5)
    try: return json.loads(b)
    except ValueError: return {}

# ---------------------------------------------------------------- the owner's one sign-in
def login():
    tunnel(); st = ts_state()
    if st.get("BackendState") == "Running": return allowed(st)
    if not st: raise Stop("the tunnel does not answer (install first)")
    ts("up", f"--hostname={NAME}", "--accept-dns=false", "--accept-routes=false", "--timeout=15s", timeout=30, check=False)
    st = ts_state()
    if st.get("BackendState") == "Running": return allowed(st)
    if not st.get("AuthURL", "").startswith("https://login.tailscale.com/"): raise Stop(f"no sign-in link came (state {st.get('BackendState')})")
    print("OWNER " + st["AuthURL"]); raise SystemExit(3)

def funnel():
    """Opens the public address; a link instead = the owner has not allowed public addresses in his account yet."""
    rc, out = ts("funnel", "--bg", "--yes", str(PORT), timeout=25, check=False)
    if is_open(): return
    link = re.search(r"https://login\.tailscale\.com/\S+", out)
    if link: print("OWNER " + link[0]); raise SystemExit(3)
    raise Stop("the public address did not open: " + (out.strip()[-300:] or str(rc)))
def is_open():
    try: return any(json.loads(ts("funnel", "status", "--json", check=False)[1]).get("AllowFunnel", {}).values())
    except (ValueError, AttributeError): raise Stop("cannot tell whether the public address is open")
def allowed(st):
    ok("signed in as " + st["Self"]["DNSName"].rstrip("."))
    if not is_open(): funnel(); ts("funnel", "reset"); ok("public addresses are allowed in the account (closed again until: open)")

# ---------------------------------------------------------------- connect this server as a family device (#6257)
def pair():
    if not health(): raise Stop("the game does not answer on this server (install first)")
    code = getpass.getpass("Family code: ") if sys.stdin.isatty() else sys.stdin.readline()
    here = f"http://localhost:{PORT}"
    r = urllib.request.Request(here + "/api/pair", data=json.dumps({"code": code.strip(), "label": "server"}).encode(), headers={"content-type": "application/json", "origin": here, "user-agent": "game-front-setup"}, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=30) as f: s = f.status
    except urllib.error.HTTPError as e: s = e.code
    except OSError: s = 0
    if s != 200: raise Stop({403: "the family code is wrong", 429: "too many wrong codes: try again in an hour"}.get(s, f"not connected (answer {s}): Cloudflare does not answer now, or connecting is not set up yet"))
    ok("this server is connected; it copies the save with its connection within two minutes")

# ---------------------------------------------------------------- verify, open, close
def verify():
    h = health()
    if not h: raise Stop("the game does not answer on this server")
    if not h["up"]: raise Stop("Cloudflare does not answer now, so there is nothing to compare with: " + h["why"])
    if h["wait"] or h["log"]: raise Stop("something saved here has not gone up yet; try again in two minutes")
    here = f"http://localhost:{PORT}"; page = [get(x + "/")[1] for x in (UPSTREAM, here)]
    if page[0] != page[1]: time.sleep(1); page[1] = get(here + "/")[1]
    if len(page[1]) < 200000 or page[0] != page[1]: raise Stop(f"the page here ({len(page[1])} bytes) is not the page of Cloudflare ({len(page[0])} bytes); right after a game update try again in five minutes")
    ok(f"the page is the same, {len(page[1])} bytes")
    n = len(list((BASE / "data/site").glob("sfx_*")))
    if n < 16: raise Stop(f"only {n} sounds are here")
    ok(f"{n} sounds are here")
    def save(x):
        s, b = get(f"{x}/api/save/{FAM}")
        try: o = json.loads(b)
        except ValueError: o = {}
        if s != 200 or o.get("v") != 4: raise Stop(f"no save from {'Cloudflare' if x == UPSTREAM else 'this server'} (answer {s})")
        return o
    for i in range(3):      # someone may be playing right now: up to three tries
        a, b = save(UPSTREAM), save(here); c = json.loads((BASE / "data/save/now.json").read_text())
        if a == b == c: break
        time.sleep(3)
    else: raise Stop("the save here is not the save of Cloudflare: " + ", ".join(sorted(k for k in {*a, *b, *c} if not a.get(k) == b.get(k) == c.get(k))[:8]))
    ok(f"the save is the same in all three places, {len(a)} parts, {len(json.dumps(a))} characters")
    print("PLAY  last upload from a device: " + time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(float(a.get("upT") or 0) / 1000)) + ". Give the family the new address only when this is later than the last play on the old one")
def open_():
    login(); verify(); host = ts_state()["Self"]["DNSName"].rstrip(".").lower()
    if not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net", host): raise Stop("unexpected address: " + host)
    (BASE / "host").write_text(host); units([(FRONT, "front")])
    for _ in range(40):
        if health(): break
        time.sleep(.5)
    funnel()
    end = time.time() + int(E.get("GAME_OUT_S", "600"))      # a new address can take some minutes to be known
    while True:
        s, b = get(f"https://{host}/", timeout=20)
        if s == 200 and b == get(f"http://localhost:{PORT}/")[1]: break
        if time.time() > end: ts("funnel", "reset", check=False); raise Stop(f"the public address does not answer from outside ({s}); it is closed again, the game stays on Cloudflare")
        time.sleep(15)
    if get(f"https://{host}/healthz")[0] != 404 or get(f"https://{host}/api/log/raw")[0] != 404: ts("funnel", "reset", check=False); raise Stop("a closed door is open from outside; the address is closed again")
    ok("the public address shows the same page"); exp = ts_state().get("Self", {}).get("KeyExpiry", "")
    if exp: print(f"NOTE  the sign-in of this server ends on {exp[:10]}, unless the owner switches off key expiry for it")
    print("OPEN  https://" + host + "/")
def close():
    if not (UNITS / NET).exists(): return ok("there is no public address; the game is at " + UPSTREAM)
    if not ts_state(): raise Stop("the tunnel program does not answer: `systemctl --user stop oren-game-net` closes the address for sure")
    ts("funnel", "reset", check=False)
    if is_open(): raise Stop("the public address is still open")
    h = health(); ok("the public address is closed; the game is at " + UPSTREAM)
    if h.get("wait") or h.get("log"): print("      something saved here still goes up to Cloudflare by itself: leave the services running (status in: verify)")
def remove():
    close(); h = health()
    if h.get("wait") or h.get("log"): raise Stop("not removed: something saved here has not gone up yet")
    ctl("disable", "--now", *[f for f in (FRONT, NET) if (UNITS / f).exists()], check=False)
    for f in (FRONT, NET): (UNITS / f).unlink(missing_ok=True)
    ctl("daemon-reload", check=False); shutil.rmtree(BASE / "app", ignore_errors=True); ok(f"removed; the copies of the saves stay in {BASE / 'data/save'}")

if __name__ == "__main__":
    todo = {"check": check, "install": install, "login": login, "verify": verify, "pair": pair, "open": open_, "close": close, "remove": remove}
    if len(sys.argv) != 2 or sys.argv[1] not in todo: sys.exit(__doc__)
    try: todo[sys.argv[1]]()
    except Stop as e: print("STOP  " + str(e)); sys.exit(1)
