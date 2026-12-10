"""#3286 read-only commit lookup for the Slack bridge's secret filter (the bridge itself may not import subprocess).
is_commit(sha) is True only when `sha` is a lone lowercase 40-hex that names an existing commit of this repo. Any failure = False (fail closed)."""
import re, subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_HEX40 = re.compile(r"[0-9a-f]{40}")

def is_commit(sha):
    if not isinstance(sha, str) or not _HEX40.fullmatch(sha): return False
    try:
        return subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", sha + "^{commit}"], capture_output=True, timeout=10, creationflags=__import__("runner").no_window()).returncode == 0
    except Exception:
        return False
