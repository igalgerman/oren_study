"""#3954 the redesigned console's day (console_day.py): the done items are the same merges the board counts, the hours, the later / do split,
the size cut and the throttled push. Temp folders and a fake console only: nothing is sent. Run: python3 tools/runner/test_console_day.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, time
from pathlib import Path
import console_day as D

fails = []
def ok(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f" - {info}" if info and not cond else ""))
    if not cond: fails.append(name)

NOW = D._midnight(1_800_000_000) + 15 * 3600 + 1800          # 15:30 of a local day
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
pr = lambda n, at, repo="o/r", ref=None, path="tools/x.py": {"number": n, "url": f"https://github.com/{repo}/pull/{n}", "title": f"PR {n}", "state": "MERGED", "mergedAt": iso(at),
                                                             "files": [{"path": path}], "closingIssuesReferences": [] if ref is None else [{"number": ref}]}
GH = {"ts": NOW, "open_complete": True, "closed": [{"number": 7, "title": "the issue seven", "closedAt": iso(NOW - 100)}],
      "open": [{"number": 20, "title": "the blocker", "body": "", "labels": []}, {"number": 21, "title": "my step", "body": "Blocked by: #20", "labels": []},
               {"number": 22, "title": "waits on the step", "body": "Blocked by: #23", "labels": []}, {"number": 23, "title": "a step", "body": "", "labels": []}],
      "prs": [pr(5, NOW - 600, ref=7), pr(6, NOW - 4000, path="oren2/core.html")], "game": {"prs": [pr(5, NOW - 7000, repo="o/game")]},
      "deploys": {"o/r": [{"oid": "b" * 40, "ctx": {"deploy": {"state": "SUCCESS", "at": iso(NOW - 3000)}}}]}}

# ---------- the done items = the board's merges ----------
merged = [(5, NOW - 600), (6, NOW - 4000), (("game", 5), NOW - 7000), (None, NOW - 9000)]
rows = D.merged_rows(merged, [], GH)
by = {(r["g"], r["n"]): r for _, r in rows}
ok("merged rows: a PR that closes an issue is named by the issue and its title", by[(False, 7)]["t"] == "the issue seven" and by[(False, 7)]["pr"] is False, rows)
ok("merged rows: a PR with no closing issue keeps its own number, marked as a PR", by[(False, 6)]["pr"] is True and by[(False, 6)]["t"] == "PR 6")
ok("merged rows: the game repo's PR 5 is its own row, not the infra PR 5", by[(True, 5)]["t"] == "PR 5" and len(rows) == 4 and [t for t, _ in rows] == sorted(t for t, _ in rows))

ev = [{"ts": NOW - 500, "event": "pr_merged", "task": 99, "detail": {"pr": 99}}]
hs, below, total = D.hours(ev, GH, {}, [], NOW, merged=rows and [(t, r) for t, r in rows])
done = sum(len(e["items"]) + e["more"] for h in hs for e in h["ev"] if e["k"] == "done")
ok("hours: with the board's merges the journal's merge events are not counted again, and the sum is the board's count", done == 4 and total["done"] == 4, (done, total))
ok("hours: without them the journal's own merge events are the done items", D.hours(ev, GH, {}, [], NOW)[2]["done"] == 1)
ok("hours: a merged game change is 'live' at the first successful deploy after it", [e["sha"] for h in hs for e in h["ev"] if e["k"] == "live"] == ["b" * 7])
ok("hours: 24 hours, newest first, no journal = unknown", len(hs) == 24 and hs[0]["t"] > hs[1]["t"] and D.hours(None, GH, {}, [], NOW) == (None, None, None))

sample = lambda t, w, a: {"ts": t, "event": "sample", "detail": {"workers": w, "allowed": a, "can_start": 3, "why": "ci gate"}}
start = int(NOW - NOW % 3600) - 3600
hs2 = D.hours([sample(start + 60 * i, 1 if i < 20 else 2, 2) for i in range(0, 60, 5)], GH, {}, [], NOW)[0]
prob = [e for e in hs2[1]["ev"] if e["k"] == "prob" and e["s"] == "lack"]
ok("hours: fewer workers than suggested = a problem with its reason code, since when and until when", bool(prob) and prob[0]["why"] == "ci gate" and prob[0]["till"] == start + 1200 and hs2[1]["below"] > 0, hs2[1])

# ---------- do now / later ----------
todos = [{"key": "k1", "title": "a", "issue": 21, "repo": "o/r"}, {"key": "k2", "title": "b", "issue": 23, "repo": "o/r"}, {"key": "k3", "title": "c"}]
st = D.steps(todos, GH, "https://github.com/o/r", NOW)
ok("to-do steps: one whose issue is blocked by an open issue is 'later' and says by what", st["k1"]["later"] is True and st["k1"]["dep"].endswith("#20") and st["k2"]["later"] is False and st["k3"]["later"] is False, st)
ok("to-do steps: what waits for a step is named; nothing recorded stays empty", st["k2"]["waits"].endswith("#22") and st["k3"]["waits"] == "")

# ---------- the size cut ----------
long = "x" * 90
big = {"v": 1, "at": NOW, "areas": {"rows": [{"items": [{"n": i, "t": long, "nt": long} for i in range(4)]} for _ in range(12)]},
       "today": {"rows": [{"n": i, "t": long, "at": NOW} for i in range(40)], "more": 5},
       "parts": {k: {"n": 9, "rows": [{"n": i, "t": long, "w": long} for i in range(7)]} for k in "abcde"},
       "hours": [{"ev": [{"k": "done", "items": [{"n": i, "t": long} for i in range(8)], "more": 0}]} for _ in range(24)]}
p = D.payload("o/r", big)
ok("size: the pushed state fits the console's limit", D._size(p["state"]) <= D.MAX_BYTES and p["project"] == "day" and p["repo"] == "o/r", D._size(p["state"]))
t = p["state"]["today"]
ok("size: rows cut from the today list are counted, never lost", len(t["rows"]) + t["more"] == 45)
ok("size: a cut done list still adds up", all(len(e["items"]) + e["more"] == 8 for h in p["state"]["hours"] for e in h["ev"]))
ok("size: the caller's state is not changed", len(big["today"]["rows"]) == 40)

# ---------- the push ----------
runs = Path(tempfile.mkdtemp(prefix="cd-runs-"))
(runs / "gh_cache.json").write_text(json.dumps(GH), encoding="utf-8")
sent = []
code = [200]
def http(method, url, key, body=None): sent.append((method, url, key, body)); return code[0], {}
conf = {"url": "https://x.test", "push_key": "pk", "read_key": "rk"}
D.SC.require = lambda: None
go = lambda at: D.tick(at, conf, http, runs, repo="o/r", todos=[])
ok("tick: pushes project 'day' with the push key", go(NOW) is False and len(sent) == 1 and sent[0][3]["project"] == "day" and sent[0][2] == "pk" and sent[0][1].endswith("/api/console/state"), sent[:1])
ok("tick: not again within 5 minutes", go(NOW + 60) is False and len(sent) == 1)
code[0] = 500
ok("tick: a refused push is said (True) and tried again", go(NOW + 700) is True and go(NOW + 701) is True and len(sent) == 3, len(sent))

# ---------- the board: the merges behind its done-today number ----------
full, plain = D.B.build(runs, NOW, cap=D.ALL), D.B.build(runs, NOW)
tile = next(x for x in full["tiles"] if x["key"] == "done_today")
ok("board: asked for every item, it also gives the merges its done-today tile counts", sum(1 for _, t in full["merged_list"] if D._midnight(NOW) <= t <= NOW) == tile["value"] == 3, (tile, full.get("merged_list")))
ok("board: board.json (no cap) does not carry them", "merged_list" not in plain)

# ---------- the project of every row (#3734), made-up project names ----------
REG = Path(tempfile.mkdtemp(prefix="reg-")) / "projects.toml"
REG.write_text('default = "alpha"\n[project.alpha]\nrepo = "a/b"\nkind = "infra"\npaths = ["tools/"]\n[project.beta]\nrepo = "a/c"\nkind = "game"\npaths = ["oren2/"]\n', encoding="utf-8")
os.environ["PROJECTS_TOML"] = str(REG)
lab = lambda *ls: [{"name": l} for l in ls]
GHP = {**GH, "closed": [{"number": 7, "title": "seven", "closedAt": iso(NOW - 100), "labels": lab("core")}],
       "open": [{"number": 20, "title": "infra one", "body": "", "labels": lab("area:console")}, {"number": 21, "title": "game one", "body": "", "labels": lab("core", "area:console")}]}
proj = D.Projects(GHP)
rows = D.merged_rows(merged, [], GHP, proj)
by = {(r["g"], r["n"]): r["p"] for _, r in rows}
ok("project: a merge says its project (its PR's / issue's side; the game repo's PR = the game project; else the default)", by[(False, 7)] == "beta" and by[(True, 5)] == "beta" and by[(False, 6)] == "alpha", by)
hs = D.hours([], GHP, {}, [], NOW, merged=rows, proj=proj)[0]
done = [e for h in hs for e in h["ev"] if e["k"] == "done"]
ok("project: a done event counts its merges per project, before any cut", sum(sum(e["by"].values()) for e in done) == 4 and all(i["p"] in ("alpha", "beta") for e in done for i in e["items"]), done)
ok("project: a live update is the game project's", [e["p"] for h in hs for e in h["ev"] if e["k"] == "live"] == ["beta"])
b = {"areas": {"rows": [{"key": "console", "name": "c", "open": 2, "working": 1, "waits": 0, "blocked": 1, "done_7d": 0, "goal": None, "items": []}]}}
full = {"parts": {"working": {"items": [{"n": 20, "why": "w"}]}, "blocked": {"items": [{"n": 21, "why": "waits"}]}}}
ledger = {"since": 0, "closed": {"7": [NOW - 100, "console"]}}
a = D.areas(b, ledger, full, [], {}, NOW, GHP, proj)
pick = lambda name: next(r for r in a["by_project"][name]["rows"] if r["key"] == "console")
ok("project: the sub-project table has its own rows per project, from that project's issues only", (pick("alpha")["open"], pick("alpha")["working"], pick("alpha")["today"]) == (1, 1, 0)
   and (pick("beta")["open"], pick("beta")["blocked"], pick("beta")["today"]) == (1, 1, 1) and [i["n"] for i in pick("beta")["items"]] == [21], a["by_project"])

print(f"RESULT console_day {'ok' if not fails else 'FAILED ' + str(len(fails))}")
raise SystemExit(1 if fails else 0)
