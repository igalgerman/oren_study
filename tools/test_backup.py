"""#5316 tools/backup/backup.py through its command line, on made-up folders only (no real private folder is read).
Run: python3 tools/test_backup.py"""
import io, json, os, re, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "backup" / "backup.py"
KID = "Dummykid"                                             # a made-up name
KID_HEB = "\u05d3\u05de\u05d9\u05d9\u05dc\u05d3"             # a made-up Hebrew name
TMP = Path(tempfile.mkdtemp(prefix="backup-test-"))
OUTPUTS = []                                                 # everything the tool ever printed: no key may be in it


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
        self.key = TMP / "usb" / f"{name}.pem"              # the private key: off the machine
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
    d = TMP / f"{name}-{len(OUTPUTS)}"; m.ok("restore", archive, "--key", m.key, "--to", d); return tree(d)


# #6459: size uses the same selection as make for runner logs.
logs = Machine("run-logs", fill=False)
logs.settings(places={"runs": logs.places["runs"]})
run_text = {
    71: rf"checkout at C:\work\n{KID} while starting",
    72: f"running {KID}-worker-helper",
    73: f"running /work/{KID}-worker, then {KID} arrived.",
    74: '{"sid":"fixture","dur_s":1}',
    75: f"running /work/{KID}-worker/",
    76: f"said hello to {KID}.",
    77: json.dumps({"message": f"Note.\n{KID} arrived."}),
    78: json.dumps({"message": f"saved C:/work/out.txt\n{KID} cried today"}),
    79: json.dumps({"message": json.dumps({"message": f"Note\n{KID} arrived"})}),
    80: json.dumps({"message": f"saved C:\\work\\out.txt\n{KID} arrived"}),
}
for issue, content in run_text.items():
    put(logs.places["runs"] / f"{issue}/run.log", content)
out = logs.ok("size")
assert out.startswith("3 files, ") and all(f"runs/{n}/run.log" in out for n in (73, 74, 76, 77, 78, 79, 80)), out
assert all(f"runs/{n}/run.log" not in out for n in (71, 72, 75)), out
counts = logs.ok("size", "--counts")
kept_bytes = sum(len(run_text[n].encode("utf-8")) for n in (71, 72, 75))
assert f"runs: packed 3 files, {kept_bytes} bytes" in counts.splitlines(), counts


# 1. make -> one encrypted file; restore --to an empty folder tree -> identical files
pc = Machine("pc")
pc.ok("new-key", pc.key)
key = pc.key.read_text(encoding="utf-8"); BODY = "".join(key.split("-----")[2].split())      # the private key without its BEGIN / END lines
arc = pc.dir / "out" / "factory.backup"; arc.parent.mkdir()
pc.ok("make", arc)
raw = arc.read_bytes()
assert b"SECRET-PEM-TEXT" not in raw and b"app.pem" not in raw and b"owner_q" not in raw, "contents and names are encrypted"
new = TMP / "new"; (new / "runs" / "77").mkdir(parents=True)      # folders without files are still an empty tree
pc.ok("restore", arc, "--key", pc.key, "--to", new)
got0 = got = tree(new)
for f in ("runs/owner_q.json", "runs/77/run.log", "private/roles/inspector-private.md", "private/app.pem", "notes/10-owner-load.md",
          "claude/settings.json", "claude/projects/c-work/memory/MEMORY.md", "config"):
    name, _, rel = f.partition("/")
    assert got.get(f) == (pc.places[name] / rel if rel else pc.places[name]).read_bytes(), f"{f} is not identical"

# #6615: the PC CLI takes sealed bytes over SSH and opens them entirely in memory.
import contextlib, stat
from unittest.mock import patch

sys.path.insert(0, str(TOOL.parent))
import drive

empty_pc = TMP / "restore-check-pc"
empty_pc.mkdir()
name = "factory-backup-20261229T200000Z.bin"
meta = {"name": name, "files": len(got0), "bytes": sum(len(data) for data in got0.values()), "sealed_bytes": len(raw)}

checking = False
def forbid_disk_writes(event, args):
    if checking and event == "open":
        path, _, flags = args
        if not isinstance(path, int) or stat.S_ISREG(os.fstat(path).st_mode):
            assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC), path
        if isinstance(path, (str, bytes)):
            assert Path(os.fsdecode(path)).name not in ("backup.toml", "drive_token.json"), path
    if checking:
        assert event not in ("os.mkdir", "os.rename"), event

sys.addaudithook(forbid_disk_writes)
real_run = subprocess.run
def drill(local_key, payload=raw, metadata=meta, ssh_status=0, source=True):
    calls = []
    def ssh_only(cmd, **kwargs):
        if cmd[0] != "ssh":
            return real_run(cmd, **kwargs)
        calls.append(cmd)
        assert cmd == ["ssh", "-T", "-a", "-x", "factory", "python3 -B factory/a/tools/backup/drive.py export-test-copy"]
        assert kwargs == {"stdin": subprocess.DEVNULL, "capture_output": True,
                          "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        sent = b" ".join(map(os.fsencode, cmd))
        assert os.fsencode(local_key) not in sent and Path(local_key).read_bytes() not in sent
        return subprocess.CompletedProcess(cmd, ssh_status, json.dumps(metadata).encode("ascii") + b"\n" + payload, b"")
    out, err = io.StringIO(), io.StringIO()
    args = ["test-restore", "--key", str(local_key)]
    if source: args += ["--from", "factory"]
    global checking
    with patch.object(drive.scrub, "HOME", empty_pc), patch.object(subprocess, "run", ssh_only), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        checking = True
        try: rc = drive.main(args)
        finally: checking = False
    assert len(calls) == (str(local_key) != "-"), calls
    assert list(empty_pc.iterdir()) == []
    lines = (out.getvalue() + err.getvalue()).splitlines()
    assert len(lines) == 1 and "app.pem" not in lines[0] and "SECRET-PEM-TEXT" not in lines[0], lines
    return rc, lines[0]

result = drill(pc.key)
assert result == (0, f"{name}: {meta['files']} files, {meta['bytes']} bytes read; match recorded totals"), result
rc, line = drill(pc.key, metadata=dict(meta, bytes=meta["bytes"] + 1))
assert rc == 1 and "do not match" in line, (rc, line)
wrong_key = TMP / "usb" / "wrong.pem"
put(wrong_key, real_run(["openssl", "genpkey", "-algorithm", "RSA"], capture_output=True, check=True).stdout)
for local_key, payload, status, message in (
    (wrong_key, raw, 0, "wrong key"),
    (pc.key, raw[:-1] + bytes([raw[-1] ^ 1]), 0, "damaged archive"),
    (pc.key, raw[:-1], 0, "transfer was cut off"),
    (pc.key, raw[:-1], 255, "transfer was cut off"),
):
    rc, line = drill(local_key, payload, ssh_status=status)
    assert rc == 1 and message in line, (rc, line)
rc, line = drill("-", source=False)
assert rc == 1 and "test-restore --key KEY_FILE --from factory" in line, (rc, line)

# 2. the play log, anything about the child and session transcripts are never packed, even when an entry covers them or points straight at them
bad = Machine("bad"); bad.ok("new-key", bad.key); P = bad.places
EVENTS = '[{"k": "ans", "sid": "s1", "t": 1, "ok": 1}]'
TALK = '{"type": "user", "sessionId": "a", "message": {"role": "user", "content": "hi"}}\n'
never = [put(P["private"] / f, t) for f, t in {
    "playlog/2026-12-01.json": EVENTS, "play/log.jsonl": "x", "play-review/2026-12-01.md": "x", "game_health/page.json": "{}", "digest/2026-12-01.txt": "x",
    "reports/game-retro-2026-12-01.md": "x", "family-vault/a.md": "x", "dbexport/1/export.sql": "x", "diag.key": "k", "old/private_names.txt.bak": "x",
    "renamed/monday.json": EVENTS, "renamed/chat.txt": TALK, "roles/a.md": f"{KID} was happy today", "roles/d.md": KID_HEB[0] + "\u05b8" + KID_HEB[1:], "roles/b.json": json.dumps({"q": f"line\n{KID_HEB}"}),
    "roles/c.md": f"line one {KID_HEB}".encode("utf-16"), f"roles/{KID}_week.md": "x", "roles/photo.png": b"\x89PNG\x00\xff\xfe"}.items()]
never += [put(P["runs"] / f, "x") for f in ("77/worker1.log", "77/review2.log", "77/worker1.screen.txt", "game_health_weekly.json", "shots/a.txt")]
never += [put(P["runs"] / f, "x") for f in ("77/worker1.out", "77/review1.out", "77/test1.out", "77/rereview.out", "codex/77-1201-101500/result.json", "codex/77-1201-101500/stderr.txt")]
CODEX = '{"type":"thread.started","thread_id":"t"}\n{"type":"item.completed","item":{"type":"agent_message","text":"hi"}}\n'       # what `codex exec --json` prints
never += [put(P["runs"] / "codex/77-1201-101500/events.jsonl", CODEX), put(P["notes"] / "kept.jsonl", CODEX), put(P["notes"] / "turn.txt", '{"type": "turn.completed", "usage": {}}'),
          put(P["notes"] / "rollout.jsonl", '{"type": "session_meta", "payload": {}}')]
put(P["runs"] / "journal/events.jsonl", '{"id": "1", "kind": "merge", "type": "pr.merged"}\n'); put(P["runs"] / "codex/sessions/77.json", '{"thread": "t"}')      # factory state with a like name
never += [put(P["claude"] / f, TALK) for f in ("projects/c-work/0a1b.jsonl", "projects/c-work/0a1b/subagents/x.jsonl", "history.jsonl", "todos/a.json")]
never += [put(P["claude"] / ".credentials.json", '{"t": 1}')]
never += [put(P["runs"] / "gh_etag/0a1b.json", '{"etag": "x", "out": "[]"}')]      # #5758: a cache of GitHub answers, thousands of files
# Claude names a memory folder after the checkout path, so it can carry the project's name; the files in it are still checked
SLUGS = [f"C--work-{KID}-study-a", f"-home-user-{KID.lower()}-study", f"C--Users-{KID}-work-x"]
memory = [f"claude/projects/{s}/memory/{f}" for s in SLUGS for f in ("MEMORY.md", "sub/lanes.md")]
for f in memory: put(bad.dir / "user" / f.replace("claude", ".claude", 1), "- the kid has a new lane rule\n")
for s in SLUGS: never += [put(P["claude"] / "projects" / s / f, t) for f, t in {"0a1b.jsonl": TALK, "memory/said.md": f"{KID} was happy", f"memory/{KID}_week.md": "x"}.items()]
never += [put(P["notes"] / f"projects/{SLUGS[0]}/a.md", "x")]       # only Claude's own folder, not any `projects`
n = KID.lower()                                              # the project carries the same name: window, task and folder names are factory state, not the child
ours = [put(P["runs"] / "tabs.json", json.dumps({"space": n, "where": f"{n} / issue-12", "task": f"{KID} beatcheck", "cwd": f"C:/work/{KID}_study"})),
        put(P["runs"] / f"{n}-lanes/a.json", "{}"), put(P["runs"] / "prompts/orchestrator.md", f"You run the {KID} game backlog in space {n}. Open the {KID} lanes.")]
never += [put(P["runs"] / "names.json", json.dumps({"who": KID})), put(P["runs"] / "said.md", f"{n} liked the {KID} game a lot"), put(P["notes"] / f"{n}-week.md", "x")]
if os.name != "nt": os.symlink(P["private"] / "playlog", P["notes"] / "innocent"); os.symlink(P["private"] / "playlog/2026-12-01.json", P["notes"] / "innocent.json")
arc2 = bad.dir / "all.backup"; out = bad.ok("make", arc2); got = packed(bad, arc2)
assert "runs/77/run.log" in got and "private/app.pem" in got and "claude/projects/c-work/memory/MEMORY.md" in got, sorted(got)
assert all(k in got for k in ("runs/tabs.json", f"runs/{n}-lanes/a.json", "runs/prompts/orchestrator.md")), f"factory state left out: {out}"
assert "runs/journal/events.jsonl" in got and "runs/codex/sessions/77.json" in got, f"factory state left out: {out}"
assert set(memory) <= set(got) and "claude/projects/*/memory/said.md" in out and "claude/projects/*/memory/MEMORY.md" in out, f"Claude memory: {sorted(set(memory) - set(got))} {out}"
left = {n: next(f"{k}/{f.relative_to(v).as_posix()}" for k, v in P.items() if v in f.parents) for n, f in enumerate(never)}
assert not set(left.values()) & set(got), f"packed but must never be: {sorted(set(left.values()) & set(got))}"
assert sorted(got) == sorted(set(got) - {"private/private_names.txt"}) and not [k for k in got if "innocent" in k], sorted(got)
assert "left out, a cache of GitHub answers" in out, out
assert "roles/a.md" in out and "photo.png" in out and KID not in out and KID_HEB not in out and (os.name == "nt" or "notes/innocent\n" in out), "what is left out is said, never with the name: " + out
direct = {"one": P["private"] / "playlog", "two": P["private"] / "playlog/2026-12-01.json", "three": P["claude"] / "projects/c-work/0a1b.jsonl", "fine": P["config"]}
bad.settings(places=direct); bad.ok("make", bad.dir / "direct.backup"); assert list(packed(bad, bad.dir / "direct.backup")) == ["fine"]
for n, (top, rel) in enumerate({P["claude"].parent: ".claude/projects/", P["claude"] / "projects": "", P["claude"] / "projects" / SLUGS[0]: None}.items()):      # the same from an entry above or below .claude
    bad.settings(places={"mem": top}); bad.ok("make", bad.dir / f"mem{n}.backup"); got = packed(bad, bad.dir / f"mem{n}.backup")
    assert {f"mem/{'' if rel is None else rel + SLUGS[0] + '/'}memory/{f}" for f in ("MEMORY.md", "sub/lanes.md")} <= set(got) and not [f for f in got if "said" in f or "_week" in f or f.endswith(".jsonl")], sorted(got)
put(P["private"] / "playlog/sums/a.txt", "x"); bad.settings(places={"sums": P["private"] / "playlog/sums", "fine": P["config"]}); bad.ok("make", bad.dir / "sums.backup")
assert list(packed(bad, bad.dir / "sums.backup")) == ["fine"], "a list entry inside the play log is still the play log"
(bad.home / "private_names.txt").unlink(); bad.settings()
bad.refused("make", bad.dir / "blind.backup", says="names list"); assert not (bad.dir / "blind.backup").exists(), "no names list = the child's files cannot be told apart"

# 2b. only the listed entry and what is under it is checked for such names, not the machine's folders above it; an archive with no files is refused
up = Machine("family/kid/pc"); up.ok("new-key", up.key); up.ok("make", up.dir / "a.backup"); got = packed(up, up.dir / "a.backup")
assert {"runs/owner_q.json", "private/app.pem", "notes/10-owner-load.md", "config"} <= set(got), sorted(got)
up.settings(places={"kid": put(up.dir / "kid/a.md", "x").parent, "config": put(up.dir / "kid/playlog.toml", "x")})      # its own `config`: no real checkout is read
up.refused("make", up.dir / "none.backup", says="nothing to pack"); assert not (up.dir / "none.backup").exists()

# 2c. a text that speaks of the kid without the name is packed (only a person can tell) and is listed for a look, by `size` too
up.settings(); about = {"runs/note.md": "The kid liked it", "notes/b.md": "we saw that my child is tired", "private/roles/c.json": json.dumps({"q": "\u05dc\u05d9\u05dc\u05d3 \u05d4\u05d9\u05d4"})}
for f, t in about.items(): n0, _, rel = f.partition("/"); put(up.places[n0] / rel, t)
put(up.places["notes"] / "plain.md", "a childish kidney"); out = up.ok("size"); look = out.partition("PACKED")[2].partition("not in the archive")[0]
assert ": 3 files" in look and all(f"  {f}\n" in look for f in about) and "plain.md" not in out and "PACKED" not in pc.ok("size"), out

# 2d. #5604: the files of the one named list (shared with switch.py) skip the name check and no other one
ok = Machine("ok"); ok.ok("new-key", ok.key); work = ok.dir / "work"; queue = work / "executor_queue.md"
put(ok.dir / "checkout/config.toml", f"main_checkout = {json.dumps((work / 'a').as_posix())}\nexecutor_queue = {json.dumps(queue.as_posix())}\n")
project = "claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", str(work))
def at(arc): return ok.dir / "user" / arc.replace("claude", ".claude", 1) if arc.startswith("claude/") else ok.places["runs"] / arc.partition("/")[2] if arc.startswith("runs/") else queue
listed = ["executor_queue", "runs/owner_todo.json", f"{project}-a/memory/no-remotetrigger.md", f"{project}/memory/MEMORY.md", f"{project}/memory/talk-in-english.md"]
unlisted = ["runs/owner_round.json", f"{project}-a/memory/MEMORY.md", f"{project}/memory/no-remotetrigger.md", f"{project}-b/memory/no-remotetrigger.md"]
def look(text):
    for arc in listed + unlisted: put(at(arc), text)
    a = ok.dir / f"{len(OUTPUTS)}.backup"; ok.ok("make", a); return set(packed(ok, a))
assert "executor_queue" not in (ok.home / "backup.toml").read_text(), "the queue needs no line in the settings file"
got = look(f"{KID} was here")
assert set(listed) <= got and not set(unlisted) & got, got                # a listed file with the name is packed; an unlisted one stays out
assert not set(listed) & look(f"{KID}: ghp_{'x' * 30}"), "a listed file with a secret shape stays out"
assert not set(listed) & look('{"k": "ans", "sid": "s1", "t": 1}'), "play data in a listed file stays out"
# the archive holds the queue; a machine whose settings do not name it: a clear line, nothing written, and --to works (#5260)
put(queue, "next: lane 3\n"); qa = ok.dir / "queue.backup"; ok.ok("make", qa); noq = Machine("noq", fill=False); noq.places["claude"].mkdir(parents=True); put(noq.dir / "checkout/config.toml", "x = 1\n"); was = tree(noq.dir)
noq.refused("restore", qa, "--key", ok.key, says="no place for `executor_queue`"); assert tree(noq.dir) == was
noq.ok("restore", qa, "--key", ok.key, "--to", noq.dir / "there"); assert (noq.dir / "there/executor_queue").is_file()
queue.unlink(); ok.ok("size")                                             # no queue yet: the backup still works
put(noq.dir / "checkout/config.toml", f"executor_queue = {json.dumps((noq.dir / 'new_queue.md').as_posix())}\n")
noq.ok("restore", qa, "--key", ok.key); assert (noq.dir / "new_queue.md").is_file(), "the queue of the runner's settings has its place also before the file is there"
ok.settings(places={**ok.places, "executor_queue": queue})
without_queue = ok.dir / "without-queue.backup"
rc, out, err = ok.run("make", without_queue)
assert rc == 0 and "executor_queue: missing file, skipped" in err, (rc, out, err)
assert "executor_queue" not in packed(ok, without_queue)

ok.settings(places={**ok.places, "public_key": ok.dir / "old-key.pub"})
rc, out, err = ok.run("size")
assert rc == 0 and "ignoring public_key under [pack]" in err, (rc, out, err)
ok.settings()


# 3. size: file count and size, nothing written
before = tree(pc.dir); out = pc.ok("size")
assert re.match(r"\d+ files, \d+\.\d MB", out) and int(out.split()[0]) == len(packed(pc, arc)) and tree(pc.dir) == before, out

# 3a. #6460: `size --counts` gives counts and bytes per entry and per reason left out, without one file name
put(pc.places["runs"] / "78/worker1.log", "x" * 700); before = tree(pc.dir); out = pc.ok("size", "--counts")
pc.ok("make", TMP / "counts.bin"); kept = packed(pc, TMP / "counts.bin")
assert f"runs: packed {sum(a.startswith('runs/') for a in kept)} files, {sum(len(v) for a, v in kept.items() if a.startswith('runs/'))} bytes" in out.splitlines(), out
assert f"runs: left out, session transcripts and session data: 1 files, 700 bytes" in out.splitlines(), out
assert not [a for a in [*kept, "runs/78/worker1.log"] if "/" in a and a.split("/")[-1] in out] and tree(pc.dir) == before, out
(pc.places["runs"] / "78/worker1.log").unlink()

# 3b. #5604: `size` says where it is while it works (stderr; the result stays on stdout), and why it is slow; never with the name
put(pc.places["notes"] / f"{KID}_big.md", "x" * 50); rc, out, err = pc.run("size"); assert rc == 0 and re.match(r"\d+ files, ", out), (rc, out, err)
for name in pc.places: assert f"size: {name}: listing" in err and re.search(rf"size: {name}: \d+ files, \d+\.\d MB read, \d+ s\n", err), (name, err)
assert KID not in err
sys.path.insert(0, str(TOOL.parent)); import backup, scrub
said, real = [], (backup.EVERY_S, backup.BIG_B, scrub.names)
backup.EVERY_S, backup.BIG_B, scrub.names = 0, 5, lambda: [KID]
try:
    files, left = backup.collect({"notes": pc.places["notes"]}, say=said.append, keep=backup.summary)
    text = "\n".join(said)
    assert "size: notes: listing, 2 files so far" in text and re.search(r"size: notes: 0 of 2 files checked, \d+\.\d MB read, \d+ s; at notes/", text) and "size: notes: 1 of 2 files checked" in text, text      # a file is named before it is checked (#5260)
    assert "is 0.0 MB: it is read whole and searched" in text and KID not in text, text
    assert all(type(x) is int and type(ask) is bool for _, _, (x, ask) in files), "`size` does not keep the bytes of every file in memory"
    # only the names that get printed are looked at: the check of one name is slow, and thousands of files can be left out
    seen, real_shown = [], backup.shown
    backup.shown = lambda a, n: (seen.append(a), real_shown(a, n))[1]
    try: backup.report([], [("why", f"runs/{n}") for n in range(500)])
    finally: backup.shown = real_shown
    assert len(seen) == backup.SHOW, len(seen)
finally: backup.EVERY_S, backup.BIG_B, scrub.names = real
(pc.places["notes"] / f"{KID}_big.md").unlink()

# 3c. #5260: a folder that cannot be listed is said as left out, the rest is still packed; the size line of `connect` speaks while a big folder is listed
shut = pc.places["notes"] / "shut"; put(shut / "a.md", "x"); real_scan = os.scandir
def no_scan(p="."):
    if Path(p) in blocked: raise PermissionError(13, "Permission denied", str(p))
    return real_scan(p)
scrub.names = lambda: [KID]; os.scandir = no_scan
try:
    blocked = [shut]; files, left = backup.collect({"notes": pc.places["notes"]})
    assert [a for a, _, _ in files] == ["notes/10-owner-load.md"] and left == [(backup.NOT_LISTED, "notes/shut")], (files, left)
    blocked = [pc.places["notes"]]; assert backup.collect({"notes": pc.places["notes"]}) == ([], [(backup.NOT_LISTED, "notes")])
finally: os.scandir, scrub.names = real_scan, real[2]
shutil.rmtree(shut)
for n in range(3): put(TMP / f"many/{n}/a.txt", "x")
said, scrub.names, backup.STEP = [], lambda: [KID], 2
try: assert backup.listed_bytes({"many": TMP / "many"}, said.append) == 3 and said[0] == "  many: listing, 2 files so far", said
finally: scrub.names, backup.STEP = real[2], 1000

# 4. restore on another machine: every entry goes to its own place there; the settings file in use stays as it is; no key of its own is needed
srv = Machine("srv", fill=False); srv.settings(extra="# this machine")
srv.ok("restore", arc, "--key", pc.key)
assert all((srv.places[n] / r if r else srv.places[n]).read_bytes() == d for n, _, r in [k.partition("/") for k in got0] for d in [got0["/".join(x for x in (n, r) if x)]]
           if r != "backup.toml") and "# this machine" in (srv.home / "backup.toml").read_text(encoding="utf-8")
put(srv.places["runs"] / "owner_q.json", "newer"); put(srv.places["runs"] / "extra.json", "mine"); was = tree(srv.dir)
srv.refused("restore", arc, "--key", pc.key, says="already holds files"); assert tree(srv.dir) == was, "a refused restore writes nothing"
srv.ok("restore", arc, "--key", pc.key, "--overwrite")
assert (srv.places["runs"] / "owner_q.json").read_text() == '{"open": 2}' and (srv.places["runs"] / "extra.json").read_text() == "mine", "only the archive's files are replaced"
pc.refused("restore", arc, "--key", pc.key, "--to", new, says="already holds files")
srv.settings(places={"runs": srv.dir / "elsewhere"}); srv.refused("restore", arc, "--key", pc.key, says="no place for"); assert not (srv.dir / "elsewhere").exists()

# 5. a wrong key or a damaged archive: one clear line, nothing written
other = Machine("other", fill=False); other.ok("new-key", other.key); there = TMP / "nothing"; BAD = "wrong key or damaged archive"
other.refused("restore", arc, "--key", other.key, "--to", there, says=BAD)
flip = lambda i: raw[:i] + bytes([raw[i] ^ 1]) + raw[i + 1:]
n0 = len(b"factory-backup-1\n"); n1 = n0 + 2 + int.from_bytes(raw[n0:n0 + 2], "big")       # the locked key ends at n1, the HMAC at n1 + 32
for n, blob in enumerate((raw[:-1], raw + b"x", flip(3), flip(n0), flip(n0 + 1), flip(n0 + 50), flip(n1), flip(n1 + 40), raw[:-9] + b"123456789", raw[:n0], raw[:n1], b"", b"not an archive")):
    pc.refused("restore", put(TMP / f"hurt{n}", blob), "--key", pc.key, "--to", there, says=BAD)
pc.refused("restore", put(TMP / "not-tar", backup.seal(pc.home / "backup.pub", b"sealed, but no tar.gz")), "--key", pc.key, "--to", there, says="not a backup")      # #5260
pc.refused("restore", put(TMP / "cut-tar", backup.seal(pc.home / "backup.pub", __import__("gzip").compress(os.urandom(9000))[:-3000])), "--key", pc.key, "--to", there, says="not a backup")
pc.refused("restore", TMP / "no-such-file", "--key", pc.key, "--to", there, says="cannot read")
pc.refused("restore", arc, "--key", TMP / "no-such-key", "--to", there, says="cannot read the private key"); assert not there.exists()

# 6. the machine that makes the backup holds no recovery key: `make` needs only the public key, nothing on the machine opens the archive, only the private key does
assert (pc.home / "backup.pub").read_text(encoding="utf-8").startswith("-----BEGIN PUBLIC KEY-----") and not (pc.home / "backup.key").exists()
away = TMP / "safe.pem"; shutil.move(pc.key, away)
arc6 = pc.dir / "out/six.backup"; pc.ok("make", arc6)
assert not [f for f, d in tree(pc.dir).items() if BODY[:200].encode() in b"".join(d.split())], "the private key is on the machine"
for f in [f for f in pc.dir.rglob("*") if f.is_file()]: pc.refused("restore", arc6, "--key", f, "--to", there, says=BAD)
rc, out, err = pc.run("restore", arc6, "--to", there); assert rc == 2 and "--key" in err and not there.exists(), "restore asks for the private key"
pc.key = away; assert packed(pc, arc6) == got0 | {"private/backup.pub": (pc.home / "backup.pub").read_bytes()} and arc6.read_bytes()[n0:n1] != raw[n0:n1], "a new random key per archive"
# a copy of the private key that lies on the machine is left out in every shape; the GitHub App key and the public key are not it
lines = key.split("-----")[2].split()
copies = {"plain.md": f"the key is\n{key}\n", "bare.txt": BODY, "one.json": json.dumps({"k": key}), "quoted.md": "\n".join("> " + x for x in lines), "wide.txt": key.encode("utf-16")}
for f, t in copies.items(): put(pc.places["notes"] / f, t)
app = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA"], capture_output=True, check=True).stdout; put(pc.home / "app2.pem", app)
arc7 = pc.dir / "out/seven.backup"; out = pc.ok("make", arc7); got = packed(pc, arc7)
assert "holds the backup's private key: 5 files" in out and all(f"notes/{f}\n" in out and f"notes/{f}" not in got for f in copies) and got["private/app2.pem"] == app, out
assert all(w in out for w in ("private_names.txt", "claude /login", "gh auth login", "new-key")), out
pc.refused("make", arc7, says="already there")
# new-key: never over an old pair, never inside a git checkout or the private folder
pub = (pc.home / "backup.pub").read_bytes(); pc.refused("new-key", TMP / "usb/again.pem", says="already there"); assert (pc.home / "backup.pub").read_bytes() == pub and not (TMP / "usb/again.pem").exists()
repo = Machine("repo"); (repo.dir / "checkout/.git").mkdir(); was = tree(repo.dir)
repo.refused("new-key", repo.dir / "checkout/k.pem", says="git checkout"); repo.refused("new-key", repo.home / "sub/k.pem", says="private folder"); repo.refused("new-key", away, says="already there")
assert tree(repo.dir) == was and away.read_text(encoding="utf-8") == key
if os.name != "nt": assert all(f.stat().st_mode & 0o077 == 0 for f in (away, arc)), "only the owner can read them"

# 6b. anyone with the public key can make an archive, so a path that leaves its place is refused, also in an archive that opens
sys.path.insert(0, str(TOOL.parent)); import backup
for n, (name, kind) in enumerate({"runs/../../x": tarfile.REGTYPE, f"runs/{TMP.as_posix()}/evil": tarfile.REGTYPE, "../x": tarfile.REGTYPE, "/x": tarfile.REGTYPE, "runs/link": tarfile.SYMTYPE}.items()):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t: i = tarfile.TarInfo(name); i.type = kind; i.linkname = "x"; t.addfile(i, io.BytesIO())
    pc.refused("restore", put(TMP / f"evil{n}", backup.seal(pc.home / "backup.pub", buf.getvalue())), "--key", pc.key, "--to", there, says="unsafe path")
assert not there.exists() and not (TMP / "evil").exists()

# 6c. #5493: the scan is fast enough for a daily run and leaves out the same files: it says what the full scrub over the whole text says
import random, scrub
NAMES = [KID, KID_HEB, "Dummy Two", "Al", "\u05d2\u05bc\u05d3 \u05d8", "\u05d6\u05d7\u05be\u05db\u05dc"]      # two with nikud / a maqaf and no plain form in the list (#5260)
assert all(backup.names_child(f"line\nsaid {n} today", [n]) for n in NAMES)
def slow(text):
    t = backup._less_project(re.sub(r'\\+[nrtbf/]', " ", backup.plain(text)).replace('\\"', '"'), NAMES, backup.PROJECT)
    return any(scrub.scrub(x, NAMES) != x for x in (t, backup.NIKUD.sub("", t)))
heb = KID_HEB
PIECES = [KID, KID.upper(), KID.lower() + "'s", "Dummy", "Two", "al", "also", "x", "_", "-", ".", "/", " ", "\n", "\\n", '\\"', "'", '"', "`", "://", "lanes", "game", "the ", "space ",
          heb, NAMES[4], NAMES[5], heb[0] + "\u05b8" + heb[1:], "\u05dc", "\u05d5\u05dc", "\u05e9\u05dc", "\u05e9\u05dc ", "\u05b8", json.dumps(heb)[1:-1], "\u0130", "\u017f", "\u05e9\u05dc\u05d5\u05dd"]
rnd = random.Random(5493); hits = 0
for n in range(6000):
    text = "".join(rnd.choice(PIECES) for _ in range(rnd.randint(1, 8))); want = slow(text); hits += want
    assert backup.names_child(text, NAMES) is want, (ascii(text), want)
assert 500 < hits < 5500, hits
big = ("2026-12-23 lane 3: started a worker, checks green \u05d1\u05d3\u05d9\u05e7\u05d4 \"state\": \"ok\"\\n next\n" * 40000)
def scrubbed(text):
    """names_child(text) -> (its answer, every text it gave to a slow name pattern). Counts text, not seconds: a busy runner cannot break it (#5550)."""
    seen = []; real = scrub.scrub, backup._less_project
    scrub.scrub = lambda t, *a: (seen.append(t), real[0](t, *a))[1]
    backup._less_project = lambda t, *a: (seen.append(t), real[1](t, *a))[1]
    try: return backup.names_child(text, NAMES), seen
    finally: scrub.scrub, backup._less_project = real
line = f"one line about {KID}"
for text, want in ((big, False), (big + line + "\n", True)):        # a name far into a long file must not bring the slow pass back
    got, seen = scrubbed(text)
    assert got is want and seen and max(map(len, seen)) <= len(line), f"the slow name patterns got {max(map(len, seen), default=0)} of {len(text)} characters"

# 6c2. #6460 fix round: factory identifiers (name-factoryword) are not the child, also after #6353; the name itself still is, and the public-text check stays as it was
for ident in ("study-bot[bot]", "study", "Study-a", "game.pages.dev", "game-voice1", "lanes", "pregen-nikud", "workers", "voicecheck", "model", "inspector",
              "inbox", "orchestrator", "dayq", "executor", "console", "audio-v2", "tasks", "runner", "questions", "page-v1", "deploy-smoke", "world-v1", "logkey-check", "home"):
    for who in (KID, KID.lower()):
        assert not backup.names_child(f'run by {who}-{ident} today', NAMES), ident
MORE = ("news", "dot", "skipped", "question", "merges", "todo", "alarms")         # #6460 fix round 2
for word in MORE:
    for who in (KID, KID.lower()):
        assert not backup.names_child(f'run by {who}-{word} today', NAMES), word
    for text in (f"{KID}-{word} and {KID} played", f"{KID}-{word}, {KID}-recommended", f"{KID}-{word}x"):
        assert backup.names_child(text, NAMES), text
    assert scrub.scrub(f"{KID}-{word}", NAMES) == f"the kid-{word}", "public text: unchanged"
for text in (KID, f"{KID} said",f"{KID}-recommended", f"{KID}-gamer", f"{KID}-studying", f"{KID}'s game", f"{KID}-study-bot and {KID} played", f"the game of {KID}-and-friends", KID_HEB):
    assert backup.names_child(text, NAMES), text
for ident in ("study-bot", "game"):
    assert scrub.scrub(f"{KID}-{ident}", NAMES) == f"the kid-{ident}", "public text: unchanged"
fac = Machine("factory"); fac.ok("new-key", fac.key); put(fac.places["notes"] / "bot.md", f"posted by {KID.lower()}-study-bot\n"); put(fac.places["notes"] / "about.md", f"{KID}-recommended\n")
for word in MORE:
    put(fac.places["notes"] / f"w-{word}.md", f"run by {KID}-{word}\n")
put(fac.places["notes"] / "mixed.md", f"{KID}-news and {KID}-recommended\n")
fac.ok("make", TMP / "factory.enc"); got = TMP / "factory-out"; fac.ok("restore", TMP / "factory.enc", "--key", fac.key, "--to", got)
assert "notes/bot.md" in tree(got) and not {"notes/about.md", "notes/mixed.md"} & set(tree(got)), sorted(tree(got))
assert {f"notes/w-{word}.md" for word in MORE} <= set(tree(got)), sorted(tree(got))

# 6d. #5260: `new-key` is the owner's first command, so it needs no settings file; it says where to keep the key
first = Machine("first", fill=False); (first.home / "backup.toml").unlink(); out = first.ok("new-key", first.key)
assert first.key.is_file() and (first.home / "backup.pub").is_file() and "Google Drive" in out and "never left on this machine or in the repo" in out, out

# 7. settings that cannot work: one line, no archive
bare = Machine("bare"); bare.refused("make", bare.dir / "x", says="run `new-key`"); bare.ok("new-key", bare.key)
bare.settings(places={"gone": bare.dir / "gone"}); bare.refused("make", bare.dir / "x", says="does not exist")
was = (bare.home / "backup.pub").read_bytes(); put(bare.home / "backup.pub", "junk"); bare.settings(); bare.refused("make", bare.dir / "x", says="is not a public key"); put(bare.home / "backup.pub", was)
(bare.home / "backup.toml").unlink(); bare.refused("make", bare.dir / "x", says="backup.example.toml"); assert not (bare.dir / "x").exists()

# 8. the example settings file is valid and names every group of the list
import tomllib
ex = tomllib.loads((TOOL.parent / "backup.example.toml").read_text(encoding="utf-8"))
assert set(ex["pack"]) == {"runs", "private", "config", "handoff", "reports", "claude"}, ex
said = "".join("".join(OUTPUTS).split()); assert not [x for x in lines if x in said], "the private key was printed"

print("test_backup: ok")
