"""#5229 log rotation in the disk tick: above the size limit the old lines go to a compressed archive (nothing lost), the live file keeps the 48 h tail;
a failed rotation leaves the log as it was and never stops the tick. Run: python3 tools/runner/test_log_rotate.py"""
import gzip, json, os, tempfile, time; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import diskwatch as D

NOW = time.time()
CFG = {"log_rotate_mb": 0.01}      # 10 kB

def stamp(hours_ago): return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW - hours_ago * 3600))
def text_log(rows): return "".join(f"{stamp(h)} {msg}\n" for h, msg in rows)
def epoch_log(rows): return "".join(f"{NOW - h * 3600:.0f} {msg}\n" for h, msg in rows)
def timing_log(rows): return "".join(json.dumps({"at": NOW - h * 3600, "sample": msg}) + "\n" for h, msg in rows)
def archived(p): return b"".join(gzip.decompress(a.read_bytes()) for a in sorted(p.parent.glob(p.name + ".*.gz")))
def run(d, logs=None):
    said = []
    D.tick(free_gb=100, cfg=CFG, path=d / "disk.json", log=said.append, notify=said.append)
    return said

# the tick rotates each registered log: old lines compressed, the 48 h tail stays live, nothing is lost
d = Path(tempfile.mkdtemp())
old = [(100 - i * 0.01, f"old {i} " + "x" * 80) for i in range(300)]
new = [(47, "new first"), (1, "new last")]
whole = {}
for name, make in (("runner.log", text_log), ("watchdog.log", text_log), ("gh_stale.log", epoch_log), ("gh_miss.log", epoch_log), ("file-timing.jsonl", timing_log)):
    body = make(old)
    if name == "runner.log": body += "Traceback line without a time (old)\n"
    body += make(new[:1]) + "continuation of the new first line\n" + make(new[1:])
    (d / name).write_bytes(body.encode()); whole[name] = body.encode()
(d / "other.log").write_bytes(text_log(old).encode())
run(d)
for name, body in whole.items():
    p = d / name; live = p.read_bytes()
    assert b"new first" in live and b"continuation of the new first" in live and b"new last" in live, (name, live[:200])
    assert b"old " not in live, name
    assert archived(p) + live == body, f"{name}: something lost"
    assert len(list(d.glob(name + ".*.gz"))) == 1 and sum(a.stat().st_size for a in d.glob(name + ".*.gz")) < len(body) / 3, name
assert not list(d.glob("other.log.*")), "only registered logs"

# a second rotation makes a second archive, the first one is untouched
p = d / "watchdog.log"; first = next(d.glob("watchdog.log.*.gz")); first_bytes = first.read_bytes()
keep = p.read_bytes()
p.write_bytes(text_log(old).encode() + keep)
run(d)
assert len(list(d.glob("watchdog.log.*.gz"))) == 2 and first.read_bytes() == first_bytes
assert p.read_bytes() == keep

# below the limit: nothing happens
d = Path(tempfile.mkdtemp()); body = text_log(old[:5]).encode(); (d / "runner.log").write_bytes(body)
run(d)
assert (d / "runner.log").read_bytes() == body and not list(d.glob("*.gz"))

# above the limit but everything is inside the 48 h window: left alone (no churn)
d = Path(tempfile.mkdtemp()); body = text_log([(10, "y" * 100)] * 300).encode(); (d / "runner.log").write_bytes(body)
run(d)
assert (d / "runner.log").read_bytes() == body and not list(d.glob("*.gz"))

# file in use (Windows: the replace is refused): the log stays as it was, no half archive, the tick goes on and the next log is still handled
d = Path(tempfile.mkdtemp())
for name in ("runner.log", "watchdog.log"): (d / name).write_bytes(text_log(old + new).encode())
before = (d / "runner.log").read_bytes()
real = os.replace
def busy(src, dst):
    if Path(dst).name == "runner.log": raise PermissionError(32, "file in use")
    return real(src, dst)
os.replace = busy
try: said = run(d)
finally: os.replace = real
assert (d / "disk.json").exists(), "the tick finished"
assert (d / "runner.log").read_bytes() == before
assert sorted(x.name for x in d.iterdir() if x.name.startswith("runner.log")) == ["runner.log"], list(d.iterdir())
assert any("runner.log" in m for m in said), said
assert list(d.glob("watchdog.log.*.gz")), "the other log was still rotated"

# a line appended while rotating is not lost: the rotation gives up
d = Path(tempfile.mkdtemp()); p = d / "runner.log"; p.write_bytes(text_log(old + new).encode())
real_gz = gzip.compress
def grow(data, *a, **k):
    with open(p, "ab") as f: f.write(b"late line\n")
    return real_gz(data, *a, **k)
gzip.compress = grow
try: run(d)
finally: gzip.compress = real_gz
assert p.read_bytes().endswith(b"late line\n") and b"old 0 " in p.read_bytes() and not list(d.glob("*.gz"))

print("OK")
