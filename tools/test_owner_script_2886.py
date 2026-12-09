"""#2886: the disk-cache owner script: --check changes nothing, only the cache folders go, profiles and logins stay,
a link leading outside stops it with nothing changed, a second run says already done. Works on temp folders only.
Run: python3 tools/test_owner_script_2886.py"""
import importlib.util, os, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner2886", HERE / "owner_scripts" / "2886_disk_caches.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

GONE = ("local/npm-cache/_npx/a/f", "home/npm-cache/_cacache/f", "local/ms-playwright/chromium-1/f", "home/.cache/huggingface/hub/m/f", "home/.cache/huggingface/xet/f")
KEPT = ("local/ms-playwright/daemon/f", "local/ms-playwright-mcp/profile/f", "home/.cache/huggingface/token", "home/.cache/other/f", "outside/f")

def setup():
    t = Path(tempfile.mkdtemp(prefix="t2886-"))
    for name in GONE + KEPT:
        (t / name).parent.mkdir(parents=True, exist_ok=True); (t / name).write_text("x", encoding="utf-8")
    return t
def files(t): return sorted(p.relative_to(t).as_posix() for p in t.rglob("*") if p.is_file())
def run(t, **kw): return S.main(home=t / "home", local=t / "local", **kw)

t = setup(); before = files(t)
assert run(t, check=True) == 0 and files(t) == before, "--check changes nothing"
assert run(t) == 0 and files(t) == sorted(KEPT), files(t)
assert run(t) == 0 and files(t) == sorted(KEPT), "second run: already done"

t = setup(); before = files(t)
try: os.symlink(t / "outside", t / "local" / "npm-cache" / "link", target_is_directory=True)
except OSError: print("skipped the link case: this system does not allow making links")
else:
    assert run(t) == 1 and all((t / name).is_file() for name in before), "a link leading outside: nothing changed"
print("ok #2886 disk caches")
