# #4117: the ONE helper that keeps a secret a script just made: offer to save/update it in Bitwarden (CLI `bw`), confirm by reading the item NAME back, offer the clipboard, then lock.
# A script calls offer(NAME, value) right after it showed the value on screen (the leading _ keeps the flag test from running this as a script).
# Rules (the issue's Acceptance, the tests in tools/test_owner_vault.py use a fake bw and never a real vault):
#  - the owner unlocks in his OWN PowerShell window: $env:BW_SESSION = (bw unlock --raw), then runs the script there. BW_SESSION is only read from this process and given to the bw child
#    process; it is never written to a file or a log, never printed, never on a command line.
#  - the secret value reaches bw only on stdin (base64 JSON, as `bw create item` wants it), never as an argument; it is never printed here, never in a log or the summary file.
#  - bw missing: installed from the official release of a PINNED version, verified against the release's own SHA-256 file (user folder, no admin). bw not logged in / locked: ONE command is
#    printed and the script carries on without saving. `bw lock` runs at the end, also after a failure.
#  - a failure here never changes the script's result: offer() never raises.
import base64, hashlib, io, json, os, re, shutil, subprocess, sys, urllib.request, zipfile
from pathlib import Path

BW_VERSION = "2024.6.0"        # pinned: the Bitwarden CLI release this installer trusts (bump on purpose, never "latest")
RELEASE = "https://github.com/bitwarden/clients/releases/download/cli-v{v}/"
UNLOCK = '$env:BW_SESSION = (bw unlock --raw)'
LOGIN = "bw login"

def home_dir(home=None): return Path(home or os.environ.get("OREN_HOME") or "~/.oren/").expanduser()

def platform_name(plat=None):
    p = plat or sys.platform
    return "windows" if p.startswith("win") else "macos" if p == "darwin" else "linux"

def bin_name(plat=None): return "bw.exe" if platform_name(plat) == "windows" else "bw"

def find_bw(env=None, home=None, plat=None):
    """-> path of bw (PATH first, then the private bin folder where install() puts it) or None."""
    env = os.environ if env is None else env
    p = shutil.which("bw", path=env.get("PATH", ""))
    if p: return p
    mine = home_dir(home) / "bin" / bin_name(plat)
    return str(mine) if mine.is_file() else None

def ps_quote(path):
    """#4164: a path as one PowerShell single-quoted string (an apostrophe is doubled), so a space or apostrophe in the folder name still runs."""
    return "'" + str(path).replace("'", "''") + "'"

def bw_words(path, env=None):
    """#4164: (login command, unlock command) the owner types. bw on PATH: the short `bw ...`; bw only in the private folder: its full path, called with & in PowerShell."""
    env = os.environ if env is None else env
    if path is None or shutil.which("bw", path=env.get("PATH", "")): return LOGIN, UNLOCK
    return f"& {ps_quote(path)} login", f"$env:BW_SESSION = (& {ps_quote(path)} unlock --raw)"

def fetch(url):
    with urllib.request.urlopen(url, timeout=120) as r: return r.read()

def install(home=None, get=fetch, out=print, plat=None, version=BW_VERSION, env=None):
    """Install the pinned Bitwarden CLI from its official GitHub release into <home>/bin (no admin). The zip is checked against the SHA-256 file of the SAME release before anything is
    extracted; a mismatch installs nothing. Creating the account and logging in stay the owner's. -> path of bw or None (a reason is printed)."""
    plat_n = platform_name(plat); base = RELEASE.format(v=version)
    zip_name, sum_name = f"bw-{plat_n}-{version}.zip", f"bw-{plat_n}-sha256-{version}.txt"
    out(f"Bitwarden CLI (bw) is missing: installing the pinned version {version} from {base} (no admin, into {home_dir(home) / 'bin'}).")
    try:
        blob = get(base + zip_name)
        want = re.search(r"\b([0-9a-fA-F]{64})\b", get(base + sum_name).decode("utf-8", "replace"))
        if not want: out("The release has no readable SHA-256 file. Nothing installed."); return None
        if hashlib.sha256(blob).hexdigest().lower() != want.group(1).lower(): out("The download does not match the release's SHA-256. Nothing installed."); return None
        dest = home_dir(home) / "bin"; dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            member = next((n for n in z.namelist() if Path(n).name == bin_name(plat)), None)
            if not member: out("The zip holds no bw program. Nothing installed."); return None
            target = dest / bin_name(plat); target.write_bytes(z.read(member))
        if plat_n != "windows": target.chmod(0o755)
    except Exception as e:
        out(f"Could not install bw ({type(e).__name__}). Install it by hand: https://bitwarden.com/help/cli/ . Carrying on without saving."); return None
    out(f"Installed bw {version}. Now create your Bitwarden account (if you have none) and run: {bw_words(str(target), env)[0]}"); return str(target)

class Bw:
    """Thin wrapper: every call is bw + fixed words, the environment carries BW_SESSION, the secret travels only on stdin."""
    def __init__(self, path, env, run=subprocess.run):
        self.path, self.env, self.run = path, env, run
    def call(self, *args, stdin=None):
        p = self.run([self.path, *args, "--nointeraction"], input=stdin or "", capture_output=True, text=True, encoding="utf-8", errors="replace", env=self.env, timeout=120)
        return p.returncode, p.stdout or "", p.stderr or ""
    def status(self):
        rc, out, _ = self.call("status")
        try: return json.loads(out).get("status") if rc == 0 else None
        except ValueError: return None
    def find(self, name):
        rc, out, _ = self.call("list", "items", "--search", name)
        try: items = json.loads(out) if rc == 0 else []
        except ValueError: items = []
        return [i for i in items if isinstance(i, dict) and i.get("name") == name]
    def save(self, name, value, existing=None):
        """Create the item, or update the one that has exactly this name. -> (ok, verb)."""
        item = dict(existing) if existing else {"type": 1, "name": name, "notes": "kept by the owner script", "login": {"username": "", "password": None}}
        if item.get("type") == 2: item["notes"] = value
        else: item["login"] = dict(item.get("login") or {}, password=value)
        payload = base64.b64encode(json.dumps(item).encode("utf-8")).decode("ascii")      # stdin only: never an argument
        rc, _, _ = self.call("edit", "item", existing["id"], stdin=payload) if existing else self.call("create", "item", stdin=payload)
        return rc == 0, "updated" if existing else "created"
    def lock(self): self.call("lock")

def clip(text, plat=None, run=subprocess.run):
    """Put text on the clipboard (stdin only); '' clears it. -> True when a clipboard tool took it."""
    for tool in (["clip"], ["pbcopy"], ["xclip", "-selection", "clipboard"]):
        if shutil.which(tool[0]) is None: continue
        try:
            if run(tool, input=text.encode("utf-8"), capture_output=True, timeout=10).returncode == 0: return True
        except Exception: pass
    return False

def yes(ask, q):
    try: return str(ask(q)).strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt): return False

def to_bitwarden(name, value, ask, out, env, home, run, get, plat):
    path = find_bw(env, home, plat) or install(home, get, out, plat, env=env)
    if not path: return False
    bw = Bw(path, dict(env), run); login, unlock = bw_words(path, env)
    try:
        st = bw.status()
        if st == "unauthenticated": out(f"Bitwarden is not logged in, so '{name}' is NOT saved there. Fix: run  {login}  then  {unlock}  in your own PowerShell window and run this script again. Carrying on."); return False
        if st != "unlocked":
            out(f"Bitwarden is locked (or no BW_SESSION here), so '{name}' is NOT saved there. Fix: in your own PowerShell window run  {unlock}  and start this script from that same window. Carrying on."); return False
        found = bw.find(name)
        if len(found) > 1: out(f"Bitwarden has {len(found)} items named '{name}': not touching any. Keep one and run again. Carrying on."); return False
        ok, verb = bw.save(name, value, found[0] if found else None)
        if not ok: out(f"Bitwarden refused to save '{name}'. Carrying on without saving."); return False
        if not bw.find(name): out(f"Saved, but I could not read the item name '{name}' back from Bitwarden. Check your vault."); return False
        out(f"Bitwarden: item '{name}' {verb} and confirmed (its name was read back; the value is not shown)."); return True
    except Exception as e:
        out(f"Bitwarden step failed ({type(e).__name__}); '{name}' is NOT confirmed there. Carrying on."); return False
    finally:
        try: bw.lock()
        except Exception: pass

def offer(name, value, ask=input, out=print, env=None, home=None, run=subprocess.run, get=fetch, plat=None, clipboard=clip):
    """After a script showed a secret: offer Bitwarden save/update (confirmed by name), then the clipboard (cleared right after). Never raises, never prints the value. -> {'bitwarden': bool, 'clipboard': bool}."""
    res = {"bitwarden": False, "clipboard": False}
    env = dict(os.environ if env is None else env)
    try:
        if yes(ask, f"Save '{name}' in Bitwarden (create or update the item)? [y/N] "): res["bitwarden"] = to_bitwarden(name, value, ask, out, env, home, run, get, plat)
        if yes(ask, f"Copy '{name}' to the clipboard (it is cleared when you press Enter)? [y/N] "):
            if clipboard(value):
                try: ask("On the clipboard. Paste it where you need it, then press Enter to clear the clipboard. ")
                except (EOFError, KeyboardInterrupt): pass
                clipboard("")
                out("Clipboard cleared."); res["clipboard"] = True
            else: out("No clipboard tool found here: nothing copied.")
    except Exception as e:
        out(f"Keeping the secret failed ({type(e).__name__}). It was shown on screen above.")
    return res
