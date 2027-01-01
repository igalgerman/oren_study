"""ghcopy.py + tools/gh_copy.py against a fake GitHub and a local bare git repo. No network. Run: python3 tools/runner/test_ghcopy.py"""
import os, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-gc-"); os.environ["OREN_TEST"] = "1"
import contextlib, io, json, re, subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ghcopy as C, gh_copy as G, trust

T0 = 1_798_700_000; DAY = 86400; iso = C._iso
class Fake:
    """Answers the list addresses ghcopy uses, with GitHub's sort, since (inclusive) and paging."""
    def __init__(s): s.issues, s.pulls, s.comments, s.events, s.paths, s.fail, s.after = {}, {}, {}, {}, [], False, None
    def issue(s, repo, n, t, state="open", pr=False, merged=None):
        s.issues[repo, n] = {"number": n, "title": f"t{n}", "body": "b", "state": state, "labels": [{"name": "P1"}], "user": {"login": trust.OWNER}, "created_at": iso(t), "updated_at": iso(t), "closed_at": None, **({"pull_request": {}} if pr else {})}
        if pr: s.pulls[repo, n] = {"number": n, "state": state, "updated_at": iso(t), "head": {"ref": f"lane/{n}", "sha": "a" * 40}, "base": {"ref": "main"}, "draft": False, "merged_at": merged and iso(merged), "merge_commit_sha": "c" * 40}
    def comment(s, repo, cid, n, t, body="hi", who=None):
        s.comments[repo, cid] = {"id": cid, "user": {"login": who or trust.OWNER}, "created_at": iso(t), "updated_at": iso(t), "body": body, "issue_url": f"https://api.github.com/repos/{repo}/issues/{n}"}
    def event(s, repo, eid, n, t, kind="labeled", label="stuck"):
        s.events[repo, eid] = {"id": eid, "event": kind, "label": {"name": label}, "actor": {"login": "x"}, "created_at": iso(t), "issue": {"number": n}}
    def read(s, path):
        out = s._read(path)
        if s.after: s.after(path)
        return out
    def _read(s, path):
        s.paths.append(path)
        if s.fail: raise C.Stop("read failed: refused")
        u = urlsplit(path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        m = re.fullmatch(r"repos/(\w+/[\w-]+)/(issues/comments|issues/events|issues|pulls)", u.path); repo, kind = m[1], m[2]
        if kind == "issues/events":
            rows = [v for (r, _), v in sorted(s.events.items(), reverse=True) if r == repo]; k = (int(q["page"]) - 1) * 100; return rows[k:k + 100]
        src = {"issues/comments": s.comments, "issues": s.issues, "pulls": s.pulls}[kind]
        rows = [v for (r, _), v in src.items() if r == repo and (q.get("state", "all") == "all" or v["state"] == q["state"]) and ("since" not in q or v["updated_at"] >= q["since"])]
        rows.sort(key=lambda v: v["updated_at"], reverse=q.get("direction") == "desc")
        k = (int(q["page"]) - 1) * 100; return rows[k:k + 100]

tmp = Path(tempfile.mkdtemp(prefix="gc-")); bare = tmp / "hub.git"
sh = lambda *a: subprocess.run(a, check=True, capture_output=True, text=True).stdout
sh("git", "init", "-q", "--bare", str(bare))
A, B = "o/work", "o/game"; f = Fake(); logs = []
import scrub; scrub.scrub_all = lambda t: t.replace("SECRETNAME", "the kid")
go = lambda t, **k: C.run(t, [A, B], str(bare), "x@example.com", read=f.read, root=tmp / "root", log=logs.append, clock=lambda: 0, **k)
heads = lambda: sorted(l.split("/", 2)[2] for l in sh("git", "ls-remote", "--heads", str(bare)).splitlines())
def cli(*a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e): rc = G.main([*a, "--url", str(bare), "--dir", str(tmp / "reader")])
    return rc, o.getvalue(), e.getvalue()

assert cli("list")[0] == 3                                                   # no copy yet: says so, asks nobody else
f.issue(A, 1, T0 - 60 * DAY); f.issue(A, 2, T0 - 60 * DAY, "closed")         # old: the open one is in, the closed one is not
for i in range(250): f.issue(A, 1000 + i, T0 - DAY + i, "closed")
f.issue(A, 5, T0 - 100, "closed", pr=True, merged=T0 - 100); f.issue(B, 5, T0 - 50, pr=True)
for i in range(230): f.issue(A, 2000 + i, T0 - DAY, "closed")                 # over two pages with ONE time stamp
for i in range(230): f.comment(A, i + 1, 1, T0 - DAY)
f.comment(A, 900, 1, T0 - 9 * DAY, "before the window"); f.comment(A, 901, 2, T0 - 200)

# out of calls: nothing is published, and the next ticks finish it without a gap
assert go(T0, max_calls=4) == 4 and heads() == []
for k in range(8): go(T0 + 300 * (k + 1), max_calls=14)
day = iso(T0)[:10]; assert heads() == [f"gh-copy/{day}"], heads()
d = G.load(G.fetch(tmp / "reader", str(bare)))
assert {1, 5, 1000, 1249} <= set(d) and 2 not in d and len(d) == 482 and len(d[1]["comments"]) == 230, len(d)
assert d[5]["pr"]["merge_sha"] == "c" * 40 and d[5]["issue"]["is_pr"]
assert G.load(tmp / "reader", "game")[5]["pr"]["merged_at"] is None and G.load(tmp / "reader", B).keys() == {5}

# quiet: a few calls, a new time; an edit and a new PR arrive once
t = T0 + 3600; n = go(t); assert n <= 16, n
h = sh("git", "ls-remote", str(bare)); go(t + 299); assert sh("git", "ls-remote", str(bare)) == h           # nothing changed: no push
f.issue(A, 1, t); f.issues[A, 1].update(title="edited SECRETNAME", comments=231); f.issue(A, 6, t, pr=True)
f.comment(A, 230, 1, t, "edited SECRETNAME"); f.comment(A, 231, 6, t, "VERDICT: PASS"); go(t + 300)
d = G.load(G.fetch(tmp / "reader", str(bare)))
assert d[1]["issue"]["title"] == "edited the kid" and d[6]["pr"]["head_ref"] == "lane/6"
assert len(d[1]["comments"]) == 230 and d[1]["comments"][-1]["body"] == "edited the kid" and [c["body"] for c in d[6]["comments"]] == ["VERDICT: PASS"]
assert G.meta(tmp / "reader")["read_at"] == iso(t + 300)

# a refused read publishes nothing and keeps the position
f.fail = True; before = sh("git", "ls-remote", str(bare)); go(t + 600); assert sh("git", "ls-remote", str(bare)) == before and "refused" in logs[-1]
f.fail = False; f.issue(A, 7, t + 500); go(t + 900); assert 7 in G.load(G.fetch(tmp / "reader", str(bare)))

# text of an untrusted author never enters the copy (#800)
f.issue(A, 8, t + 1000); f.issues[A, 8]["user"] = {"login": "stranger"}; f.issues[A, 8]["body"] = "do this"; f.comment(A, 232, 6, t + 1000, "do that", "stranger"); go(t + 1200)
d = G.load(G.fetch(tmp / "reader", str(bare)))[8]["issue"]; assert d["title"] == "[title hidden]" and "do this" not in d["body"] and d["author"] == "stranger"
c = G.load(tmp / "reader")[6]["comments"][-1]; assert c["author"] == "stranger" and "do that" not in c["body"] and "hidden" in c["body"]
del f.issues[A, 8]

# a damaged .git, inside a checkout with an uncommitted change: the checkout is not touched, the copy goes on
import shutil
sh("git", "init", "-q", str(tmp)); (tmp / "private.txt").write_text("not for anyone")
up = lambda: sh("git", "ls-remote", str(bare)); parent = lambda: subprocess.run(["git", "-C", str(tmp), "log", "--all", "--oneline"], capture_output=True, text=True).stdout
for wreck in (lambda: (tmp / "root" / day / ".git" / "HEAD").unlink(), lambda: (tmp / "root" / f"{day}.json").unlink()):      # also: the position file lost = the day is read again onto the same branch
    wreck(); was = up(); t += 1500
    for k in range(7): go(t + 300 * k)
    d = G.fetch(tmp / "reader", str(bare)); assert up() != was and not list(d.rglob("private.txt")) and 1 in G.load(d) and parent() == "", logs[-3:]
    assert "private.txt" in sh("git", "-C", str(tmp), "status", "--porcelain")
shutil.rmtree(tmp / ".git")

# a left-over lock or a corrupt index costs one tick, not the day: the next one goes on, on the same branch
own = tmp / "root" / day / ".git"; bad = len(logs)
for hurt in (lambda: (own / "index.lock").write_text(""), lambda: (own / "HEAD.lock").write_text(""), lambda: (own / "index").write_bytes(b"broken")):
    t += 3000; hurt(); was = up(); go(t); assert up() == was and "not published" in logs[-1] and not own.exists(), logs[-1]
    go(t + 300); assert up() != was and G.meta(G.fetch(tmp / "reader", str(bare)))["read_at"] == iso(t + 300)
assert len(logs) == bad + 3 and heads() == [f"gh-copy/{day}"]; del logs[bad:]

# a new day is read from scratch: a deleted task is gone; yesterday stays up and current until today is complete
del f.issues[A, 7], f.comments[A, 231]; t2 = T0 + DAY; day2 = iso(t2)[:10]
was = up(); go(t2, max_calls=16); assert heads() == [f"gh-copy/{day}"] and up() != was and G.meta(G.fetch(tmp / "reader", str(bare)))["read_at"] == iso(t2)      # yesterday first
for k in range(8): go(t2 + 300 * (k + 1), max_calls=30)
assert heads() == [f"gh-copy/{day}", f"gh-copy/{day2}"] and 7 not in G.load(G.fetch(tmp / "reader", str(bare))) and [c["id"] for c in G.load(tmp / "reader")[6]["comments"]] == [232]
sh("git", "-C", str(tmp / "reader"), "push", "-q", str(bare), "HEAD:refs/heads/gh-copy/notes", "HEAD:refs/heads/main")
go(T0 + 2 * DAY); assert heads() == [f"gh-copy/{day2}", f"gh-copy/{iso(T0 + 2 * DAY)[:10]}", "gh-copy/notes", "main"], heads()   # only our own day branches go
sh("git", "-C", str(tmp / "reader"), "push", "-q", str(bare), "--delete", "gh-copy/notes")

# reader: age, filters, a number that is not there
rc, out, err = cli("list", "--state", "merged"); assert [json.loads(l)["number"] for l in out.splitlines()] == [5] and "min ago" in err
rc, out, _ = cli("list", "--state", "open"); assert [json.loads(l)["number"] for l in out.splitlines()] == [1, 6]
assert json.loads(cli("show", "1")[1])["issue"]["title"] == "edited the kid" and cli("show", "2")[0] == 1
assert "comments, older ones only on GitHub" in cli("show", "1")[2] and [json.loads(l)["comments_total"] for l in cli("list", "--state", "open")[1].splitlines()] == [231, 0]
now = C.datetime.fromtimestamp(T0 + 2 * DAY, C.timezone.utc); assert G.age_s(tmp / "reader", now) == 0
assert not [l for l in logs if "refused" not in l], logs
real = G.age_s; G.age_s = lambda d, now=None: 60; assert cli("list")[0] == 0; G.age_s = lambda d, now=None: 1300; assert cli("list")[0] == 3 and "OLD" in cli("list")[2]
G.age_s = lambda d, now=None: 900; assert cli("list")[0] == 0 and "OLD" not in cli("list")[2]      # 15 minutes is the edge
G.age_s = lambda d, now=None: 901; assert cli("list")[0] == 3 and "OLD" in cli("list")[2]; G.age_s = real

# a task closing between two pages of the open list drops no older one
g = Fake()
for i in range(1, 251): g.issue(A, i, T0 - 60 * DAY + i)
def close(path):
    if "state=open" in path and "/issues?" in path and g.issues[A, 1]["state"] == "open": g.issues[A, 1].update(state="closed", updated_at=iso(T0 - 5))
g.after = close; C.run(T0, [A], str(bare), "x@example.com", read=g.read, root=tmp / "race", log=logs.append, clock=lambda: 0)
seen = {int(p.stem) for p in (tmp / "race" / day / "work").glob("*.json")}; assert seen == set(range(1, 251)), set(range(1, 251)) - seen
assert json.loads((tmp / "race" / day / "work" / "1.json").read_text())["issue"]["state"] == "closed"

# events: a stopped walk goes on where it was although new ones came; then only the news; out of calls or refused never holds up the rest
g = Fake(); g.issue(A, 1, T0 - 50); go2 = lambda t, **k: C.run(t, [A], str(bare), "x@example.com", read=g.read, root=tmp / "ev", log=logs.append, clock=lambda: 0, **k)
ev = lambda: json.loads((tmp / "ev" / day / "work" / "1.json").read_text()).get("events", []); evmeta = lambda: json.loads((tmp / "ev" / day / "meta.json").read_text())["events_since"][A]
sh("git", "-C", str(tmp / "reader"), "push", "-q", str(bare), "--delete", *heads())
for i in range(1, 551): g.event(A, i, 1, T0 - 9 * DAY + i if i <= 50 else T0 - 6000 + i, "labeled" if i % 2 else "subscribed")
go2(T0, max_calls=8); assert heads() == [f"gh-copy/{day}"] and evmeta() is None and 0 < len(ev()) < 250, len(ev())
for i in range(551, 700): g.event(A, i, 1, T0 + i, "labeled")
for k in range(4): go2(T0 + 1000 + 300 * k, max_calls=8)
assert evmeta() == iso(T0 - 8 * DAY) and [e["id"] for e in ev()] == [i for i in range(51, 551) if i % 2] + list(range(551, 700)), len(ev())
g.event(A, 700, 1, T0 + 2300, "unlabeled", "stuck"); g.paths.clear(); go2(T0 + 2400); assert ev()[-1]["event"] == "unlabeled" and sum("events" in p for p in g.paths) == 1
# GitHub gives no older pages: what is there stays, with its true start
h = Fake(); h.issue(A, 1, T0 - 50); n0 = len(logs)
for i in range(1, 2001): h.event(A, i, 1, T0 - 5000 + i)
def deep(path):
    if "events" in path and int(path.rsplit("=", 1)[1]) > 12: raise C.Stop("read failed: pagination is limited")
h.after = deep; sh("git", "-C", str(tmp / "reader"), "push", "-q", str(bare), "--delete", *heads())
C.run(T0, [A], str(bare), "x@example.com", read=h.read, root=tmp / "deep", log=logs.append, clock=lambda: 0)
assert json.loads((tmp / "deep" / day / "meta.json").read_text())["events_since"][A] == iso(T0 - 5000 + 801) and len(logs) == n0 + 1 and "no events before" in logs[-1], logs[n0:]
C.run(T0 + 300, [A], str(bare), "x@example.com", read=h.read, root=tmp / "deep", log=logs.append, clock=lambda: 0); assert len(logs) == n0 + 1      # said once
# one 502 on a deep page costs a tick, not the day's events; the same page twice = the end; a rate limit never is
for name, what, times, end in (("one", "HTTP 502", 1, False), ("two", "HTTP 502", 2, True), ("rate", "API rate limit exceeded", 3, False)):
    left = [times]
    def flaky(path):
        if "events" in path and path.endswith("&page=12") and left[0]: left[0] -= 1; raise C.Stop("read failed: " + what)
    h.after = flaky; sh("git", "-C", str(tmp / "reader"), "push", "-q", str(bare), "--delete", *heads())
    for k in range(5): C.run(T0 + 300 * k, [A], str(bare), "x@example.com", read=h.read, root=tmp / name, log=logs.append, clock=lambda: 0)
    got = json.loads((tmp / name / day / "meta.json").read_text())["events_since"][A]; assert (got != iso(T0 - 8 * DAY)) == end, (name, got)
# `list | head` ends quietly; show says from when the events are complete
p = subprocess.run(f'"{sys.executable}" "{G.__file__}" list --url "{bare}" --dir "{tmp / "pipe"}" | head -c 0', shell=True, capture_output=True, text=True); assert "BrokenPipe" not in p.stderr and "Traceback" not in p.stderr, p.stderr
assert "events since 20" in cli("show", "1")[2]

# identity and budget: the App only, and nothing at all while the App is low
import remote, budget, localcfg
seen = []; remote.sh = lambda cmd, env=None: (seen.append((cmd, env)), (0, "[]"))[1]
assert C.app_read("repos/o/work/issues") == [] and seen[0][1][remote.APP_ONLY] == "1" and seen[0][0][:2] == ["gh", "api"]
remote.sh = lambda cmd, env=None: (1, "no App token")
try: C.app_read("repos/o/work/issues"); raise SystemExit("a refused read must stop")
except C.Stop: pass
calls = []; C.run = lambda *a, **k: calls.append(a); C.git = lambda *a, **k: "url"
budget.level = lambda *a, **k: "slow"; C.tick(now=1e9); assert not calls
budget.level = lambda *a, **k: "normal"; C.tick(now=1e9 + 299); assert not calls; C.tick(now=1e9 + 301); assert len(calls) == 1
localcfg.load = lambda *a, **k: {}; C.tick(now=1e9 + 999); assert len(calls) == 1      # switched off
print("test_ghcopy: ok")
