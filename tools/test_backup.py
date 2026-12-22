"""#5316 tools/backup/backup.py through its command line, on made-up folders only (no real private folder is read).
Run: python3 tools/test_backup.py"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "backup" / "backup.py"
KID = "Dummykid"                                             # a made-up name
KID_HEB = "\u05d3\u05de\u05d9\u05d9\u05dc\u05d3"             # a made-up Hebrew name
TMP = Path(tempfile.mkdtemp(prefix="backup-test-"))
OUTPUTS = []                                                 # everything the tool ever printed: the key must not be in it


def put(p, text):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8")); return p


def tree(d):
    """-> {relative path: bytes} of every file under d."""
    d = Path(d); return {f.relative_to(d).as_posix(): f.read_bytes() for f in sorted(d.rglob("*")) if f.is_file()}


class Machine:
    """One made-up PC: a private folder with settings, a runner state folder, notes and a Claude folder."""
    def __init__(self, name, fill=True):
        self.dir = TMP / name; self.home = self.dir / "private"; self.home.mkdir(parents=True)
        self.places = {"runs": self.dir / "checkout/.runs", "private": self.home, "notes": self.dir / "reports",
                       "claude": self.dir / "user/.claude", "config": self.dir / "checkout/config.local.toml"}
        self.settings()
        put(self.home / "private_names.txt", f"{KID}\n{KID_HEB}\n")
        if fill:
            put(self.places["runs"] / "owner_q.json", '{"open": 2}'); put(self.places["runs"] / "77/run.log", "started\n")
            put(self.home / "roles/inspector-private.md", "handoff: check the lanes\n"); put(self.home / "app.pem", "SECRET-PEM-TEXT\n")
            put(self.places["notes"] / "10-owner-load.md", "דוח פרטי\n")
            put(self.places["claude"] / "settings.json", '{"model": "x"}'); put(self.places["claude"] / "projects/c-work/memory/MEMORY.md", "- a note\n")
            put(self.places["config"], "remote_lanes = 3\n")

    def settings(self, extra="", places=None):
        body = "\n".join(f"{k} = {json.dumps(v.as_posix())}" for k, v in (places or self.places).items())
        put(self.home / "backup.toml", f"{extra}\n[pack]\n{body}\n")

    def run(self, *args, env=None):
        e = {k: v for k, v in os.environ.items() if not k.startswith("PRIVATE_")}
        e.update({"OREN_HOME": str(self.home), "OREN_TEST": "1", "PYTHONIOENCODING": "utf-8", **(env or {})})
        p = subprocess.run([sys.executable, str(TOOL), *map(str, args)], cwd=str(self.dir), env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace"); OUTPUTS.append(out + err)
        return p.returncode, out, err

    def ok(self, *args, **kw):
        rc, out, err = self.run(*args, **kw); assert rc == 0, (args, rc, out, err); return out

    def refused(self, *args, says="", **kw):
        """The command fails with ONE clear line."""
        rc, out, err = self.run(*args, **kw)
        assert rc == 1 and out == "" and len(err.strip().splitlines()) == 1 and says in err, (args, rc, out, err); return err


def packed(m, archive, name="look"):
    d = TMP / f"{name}-{len(OUTPUTS)}"; m.ok("restore", archive, "--to", d); return tree(d)


# 1. make -> one encrypted file; restore --to an empty folder tree -> identical files
pc = Machine("pc")
pc.ok("new-key")
key = (pc.home / "backup.key").read_text(encoding="utf-8").strip()
arc = pc.dir / "out" / "factory.backup"; arc.parent.mkdir()
pc.ok("make", arc)
raw = arc.read_bytes()
assert b"SECRET-PEM-TEXT" not in raw and b"app.pem" not in raw and b"owner_q" not in raw, "contents and names are encrypted"
new = TMP / "new"; (new / "runs" / "77").mkdir(parents=True)      # folders without files are still an empty tree
pc.ok("restore", arc, "--to", new)
got0 = got = tree(new)
for f in ("runs/owner_q.json", "runs/77/run.log", "private/roles/inspector-private.md", "private/app.pem", "notes/10-owner-load.md",
          "claude/settings.json", "claude/projects/c-work/memory/MEMORY.md", "config"):
    name, _, rel = f.partition("/")
    assert got.get(f) == (pc.places[name] / rel if rel else pc.places[name]).read_bytes(), f"{f} is not identical"

# 2. the play log, anything about the child and session transcripts are never packed, even when an entry covers them or points straight at them
bad = Machine("bad"); bad.ok("new-key"); P = bad.places
EVENTS = '[{"k": "ans", "sid": "s1", "t": 1, "ok": 1}]'
TALK = '{"type": "user", "sessionId": "a", "message": {"role": "user", "content": "hi"}}\n'
never = [put(P["private"] / f, t) for f, t in {
    "playlog/2026-12-01.json": EVENTS, "play/log.jsonl": "x", "play-review/2026-12-01.md": "x", "game_health/page.json": "{}", "digest/2026-12-01.txt": "x",
    "reports/game-retro-2026-12-01.md": "x", "family-vault/a.md": "x", "dbexport/1/export.sql": "x", "diag.key": "k", "old/private_names.txt.bak": "x",
    "renamed/monday.json": EVENTS, "renamed/chat.txt": TALK, "roles/a.md": f"{KID} was happy today", "roles/d.md": KID_HEB[0] + "\u05b8" + KID_HEB[1:], "roles/b.json": json.dumps({"q": f"line\n{KID_HEB}"}),
    "roles/c.md": f"line one {KID_HEB}".encode("utf-16"), f"roles/{KID}_week.md": "x", "roles/photo.png": b"\x89PNG\x00\xff\xfe"}.items()]
never += [put(P["runs"] / f, "x") for f in ("77/worker1.log", "77/review2.log", "77/worker1.screen.txt", "game_health_weekly.json", "shots/a.txt")]
never += [put(P["claude"] / f, TALK) for f in ("projects/c-work/0a1b.jsonl", "projects/c-work/0a1b/subagents/x.jsonl", "history.jsonl", "todos/a.json")]
never += [put(P["claude"] / ".credentials.json", '{"t": 1}')]
n = KID.lower()                                              # the project carries the same name: window, task and folder names are factory state, not the child
ours = [put(P["runs"] / "tabs.json", json.dumps({"space": n, "where": f"{n} / issue-12", "task": f"{KID} beatcheck", "cwd": f"C:/work/{KID}_study"})),
        put(P["runs"] / f"{n}-lanes/a.json", "{}"), put(P["runs"] / "prompts/orchestrator.md", f"You run the {KID} game backlog in space {n}. Open the {KID} lanes.")]
never += [put(P["runs"] / "names.json", json.dumps({"who": KID})), put(P["runs"] / "said.md", f"{n} liked the {KID} game a lot"), put(P["notes"] / f"{n}-week.md", "x")]
if os.name != "nt": os.symlink(P["private"] / "playlog", P["notes"] / "innocent"); os.symlink(P["private"] / "playlog/2026-12-01.json", P["notes"] / "innocent.json")
arc2 = bad.dir / "all.backup"; out = bad.ok("make", arc2); got = packed(bad, arc2)
assert "runs/77/run.log" in got and "private/app.pem" in got and "claude/projects/c-work/memory/MEMORY.md" in got, sorted(got)
assert all(k in got for k in ("runs/tabs.json", f"runs/{n}-lanes/a.json", "runs/prompts/orchestrator.md")), f"factory state left out: {out}"
left = {n: next(f"{k}/{f.relative_to(v).as_posix()}" for k, v in P.items() if v in f.parents) for n, f in enumerate(never)}
assert not set(left.values()) & set(got), f"packed but must never be: {sorted(set(left.values()) & set(got))}"
assert sorted(got) == sorted(set(got) - {"private/private_names.txt"}) and not [k for k in got if "innocent" in k], sorted(got)
assert "roles/a.md" in out and "photo.png" in out and KID not in out and KID_HEB not in out and (os.name == "nt" or "notes/innocent\n" in out), "what is left out is said, never with the name: " + out
direct = {"one": P["private"] / "playlog", "two": P["private"] / "playlog/2026-12-01.json", "three": P["claude"] / "projects/c-work/0a1b.jsonl", "fine": P["config"]}
bad.settings(places=direct); bad.ok("make", bad.dir / "direct.backup"); assert list(packed(bad, bad.dir / "direct.backup")) == ["fine"]
(bad.home / "private_names.txt").unlink(); bad.settings()
bad.refused("make", bad.dir / "blind.backup", says="names list"); assert not (bad.dir / "blind.backup").exists(), "no names list = the child's files cannot be told apart"

# 3. size: file count and size, nothing written
before = tree(pc.dir); out = pc.ok("size")
assert re.match(r"\d+ files, \d+\.\d MB", out) and int(out.split()[0]) == len(packed(pc, arc)) and tree(pc.dir) == before, out

# 4. restore on another machine: every entry goes to its own place there; the settings and key files in use stay as they are
srv = Machine("srv", fill=False); srv.settings(extra="# this machine"); put(srv.home / "backup.key", key + "\n")
srv.ok("restore", arc)
assert all((srv.places[n] / r if r else srv.places[n]).read_bytes() == d for n, _, r in [k.partition("/") for k in got0] for d in [got0["/".join(x for x in (n, r) if x)]]
           if r != "backup.toml") and "# this machine" in (srv.home / "backup.toml").read_text(encoding="utf-8")
put(srv.places["runs"] / "owner_q.json", "newer"); put(srv.places["runs"] / "extra.json", "mine"); was = tree(srv.dir)
srv.refused("restore", arc, says="already holds files"); assert tree(srv.dir) == was, "a refused restore writes nothing"
srv.ok("restore", arc, "--overwrite")
assert (srv.places["runs"] / "owner_q.json").read_text() == '{"open": 2}' and (srv.places["runs"] / "extra.json").read_text() == "mine", "only the archive's files are replaced"
pc.refused("restore", arc, "--to", new, says="already holds files")
srv.settings(places={"runs": srv.dir / "elsewhere"}); srv.refused("restore", arc, says="no place for"); assert not (srv.dir / "elsewhere").exists()

# 5. a wrong key or a damaged archive: one clear line, nothing written
other = Machine("other", fill=False); other.ok("new-key"); there = TMP / "nothing"
other.refused("restore", arc, "--to", there, says="wrong key or damaged archive")
for n, blob in enumerate((raw[:-1], raw + b"x", raw[:60] + bytes([raw[60] ^ 1]) + raw[61:], raw[:20] + bytes([raw[20] ^ 1]) + raw[21:], raw[:-9] + b"123456789", b"", b"not an archive")):
    pc.refused("restore", put(TMP / f"hurt{n}", blob), "--to", there, says="wrong key or damaged archive")
pc.refused("restore", TMP / "no-such-file", "--to", there, says="cannot read"); assert not there.exists()

# 6. the key: never in the archive (also not a copy under another name), the repo or any output; what is not packed is listed with how to make it again
put(pc.places["notes"] / "my-notes.md", f"the key is {key}\n"); arc6 = pc.dir / "out/six.backup"; out = pc.ok("make", arc6)
assert not [f for f, d in packed(pc, arc6).items() if key.encode() in d] and "my-notes.md" in out
assert all(w in out for w in ("private_names.txt", "claude /login", "gh auth login", "new-key")), out
pc.refused("new-key", says="already there"); assert (pc.home / "backup.key").read_text().strip() == key
pc.refused("make", arc6, says="already there")
repo = Machine("repo"); (repo.dir / "checkout/.git").mkdir(); inrepo = repo.dir / "checkout/backup.key"
repo.settings(extra=f"key = {json.dumps(inrepo.as_posix())}"); repo.refused("new-key", says="git checkout"); assert not inrepo.exists()
put(inrepo, key); repo.refused("make", repo.dir / "x.backup", says="git checkout")
if os.name != "nt": assert (pc.home / "backup.key").stat().st_mode & 0o077 == 0 and arc.stat().st_mode & 0o077 == 0, "only the owner can read them"

# 7. settings that cannot work: one line, no archive
bare = Machine("bare"); bare.refused("make", bare.dir / "x", says="no readable key"); bare.ok("new-key")
bare.settings(places={"gone": bare.dir / "gone"}); bare.refused("make", bare.dir / "x", says="does not exist")
(bare.home / "backup.toml").unlink(); bare.refused("make", bare.dir / "x", says="backup.example.toml"); assert not (bare.dir / "x").exists()

# 8. the example settings file is valid and names every group of the list
import tomllib
ex = tomllib.loads((TOOL.parent / "backup.example.toml").read_text(encoding="utf-8"))
assert set(ex["pack"]) == {"runs", "private", "config", "handoff", "reports", "claude"}, ex
assert key not in "".join(OUTPUTS), "the key was printed"

print("test_backup: ok")
