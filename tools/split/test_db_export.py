# #1374: python tools/split/test_db_export.py  (a fake Cloudflare; nothing real is read or written)
import io, json, os, subprocess, sys, tempfile
from contextlib import redirect_stdout
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_export as X

tmp = Path(tempfile.mkdtemp(prefix="dbexport-test-"))

class Fake:
    """The Cloudflare API: one database 'oren-game', bound to the Pages project. Records every call; refuses a call that could write."""
    def __init__(self, tables, db="id-1", bound="id-1"):
        self.tables, self.db, self.bound, self.calls = dict(tables), db, bound, []
    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET" and path.startswith("/d1/database?name="): return {"result": [{"name": "oren-game", "uuid": self.db}]}
        if method == "GET" and path.startswith("/pages/projects/"):
            return {"result": {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": self.bound}}}}}}
        if method == "POST" and path.endswith("/query"):
            sql = body["sql"]
            assert sql.lstrip().upper().startswith("SELECT"), "write attempt: " + sql
            if "sqlite_master" in sql: return {"result": [{"results": [{"name": n} for n in self.tables] + [{"name": "_cf_KV"}]}]}
            t = sql.split('"')[1]
            return {"result": [{"results": [{"n": self.tables[t]}]}]}
        if method == "POST" and path.endswith("/export"):
            assert body.get("output_format") == "polling"
            return {"result": {"status": "complete", "result": {"signed_url": "https://files.invalid/dump.sql"}}}
        raise AssertionError(("unexpected call", method, path))

def run(fake, home, fetch=lambda url: b"CREATE TABLE saves(id);\n"):
    out = io.StringIO()
    with redirect_stdout(out): rc = X.main([], cf=fake, fetch=fetch, home=Path(home), env={"CLOUDFLARE_API_TOKEN": "t"})
    return rc, out.getvalue()

home = tmp / "private"
T = {"saves": 10, "tts_audio": 100, "diag": 5}

# 1. first run: exports into the private folder, records the counts, prints only OK
f = Fake(T); rc, out = run(f, home)
assert (rc, out) == (0, "OK\n"), (rc, out)
runs = sorted((home / "dbexport").glob("2*"))
assert len(runs) == 1 and (runs[0] / "export.sql").read_bytes().startswith(b"CREATE TABLE")
rec = json.loads((runs[0] / "counts.json").read_text())
assert rec["tables"] == T and rec["db"] == "id-1", rec        # _cf_KV (D1 internal) is not counted
# read only: only GETs, SELECT queries and the export call; no write SQL, no other POST
assert {(m, p.rsplit("/", 1)[-1]) for m, p, b in f.calls if m == "POST"} <= {("POST", "query"), ("POST", "export")}

# 2. second run, same or more rows: OK, and a new record
T2 = dict(T, saves=12)
rc, out = run(Fake(T2), home); assert (rc, out) == (0, "OK\n"), (rc, out)
assert len(sorted((home / "dbexport").glob("2*"))) == 2

# 3. fewer rows: only the table name is printed, exit 1, nothing new recorded, baseline kept
before = sorted((home / "dbexport").glob("2*"))
rc, out = run(Fake(dict(T2, tts_audio=99)), home); assert (rc, out) == (1, "FAILED tts_audio\n"), (rc, out)
assert sorted((home / "dbexport").glob("2*")) == before
rc, out = run(Fake({k: v for k, v in T2.items() if k != "diag"}), home); assert (rc, out) == (1, "FAILED diag\n"), (rc, out)   # a missing table

# 4. a different bound database: refused with one word, no id printed
for fk in (Fake(T2, db="id-2", bound="id-2"), Fake(T2, db="id-1", bound="id-3")):
    rc, out = run(fk, home); assert (rc, out) == (1, "FAILED database\n"), (rc, out)
    assert "id-" not in out

# 5. never inside a repo: a private folder under a git checkout is refused, nothing written
repo = tmp / "somerepo"; subprocess.run(["git", "init", "-q", str(repo)], check=True)
rc, out = run(Fake(T), repo / "sub" / "private"); assert (rc, out) == (1, "FAILED folder\n"), (rc, out)
assert not (repo / "sub").exists()

# 6. an unreadable API or a missing token: one word, no traceback, nothing posted
def boom(*a, **k): raise OSError("net down")
rc, out = run(boom, tmp / "p2"); assert (rc, out) == (1, "FAILED api\n"), (rc, out)
out = io.StringIO()
with redirect_stdout(out): rc = X.main([], cf=Fake(T), fetch=lambda u: b"", home=tmp / "p3", env={})
assert (rc, out.getvalue()) == (1, "FAILED api\n")

# 7. nothing is posted anywhere: the tool never calls gh or git, and imports no runner / GitHub module
src = (Path(X.__file__)).read_text()
for bad in ("import runner", "\"gh\"", "'gh'", "subprocess", "gh api"): assert bad not in src, bad
# 8. #5789: the clips moved to the voice databases bound as VOICE1 / VOICE2 are still counted as tts_audio: a moved clip is not a lost row
class Voices(Fake):
    def __init__(self, tables, v1, v2):
        super().__init__(tables); self.voices = {"v-1": v1, "v-2": v2}
    def __call__(self, method, path, body=None):
        if method == "GET" and path.startswith("/pages/projects/"):
            return {"result": {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": self.bound}, "VOICE1": {"id": "v-1"}, "VOICE2": {"id": "v-2"}}}}}}
        v = self.voices.get(path.split("/")[3]) if path.startswith("/d1/database/") else None
        if v is not None and path.endswith("/query"):
            sql = body["sql"]; assert sql.lstrip().upper().startswith("SELECT"), sql
            return {"result": [{"results": [{"name": "tts_audio"}] if "sqlite_master" in sql else [{"n": v}]}]}
        return super().__call__(method, path, body)
vh = tmp / "voices"
assert run(Fake(T), vh)[0] == 0
rc, out = run(Voices(dict(T, tts_audio=0), 60, 40), vh); assert (rc, out) == (0, "OK\n"), (rc, out)
rc, out = run(Voices(dict(T, tts_audio=0), 60, 39), vh); assert (rc, out) == (1, "FAILED tts_audio\n"), (rc, out)
print("test_db_export ok")
