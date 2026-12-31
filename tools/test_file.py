"""#981: tools/file.py reads/writes gh as UTF-8 whatever the console code page; an unreadable duplicate check files nothing."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(); os.environ["OREN_TEST"] = "1"
os.environ["HYGIENE_MEASURED"] = "off"   # #4916 has its own test (test_task_hygiene.py); this one is about UTF-8
os.environ["HYGIENE_VALUE_GATE"] = "off"   # #5716 has its own test (test_value_gate.py)
import file as F
sys.path.insert(0, str(Path(__file__).resolve().parent / 'runner'))

ACC = "\n\n## Acceptance\n- x"
HEB = "שלום עולם – בדיקה"
OUT = '[{"number": 7, "title": "%s", "state": "OPEN"}]' % HEB

# 1. every gh call is UTF-8, even under cp1255: a fake gh run through the real gh() path must see encoding utf-8
seen = {}
real = subprocess.run
def fake(cmd, **kw):
    seen.update(kw); seen["cmd"] = cmd
    return subprocess.CompletedProcess(cmd, 0, OUT, "")
subprocess.run = fake
try:
    r = F.gh(["issue", "list"], capture_output=True, text=True)
finally:
    subprocess.run = real
assert seen.get("encoding") == "utf-8", seen
# a bytes-level reader: cp1255 decoding of a Hebrew UTF-8 stream differs from UTF-8 decoding (the bug)
raw = OUT.encode("utf-8")
try: bad = raw.decode("cp1255") != OUT
except UnicodeDecodeError: bad = True
assert bad

# 2. duplicates finds a Hebrew title
mk = lambda rc, out: (lambda args, **kw: subprocess.CompletedProcess(args, rc, out, "boom"))
assert [i["number"] for i in F.duplicates("x/y", HEB, run=mk(0, OUT))] == [7]
# REST shape: pull requests are dropped, state is upper-cased, pages stop when one is short
REST = json.dumps([{"number": 8, "title": HEB, "state": "closed"}, {"number": 9, "title": HEB, "state": "open", "pull_request": {}}])
assert [(i["number"], i["state"]) for i in F.duplicates("x/y", HEB, run=mk(0, REST))] == [(8, "CLOSED")]

# 3. unreadable check -> error, not "no duplicates"
for rc, out in [(1, ""), (0, ""), (0, "not json"), (0, None)]:
    try: F.duplicates("x/y", HEB, run=mk(rc, out))
    except F.DuplicateCheckError as e: assert str(e)
    else: raise AssertionError(f"duplicate check passed silently for rc={rc} out={out!r}")

# 4. main exits non-zero, says why and files nothing
calls = []
F.gh = lambda args, **kw: (calls.append(args), subprocess.CompletedProcess(args, 1, "", "gh: not logged in"))[1]
import io, contextlib
err = io.StringIO()
with contextlib.redirect_stderr(err):
    rc = F.main(["issue", "--title", HEB, "--body", HEB + ACC])
assert rc not in (0, 2) and "duplicate check" in err.getvalue() and "not logged in" in err.getvalue(), (rc, err.getvalue())
assert not any(c[:2] == ["api", "-X"] and c[2] == "POST" for c in calls), calls

# 5. Hebrew --body reaches gh unchanged
calls.clear()
F.gh = lambda args, **kw: (calls.append(args), subprocess.CompletedProcess(args, 0, "[]", ""))[1]
F.main(["issue", "--title", HEB, "--body", HEB + ACC])
create = [c for c in calls if c[:3] == ["api", "-X", "POST"]][0]
assert f"body={HEB}{ACC}" in create, create

# 6 (#1448): a cloud session has only `gh api` (REST): duplicate check and create never call `gh issue` / `gh pr` porcelain
def run_all(kind, extra=()):
    calls = []
    def g(args, **kw):
        calls.append(list(args))
        a = " ".join(args)
        if "POST" in args and "/pulls" in a: out = json.dumps({"number": 55, "html_url": "https://x/pull/55"})
        elif "POST" in args: out = json.dumps({"number": 56, "html_url": "https://x/issues/56"})
        else: out = "[]"
        return subprocess.CompletedProcess(args, 0, out, "")
    F.gh = g
    rc = F.main([kind, "--title", "T-1484 " + kind, "--body", ACC, "--path", "tools/file.py", "--label", "P2", *(["--why", "בדיקה", "--keep", "judgment"] if kind == "question" else []), *extra])
    assert rc == 0, (kind, rc, calls)
    assert calls and all(c[0] == "api" for c in calls), calls                                     # only `gh api`
    return calls
for kind in ("issue", "question"):
    calls = run_all(kind)
    get, post = calls[0], calls[-1]
    assert "-X" not in get and "state=all" in get[1] and "per_page=100" in get[1], get          # duplicate check: REST GET
    assert post[:3] == ["api", "-X", "POST"] and post[3].endswith("/issues"), post
    assert "labels[]=P2" in post and f"title=T-1484 {kind}" in post, post
assert "labels[]=question" in run_all("question")[-1]
calls = run_all("pr", ["--head", "lane/9"])
assert not any("state=all" in " ".join(c) for c in calls), calls                                # a PR has no duplicate check (as before)
assert calls[0][1].endswith("/pulls?state=open&head=igalgerman:lane/9"), calls                  # #6743: first, is there an open PR of this branch?
pr = calls[1]
assert pr[:3] == ["api", "-X", "POST"] and pr[3].endswith("/pulls") and "head=lane/9" in pr and "base=main" in pr, pr
lab = calls[2]                                                                                  # PRs take labels through the issues API
assert lab[:3] == ["api", "-X", "POST"] and lab[3].endswith("/issues/55/labels") and "labels[]=P2" in lab, lab
# a duplicate title is refused, nothing created
F.gh = lambda args, **kw: subprocess.CompletedProcess(args, 0, json.dumps([{"number": 3, "title": "dup", "state": "open"}]), "")
with contextlib.redirect_stderr(io.StringIO()):
    assert F.main(["issue", "--title", "dup", "--body", ACC]) == 2

# 7 (#2196): --dry-run prints ONE JSON object (synthetic id, payload, repo, project, labels, duplicates) and calls no write command
def dry(kind, title, existing):
    calls = []
    def g(args, **kw):
        calls.append(list(args)); return subprocess.CompletedProcess(args, 0, json.dumps(existing), "")
    F.gh = g; F._DRY_N = 0
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = F.main([kind, "--title", title, "--body", ACC, "--path", "tools/file.py", "--label", "P2", *(["--why", "בדיקה", "--keep", "judgment"] if kind == "question" else []), "--dry-run"])
    return rc, out.getvalue(), calls
rc, out, calls = dry("issue", "dup", [{"number": 3, "title": "dup", "state": "closed"}])
d = json.loads(out)                                                                              # exactly one JSON object
assert rc == 0 and d["id"] == "dry-0001" and d["repo"] and d["project"] and "P2" in d["labels"], d
assert d["payload"]["title"] == "dup" and d["duplicates"] == [{"number": 3, "state": "CLOSED"}], d
assert all(c[0] == "api" and "-X" not in c for c in calls), calls                                # no write: GET only
rc, out, calls = dry("question", "fresh", [])
assert json.loads(out)["duplicates"] == [] and "question" in json.loads(out)["labels"]
F._DRY_N = 0; seen = []
for _ in range(2):
    with contextlib.redirect_stdout(io.StringIO()) as o: F.main(["issue", "--title", "t", "--body", ACC, "--dry-run"])
    seen.append(json.loads(o.getvalue())["id"])
assert seen == ["dry-0001", "dry-0002"], seen
# a failing duplicate check in a dry run is reported in the object, never a write
F.gh = lambda args, **kw: subprocess.CompletedProcess(args, 1, "", "boom")
with contextlib.redirect_stdout(io.StringIO()) as o: assert F.main(["issue", "--title", "t", "--body", ACC, "--dry-run"]) == 0
assert "error" in json.loads(o.getvalue())["duplicates_check"]
# 8 (#2196): a dry run reads the duplicate check from the gh cache when it is fresh (no gh call); live GET only as fallback
import time as _t
import ghcache as GC
GC.RUNS = Path(tempfile.mkdtemp()); GC.CACHE = GC.RUNS / "gh_cache.json"
repo = F.plan("issue", F.resolve(None, [])[0], "x", "b")["repo"]
def cache(ts): GC.CACHE.write_text(json.dumps({"ts": ts, "open_complete": True, "closed_total": 1, "open": [{"number": 4, "title": "Cached One", "labels": []}], "closed": [{"number": 2, "title": "cached one", "state": "CLOSED"}]}), encoding="utf-8")
def dry2(title):
    calls = []
    F.gh = lambda args, **kw: (calls.append(args), subprocess.CompletedProcess(args, 0, "[]", ""))[1]
    with contextlib.redirect_stdout(io.StringIO()) as o: assert F.main(["issue", "--title", title, "--body", ACC, "--dry-run"]) == 0
    return json.loads(o.getvalue()), calls
cache(_t.time()); d, calls = dry2("Cached ONE")
assert d["duplicates_source"] == "cache" and sorted(x["number"] for x in d["duplicates"]) == [2, 4] and not calls, (d, calls)
cache(_t.time() - 99999); d, calls = dry2("Cached ONE")                                         # stale -> live read-only GET
assert d["duplicates_source"] == "live" and calls and all("-X" not in c for c in calls), (d, calls)
GC.CACHE.unlink(); d, calls = dry2("Cached ONE")                                                # missing -> live
assert d["duplicates_source"] == "live"
print("ok")

# 9 (#3957): every issue / question gets exactly one `area:` tag; a PR gets none
def tags(labels): return [l for l in labels if l.startswith("area:")]
assert tags(F.plan("issue", "infra", "Console: x", "b")["labels"]) == ["area:console"]
assert tags(F.plan("question", "infra", "x", "b")["labels"]) == ["area:factory"]
assert tags(F.plan("issue", "game", "x", "b")["labels"]) == ["area:game"]
assert tags(F.plan("issue", "infra", "x", "b", paths=["tools/herdr/factory-board/board.py"])["labels"]) == ["area:panel"]
assert tags(F.plan("issue", "infra", "Console: x", "b", labels=["area:dot"])["labels"]) == ["area:dot"]
assert tags(F.plan("pr", "infra", "Console: x", "b", head="h")["labels"]) == []
for bad in (["--area", "nope"], ["--area", "dot", "--label", "area:game"]):
    err = io.StringIO()
    with contextlib.redirect_stderr(err): rc = F.main(["issue", "--title", "x", "--body", ACC, *bad])
    assert rc == 2 and "tag" in err.getvalue(), (bad, rc, err.getvalue())
calls.clear()
F.gh = lambda args, **kw: (calls.append(args), subprocess.CompletedProcess(args, 0, "[]", ""))[1]
with contextlib.redirect_stdout(io.StringIO()): F.main(["issue", "--title", "x", "--body", ACC, "--area", "credit"])
post = [c for c in calls if c[:3] == ["api", "-X", "POST"]][0]
assert [a for a in post if a.startswith("labels[]=area:")] == ["labels[]=area:credit"], post
print("ok: tags")

# 10 (#3957 level 2): --sub; every issue of a project with sub-projects gets one (a FAKE list), one of a project without gets none
import mission as M
real_subs = M.sub_list
fake = {"console": {"s1": {"name": "S1", "words": "ask", "default": False}, "s2": {"name": "S2", "words": "", "default": True}}, "credit": {"s3": {"name": "S3", "words": "", "default": True}}}
M.sub_list = lambda cfg=None: fake
def subs_of(labels): return [l for l in labels if l.startswith(("area:", "sub:"))]
assert subs_of(F.plan("issue", "infra", "Console: ask", "b")["labels"]) == ["area:console", "sub:s1"]
assert subs_of(F.plan("issue", "infra", "Console: x", "b")["labels"]) == ["area:console", "sub:s2"]
assert subs_of(F.plan("issue", "infra", "herdr panel", "b")["labels"]) == ["area:panel"]
assert subs_of(F.plan("pr", "infra", "Console: x", "b", head="h")["labels"]) == []
for bad in (["--sub", "nope"], ["--area", "console", "--sub", "s3"], ["--sub", "s1", "--label", "sub:s2"]):
    err = io.StringIO()
    with contextlib.redirect_stderr(err): rc = F.main(["issue", "--title", "x", "--body", ACC, *bad])
    assert rc == 2 and "sub" in err.getvalue(), (bad, rc, err.getvalue())
calls.clear()
with contextlib.redirect_stdout(io.StringIO()): F.main(["issue", "--title", "x", "--body", ACC, "--sub", "s3"])
post = [c for c in calls if c[:3] == ["api", "-X", "POST"]][0]
assert sorted(a for a in post if a.startswith(("labels[]=area:", "labels[]=sub:"))) == ["labels[]=area:credit", "labels[]=sub:s3"], post
M.sub_list = real_subs
print("ok: sub-projects")

# #4354: no-PR alarm issues get no ready label; a near-same title within 10 minutes is refused
import datetime as _dt
assert F.drop_ready("Repeated runner failure: x", ["P1", "ready-for-agent"]) == ["P1"]
assert F.drop_ready("Failure with no ticket: the run of #5", ["ready-for-agent"]) == []
assert F.drop_ready("Add a thing", ["P1", "ready-for-agent"]) == ["P1", "ready-for-agent"]
_now = _dt.datetime(2026, 12, 16, 9, 0, tzinfo=_dt.timezone.utc).timestamp()
def _at(mins): return (_dt.datetime(2026, 12, 16, 9, 0, tzinfo=_dt.timezone.utc) - _dt.timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")
_it = [{"number": 1, "title": "Repeated runner failure: blocked on #12", "created_at": _at(5)}]
assert not F.near_same("repeated runner failure: blocked on #13!", _it, _now), "titles that differ only in a number are not near-same"
assert F.near_same("Repeated runner failure: blocked on #12!", _it, _now), "case and punctuation only: near-same within 10 min is refused"
for _a, _b in (("run #12", "run #13"), ("Token cut 1", "Token cut 2")):
    assert not F.near_same(_b, [{"number": 2, "title": _a, "created_at": _at(1)}], _now), f"{_a} vs {_b} is not refused"
assert not F.near_same("repeated runner failure: blocked on #13", [{**_it[0], "created_at": _at(11)}], _now), "older than 10 min is allowed"
assert not F.near_same("a different title", _it, _now)
print("ok: #4354 filer")

# #3845: runner defaults, lane label, and the Acceptance gate
_pl = lambda labels=(), paths=(), kind="issue": F.plan(kind, "game" if False else F.resolve(None, [])[0], "T", "b", labels, paths=paths)["labels"]
_l = _pl()
assert "model:sonnet" in _l and "effort:medium" in _l and "pack" in _l and "core" not in _l, _l
_l = _pl(["model:opus", "effort:high", "core"])
assert "model:opus" in _l and "model:sonnet" not in _l and "effort:high" in _l and "effort:medium" not in _l and "core" in _l and "pack" not in _l, _l
assert "core" in _pl(paths=["oren2/core.html"]) and "pack" not in _pl(paths=["oren2/core.html"])
assert "pack" in _pl(paths=["oren2/missions_new.js"]) and "core" not in _pl(paths=["oren2/missions_new.js"])
_g = lambda labels=(), paths=(): F.plan("issue", "game", "T", "b", labels, paths=paths)["labels"]   # the game project carries a standard pack label
_l = _g(paths=["oren2/core.html"]); assert "core" in _l and "pack" not in _l, _l
_l = _g(paths=["oren2/missions_new.js"]); assert "pack" in _l and "core" not in _l, _l
_l = _g(["review"], paths=["oren2/core.html"]); assert "review" in _l and "core" not in _l, _l
_r = _pl(["review"]); assert "review" in _r and "pack" not in _r and "core" not in _r, _r
_q = _pl(kind="question"); assert not any(x.startswith(("model:", "effort:")) for x in _q) and "pack" not in _q, _q
_pr = _pl(kind="pr"); assert "model:sonnet" not in _pr
# the gate: no '## Acceptance' = exit 2, nothing filed; exempt labels pass the gate
import io, contextlib
def _run(*a):
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        rc = F.main(["issue", "--dry-run", "--title", "Gate test x1", *a])
    return rc, err.getvalue()
rc, msg = _run("--body", "no list here")
assert rc == 2 and "Acceptance" in msg, (rc, msg)
for ex in ("needs-triage", "manual", "hand", "later", "P0"):
    rc, msg = _run("--body", "no list", "--label", ex); assert rc != 2 or "Acceptance" not in msg, (ex, rc, msg)
rc, msg = _run("--body", "x\n\n## Acceptance\n- a thing"); assert not (rc == 2 and "Acceptance" in msg), (rc, msg)
print("ok: #3845 filer defaults")

# 11 (#5711): a new issue with no P label gets exactly one, also while `intake-rules` is log or off; a P given by the caller or the intake cap stays the only one
import intake_cap
def ps(labels): return [l for l in labels if l in ("P0", "P1", "P2", "P3")]
def filed(title, *extra):
    sent = []
    F.gh = lambda args, **kw: (sent.append(list(args)), subprocess.CompletedProcess(args, 0, json.dumps({"number": 56}) if "-X" in args else "[]", ""))[1]
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        rc = F.main(["issue", "--wait", "--title", title, "--body", ACC, *extra])
    assert rc == 0, (title, extra, rc)
    post = [c for c in sent if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/issues")]
    assert len(post) == 1, sent
    return ps(a.split("=", 1)[1] for a in post[0] if a.startswith("labels[]="))
real_cap = intake_cap.for_filing
intake_cap.for_filing = lambda *a, **k: None
for mode in ("log", "off"):
    os.environ["HYGIENE_INTAKE_RULES"] = mode
    assert filed("Add a thing 5711") == ["P2"], mode
    assert filed("Broken thing 5711") == ["P1"], mode
    assert filed("Thing 5711", "--label", "bug") == ["P1"], mode
    assert filed("Thing 5711", "--label", "main-red") == ["P1"], mode
    assert filed("Thing 5711", "--creator", "main-red") == ["P1"], mode      # only the creator: tag says so
    assert filed("Thing 5711", "--label", "polish") == ["P3"], mode
    assert filed("Thing 5711", "--label", "P0") == ["P0"], mode
    assert filed("Broken thing 5711", "--label", "P3") == ["P3"], mode
    intake_cap.for_filing = lambda *a, **k: {"action": "low", "labels": ["P3"], "reason": "over the cap"}
    assert filed("Broken thing 5711") == ["P3"], mode                          # the cap replaces the default
    assert filed("Thing 5711", "--label", "P1") == ["P3"], mode
    intake_cap.for_filing = lambda *a, **k: None
os.environ.pop("HYGIENE_INTAKE_RULES")
intake_cap.for_filing = real_cap
assert ps(F.plan("pr", "infra", "Broken x", "b", head="h")["labels"]) == []
print("ok: #5711 priority at filing")

# #5704: one warning line names the near-same tasks, open and closed, also a closed one older than the 300 the cache keeps; a match only in that index never refuses
GC.RUNS = Path(tempfile.mkdtemp()); GC.CACHE = GC.RUNS / "gh_cache.json"
_old = "Daily upkeep closes protected tasks with no undo"
GC.CACHE.write_text(json.dumps({"ts": _t.time(), "open_complete": True, "closed_total": 900, "open": [{"number": 2000, "title": "Daily upkeep closes protected tasks without undo", "labels": []}],
    "closed": [{"number": 1000 + k, "title": f"thing {k} of another kind", "state": "CLOSED"} for k in range(GC.CLOSED_KEEP)]}), encoding="utf-8")
GC.closed_index_path().write_text(json.dumps({"items": {"12": _old, "13": "Nothing alike here"}}), encoding="utf-8")
_body = "One sentence that says what is wrong and why it matters to the whole factory, in more than a few plain words so the text is not tiny.\n\nIf never done: finished work is built again.\nFiles: tools/file.py\n" + ACC + "\n- y"
def _file(title, mode, *extra):
    os.environ["HYGIENE_INTAKE_RULES"] = mode; calls = []
    import jobq; (jobq._dir(None) / "filed.json").unlink(missing_ok=True)          # each case is the first filing of its title
    F.gh = lambda args, **kw: (calls.append(list(args)), subprocess.CompletedProcess(args, 0, json.dumps({"number": 3000, "html_url": "https://x/issues/3000"}), ""))[1]
    err, out = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out): rc = F.main(["issue", "--title", title, "--body", _body, "--path", "tools/file.py", *extra])
    return rc, [l for l in err.getvalue().splitlines() if l.startswith("warning: similar")], [c for c in calls if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/issues")]
for _mode in ("off", "log", "on"):
    rc, warn, posts = _file(_old, _mode, "--wait")                           # the SAME title as the old closed one
    assert rc == 0 and len(posts) == 1, (_mode, rc, posts)
    assert len(warn) == 1 and "#12 (closed)" in warn[0] and "#2000 (open)" in warn[0] and "#13" not in warn[0], (_mode, warn)
    rc, warn, posts = _file("Paint the garden fence in blue", _mode, "--wait"); assert rc == 0 and not warn and posts, (_mode, warn)
rc, warn, posts = _file(_old, "log", "--dry-run"); assert rc == 0 and len(warn) == 1 and not posts, (rc, warn)
rc, warn, posts = _file("Daily upkeep closes protected tasks without undo", "log", "--wait"); assert rc == 2 and not posts, "the same title in the cache list is refused as before"
os.environ.pop("HYGIENE_INTAKE_RULES")
print("ok: #5704 similar tasks warning")

# #6348: the CLI writes one text-free timing record even for a refusal.
timings = Path(os.environ["RUNNER_RUNS"]) / "file-timing.jsonl"
before = timings.read_text().splitlines() if timings.exists() else []
assert _run("--body", "private filing text")[0] == 2
after = timings.read_text().splitlines()
assert after[:-1] == before
row = json.loads(after[-1])
assert row["outcome"] == "refused" and row["kind"] == "issue"
assert row["total_s"] >= row["steps_s"]["imports"] >= 0
assert "private filing text" not in after[-1]

# A fresh cache allows no GitHub calls. A stale cache allows only the list read.
# Record unexpected calls too, since the production gates catch network failures.
import jobq
from unittest.mock import patch
import task_hygiene as TH

jobq.beat()
park_body = "Problem: the watchdog restarts lanes\nGain: speed, fewer lost runs\nMeasured: 4 failed runs in the log\n" + ACC
recent = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime())
pool = [
    {"number": n, "title": f"An existing retro task {n}", "created_at": recent,
     "createdAt": recent, "labels": ["creator:retro"], "state": "OPEN"}
    for n in range(1, intake_cap.PER_CREATOR + 1)
]
pool.append({"number": 99, "title": "Already filed before", "labels": [], "state": "OPEN"})
for fresh_cache in (True, False):
    GC.CACHE.write_text(json.dumps({"ts": _t.time() - (0 if fresh_cache else 86400),
                                   "open_complete": True, "open": pool, "closed": []}))
    calls = []

    def only_issue_list(args, **kw):
        calls.append(args)
        expected = ["api", f"repos/{GC.REPO}/issues?state=all&per_page=100&page=1"]
        assert not fresh_cache and args == expected, args
        return subprocess.CompletedProcess(args, 0, json.dumps(pool), "")

    F.gh = only_issue_list
    os.environ["HYGIENE_INTAKE_CAP"] = "on"
    os.environ["HYGIENE_INTAKE_RULES"] = "log"
    for case, title, body, extra, expected in (
        ("queued", "Paint the barn door", _body, [], 0),
        ("parked", "Stop the lanes restarting", park_body, ["--area", "factory", "--label", "P2"], 0),
        ("listed", "Weekly indexing concern", _body, ["--creator", "retro"], 0),
        ("refused", "Already filed before", _body, [], 2),
    ):
        os.environ["HYGIENE_VALUE_GATE"] = "on" if case == "parked" else "off"
        calls.clear()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            with patch.object(TH, "similar", wraps=TH.similar) as similar:
                rc = F.main(["issue", "--title", f"{title}{' live' if not fresh_cache and expected == 0 else ''}",
                             "--body", body, *extra])
        assert rc == expected, (case, rc, out.getvalue())
        assert len(calls) == (0 if fresh_cache else 1), (case, calls)
        row = json.loads(timings.read_text().splitlines()[-1])
        assert row["outcome"] == case and row["steps_s"]["list_cache"] > 0, row
        assert (row["steps_s"]["list_live"] > 0) == (not fresh_cache), row
        if case in ("parked", "listed"):
            assert out.getvalue().startswith("parked: queued j"), out.getvalue()
        if case == "queued":
            assert similar.call_count == 1, similar.call_args_list

# A broken log destination cannot change a successful result.
def blocked_log(path, *args, **kwargs):
    if path == timings:
        raise PermissionError("timing log unavailable")
    return real_open(path, *args, **kwargs)


real_open = Path.open
with patch.object(Path, "open", blocked_log):
    with contextlib.redirect_stdout(io.StringIO()):
        assert F.main(["comment", "--issue", "1", "--body", "test", "--dry-run"]) == 0
print("ok: #6348 timing, one comparison and cache/live network limits")

# A fuzzy match from the current list still reaches both the warning and intake.
GC.CACHE.write_text(json.dumps({"ts": _t.time(), "open_complete": True, "open": [],
                               "closed": [{"number": 98, "title": "Cloud backups skip the final checkpoint"}]}))
os.environ["HYGIENE_INTAKE_RULES"] = "on"
calls.clear()
with patch.object(TH, "similar", wraps=TH.similar) as similar:
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        rc = F.main(["issue", "--title", "Cloud backups skip the final checkpoints. ", "--body", _body])
assert rc == 2 and not calls and similar.call_count == 1
assert "#98 (closed)" in err.getvalue() and "near-same as closed #98" in err.getvalue(), err.getvalue()

# Failed GitHub writes and help have their own outcomes.
with patch.object(F, "gh", return_value=subprocess.CompletedProcess([], 2, "", "")):
    assert F.main(["comment", "--issue", "1", "--body", "fixture", "--wait"]) == 2
assert json.loads(timings.read_text().splitlines()[-1])["outcome"] == "failed"
with contextlib.redirect_stdout(io.StringIO()):
    try:
        F.main(["--help"])
    except SystemExit as exc:
        assert exc.code == 0
assert json.loads(timings.read_text().splitlines()[-1])["outcome"] == "help"

# ---------- #6743: one fixed command opens a PR from a text file ----------
import importlib.util
folder = Path(tempfile.mkdtemp())
TEXT = "## Summary\nSee `.claude/settings.json`: `git push origin main` and `gh pr merge 5` are refused.\n" + HEB
body_file = folder / "pr.md"; body_file.write_text(TEXT, encoding="utf-8-sig")        # a BOM (PowerShell) never reaches the PR
empty = folder / "empty.md"; empty.write_text(" \n", encoding="utf-8")
binary = folder / "binary.md"; binary.write_bytes(b"\xff\xfe\x00")
OPEN = []
def pr_gh(args, **kw):
    calls.append(list(args))
    if "POST" in args: return subprocess.CompletedProcess(args, 0, json.dumps({"number": 55, "html_url": "https://x/pull/55"}), "")
    return subprocess.CompletedProcess(args, 0, json.dumps(OPEN), "")
def open_pr(*extra):
    calls.clear(); out, err = io.StringIO(), io.StringIO()
    with patch.object(F, "gh", pr_gh), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = F.main(["pr", "--wait", "--head", "lane/9", "--title", "T-6743", *extra])
    return rc, out.getvalue(), err.getvalue()
def posts(): return [c for c in calls if "POST" in c]

# the text comes from the file, and --draft is a real boolean (-F), not the string "true"
rc, out, err = open_pr("--draft", "--body-file", str(body_file))
assert rc == 0 and out.strip() == "https://x/pull/55", (rc, out, err)
assert f"body={TEXT}" in posts()[0] and posts()[0][posts()[0].index("draft=true") - 1] == "-F", posts()
rc, out, err = open_pr("--body", "short")
assert rc == 0 and "draft=true" not in posts()[0] and "body=short" in posts()[0], posts()
# refused with a clear message, nothing filed
for extra, word in ((["--body-file", str(folder / "none.md")], "not found"), (["--body-file", str(empty)], "empty"),
                    (["--body-file", str(binary)], "UTF-8"), (["--body-file", str(body_file), "--body", "b"], "not both"),
                    (["--body-file", str(body_file), "--body", ""], "not both"), (["--body-file", ""], "not found")):
    rc, out, err = open_pr(*extra)
    assert rc == 2 and word in err and not calls, (extra, rc, err, calls)
with patch.object(F, "gh", pr_gh), contextlib.redirect_stderr(io.StringIO()):
    calls.clear()
    for flags in (["--draft"], ["--body-file", str(body_file)], ["--repo", "other/app"]):
        assert F.main(["comment", "--issue", "1", "--body", "b", "--wait", *flags]) == 2 and not calls, (flags, calls)
# an open PR of the branch is not opened twice: its address is printed
OPEN = [{"number": 40, "html_url": "https://x/pull/40"}]
rc, out, err = open_pr("--body-file", str(body_file))
assert rc == 0 and out.strip() == "https://x/pull/40" and not posts() and "already open" in err, (rc, out, err, calls)
assert calls[0][1].endswith("/pulls?state=open&head=igalgerman:lane/9"), calls
OPEN = []
# an unreadable list of open PRs files nothing
calls.clear()
with patch.object(F, "gh", lambda args, **kw: (calls.append(list(args)), subprocess.CompletedProcess(args, 1, "", "boom"))[1]), contextlib.redirect_stderr(io.StringIO()):
    assert F.main(["pr", "--wait", "--head", "lane/9", "--title", "T", "--body", "b"]) == 3
assert not posts(), calls
# --repo: the PR of an added project (a cloud session may not have its registry entry); no factory labels there
rc, out, err = open_pr("--repo", "other/app", "--body", "b")
assert rc == 0 and posts()[0][3] == "repos/other/app/pulls" and len(posts()) == 1 and calls[0][1].endswith("head=other:lane/9"), calls
print("ok: #6743 PR from a text file")

# the guard's own check passes the command, whatever protected steps the file names as text (no change under .claude/)
GUARD = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "guard.py"
spec = importlib.util.spec_from_file_location("guard", GUARD); G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
assert G.check("git push origin main") and G.check("gh pr merge 5")                        # the steps the text names are refused as commands
command = f'python3 tools/file.py pr --wait --draft --head lane/9 --title "T-6743" --body-file {body_file.as_posix()}'
for cmd in (command, "git push -u origin lane/9 && " + command):
    for branch in ("main", "lane/9"):
        assert not G.check(cmd, branch=lambda: branch), (cmd, G.check(cmd, branch=lambda: branch))
    hook = subprocess.run([sys.executable, str(GUARD)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}),
                          capture_output=True, text=True, encoding="utf-8")
    assert hook.returncode == 0, (cmd, hook.stderr)
print("ok: #6743 the guard lets the command through")
