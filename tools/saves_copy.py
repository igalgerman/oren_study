#!/usr/bin/env python3
"""#6165: copy the family save rows to the game project's private data folder.

The play-data timer runs this once a day. A dated JSON file retains the source
table, row key, saved JSON text and update time for recovery. The legacy table
can still hold the current family save before family enforcement. The job
keeps the latest 30 successful daily copies, including through outages.
"""
import json
import os
import stat
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from d1_meter import ACC, TOKEN_FILE

KEEP_COPIES = 30
USER = "play-data"
PRIVATE = Path(f"/home/{USER}/private")
ZONE = "Asia/Jerusalem"
HOUR, MINUTE = 6, 40
CALENDAR = f"*-*-* {HOUR:02d}:{MINUTE:02d} {ZONE}"
FAMILY_ID = "a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0"
SQL = (
    "SELECT 'famsave' AS source, id, data, updated FROM famsave "
    "UNION ALL SELECT 'saves' AS source, id, data, updated FROM saves "
    "WHERE id = ? OR id IN (SELECT id FROM famsave)"
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


open_request = urllib.request.build_opener(NoRedirect()).open


def request(token, path, body=None):
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{ACC}{path}",
        data=None if body is None else json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with open_request(req, timeout=30) as reply:
        result = json.load(reply)
    if result["success"] is not True:
        raise ValueError("Cloudflare request failed")
    return result["result"]


def read_rows(token):
    databases = request(token, "/d1/database?name=oren-game")
    db, = (UUID(item["uuid"]) for item in databases if item["name"] == "oren-game")
    result, = request(token, f"/d1/database/{db}/query", {"sql": SQL, "params": [FAMILY_ID]})
    rows = result["results"]
    if result["success"] is not True or not isinstance(rows, list):
        raise ValueError("D1 query failed")
    if not rows:
        raise ValueError("no save rows")
    if any(not isinstance(row, dict) or set(row) != {"source", "id", "data", "updated"} for row in rows):
        raise ValueError("invalid save rows")
    return rows


def closed(path, kind, mode):
    info = path.lstat()
    return (kind(info.st_mode) and info.st_uid == os.geteuid()
            and stat.S_IMODE(info.st_mode) == mode)


def good_copy(path):
    """A private regular file that holds at least one save row."""
    if not closed(path, stat.S_ISREG, 0o600):
        return False
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return False
    return isinstance(rows, list) and bool(rows)


def prune_copies(folder, target):
    digit = "[0-9]"
    pattern = f"{digit * 4}-{digit * 2}-{digit * 2}.json"
    copies = sorted(path for path in folder.glob(pattern)
                    if path <= target and good_copy(path))
    for path in copies[:-KEEP_COPIES]:
        path.unlink()


def run(home, day):
    try:
        if not closed(home, stat.S_ISDIR, 0o700):
            raise ValueError("invalid private home")
        folder = home / "saves-copy"
        folder.mkdir(mode=0o700, exist_ok=True)
        if not closed(folder, stat.S_ISDIR, 0o700):
            raise ValueError("invalid backup folder")
        target = folder / f"{day}.json"
        if target.exists() or target.is_symlink():
            if not good_copy(target):
                raise ValueError("invalid existing backup")
            prune_copies(folder, target)
            return 0
        key = home / TOKEN_FILE
        if not closed(key, stat.S_ISREG, 0o600):
            raise ValueError("invalid read token file")
        token = key.read_text(encoding="utf-8").strip()
        if not token:
            raise ValueError("missing read token")
        rows = read_rows(token)
        copy = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False)
        try:
            with copy:
                json.dump(rows, copy, ensure_ascii=False)
                copy.write("\n")
                copy.flush()
                os.fsync(copy.fileno())
            os.replace(copy.name, target)
        finally:
            Path(copy.name).unlink(missing_ok=True)
        prune_copies(folder, target)
    except Exception:
        print("Family saves copy failed.")
        return 1
    print("Family saves copy complete.")
    return 0


def main():
    import pwd

    repo = Path(__file__).resolve().parents[1]
    if (pwd.getpwuid(os.geteuid()).pw_name != USER
            or PRIVATE.resolve() != PRIVATE or PRIVATE.is_relative_to(repo)
            or any((parent / ".git").exists() for parent in (PRIVATE, *PRIVATE.parents))):
        print("Family saves copy requires the private play-data account.")
        return 1
    return run(PRIVATE, datetime.now(ZoneInfo(ZONE)).date().isoformat())


if __name__ == "__main__":
    raise SystemExit(main())
