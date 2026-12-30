#!/usr/bin/env python3
"""#6183 the Antigravity CLI (`agy`) on the server runs as its own Linux user: the launcher (docs/agents/antigravity.md). Every start of agy goes
through run(): `sudo -n -u <user>` with a fixed, empty environment (codex_launch.LinuxSystem) and one run at a time, because two token refreshes
at once can break the login. Off (nothing looks at it) until the owner script 6183_agy_server.py wrote the settings file.
Usage: python3 tools/runner/agy_launch.py check | status | login | logout | credits-off | usage | models | readiness
  check        one line, PASS or FAIL + why: the version, `agy login --status`, the login is on disk and (after a restart) still good, its own user in
               no admin group, the program closed to that user (so it cannot update itself), AI credit overages off. No model call.
  status       `agy login --status` says yes and the login is on disk (exit 0 = both)
  login        shows the address, reads the code (the owner, in a terminal);   logout  removes that login
  credits-off  sets the two AI credit settings of the agy user to false
  models       compare the CLI listing with the configured model IDs and efforts
  readiness    report each enablement prerequisite, without repairs or a model call
  usage        #6186 `agy usage --help` and `--json`: the output is kept in the private home (agy_usage_help.txt, agy_usage.json); only key paths and value types are printed
Exit: 0 good, 1 not good, 3 another agy run is going. No account name and no token is ever printed.
Settings: <private home>/agy.json {user, agy (full path of the program: <root>/<version>/agy), work (#6185: the folder of its runs, outside its home)}. Test: test_agy_launch.py"""
import argparse, contextlib, datetime, hashlib, io, json, os, re, subprocess, sys, tarfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import localcfg, safety_box, scrub
import codex_launch as L

SETTINGS, LOCK, LOGIN = "agy.json", "agy.lock", "agy_login.json"
VER = re.compile(r"\d+\.\d+\.\d+")
# only the exact word `true` counts. The second one keeps the login in a file: a keyring needs a desktop session, so it is gone after a restart
ENV = ["AGY_CLI_DISABLE_AUTO_UPDATE=true", "AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true"]
MANIFEST = "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/linux_{arch}.json"      # what the maker's installer reads
FILES = "https://storage.googleapis.com/"
ARCH = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}
CHECK_S, LOGIN_S = 120, 900
LOGIN_CALLS = (["login", "--status"], ["logout"])
USAGE_CALLS = (["usage", "--help"], ["usage", "--json"])      # #6186 they read the plan's limits: no model runs
MODELS_CALL = ["models"]
USAGE_FILES = ("agy_usage_help.txt", "agy_usage.json")        # in the private home, one per call
KERNEL = ("kernel/apparmor_restrict_unprivileged_userns", "kernel/unprivileged_userns_clone", "user/max_user_namespaces")      # these switch agy's sandbox off, silently

OWNER = "run the owner script tools/owner_scripts/6183_agy_server.py"

Refused = L.Refused
class ModelRefused(Refused): pass
class Busy(safety_box.Busy): pass      # so harness.unsafe() sees a busy check as busy, not as unsafe

# run as the agy user: what the factory's user cannot read itself. Prints no token and no account name.
PROBE = r'''import glob, grp, json, os, sys
base = os.environ["HOME"] + "/.gemini/"
def read(p):
    try: d = json.load(open(base + p, encoding="utf-8"))
    except FileNotFoundError: return {}
    except (OSError, ValueError): return None
    return d if isinstance(d, dict) else None
cli, app = read("antigravity-cli/settings.json"), read("config/config.json")
user = (app or {}).get("userSettings", {})
bad = cli is None or app is None or not isinstance(user, dict)
found = [] if bad else [d[k] for d in (cli, app, user) for k in ("useG1Credits", "useAiCredits") if k in d]
off = not bad and cli.get("useG1Credits") is False and ("useAiCredits" in app or "useAiCredits" in user) and all(v is False for v in found)
def full(p):
    try: return any(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(p) for f in fs) if os.path.isdir(p) else os.path.getsize(p) > 0
    except OSError: return False
kept = any(full(p) for n in ("antigravity-cli/antigravity-oauth-token*", "antigravity-unified-session*") for p in glob.glob(base + n))
def name(g):
    try: return grp.getgrgid(g).gr_name
    except KeyError: return str(g)
exe = sys.argv[1]
print(json.dumps({"off": off, "kept": kept, "groups": [name(g) for g in {os.getgid(), *os.getgroups()}],
                  "open": any(os.access(p, os.W_OK) for p in (exe, os.path.dirname(exe), os.path.dirname(os.path.dirname(exe))))}))'''
CREDITS_OFF = r'''import json, os, sys
base = os.environ["HOME"] + "/.gemini/"
out = []
for p in ("antigravity-cli/settings.json", "config/config.json"):
    try: d = json.load(open(base + p, encoding="utf-8"))
    except FileNotFoundError: d = {}
    except (OSError, ValueError): sys.exit(1)
    if not isinstance(d, dict) or not isinstance(d.get("userSettings", {}), dict): sys.exit(1)
    out.append((base + p, d))
out[0][1]["useG1Credits"] = False
out[1][1].setdefault("userSettings", {})["useAiCredits"] = False
if "useAiCredits" in out[1][1]: out[1][1]["useAiCredits"] = False
for p, d in out:
    try: same = json.load(open(p, encoding="utf-8")) == d      # #6184 locked and already off: nothing to write
    except (OSError, ValueError): same = False
    if same: continue
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".part", "w", encoding="utf-8") as f: json.dump(d, f, indent=1)
    os.replace(p + ".part", p)'''

class System(L.LinuxSystem):
    """Everything that touches the machine; the tests replace account(), run_as(), terminal() and boot()."""
    harness = "agy"
    def boot(self):
        """A number that changes with every restart of the machine."""
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
    def kernel(self):
        def read(p):
            try: return p.read_text(encoding="utf-8").strip()
            except OSError: return ""
        return [read(Path("/proc/sys") / k) for k in KERNEL]
    def terminal(self, argv, cwd):
        """The login talks to the owner's terminal itself."""
        try: return subprocess.run(argv, cwd=cwd, timeout=LOGIN_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
        except subprocess.TimeoutExpired: return 1

def settings_path(): return Path(os.environ.get("AGY_SETTINGS") or scrub.HOME / SETTINGS)

def set_up(): return os.name != "nt" and settings_path().is_file()

def load_settings():
    try: d = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError): d = None
    if not isinstance(d, dict): raise Refused("the agy settings file is missing or unreadable (run the owner setup first)")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", str(d.get("user") or "")) or not os.path.isabs(str(d.get("agy") or "")): raise Refused("the agy settings are incomplete: user, agy")
    return d

def work_folder(cfg, system):
    """#6185 the folder agy's runs lie in, links followed. Never in the agy user's home (its login and rules lie there) and never around it."""
    w = cfg.get("work")
    if not isinstance(w, str) or not os.path.isabs(w): raise Refused(f"the agy settings file names no folder for its runs. To repair: {OWNER}")
    real, home = os.path.realpath(w), os.path.realpath(system.home(cfg["user"]))
    if L.inside(real, home) or L.inside(home, real): raise Refused(f"the folder for agy's runs is inside its user's home, or around it. To repair: {OWNER}")
    if not os.path.isdir(real): raise Refused(f"the folder for agy's runs is not there. To repair: {OWNER}")
    return real

_held = 0
@contextlib.contextmanager
def one_at_a_time(system, *, read_only=False):
    """The one lock of every agy start. A start inside a turn this process already holds goes on (the update checks between its steps)."""
    global _held
    h = None
    if not _held:
        path = scrub.HOME / LOCK
        if read_only:
            import fcntl
            try:
                h = path.open("rb")
            except FileNotFoundError:
                raise Refused("the agy lock is missing (run the owner setup first)") from None
            try:
                fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                h.close()
                h = None
            except OSError:
                h.close()
                raise
        else:
            h = system.lock(path)
    if not _held and h is None: raise Busy("another agy run is going: one at a time")
    _held += 1
    try: yield
    finally:
        _held -= 1
        if h is not None: system.unlock(h)

def _start(cfg, system, line, stdin="", timeout=CHECK_S, cwd="/", echo=None, folder=None):
    """folder = where the program starts, a folder of the agy user (the factory's user cannot enter it, so cwd stays)."""
    line = ["/usr/bin/env", *(["-C", folder] if folder else []), *ENV, *line]
    rc, out, err, late = system.run_as(cfg["user"], None, line, line[0], cwd, stdin.encode("utf-8"), timeout, echo)
    return rc, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), late

def run(cfg, system, args, proving=False, *, row=None, **how):
    """THE way to start agy: as its own user, one at a time -> (rc, out, err, timed_out). Refused (Busy) while another one runs. #6184: anything but the login
    and the usage and model listings is a model start, and that is refused unless its hard stops and its sandbox are proven (agy_safety.gate)."""
    with one_at_a_time(system):
        if list(args) not in (*LOGIN_CALLS, *USAGE_CALLS, MODELS_CALL):
            import agy_safety
            agy_safety.gate(cfg, system, args, proving)
            if not proving:
                flags = dict(zip(args[1::2], args[2::2]))
                check_model(cfg, system, row if row is not None else localcfg.load()["providers"]["agy"], flags.get("--model"))
        return _start(cfg, system, [cfg["agy"], *args], **how)

def version(cfg, system, exe=None):
    """What the program answers to --version, None = no answer. It does not touch the login, so it needs no turn."""
    rc, out, _, late = _start(cfg, system, [exe or cfg["agy"], "--version"]); m = VER.search(out)
    return m.group() if rc == 0 and not late and m else None

def signed_in(cfg, system):
    rc, _, _, late = run(cfg, system, ["login", "--status"]); return rc == 0 and not late

def probe(cfg, system):
    rc, out, _, _ = _start(cfg, system, ["/usr/bin/python3", "-I", "-c", PROBE, cfg["agy"]])
    try: data = json.loads(out) if rc == 0 else {}
    except ValueError: return {}
    return data if isinstance(data, dict) else {}

def checks(cfg, system):
    """-> (version, [(check, ok, why not)])."""
    with one_at_a_time(system):
        v, login, p = version(cfg, system), signed_in(cfg, system), probe(cfg, system)
    admin = sorted(set(p.get("groups", [])) & L.ADMIN_GROUPS)
    return v, [("version", v is not None, "no answer to --version"),
               ("login", login, "agy login --status says signed out"),
               ("login kept", p.get("kept") is True, "the login is not on disk, so a restart would lose it"),
               ("own user", "groups" in p and not admin, f"the agy user is in an admin group ({', '.join(admin) or 'cannot tell'})"),
               ("auto-update off", p.get("open") is False, "the agy user can change its own program"),
               ("AI credits", p.get("off") is True, "AI credit overages are not proven off")]

def failing(cfg, system):
    """The failing checks in one line, "" = all good."""
    return "; ".join(f"{n}: {why}" for n, ok, why in checks(cfg, system)[1] if not ok)

def restart_said(system):
    try: at = json.loads((scrub.HOME / LOGIN).read_text(encoding="utf-8"))["boot"]
    except (OSError, ValueError, KeyError, TypeError): return "restart since the login: unknown"
    return "kept over a restart" if at != system.boot() else "no restart since the login yet"

def model_names(row):
    """The CLI IDs for every configured model and effort."""
    ids, models = row.get("ids"), row.get("models")
    if not isinstance(ids, dict) or not isinstance(models, dict) or not models:
        raise Refused("no model IDs and efforts configured in [providers.agy]")
    names = set()
    for model, efforts in models.items():
        ident = ids.get(model)
        if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", ident) or not isinstance(efforts, list) or not efforts:
            raise Refused("invalid model IDs or efforts in [providers.agy]")
        for effort in efforts:
            if not isinstance(effort, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", effort):
                raise Refused("invalid model effort in [providers.agy]")
            names.add(f"{ident}-{effort}")
    return names

def check_models(cfg, system, row):
    expected = model_names(row)
    rc, out, _, late = run(cfg, system, MODELS_CALL)
    if rc or late:
        raise Refused("agy models did not return a listing")
    # Match complete identifiers in the CLI listing, never print its raw output.
    plain = re.sub(r"\x1b\[[0-9;]*m", "", out)
    missing = expected - set(re.findall(r"[A-Za-z0-9._-]+", plain))
    if missing:
        raise Refused("agy models did not list " + ", ".join(sorted(missing)))
    return expected

def check_model(cfg, system, row, name):
    try:
        names = check_models(cfg, system, row)
    except Refused as e:
        if isinstance(e, Busy):
            raise
        raise ModelRefused(str(e)) from e
    if name not in names:
        raise ModelRefused(f"{name or 'an explicit model'} is not configured in [providers.agy]")


READY_ITEMS = ("login", "hard stops", "sandbox proof", "model names", "usage reading", "work folder")

def readiness(system, say, row=None):
    """Report each prerequisite independently, with no model call or repair."""
    import agy_safety as S

    def report(name, check):
        try:
            reason = check()
        except Refused as e:
            reason = str(e)
            if "could not start the program:" in reason:
                reason = "the agy user could not start the check"
            say(f"{name}: missing ({reason})")
            return False
        except (OSError, ValueError, TypeError) as e:
            say(f"{name}: missing (check could not finish: {type(e).__name__})")
            return False
        say(f"{name}: ready ({reason})")
        return True

    def require(ok, missing, ready):
        if not ok:
            raise Refused(missing)
        return ready

    def login():
        return require(signed_in(cfg, system) and probe(cfg, system).get("kept") is True,
                       "agy is signed out or its login is absent from disk", "signed in with login kept on disk")

    def stops():
        bad = [f"{name}: {why}" for name, ok, why in checks(cfg, system)[1]
               if not ok and name not in ("login", "login kept")]
        bad += S.locked(cfg, system, read_only=True)
        if not bad:
            bad = S.hook_answers(cfg, system)
        return require(not bad, "; ".join(bad), "rules and hook locked, AI credit overages off")

    def proof():
        return require(S.proven(cfg, system), "run tools/runner/agy_safety.py check for a current proof",
                       "proof matches this version, rules, kernel settings and boot")

    def models():
        check_models(cfg, system, row if row is not None else localcfg.load()["providers"]["agy"])
        return "all configured names listed"

    def usage():
        why = reading(cfg, system).get("why")
        return require(not why, why, "weekly and five-hour limits read")

    def work():
        folder = work_folder(cfg, system)
        rc, _, _, late = _start(cfg, system, ["/usr/bin/test", "-r", folder, "-a", "-w", folder, "-a", "-x", folder])
        return require(not rc and not late and os.access(folder, os.R_OK | os.W_OK | os.X_OK),
                       "the factory and agy must both be able to use the work folder", "accessible outside agy's home")

    try:
        cfg = load_settings()
        with one_at_a_time(system, read_only=True):
            results = [report(name, check) for name, check in zip(
                READY_ITEMS, (login, stops, proof, models, usage, work))]
        return 0 if all(results) else 1
    except (Busy, Refused, OSError) as e:
        why = str(e) if isinstance(e, (Busy, Refused)) else type(e).__name__
        for name in READY_ITEMS:
            say(f"{name}: missing ({why})")
        return 3 if isinstance(e, Busy) else 1

# ---------------------------------------------------------------- #6186 the usage reading
def shape(value, path=""):
    """Pure: the key paths and value types of a JSON value, never a value. A key that does not look like a field name (an address, an id) is not printed."""
    kind = next(n for t, n in ((dict, "object"), (list, "array"), (str, "string"), (bool, "boolean"), ((int, float), "number"), (type(None), "null")) if isinstance(value, t))
    out = [f"{path}: {kind}"] if path else []
    if kind == "object":
        for k, v in value.items(): out += shape(v, f"{path}.{k}".lstrip(".") if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,39}", k) else f"{path}.<key>".lstrip("."))
    if kind == "array":
        for v in value: out += shape(v, f"{path}[]")
    return list(dict.fromkeys(out))

def usage(cfg, system, say):
    """Both usage calls; what they answer is kept private (0600). -> True when `usage --json` gave JSON."""
    for args, name in zip(USAGE_CALLS, USAGE_FILES):
        rc, out, err, late = run(cfg, system, args)
        f = scrub.HOME / name
        f.touch(mode=0o600); os.chmod(f, 0o600); f.write_text(out + err, encoding="utf-8")
    try: d = json.loads(out) if rc == 0 and not late else None
    except ValueError: d = None
    if d is None: say(f"agy usage: {'no answer in time' if late else f'exit code {rc}' if rc else 'the answer is not JSON'}; kept privately in {f.name}"); return False
    got = limits(d, time.time())
    said = (f"the weekly and five-hour limits: not read: {got['why']}" if got.get("why") else
            "the weekly limit: read; no five-hour window in the reply, so the five-hour line does not apply" if got["five"] is None else "the weekly and five-hour limits: read")
    say("\n".join([f"agy usage: kept privately in {f.name}; its fields:", *shape(d), said])); return True

# the two windows of the plan, as `window` of a bucket may name them (the field names are from a real output; the values are not published)
WINDOWS = {"week": r"week|(?<!\d)7[\W_]*d|604800|(?<!\d)168[\W_]*h", "five": r"five[\W_]*h|(?<!\d)5[\W_]*h|18000|(?<!\d)300[\W_]*m"}

def _epoch(text):
    try: return int(datetime.datetime.fromisoformat(text).timestamp())
    except (TypeError, ValueError): return None

def limits(data, now):
    """Pure: the JSON of `usage --json` -> {pct (week used), five (five hours used), reset, at}; the fullest bucket of each window counts, over all groups.
    The weekly window is required; a plan may have no five-hour window (five: None, so its line does not apply).
    No weekly window, or a limit of either window that is unreadable or old (a reset time that has passed) -> {pct: None, five: None, at, why}: never a guessed number."""
    def bad(why): return {"pct": None, "five": None, "at": now, "why": why}
    try: buckets = [b for g in data["command"]["data"]["groups"] for b in g["buckets"]]
    except (KeyError, TypeError): return bad("no limit groups in the answer")
    found = {k: [] for k in WINDOWS}
    for b in buckets:
        if not isinstance(b, dict): return bad("a limit that is not readable")
        name = next((k for k, p in WINDOWS.items() if re.search(p, str(b.get("window") or ""), re.I)), None)
        if not name: continue
        left, reset = b.get("remaining_fraction"), _epoch(b.get("reset_time"))
        if isinstance(left, bool) or not isinstance(left, (int, float)) or not 0 <= left <= 1: return bad("a limit without a readable remaining_fraction")
        if reset is not None and reset <= now: return bad("an old reading: a reset time in it has passed")
        found[name].append((round((1 - left) * 100, 2), reset))
    if not found["week"]: return bad("no weekly limit among its windows")
    week, reset = max(found["week"], key=lambda x: x[0])
    five = max((pct for pct, _ in found["five"]), default=None)
    return {"pct": week, "five": five, "reset": reset, "at": now}

def reading(cfg, system, now=None):
    """The plan's use now, by `agy usage --json` (no model call) -> limits(). Raises Busy while another agy run goes on."""
    rc, out, _, late = run(cfg, system, ["usage", "--json"])
    try: data = json.loads(out) if rc == 0 and not late else None
    except ValueError: data = None
    return limits(data, time.time() if now is None else now)

# ---------------------------------------------------------------- the maker's release
def release(get, machine):
    """-> {version, url, sha512} of the latest release for this processor, None = cannot tell. `get(url)` -> bytes or None."""
    arch = ARCH.get(machine.lower())
    try: d = json.loads((get(MANIFEST.format(arch=arch)) if arch else None) or b"")
    except ValueError: return None
    if not isinstance(d, dict): return None
    m = VER.search(str(d.get("version") or ""))
    return {"version": m.group(), "url": str(d["url"]), "sha512": str(d["sha512"]).lower()} if m and d.get("url") and d.get("sha512") else None

def fetch(get, rel):
    """-> the program's bytes. Refused when anything about the file is not as the release list says."""
    if not rel["url"].startswith(FILES): raise Refused("the release list names another download host")
    data = get(rel["url"])
    if not data: raise Refused("the download failed")
    if hashlib.sha512(data).hexdigest() != rel["sha512"]: raise Refused("the download has a wrong checksum")
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:      # read in memory: nothing is unpacked to disk
            found = [m for m in t.getmembers() if m.isfile() and m.name.rsplit("/", 1)[-1] in ("antigravity", "agy")]
            if found: return t.extractfile(found[0]).read()
    except (tarfile.TarError, EOFError, OSError): raise Refused("the download cannot be unpacked")
    raise Refused("the download holds no agy program")

def save(program, root, v):
    """Put next to the other versions: <root>/<version>/agy, readable by the agy user, writable only by the caller. -> its path."""
    exe = Path(root) / v / "agy"; exe.parent.mkdir(exist_ok=True); os.chmod(exe.parent, 0o755)
    part = exe.with_name("agy.part"); part.write_bytes(program); os.chmod(part, 0o755); os.replace(part, exe)
    return exe

def main(argv=None, system=None, say=print):
    ap = argparse.ArgumentParser(prog="agy_launch.py", description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("mode", choices=("check", "status", "login", "logout", "credits-off", "usage", "models", "readiness"))
    mode = ap.parse_args(argv).mode
    if os.name == "nt":
        for name in READY_ITEMS if mode == "readiness" else ("agy",):
            say(f"{name}: missing (requires the Linux server)")
        return 1
    system = system or System()
    if mode == "readiness": return readiness(system, say)
    try:
        cfg = load_settings()
        with one_at_a_time(system):
            if mode == "models":
                try: check_models(cfg, system, localcfg.load()["providers"]["agy"])
                except Refused as e: say(f"model names: missing ({e})"); return 1
                say("model names: ready (all configured names listed)"); return 0
            if mode == "status":
                rc, _, _, late = run(cfg, system, ["login", "--status"])
                if late or rc not in (0, 1):
                    say("agy login status could not be read"); return 2
                ok = rc == 0 and probe(cfg, system).get("kept") is True
                say("signed in" if ok else "the login is not on disk" if rc == 0 else "signed out"); return 0 if ok else 1
            if mode == "usage": return 0 if usage(cfg, system, say) else 1
            if mode == "logout": return 0 if run(cfg, system, ["logout"])[0] == 0 else 1
            if mode == "credits-off":
                ok = _start(cfg, system, ["/usr/bin/python3", "-I", "-c", CREDITS_OFF])[0] == 0
                say("AI credit overages are set to off" if ok else "a settings file of the agy user is not readable: not touched"); return 0 if ok else 1
            if mode == "login":
                user, home = cfg["user"], system.home(cfg["user"])
                rc = system.terminal([L.SUDO, "-n", "-u", user, "--", "/usr/bin/env", "-i", f"HOME={home}", f"USER={user}", f"LOGNAME={user}", f"PATH={L.LINUX_PATH}",
                                      "LANG=C.UTF-8", "TERM=xterm", *ENV, cfg["agy"], "login", "--no-browser"], "/")
                if rc == 0: (scrub.HOME / LOGIN).write_text(json.dumps({"boot": system.boot()}), encoding="utf-8")
                return 0 if rc == 0 else 1
            v, got = checks(cfg, system); bad = "; ".join(f"{n}: {why}" for n, ok, why in got if not ok)
            say(f"FAIL agy {v or '?'}: {bad}" if bad else f"PASS agy {v}: signed in, {restart_said(system)}, own user, auto-update off, AI credit overages off")
            return 1 if bad else 0
    except Busy as e: say(f"agy: {e}"); return 3
    except (Refused, OSError) as e: say("agy: " + str(e).replace("Codex", "agy")); return 1

if __name__ == "__main__": sys.exit(main())
