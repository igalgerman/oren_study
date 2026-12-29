"""#6165: exercise the private backup through a fake Cloudflare API."""
import contextlib
import io
import json
import os
import stat
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

import saves_copy as S

home = Path(tempfile.mkdtemp(prefix="saves-copy-"))
home.chmod(0o700)
token = home / "cf_read.token"
token.write_text("fake-read-token")
token.chmod(0o600)
day = "2026-12-26"
db = "01234567-89ab-cdef-0123-456789abcdef"
rows = [
    {"source": "famsave", "id": "fixture", "data": '{"fixture":true}', "updated": 42},
    {"source": "saves", "id": S.FAMILY_ID, "data": '{"legacy":true}', "updated": 43},
]
calls = []


def cloudflare(request, *, timeout):
    calls.append((request.get_method(), request.full_url, request.data))
    assert request.get_header("Authorization") == "Bearer fake-read-token"
    if request.get_method() == "GET":
        assert request.full_url.endswith("/d1/database?name=oren-game")
        result = [{"name": "oren-game", "uuid": db}]
    else:
        assert request.full_url.endswith(f"/d1/database/{db}/query")
        query = json.loads(request.data)
        sql = query["sql"]
        assert sql.startswith("SELECT ") and ";" not in sql
        assert "FROM famsave" in sql and "FROM saves" in sql
        with sqlite3.connect(":memory:") as database:
            database.row_factory = sqlite3.Row
            database.executescript(
                "CREATE TABLE famsave (id TEXT, data TEXT, updated INTEGER);"
                "CREATE TABLE saves (id TEXT, data TEXT, updated INTEGER);"
            )
            database.execute("INSERT INTO famsave VALUES (?, ?, ?)", ("fixture", '{"fixture":true}', 42))
            database.executemany("INSERT INTO saves VALUES (?, ?, ?)", [
                (S.FAMILY_ID, '{"legacy":true}', 43), ("unrelated", '{"other":true}', 44),
            ])
            database.execute("PRAGMA query_only=ON")
            selected = [dict(row) for row in database.execute(sql, query["params"])]
        result = [{"success": True, "results": selected}]
    return io.BytesIO(json.dumps({"success": True, "result": result}).encode())


out = io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
    with patch.object(S, "open_request", cloudflare):
        assert S.run(home, day) == 0
        assert S.run(home, day) == 0
assert [call[0] for call in calls] == ["GET", "POST"]
copy = home / "saves-copy" / f"{day}.json"
assert json.loads(copy.read_text()) == rows
assert stat.S_IMODE(copy.parent.stat().st_mode) == 0o700
assert stat.S_IMODE(copy.stat().st_mode) == 0o600
assert copy.stat().st_uid == os.geteuid()
assert "fixture" not in out.getvalue() and "token" not in out.getvalue()
assert {p.name for p in home.iterdir()} == {"cf_read.token", "saves-copy"}

# Cloudflare errors leave yesterday's copy intact and expose only a fixed status.
def rejected(*args, **kwargs):
    raise OSError("fixture-private-value")


out = io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
    with patch.object(S, "open_request", rejected):
        assert S.run(home, "2026-12-27") == 1
assert out.getvalue() == "Family saves copy failed.\n"
assert list(copy.parent.iterdir()) == [copy]

# An unsafe folder is rejected before fetching any saves.
copy.parent.chmod(0o755)
with contextlib.redirect_stdout(io.StringIO()), patch.object(S, "open_request") as request:
    assert S.run(home, "2026-12-27") == 1
    request.assert_not_called()
copy.parent.chmod(0o700)
print("ok: daily private saves copy")

# A local write failure must leave neither a partial backup nor a temp file.
with contextlib.redirect_stdout(io.StringIO()):
    with patch.object(S, "open_request", cloudflare), patch.object(S.os, "replace", side_effect=OSError):
        assert S.run(home, "2026-12-27") == 1
assert list(copy.parent.iterdir()) == [copy]

# Keep the latest 30 successful daily copies. Failed runs never prune, and
# unrelated files stay outside retention.
older = [copy.parent / f"2026-11-{n:02}.json" for n in range(1, 31)]
for snapshot in older:
    snapshot.write_text(json.dumps(rows))
    snapshot.chmod(0o600)
unrelated = copy.parent / "notes.json"
unrelated.write_text("{}")
removed = []
unlink = Path.unlink


def record_prune(path, *args, **kwargs):
    if path.suffix == ".json":
        removed.append(path)
    else:
        unlink(path, *args, **kwargs)


with contextlib.redirect_stdout(io.StringIO()), patch.object(Path, "unlink", record_prune):
    with patch.object(S, "open_request", rejected):
        assert S.run(home, "2026-12-27") == 1
        assert removed == []
    with patch.object(S, "open_request", cloudflare):
        assert S.run(home, "2026-12-27") == 0
assert set(removed) == set(older[:2]), removed
assert unrelated.is_file()

# An answer with no save rows is an error: nothing is written, nothing pruned.
def empty(request, *, timeout):
    result = ([{"name": "oren-game", "uuid": db}] if request.get_method() == "GET"
              else [{"success": True, "results": []}])
    return io.BytesIO(json.dumps({"success": True, "result": result}).encode())


before = sorted(copy.parent.iterdir())
with contextlib.redirect_stdout(io.StringIO()), patch.object(S, "open_request", empty):
    assert S.run(home, "2026-12-28") == 1
assert sorted(copy.parent.iterdir()) == before

# Newer files without save rows never count as copies, so they cannot push
# the last good copy out; one as today's copy is an error.
for path in before:
    if path != unrelated:
        path.unlink()
last_good = copy.parent / "2026-10-01.json"
bad = [copy.parent / f"2026-11-{n:02}.json" for n in range(1, 31)]
for path, text in [(last_good, json.dumps(rows))] + [(p, "[]") for p in bad[:-2]] + [(bad[-2], ""), (bad[-1], "{")]:
    path.write_text(text)
    path.chmod(0o600)
with contextlib.redirect_stdout(io.StringIO()), patch.object(S, "open_request", cloudflare):
    assert S.run(home, "2026-12-01") == 0
    assert S.run(home, "2026-11-01") == 1
assert last_good.is_file()
print("ok: empty answers and last good copy")
