# #1634: python tools/split/test_refile.py  (a fake gh over in-memory repos; no network, no real names)
import json, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import refile as R
import runner, observer                     # the real readers of 'Blocked by' (refile already put tools/runner on the path)
import time

def groom_log(*recs):
    """#5022: a fake cleaner run log; each rec is (stage, age in days, line)."""
    f = tmp / "groom_runs.jsonl"
    f.write_text("".join(json.dumps({"ts": time.time() - age * 86400, "stage": st, "line": ln}) + "\n" for st, age, ln in recs), encoding="utf-8")
    R.GROOM_LOG = f

DUMMY = "Dummykid"                  # the fixture's stand-in for the private name list
NS = [DUMMY]
tmp = Path(tempfile.mkdtemp(prefix="refile-test-"))
LABELS = [{"name": "P1", "color": "ff0000", "description": "urgent"}, {"name": "core", "color": "00ff00", "description": ""},
          {"name": "in-progress", "color": "0000ff", "description": ""}, {"name": "ready-for-agent", "color": "123456", "description": ""}]

class World:
    """two repos: old (open + closed issues, labels) and new (empty); records every write."""
    def __init__(self):
        L = lambda *n: [{"name": x} for x in n]
        self.issues = {"o/old": [
            {"number": 1, "title": "First", "body": "see #2 and #9 and https://github.com/o/old/issues/3", "labels": L("P1", "core", "in-progress")},
            {"number": 2, "title": "Second", "body": "Blocked by: #1\n\nFixes #1", "labels": L("P1")},
            {"number": 3, "title": "Third has a name", "body": f"about {DUMMY} here", "labels": L("core")},
            {"number": 4, "title": R.owner_q.TITLE, "body": "pinned", "labels": L("P1")},
            {"number": 5, "title": "Fourth", "body": "Blocked by: #3", "labels": L("P1")},
            {"number": 6, "title": "Fifth", "body": "clean", "labels": L("core")},
            {"number": 7, "title": "Canary raises a P0 while the runner is frozen", "body": "Blocked by: #5, #3\n\nlike `#3` and\n```\ncolor: #123456\n```", "labels": L("P1")},
            {"number": 8, "title": "recover.py role refresh times out", "body": "after #7, see https://github.com/o/old/pull/9", "labels": L("core")},
            {"number": 10, "title": R.desks.TITLE, "body": "", "labels": []},
            {"number": 11, "title": R.canary.TITLE, "body": "", "labels": []},
            {"number": 12, "title": R.owner_q.ARCH_TITLE + "2026-11)", "body": "", "labels": []},
            {"number": 13, "title": R.runner.POLISH_TITLE + "core, 6 notes)", "body": "", "labels": []},
            {"number": 14, "title": "Reminder: renew the repo interaction limit (collaborators only) before 2027-05-28", "body": "", "labels": []},
            {"number": 138, "title": "Freeze and recover epic", "body": "", "labels": []},
        ], "o/new": []}
        self.comments = {("o/old", 6): [{"body": f"{DUMMY} said"}]}      # a name hiding in a comment
        self.labels = {"o/old": [dict(x) for x in LABELS], "o/new": []}
        self.closed_numbers = {9}
        self.writes = []
    def __call__(self, cmd, input=None):
        a = [str(c) for c in cmd]
        assert a[:2] == ["gh", "api"], a
        method = "GET"; fields = {}; lab = []
        path = next(x for x in a if x.startswith("repos/")); i = 2
        while i < len(a):
            if a[i] in ("-X", "--method"): method = a[i + 1]; i += 2; continue
            if a[i] in ("-f", "-F"):
                k, _, v = a[i + 1].partition("=")
                (lab.append(v) if k == "labels[]" else fields.__setitem__(k, v)); i += 2; continue
            i += 1
        repo = "/".join(path.split("/")[1:3]); rest = path.split("/")[3:]
        if method == "GET":
            if rest[0] == "issues" and len(rest) == 1:
                page = int(fields.get("page", 1))
                return 0, json.dumps(self.issues[repo] if page == 1 else [])
            if rest[0] == "issues" and rest[2] == "comments": return 0, json.dumps(self.comments.get((repo, int(rest[1])), []) if int(fields.get("page", 1)) == 1 else [])
            if rest[0] == "labels": return 0, json.dumps(self.labels[repo] if int(fields.get("page", 1)) == 1 else [])
        self.writes.append((method, path))
        if method == "POST" and rest == ["labels"]:
            self.labels[repo].append({"name": fields["name"], "color": fields["color"], "description": fields.get("description", "")}); return 0, "{}"
        if method == "POST" and rest == ["issues"]:
            n = len(self.issues[repo]) + 1
            self.issues[repo].append({"number": n, "title": fields["title"], "body": fields["body"], "labels": [{"name": x} for x in lab]})
            return 0, json.dumps({"number": n})
        if method == "PATCH":
            for it in self.issues[repo]:
                if it["number"] == int(rest[1]): it["body"] = fields["body"]
            return 0, "{}"
        raise AssertionError(a)

def run(w, *args, ns=NS):
    R.RUN = w
    return R.main(["--from", "o/old", "--to", "o/new", "--map", str(tmp / "map.json"), "--list", str(tmp / "list.txt"), *args], ns=ns)

import io, contextlib
def out_of(fn):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): rc = fn()
    return rc, b.getvalue()

groom_log(("weekly", 2, "closed 0, reopened 0, merged 0"), ("nightly", 0.5, ""))     # a fresh full cleaner pass (#5022)

# ---- dry run: expected actions, zero writes, list file outside the repo, no issue text printed
w = World()
rc, out = out_of(lambda: run(w))
assert rc == 0 and w.writes == [], w.writes
lst = (tmp / "list.txt").read_text()
assert not R.inside_repo(tmp / "list.txt") and R.inside_repo(R.C.ROOT / "x.txt")
moves, stays = lst.split("stays, with the reason")
assert moves.startswith("moves") and all(f"#{n} " in moves for n in (1, 2, 5, 7, 8)) and "#3 " not in moves, lst
assert "#1 First" in moves and "#2 Second" in moves                                          # the title when the body has no Hebrew name line
assert "#3 skip-scrub\n" in stays and "#6 skip-scrub\n" in stays and "Third" not in lst      # a privacy skip shows only its number and reason
assert "#7 " in moves and "#8 " in moves                                                    # 'Canary ...' / 'recover.py ...' work issues are copied
assert all(f"#{n} skip-special" in stays for n in (4, 10, 11, 12, 13, 14, 138)), lst          # the real special titles + the recover issue
assert "#5 Fourth" in moves and "blocker stays behind: #3" in moves.split("#5 ")[1].split("\n")[0], lst    # #5022: a wait is never lost silently
assert "Second" not in out and "First" not in out and DUMMY not in out and DUMMY not in lst
assert "old open 14 = created 5 + mapped 0 + skipped 9" in out, out
assert not (tmp / "map.json").exists()
print("ok dry run")

# ---- apply
w = World()
rc, out = out_of(lambda: run(w, "--apply"))
assert rc == 0, out
new = {i["number"]: i for i in w.issues["o/new"]}
m = json.loads((tmp / "map.json").read_text())["map"]
assert m == {"1": 1, "2": 2, "5": 3, "7": 4, "8": 5}, m
assert not R.inside_repo(tmp / "map.json")
assert {x["name"] for x in w.labels["o/new"]} == {x["name"] for x in LABELS}              # labels first, same set
assert {l["name"] for l in new[1]["labels"]} == {"P1", "core", "creator:agent"}                            # in-progress not copied
assert "Re-filed from old issue 1" in new[1]["body"] and "Re-filed from old issue 2" in new[2]["body"]
assert "#2" in new[1]["body"] and "(done, old issue 9)" in new[1]["body"] and "issues/3" not in new[1]["body"] and "(done, old issue 3)" in new[1]["body"]
assert "Blocked by: #1" in new[2]["body"] and "Fixes #1" in new[2]["body"]
assert "Blocked by" not in new[3]["body"]                                                    # its only blocker is done: the line is gone
assert new[3]["body"].count("Re-filed from") == 1
assert "Blocked by: #3\n" in new[4]["body"] and "`#3`" in new[4]["body"] and "#123456" in new[4]["body"]   # done blocker dropped, code untouched
assert "after #4" in new[5]["body"] and "(done, old issue 9)" in new[5]["body"]
mapped = set(m.values())
for k, i in new.items():                                                                     # the runner reads only mapped numbers, never its own
    for b in (i["body"], observer.normalize_body(i["body"])[0]):
        got = runner.blockers(b)
        assert set(got) <= mapped and k not in got, (k, got)
    assert "#" not in i["body"].split("Re-filed from")[1]
assert runner.blockers(new[4]["body"]) == [3]
assert not any(R.owner_q.TITLE == i["title"] for i in new.values())                          # special not copied
assert not any(DUMMY in json.dumps(i) for i in new.values())                                # name-hit never copied
assert "old open 14 = created 5 + mapped 0 + skipped 9" in out and DUMMY not in out and "First" not in out
first_writes = list(w.writes)
print("ok apply")

# ---- second apply: no writes
w.writes.clear()
rc, out = out_of(lambda: run(w, "--apply"))
assert rc == 0 and w.writes == [], w.writes
assert "new this run 0" in out and "old open 14 = created 5 + mapped 0 + skipped 9" in out
print("ok idempotent")

# ---- Blocked by resolves in a second pass even when the blocker has the higher old number
w2 = World(); w2.issues["o/old"][0]["body"] = "Blocked by: #2"
(tmp / "map.json").unlink()
run(w2, "--apply")
assert "Blocked by: #2" in w2.issues["o/new"][0]["body"]
print("ok second pass")

# ---- a missing names list stops the apply (loud), dry run still works
w3 = World(); (tmp / "map.json").unlink() if (tmp / "map.json").exists() else None
try: run(w3, "--apply", ns=[]); raise SystemExit("apply without names must fail")
except RuntimeError: assert w3.writes == []
print("ok names required")

# ---- reverse mode: new -> old, on the fixture; refs map back, an issue born in the new repo is filed in the old repo
w4 = World(); run(w4, "--apply")
w4.issues["o/new"].append({"number": 6, "title": "Born later", "body": "Blocked by: #3 and #99\n\nsee #99", "labels": [{"name": "P1"}]})
R.RUN = w4
rc, out = out_of(lambda: R.main(["--from", "o/new", "--to", "o/old", "--reverse", "--map", str(tmp / "map.json"), "--list", str(tmp / "rlist.txt"), "--apply"], ns=NS))
assert rc == 0, out
back = [i for i in w4.issues["o/old"] if i["title"] == "Born later"]
assert len(back) == 1 and "Blocked by: #5\n" in back[0]["body"] and "see (done, new issue 99)" in back[0]["body"], back
assert "Re-filed from new issue 6" in back[0]["body"] and runner.blockers(back[0]["body"]) == [5]
assert len(w4.issues["o/old"]) == 15                                                          # the 5 re-filed ones were not duplicated
assert "new open 6 = created 1 + mapped 5 + skipped 0" in out, out
w4.writes.clear(); out_of(lambda: R.main(["--from", "o/new", "--to", "o/old", "--reverse", "--map", str(tmp / "map.json"), "--list", str(tmp / "rlist.txt"), "--apply"], ns=NS))
assert w4.writes == []
print("ok reverse")

# ---- lane branches are re-pushed under the new number
def sh(cwd, *a): r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}); assert r.returncode == 0, r.stderr; return r.stdout.strip()
ob, nb = tmp / "ob.git", tmp / "nb.git"
for b in (ob, nb): subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(b)], check=True)
wc = tmp / "wc"; subprocess.run(["git", "init", "-q", "-b", "main", str(wc)], check=True)
(wc / "f").write_text("x"); sh(wc, "add", "-A"); sh(wc, "commit", "-qm", "s"); sh(wc, "remote", "add", "origin", str(ob)); sh(wc, "remote", "add", "newrepo", str(nb))
sh(wc, "push", "-q", "origin", "main"); sh(wc, "checkout", "-q", "-b", "lane/5"); (wc / "g").write_text("y"); sh(wc, "add", "-A"); sh(wc, "commit", "-qm", "w"); sh(wc, "push", "-q", "origin", "lane/5")
pushed = R.push_branches(wc, "origin", "newrepo", {"1": 1, "5": 3})
assert pushed == {"5": 3} and sh(nb, "rev-parse", "lane/3") == sh(ob, "rev-parse", "lane/5")
print("ok branches")
assert R.decide("o/old", {"number": 60, "title": "t", "body": '{"answers": [1]}', "labels": []}, NS) == "skip-playdata" and R.decide("o/old", {"number": 1, "title": "t", "body": "make mission X easier", "labels": []}, NS) == "create"
print("ok playdata")

# ---- #5022 need check: a shelved open issue is skip-need; an owner/game task with an open cleaner question still moves
def need_world():
    w = World()
    w.issues["o/old"] += [
        {"number": 20, "title": "Put aside", "body": "שם בעברית: משימה בצד\n\nold waste", "labels": [{"name": R.SHELF}, {"name": "P3"}]},
        {"number": 21, "title": "Owner game task", "body": "שם בעברית: משחק חדש\n\nmake mission X easier", "labels": [{"name": "creator:owner"}, {"name": sorted(R.TC.GAME_LABELS)[0]}]},
        {"number": 22, "title": "Waits on the shelf", "body": "Blocked by: #20", "labels": [{"name": "P2"}]}]
    w.comments[("o/old", 21)] = [{"body": "QUESTION: close this game task? (the cleaner asks; no answer = keep)"}]
    return w
for f in ("map.json", "list.txt"): (tmp / f).unlink(missing_ok=True)
w = need_world()
rc, out = out_of(lambda: run(w))
lst = (tmp / "list.txt").read_text(); moves, stays = lst.split("stays, with the reason")
assert "#20 skip-need משימה בצד" in stays and "\n#20 " not in moves, lst                         # the Hebrew body line, else the title
assert "#21 משחק חדש" in moves and "skip-need" not in moves, lst                              # an unanswered question = it moves
assert "blocker stays behind: #20" in moves.split("#22 ")[1].split("\n")[0], lst
assert "skipped need 1" in out and "old open 17 = created 7 + mapped 0 + skipped 10" in out, out
assert "משימה" not in out and "Put aside" not in out
print("ok need check")
w.writes.clear(); rc, out = out_of(lambda: run(w, "--apply"))
assert rc == 0 and not any(i["title"] == "Put aside" for i in w.issues["o/new"]) and any(i["title"] == "Owner game task" for i in w.issues["o/new"])
assert "skipped need 1" in out and "old open 17 = created 7 + mapped 0 + skipped 10" in out, out
w.writes.clear(); rc, out = out_of(lambda: run(w, "--apply"))
assert rc == 0 and w.writes == [] and "new this run 0" in out, w.writes
print("ok need apply + second apply")

# ---- #5022 --apply needs a weekly full pass that really ran in the last 7 days; the dry run only warns; --reverse needs none
for recs, why in ((((("nightly", 1, ""),)), "no weekly full cleaner pass"),
                  ((("weekly", 1, "skipped: the week budget is tight (rule 24)"),), "was skipped"),
                  ((("weekly", 9, ""), ("nightly", 1, "")), "older than 7 days"),
                  # #5024: a weekly record whose run started no real pass (failed, cut, proposer failed, a --check dry run) is no pass
                  ((("weekly", 1, "failed: RuntimeError('x')"),), "did not really run"),
                  ((("weekly", 1, "cut: over the run's token limit; its decisions are dropped"),), "did not really run"),
                  ((("weekly", 1, "proposer failed: timeout"),), "did not really run"),
                  ((("weekly", 1, "check: 3 task(s) would go to the proposer (no model session started)"),), "did not really run"),
                  ((("weekly", 1, "x; cut: over the run's token limit (reviewer included); its decisions are dropped"),), "did not really run")):
    groom_log(*recs)
    for f in ("map.json", "list.txt"): (tmp / f).unlink(missing_ok=True)
    w = need_world()
    rc, out = out_of(lambda: run(w, "--apply"))
    assert rc != 0 and w.writes == [] and why in out and "REFUSED" in out, (why, rc, out, w.writes)
    rc, out = out_of(lambda: run(w))
    assert rc == 0 and w.writes == [] and why in out and "WARNING" in out, (why, out)
saved_log, R.GROOM_LOG = R.GROOM_LOG, tmp / "nope.jsonl"
try: assert "no weekly full cleaner pass" in out_of(lambda: run(need_world(), "--apply"))[1]
finally: R.GROOM_LOG = saved_log                                                             # #5024: later cases start from the log they set up
assert R.GROOM_LOG == saved_log
print("ok stale pass refused")
groom_log(("weekly", 2, ""))
for f in ("map.json", "list.txt"): (tmp / f).unlink(missing_ok=True)
w5 = need_world(); run(w5, "--apply")
groom_log(("weekly", 30, "skipped: off"))                                                    # the way back needs no pass and skips nothing for need
w5.issues["o/new"].append({"number": 99, "title": "Shelved in new", "body": "", "labels": [{"name": R.SHELF}]})
R.RUN = w5
rc, out = out_of(lambda: R.main(["--from", "o/new", "--to", "o/old", "--reverse", "--map", str(tmp / "map.json"), "--list", str(tmp / "rlist.txt"), "--apply"], ns=NS))
assert rc == 0 and any(i["title"] == "Shelved in new" for i in w5.issues["o/old"]) and "skipped need 0" in out, out
print("ok reverse needs no pass")
print("all ok")
