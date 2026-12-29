#!/usr/bin/env python3
"""#4144 keep Claude Code, Codex and herdr-core up to date, run daily by the watchdog (no model, no new service). #5715: on a machine the
factory moved away from, away_care.py runs it (from the beatcheck timer).
Linux installs into the factory user's own ~/.local (#5515). For every install: read the installed and latest version; newer + tool not running -> install it, run the health check; health fails ->
reinstall the previous version and raise TOOL-UPDATE-FAILED naming the failing check (#4454: the check also runs BEFORE an install; already
failing = nothing installed, the row names that check; a failed npm install = nothing to restore). The Codex user runs the standalone codex.exe
named in its settings and has no Node (#4149), so npm never updates it; #4953: the public release exe (GitHub, no login) is downloaded next to
the old one, asked --version as that user, and only then its settings point at it (backup codex.json.bak, the old exe stays, older downloads
are removed, #4870; a failed check keeps the old exe). #5525: on Linux the same with the Linux release program, once the Codex settings file
is there (without it nothing is looked at); #5997: there the program and its
code-mode host are one install in one folder per version, and a set program whose host is missing gets the pair on the next run. A running tool is skipped (never killed or restarted). #5715: except Claude Code on Linux, where
role sessions always run: the new version is installed BESIDE the running one (~/.local/share/factory-claude/<version>), asked --version, and only
then ~/.local/bin/claude is pointed at it (atomic; health fails -> pointed back); running sessions keep their files, a version a process uses
is never removed. herdr-core (`hc`): `hc update` runs also while terminals run when config.toml says herdr_update_live = true
(set only after a live test showed that they survive it); without it a running local terminal holds it back: nothing is installed and
HERDR-NOT-UPDATED alarms once per release. #6183 the Antigravity CLI (`agy`, Linux, once agy_launch.py is set up): its own updater is off; the
maker's release is checked by its checksum, put beside the running one, and its settings point at it; a failing agy_launch check points them back;
while an agy run goes on nothing is updated. Alarms: TOOL-BEHIND (behind
> 3 days), TOOL-UPDATE-IDLE (no run for 2 days). Status for the owner: `python3 tools/runner/tool_update.py status` (private file
<private home>/tool_update.json; also one watchdog log line per run). Installs: built-in owner defaults, or <private home>/tool_update_installs.json
(a list of {name, tool, codex_user?, models_cmd?}). Cloud sessions run the environment's own image (managed there, not by this job).
Usage: tool_update.py run | status | check     (check = look only, installs nothing)
Every system call goes through Sys; the tests replace it."""
import contextlib, json, os, platform, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scrub, atomic_io as AW, localcfg
import agy_launch as AG
import codex_launch as _CL          # the real module at import time (tests swap sys.modules["codex_launch"] for the Sys calls only)
sys.path.insert(0, str(HERE.parent))
import utf8run

STATE, SETTINGS = "tool_update.json", "tool_update_installs.json"
BEHIND_DAYS, IDLE_DAYS, DAY = 3, 2, 86400
PKG = {"claude": "@anthropic-ai/claude-code", "codex": "@openai/codex"}
BIN = {"claude": "claude", "codex": "codex"}
TOOLS = (*PKG, "herdr", "agy")   # #5715 herdr-core is not an npm package, #6183 agy neither
HERDR_LATEST = "https://releases.herdr.dev/core/latest.json"      # its field `version`; the GitHub releases address answers 404
DEFAULT_INSTALLS = [{"name": "owner-claude", "tool": "claude"}, {"name": "owner-codex", "tool": "codex"},
                    {"name": "codex-user", "tool": "codex", "codex_user": True},
                    {"name": "herdr-core", "tool": "herdr"}, {"name": "agy", "tool": "agy"}]
VER = re.compile(r"\d+\.\d+\.\d+")
WIN_ASSET = "codex-x86_64-pc-windows-msvc.exe.zip"                  # #4953 the public Codex release asset for Windows
DOWNLOADS = "https://github.com/openai/codex/releases/download/rust-v{v}/"
LINUX_ASSET = "codex-{arch}-unknown-linux-musl.tar.gz"              # #5525 one program inside, named after the platform
HOST_ASSET = "codex-code-mode-host-{arch}-unknown-linux-musl.tar.gz"  # #5997 the second program of the same release (codex_launch.MODE_HOST)
LINUX_ARCH = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}

def user_prefix():
    """#5515: not on Windows, the npm prefix the factory user owns (as setup.sh installs): /usr is root's, `npm install -g` fails there."""
    return "" if os.name == "nt" else str(Path.home() / ".local")

def hc_path():
    """#5715 this machine's herdr-core program: the `hc` of the settings, else the one on PATH; None = not installed."""
    p = localcfg.native_path(localcfg.load().get("hc", ""))
    return p if p and os.path.isfile(p) else shutil.which("hc")

def codex_settings_path():
    """The Codex user's settings file: codex_launch's own rule (#4870), so the two never drift apart."""
    return _CL.settings_path()

def ver_tuple(v):
    m = VER.search(str(v or ""))
    return tuple(int(x) for x in m.group().split(".")) if m else None

def newer(latest, installed):
    a, b = ver_tuple(latest), ver_tuple(installed)
    return bool(a and b and a > b)

def load_installs(path=None, os_name=None):
    """The installs to keep up to date. #5525: on Linux the only Codex this job updates is the Codex user's, and only once the Codex settings file
    is there (#5318: else it is not looked for and never alarms)."""
    rows = [i for i in _installs(path) if i["tool"] != "herdr" or hc_path()]
    rows = [i for i in rows if i["tool"] != "agy" or ((os_name or os.name) != "nt" and AG.set_up())]      # #6183
    if (os_name or os.name) == "nt": return rows
    return [i for i in rows if i["tool"] != "codex" or (i.get("codex_user") and _CL.set_up(os_name))]

def _installs(path):
    try: d = json.loads(Path(path or scrub.HOME / SETTINGS).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): return list(DEFAULT_INSTALLS)
    return [i for i in d if isinstance(i, dict) and i.get("tool") in TOOLS and i.get("name")] if isinstance(d, list) else list(DEFAULT_INSTALLS)

def load_state(path=None):
    try: d = json.loads(Path(path or scrub.HOME / STATE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save_state(st, path=None):
    try: p = Path(path or scrub.HOME / STATE); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st, indent=1), encoding="utf-8")
    except OSError: pass

def status_text(st):
    rows = [f"{n}: {v.get('version', '?')} (latest {v.get('latest', '?')}) - {v.get('result', '?')}"
            + (f"; new models: {', '.join(v['new_models'])}" if v.get("new_models") else "")
            for n, v in sorted(st.items()) if not n.startswith("_")]
    return "\n".join(rows) or "no tool update check has run yet"

def _base(token):
    return token.strip('"').replace("\\", "/").rsplit("/", 1)[-1]

def busy_in(listing, tool):
    """True when a process list (one 'name command line' per line) shows a real session (#5235): the line's program is the tool itself
    (codex-<version> too, #4953), or it is node and the script it runs is the tool (npm installs). Arguments never count."""
    own = re.compile(rf"{BIN[tool]}(-\d+\.\d+\.\d+)?(\.exe|\.cmd)?")
    for line in listing.lower().splitlines():
        words = re.findall(r'"[^"]*"|[^\s"]+', line)
        if not words: continue
        if own.fullmatch(_base(words[0])): return True
        if _base(words[0]) not in ("node", "node.exe"): continue
        script = next((w for w in words[1:] if not w.startswith("-") and _base(w) not in ("node", "node.exe")), "")
        script = script.strip('"').replace("\\", "/")
        if f"{PKG[tool]}/" in script or _base(script) in (BIN[tool], BIN[tool] + ".js"): return True
    return False

class Sys:
    """The real world: npm and the OS process list. The Codex user's install is run through codex_launch (its own Windows user)."""
    def __init__(self, os_name=None, machine=None):
        self.linux = (os_name or os.name) != "nt"
        self.machine = (machine or platform.machine()).lower()
        self.proc = Path("/proc")
        self.agy_free = False                  # #6183: this process holds the one agy turn
        self.switched, self.seen = {}, {}      # #5715: per install: (version before the switch, old link target) / the latest release read
    @contextlib.contextmanager
    def turn(self, i):
        """#6183 agy: hold its one-run-at-a-time lock over the whole update, so no run starts between the steps. Taken = busy() says so."""
        turn = AG.one_at_a_time(AG.System()) if i["tool"] == "agy" else contextlib.nullcontext()
        try: turn.__enter__()
        except AG.Refused: yield; return
        self.agy_free = i["tool"] == "agy"
        try: yield
        finally: self.agy_free = False; turn.__exit__(None, None, None)
    def beside(self, i):
        """#5715 a new version can go next to the running one: Claude Code on Linux (its files are this job's own link)."""
        return self.linux and i["tool"] == "claude" and not i.get("codex_user")
    def _settings(self):
        import codex_launch as L
        return L.load_settings(linux=True) if self.linux else L.load_settings()
    def _run(self, i, argv, timeout=300):
        try:
            if i.get("codex_user"):
                import codex_launch as L
                cfg = self._settings()
                if argv[0] == BIN["codex"]: argv = [cfg["codex"], *argv[1:]]            # the Codex user's own codex.exe
                elif argv[0] == "npm" and os.name == "nt": argv = [L.system32("cmd.exe"), "/d", "/c", *argv]   # npm is npm.cmd there
                system, line = (L.here("posix"), list(argv)) if self.linux else (L.System(), subprocess.list2cmdline(argv))
                rc, out, err, late = L.launch(cfg, system, line, argv[0], timeout=timeout)
                if isinstance(out, (bytes, bytearray)): out = bytes(out).decode("utf-8", "replace")      # launch returns text; tolerate bytes
                return (1 if late else rc), (out or "")
            own = user_prefix()      # its programs come before the system ones: the version read and checked is the one just installed
            env = {**os.environ, "PATH": f"{own}/bin{os.pathsep}{os.environ.get('PATH', os.defpath)}"} if own else None
            p = utf8run.run(argv, capture_output=True, text=True, timeout=timeout, shell=(os.name == "nt"), env=env)
            self.err = p.stderr or ""
            return p.returncode, p.stdout
        except Exception as e:
            print(f"tool_update: {argv[:2]} failed: {e!r}"[:200], file=sys.stderr); return 1, ""
    def _hc_live(self, i):
        """True/False: a terminal of THIS machine runs (term_adapter.local_rows drops only another machine's rows); None = the list cannot be read."""
        import recover, term_adapter
        rc, out = self._run(i, [hc_path() or "hc", "ls", "--all", "--json"], 60)
        try: return any(t.get("state") not in recover.FINISHED for t in json.loads(term_adapter.local_rows(out))["terminals"]) if rc == 0 else None
        except (ValueError, KeyError, TypeError, AttributeError): return None
    def installed(self, i):
        if i["tool"] == "agy":
            try: return AG.version(AG.load_settings(), AG.System())
            except (AG.Refused, OSError): return None
        if i["tool"] == "herdr":
            rc, out = self._run(i, [hc_path() or "hc", "--version"], 60); m = VER.search(out or "")
            return m.group() if rc == 0 and m else None
        rc, out = self._run(i, [BIN[i["tool"]], "--version"], 60); m = VER.search(out or "")
        return m.group() if rc == 0 and m else None
    def latest_of(self, i):
        if i["tool"] == "agy":
            rel = self.seen[i["name"]] = AG.release(self.download, self.machine)
            return rel and rel["version"]
        if i["tool"] == "herdr":
            try: m = VER.search(str(json.loads(self.download(HERDR_LATEST) or b"")["version"]))
            except (ValueError, KeyError, TypeError): return None
            if m: self.seen[i["name"]] = m.group()
            return m.group() if m else None
        try: out = utf8run.run(["npm", "view", PKG[i["tool"]], "version"], capture_output=True, text=True, timeout=120, shell=(os.name == "nt")).stdout
        except Exception: return None
        m = VER.search(out or ""); return m.group() if m else None
    def busy(self, i):
        if i["tool"] == "agy": return not self.agy_free
        if i["tool"] == "herdr":      # a terminal holds the update back until the setting says that terminals survive it; cannot tell = running
            return localcfg.load().get("herdr_update_live") is not True and self._hc_live(i) is not False
        try:
            cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object { $_.Name + ' ' + $_.CommandLine }"] if os.name == "nt" else ["ps", "-eo", "args"]
            out = utf8run.run(cmd, capture_output=True, text=True, timeout=60).stdout
        except Exception: return True                       # cannot tell: treat as busy, never risk a running session
        return busy_in(out, i["tool"])
    def install(self, i, version):
        """-> (ok, the reason: npm's error code only, so no local path reaches the status; "" when ok)."""
        self.err = ""
        if i["tool"] == "agy": return self._agy(i, version)
        if i["tool"] == "herdr":
            if version != self.seen.get(i["name"]): return False, "herdr-core cannot be set back to an older version"
            rc, _ = self._run(i, [hc_path() or "hc", "update"], 600)
            return (True, "") if rc == 0 else (False, f"hc update exit {rc}")
        if self.beside(i):
            done = self.switched.pop(i["name"], None)
            if done and version == done[0]: return self._restore_link(i, done[1])     # the version that ran before the last switch = the rollback
            return self._install_beside(i, version)
        own = "" if i.get("codex_user") else user_prefix()
        return self._npm(i, own, version)
    def _agy(self, i, version):
        """#6183 the new version goes beside the old one, must answer --version, then the settings point at it. A version still there (the roll
        back) is only pointed at. The current and the previous one stay."""
        try:
            system, cfg, path = AG.System(), AG.load_settings(), AG.settings_path()
            root = codex_root(cfg["agy"]); exe, rel = root / version / "agy", self.seen.get(i["name"]) or {}
            if not exe.is_file():
                if rel.get("version") != version: return False, f"the release list has no {version}"
                AG.save(AG.fetch(self.download, rel), root, version)
            if AG.version(cfg, system, str(exe)) != version: return False, f"the program did not answer --version with {version}"
            raw = path.read_text(encoding="utf-8")
            path.with_name(path.name + ".bak").write_text(raw, encoding="utf-8")
            AW.write_text(path, json.dumps({**cfg, "agy": str(exe)}, indent=1), tmp=path.with_name(path.name + ".part"))
        except (AG.Refused, OSError) as e: return False, str(e) if isinstance(e, AG.Refused) else type(e).__name__
        for d in root.iterdir():
            if VER.fullmatch(d.name) and d.is_dir() and d not in (exe.parent, Path(cfg["agy"]).parent): shutil.rmtree(d, ignore_errors=True)
        return True, ""
    def _npm(self, i, prefix, version):
        rc, _ = self._run(i, ["npm", "install", "-g", *(["--prefix", prefix] if prefix else []), f"{PKG[i['tool']]}@{version}"], 600)
        code = re.search(r"npm (?:error|ERR!) code (\w+)", self.err)
        return (True, "") if rc == 0 else (False, f"npm {code.group(1)}" if code else f"npm exit {rc}")
    def _link(self, i): return Path.home() / ".local" / "bin" / BIN[i["tool"]]
    def _restore_link(self, i, target):
        try: point(self._link(i), target); return True, ""
        except OSError as e: return False, f"the link could not be set back ({type(e).__name__})"
    def _install_beside(self, i, version):
        """#5715 never writes into the running version's files."""
        link = self._link(i)
        root = Path.home() / ".local" / "share" / f"factory-{BIN[i['tool']]}"
        exe = root / version / "bin" / BIN[i["tool"]]
        said = lambda: exe.exists() and (m := VER.search(self._run(i, [str(exe), "--version"], 60)[1] or "")) and m.group()
        try:
            if said() != version:
                if (root / version).exists(): shutil.rmtree(root / version)
                ok, why = self._npm(i, str(root / version), version)
                if not ok: return False, why
                if said() != version: return False, f"the new program did not answer --version with {version}"
            before = self.installed(i)
            prev = os.readlink(link) if link.is_symlink() else None
            if prev is None and link.exists():                 # a plain file: kept under another name as the rollback target
                old = link.with_name(link.name + ".old"); old.unlink(missing_ok=True); os.link(link, old); prev = str(old)
            link.parent.mkdir(parents=True, exist_ok=True); point(link, str(exe))
        except OSError as e: return False, f"switching failed ({type(e).__name__})"
        self.switched[i["name"]] = (before, prev)
        prune_versions(root, [str(exe), prev], self.proc)
        return True, ""
    def health(self, i):
        """-> (ok, the failing check by name; "" when ok)."""
        if i["tool"] == "agy":
            try: bad = AG.failing(AG.load_settings(), AG.System())
            except (AG.Refused, OSError) as e: bad = str(e)
            return not bad, bad
        if i["tool"] == "herdr":
            if self.installed(i) is None: return False, "hc --version unreadable"
            return (True, "") if self._hc_live(i) is not None else (False, "hc ls unreadable")
        if i["tool"] == "codex" and i.get("codex_user"):
            p = utf8run.run([sys.executable, str(HERE / "codex_launch.py"), "check"], capture_output=True, text=True, timeout=600)
            if p.returncode == 0 and "PASS" in p.stdout: return True, ""        # logins and fences kept
            try: bad = (scrub.HOME / "codex_check.log").read_text(encoding="utf-8").splitlines()[1:]
            except OSError: bad = []
            return False, "codex_launch check: " + ("; ".join(l.split(":", 1)[0] for l in bad if l.strip()) or "FAIL")
        return (True, "") if self.installed(i) is not None else (False, f"{BIN[i['tool']]} --version unreadable")
    def download(self, url):
        import urllib.request
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "tool-updater"})
            with urllib.request.urlopen(request, timeout=600) as r: return r.read()
        except Exception as e: print(f"tool_update: download failed: {e!r}"[:200], file=sys.stderr); return None
    def fetch_exe(self, i, version):
        """#4953 the release program saved as codex-<version>.exe next to the old one (same folder = same rights for the Codex user); #5997 on Linux
        it and its host, in the version's own folder. -> the program's path or None (nothing to switch to); self.step then names the failed step."""
        self.step = "download"
        try:
            cur = Path(self._settings()["codex"])
            if not self.linux: return self._save(DOWNLOADS.format(v=version) + WIN_ASSET, cur.with_name(f"codex-{version}.exe"), "")
            arch = LINUX_ARCH.get(self.machine)
            if not arch:
                print(f"tool_update: no Codex release for processor {self.machine}"[:200], file=sys.stderr); return None
            folder = codex_root(cur) / version; folder.mkdir(exist_ok=True); os.chmod(folder, 0o755)      # the Codex user is another user; the umask must not close it
            url = lambda asset: DOWNLOADS.format(v=version) + asset.format(arch=arch)
            if not self._save(url(HOST_ASSET), folder / _CL.MODE_HOST, "code-mode host "): return None
            return self._save(url(LINUX_ASSET), folder / BIN["codex"], "")
        except Exception as e: print(f"tool_update: {self.step} codex {version} failed: {e!r}"[:200], file=sys.stderr); return None
    def _save(self, url, dst, what):
        """One release file downloaded, unpacked and put at `dst` in one step. -> its path or None."""
        self.step = what + "download"
        data = self.download(url)
        if not data: return None
        self.step = what + "unpacking"
        exe = unpack(data, self.linux, dst.name)
        if exe is None: return None
        self.step = what + "saving"
        tmp = dst.with_name(dst.name + ".part"); tmp.write_bytes(exe)
        if self.linux: os.chmod(tmp, 0o755)
        AW.replace(tmp, dst)
        return str(dst)
    def host_missing(self, i):
        """#5997 Linux: the Codex user's program is there, but the Codex user cannot run the host next to it. False when it cannot be asked."""
        if not (self.linux and i.get("codex_user")): return False
        try: line = _CL.host_line(self._settings()["codex"])
        except Exception: return False
        return self._run(i, line, 60)[0] == 3
    def exe_version(self, i, path):
        """The version the given exe answers to --version, run as the Codex user. None = no answer."""
        rc, out = self._run(i, [path, "--version"], 60); m = VER.search(out or "")
        return m.group() if rc == 0 and m else None
    def switch_exe(self, i, path):
        """The settings point at the new exe; the old settings are kept as codex.json.bak. Other keys untouched."""
        p = codex_settings_path()
        try:
            raw = p.read_text(encoding="utf-8-sig"); d = json.loads(raw)
            prev, d["codex"] = d.get("codex"), path
            if prev == path: return True      # #5997 repaired in its own folder: nothing to switch, the previous version stays
            p.with_name(p.name + ".bak").write_text(raw, encoding="utf-8")
            AW.write_text(p, json.dumps(d, indent=1), tmp=p.with_name(p.name + ".part"))
        except (OSError, ValueError) as e: print(f"tool_update: switching codex settings failed: {e!r}"[:200], file=sys.stderr); return False
        prune_exes(path, prev); return True
    def model_list(self, i):
        cmd = i.get("models_cmd")
        if not cmd: return []
        rc, out = self._run(i, list(cmd), 120)
        return [l.strip() for l in out.splitlines() if l.strip()] if rc == 0 else []

def point(link, target):
    """The link is replaced in one step, so a session starting right now finds the old or the new program. target None = no link before."""
    if target is None: link.unlink(missing_ok=True); return
    tmp = link.with_name(link.name + ".new"); tmp.unlink(missing_ok=True)
    os.symlink(target, tmp); os.replace(tmp, link)

def prune_versions(root, keep, proc):
    """#5715 removes old version folders, except the current one, the rollback target and any a running process uses. No process list = keep all."""
    used = [str(k) for k in keep if k]
    try: pids = [p for p in Path(proc).iterdir() if p.name.isdigit()]
    except OSError: return
    if not pids: return
    for p in pids:
        for read in (lambda: os.readlink(p / "exe"), lambda: (p / "cmdline").read_bytes().decode("utf-8", "replace")):
            try: used.append(read())
            except OSError: pass
    for d in Path(root).iterdir():
        if d.is_dir() and not any(f"{d}{os.sep}" in u for u in used): shutil.rmtree(d, ignore_errors=True)

def codex_root(exe):
    """#5997 the folder that holds the version folders: `exe` is <root>/<version>/codex, or a program of an older install lying in <root> itself."""
    d = Path(exe).parent
    return d.parent if VER.fullmatch(d.name) else d

def unpack(data, linux, name="codex"):
    """The program `name` (Linux: codex or its host) inside a release file, read in memory (nothing is extracted to disk). None = it is not in there."""
    import io, tarfile, zipfile
    if linux:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            found = [m for m in t.getmembers() if m.isfile() and re.fullmatch(rf"{re.escape(name)}(-(x86_64|aarch64)-.*)?", _base(m.name))]
            return t.extractfile(found[0]).read() if found else None
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".exe")]
        return z.read(names[0]) if names else None

def prune_exes(new, prev):
    """#4870: after a good switch only the new exe and the previous one (the rollback target) stay: older codex-<X>.exe downloads
    (about 100 MB each) in the same folder are removed. The original codex(.exe) is never touched. Never raises. #5997: on Linux the same for the
    version folders."""
    keep = {os.path.normcase(str(Path(x))) for x in (new, prev) if x}
    exe = str(new).lower().endswith(".exe")            # Linux downloads have no ending (#5525)
    root = Path(new).parent if exe else codex_root(new)
    for d in [] if exe else root.glob("*"):
        if VER.fullmatch(d.name) and d.is_dir() and not any(Path(k).parent == d for k in keep): shutil.rmtree(d, ignore_errors=True)
    for f in root.glob("codex-*.exe" if exe else "codex-*"):
        if (VER.search(f.name) if exe else re.fullmatch(rf"codex-{VER.pattern}", f.name)) and os.path.normcase(str(f)) not in keep:
            try: f.unlink()
            except OSError as e: print(f"tool_update: removing old {f.name} failed: {e!r}"[:200], file=sys.stderr)

def one(i, now, system, prev, alarm, log, dry=False):
    """-> the new status row for one install."""
    row = dict(prev); name = i["name"]
    cur, latest = system.installed(i), system.latest_of(i)
    row.update(version=cur or prev.get("version"), latest=latest or prev.get("latest"), checked=now)
    if cur is None or latest is None:
        row["result"] = "unreadable (installed or latest version not found)"
        row["unreadable_since"] = prev.get("unreadable_since") or now
        if now - row["unreadable_since"] > BEHIND_DAYS * DAY and row.get("unreadable_alarm") != row["unreadable_since"]:
            row["unreadable_alarm"] = row["unreadable_since"]
            alarm("TOOL-UNREADABLE", name, f"TOOL UPDATE: {name} version unreadable for more than {BEHIND_DAYS} days (install missing or broken). The orchestrator checks it. No owner step.")
        return row
    row["unreadable_since"] = None
    models = system.model_list(i)
    if models:
        seen = prev.get("models")
        row["new_models"] = [m for m in models if m not in seen] if seen is not None else []
        row["models"] = models
    hostless = getattr(system, "host_missing", lambda i: False)(i)      # #5997: a program without its host is not up to date
    if not newer(latest, cur):
        if not hostless: row.update(result="up to date", behind_since=None); return row
        latest = cur      # the pair of the version it has: never set back
    row["behind_since"] = prev.get("behind_since") or now
    if dry:
        row["result"] = ("its code-mode host is missing" if hostless else f"behind {latest}") + " (check only, nothing installed)"
    elif not getattr(system, "beside", lambda i: False)(i) and system.busy(i):
        row["result"] = f"skipped: {i['tool']} is running, will retry"
        if i["tool"] == "herdr":
            row["result"] = "not updated: herdr terminals are running (or cannot be listed) and updating could end them, will retry"
            if row.get("blocked_alarm") != latest:
                row["blocked_alarm"] = latest
                alarm("HERDR-NOT-UPDATED", name, f"TOOL UPDATE: herdr-core {latest} is out ({cur} installed). Not installed: terminals are running and `hc update` is not proven to keep them. Action (orchestrator): at the next planned factory restart, with no terminal running, run `hc update` from a plain shell. No owner step.")
    elif i["tool"] == "herdr":
        row.update(herdr_update(i, cur, latest, row, system, alarm, log))
    elif i.get("codex_user"):
        row.update(codex_exe(i, cur, latest, system, alarm, log))
    elif not (pre := system.health(i))[0]:
        row["result"] = f"not updated: the health check already fails before the update ({pre[1]}); nothing installed"
    elif not (done := system.install(i, latest))[0]:
        # #5235 e.g. a background service holds files: the old version must still work, else it is reinstalled
        said = f"installing {latest}{' with npm' if i['tool'] in PKG else ''} failed ({done[1]})"
        if system.health(i)[0]: after = f"{cur} left as it was"
        else: after = f"{cur} restored" if system.install(i, cur)[0] else f"restoring {cur} FAILED"
        row["result"] = f"not updated: {said}; {after}"
        alarm("TOOL-UPDATE-FAILED", name, f"TOOL UPDATE: {name}: {said}, {after}. The orchestrator checks it. No owner step.")
    elif not (post := system.health(i))[0]:
        ok = system.install(i, cur)[0]                           # restore the previous version
        row["version"] = cur if ok else row["version"]
        row["result"] = f"rolled back to {cur}: {latest} failed the health check ({post[1]})" + ("" if ok else " (RESTORE FAILED)")
        alarm("TOOL-UPDATE-FAILED", name, f"TOOL UPDATE: {name} {latest} failed the health check ({post[1]}), " + (f"{cur} restored" if ok else f"restoring {cur} FAILED") + ". The orchestrator checks it. No owner step.")
    else:
        row.update(version=latest, result=f"updated {cur} -> {latest}", behind_since=None)
        log(f"TOOL UPDATE: {name} {cur} -> {latest}")
    if row.get("behind_since") and now - row["behind_since"] > BEHIND_DAYS * DAY and not str(row["result"]).startswith("updated"):
        if row.get("behind_alarm") != row["behind_since"] and not (i["tool"] == "herdr" and latest in (row.get("blocked_alarm"), row.get("failed_alarm"))):
            row["behind_alarm"] = row["behind_since"]
            alarm("TOOL-BEHIND", name, f"TOOL UPDATE: {name} is behind {latest} for more than {BEHIND_DAYS} days ({row['result']}). The orchestrator checks it. No owner step.")
    return row

def herdr_update(i, cur, latest, row, system, alarm, log):
    """#5715 `hc update` takes no version and may exit 0 without changing anything, so the installed version is read again. -> row fields;
    one alarm per release when it did not work."""
    name = i["name"]
    pre = system.health(i)
    if not pre[0]: return {"result": f"not updated: the health check already fails before the update ({pre[1]}); nothing installed"}
    done, post = system.install(i, latest), system.health(i)
    got = system.installed(i)
    if done[0] and post[0] and got and not newer(latest, got):
        log(f"TOOL UPDATE: {name} {cur} -> {got}")
        return {"version": got, "result": f"updated {cur} -> {got}", "behind_since": None}
    why = done[1] if not done[0] else post[1] if not post[0] else "`hc update` ended well but the version is still old"
    now_has = f"installed {got or 'unreadable'}"
    out = {"version": got or cur, "result": f"not updated: {why}; {now_has}"}
    if row.get("failed_alarm") != latest:
        out["failed_alarm"] = latest
        alarm("TOOL-UPDATE-FAILED", name, f"TOOL UPDATE: {name} {latest}: {why}; {now_has}. The orchestrator checks it. No owner step.")
    return out

def codex_exe(i, cur, latest, system, alarm, log):
    """#4953 the Codex user's codex.exe: fetch the release exe, it must answer --version with the new version, then switch the settings. -> row fields."""
    name = i["name"]; path = system.fetch_exe(i, latest)
    if not path: return {"result": f"not updated: the codex.exe {latest} {getattr(system, 'step', 'download')} failed; {cur} kept, will retry"}
    got = system.exe_version(i, path)
    if got != latest:
        alarm("TOOL-UPDATE-FAILED", name, f"TOOL UPDATE: {name}: the downloaded codex.exe {latest} did not answer --version ({got or 'no answer'}); {cur} kept. The orchestrator checks it. No owner step.")
        return {"result": f"not updated: the new codex.exe did not answer --version with {latest}; {cur} kept"}
    if not system.switch_exe(i, path): return {"result": f"not updated: the settings could not be switched to codex.exe {latest}; {cur} kept"}
    if cur == latest:
        log(f"TOOL UPDATE: {name} {cur} installed again with its code-mode host")
        return {"version": latest, "result": f"{latest} installed again: its code-mode host was missing", "behind_since": None}
    log(f"TOOL UPDATE: {name} {cur} -> {latest} (codex.exe)")
    return {"version": latest, "result": f"updated to {latest} (codex.exe {cur} -> {latest}, old exe and settings backup kept)", "behind_since": None}

def watch(now, st, alarm):
    """The check itself must run: no run for IDLE_DAYS = one alarm."""
    last = st.get("_last_run")
    if last and now - last > IDLE_DAYS * DAY and st.get("_idle_alarm") != last:
        st["_idle_alarm"] = last
        alarm("TOOL-UPDATE-IDLE", "tool-update", f"TOOL UPDATE: the update check has not run for {IDLE_DAYS} days (watchdog.log has the reason). The orchestrator checks it. No owner step.")

def due(now, st): return now - st.get("_last_run", 0) >= DAY - 3600

def tick(now, system, alarm, log, installs=None, state=None, force=False, dry=False, idle_check=True):
    """Watchdog step. -> the state. Never raises. dry = look only. idle_check False: a machine that may be off for days (#5715, the PC)."""
    st = load_state() if state is None else state
    try:
        if idle_check: watch(now, st, alarm)
        rows, full = installs or load_installs(), force or due(now, st)
        if not full: rows = [i for i in rows if i["name"] not in st]      # #5715 a tool new in the list does not wait a day for its first check
        if not rows: return st
        for i in rows:
            try:
                with getattr(system, "turn", contextlib.nullcontext)(i): st[i["name"]] = one(i, now, system, st.get(i["name"], {}), alarm, log, dry)
            except Exception as e: st.setdefault(i["name"], {}); log(f"tool update {i.get('name')} failed: {e!r}"[:200])
        if full: st["_last_run"] = now
        log("TOOL UPDATES: " + "; ".join(f"{n} {v.get('version')} {v.get('result')}" for n, v in sorted(st.items()) if not n.startswith("_")))
        if state is None: save_state(st)
    except Exception as e: log(f"tool update failed: {e!r}"[:200])
    return st

def main(argv=None):
    mode = (argv or sys.argv[1:] or ["status"])[0]
    if mode == "status": print(status_text(load_state())); return 0
    if mode not in ("run", "check"): print("usage: tool_update.py run | status | check"); return 2
    tick(time.time(), Sys(), lambda r, s, t: print("ALARM", r, s, t), print, force=True, dry=(mode == "check"))
    print(status_text(load_state())); return 0

if __name__ == "__main__": sys.exit(main())
