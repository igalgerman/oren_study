# #1634: python tools/split/test_refile.py  (a fake gh over in-memory repos; no network, no real names)
import json, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import refile as R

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
            {"number": 4, "title": "Owner questions", "body": "pinned", "labels": L("P1")},
            {"number": 5, "title": "Fourth", "body": "Blocked by: #3", "labels": L("P1")},
            {"number": 6, "title": "Fifth", "body": "clean", "labels": L("core")},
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
            if rest[0] == "issues" and rest[2] == "comments": return 0, json.dumps(self.comments.get((repo, int(rest[1])), []))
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

# ---- dry run: expected actions, zero writes, list file outside the repo, no issue text printed
w = World()
rc, out = out_of(lambda: run(w))
assert rc == 0 and w.writes == [], w.writes
lst = (tmp / "list.txt").read_text()
assert not R.inside_repo(tmp / "list.txt") and R.inside_repo(R.C.ROOT / "x.txt")
assert "#1 create" in lst and "#2 create" in lst and "#3 skip-scrub" in lst and "#4 skip-special" in lst and "#6 skip-scrub" in lst
assert "Second" not in out and DUMMY not in out and DUMMY not in lst and "First" not in lst
assert "old open 6 = created 3 + skipped 3" in out, out
assert not (tmp / "map.json").exists()
print("ok dry run")

# ---- apply
w = World()
rc, out = out_of(lambda: run(w, "--apply"))
assert rc == 0, out
new = {i["number"]: i for i in w.issues["o/new"]}
m = json.loads((tmp / "map.json").read_text())["map"]
assert m == {"1": 1, "2": 2, "5": 3}, m
assert not R.inside_repo(tmp / "map.json")
assert {x["name"] for x in w.labels["o/new"]} == {x["name"] for x in LABELS}              # labels first, same set
assert {l["name"] for l in new[1]["labels"]} == {"P1", "core"}                              # in-progress not copied
assert "Re-filed from #1" in new[1]["body"] and "Re-filed from #2" in new[2]["body"]
assert "#2" in new[1]["body"] and "(done, old #9)" in new[1]["body"] and "issues/3" not in new[1]["body"] and "(done, old #3)" in new[1]["body"]
assert "Blocked by: #1" in new[2]["body"] and "Fixes #1" in new[2]["body"]
assert "Blocked by: #3" not in new[3]["body"] and "(done, old #3)" in new[3]["body"]          # points at a skipped issue
assert new[3]["body"].count("Re-filed from") == 1
assert not any("Owner questions" == i["title"] for i in new.values())                       # pinned not copied
assert not any(DUMMY in json.dumps(i) for i in new.values())                                # name-hit never copied
assert "old open 6 = created 3 + skipped 3" in out and DUMMY not in out and "First" not in out
first_writes = list(w.writes)
print("ok apply")

# ---- second apply: no writes
w.writes.clear()
rc, out = out_of(lambda: run(w, "--apply"))
assert rc == 0 and w.writes == [], w.writes
assert "new this run 0" in out and "old open 6 = created 3 + skipped 3" in out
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
w4.issues["o/new"].append({"number": 4, "title": "Born later", "body": "Blocked by: #3 and #99", "labels": [{"name": "P1"}]})
R.RUN = w4
rc, out = out_of(lambda: R.main(["--from", "o/new", "--to", "o/old", "--reverse", "--map", str(tmp / "map.json"), "--list", str(tmp / "rlist.txt"), "--apply"], ns=NS))
assert rc == 0, out
back = [i for i in w4.issues["o/old"] if i["title"] == "Born later"]
assert len(back) == 1 and "Blocked by: #5" in back[0]["body"] and "(done, old #99)" in back[0]["body"], back
assert len(w4.issues["o/old"]) == 7                                                           # the 3 re-filed ones were not duplicated
assert "old open 4 = created 1 + skipped 3" in out or "open 4 = created 1 + skipped 3" in out, out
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
print("all ok")
