"""#2453 a failing nightly run alarms once (orchestrator + Slack/Dot); green, running, and an already-seen failure do not.
#6465 the moved-clock jobs' date-bound notices become tasks: one per file, never a second while one is open, one for all over 5, nothing from an unreadable result.
Run: python3 tools/runner/test_nightly_ci_watch.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re
import nightly_ci_watch as N

red = {"id": 7, "status": "completed", "conclusion": "failure", "name": "tests-nightly", "html_url": "https://x/7"}
green = {"id": 8, "status": "completed", "conclusion": "success"}
run = {"id": 9, "status": "in_progress", "conclusion": None}
t, seen = N.check([red], None); assert t and "NIGHTLY CI FAILED" in t and "7" in t and seen == 7, t
assert N.check([red], 7) == (None, 7), "the same failed run alarms once"
assert N.check([green, red], None)[0] is None, "the newest finished run decides: green after red = quiet"
assert N.check([run, red], None)[0] is not None, "a running run is skipped, the last finished one counts"
assert N.check([], None) == (None, None) and N.check(None, 3) == (None, 3)
sent, st = [], {}
get = lambda p: {"workflow_runs": [red]} if "tests-nightly.yml" in p else None
assert N.tick(st, get, sent.append, now=10_000) and len(sent) == 1
assert N.tick(st, get, sent.append, now=10_100) is None and len(sent) == 1, "reads GitHub at most hourly"
assert N.tick(st, get, sent.append, now=20_000) is None and len(sent) == 1, "the same run is not alarmed twice"
assert N.tick({}, lambda p: 1 / 0, sent.append, now=1) is None, "never raises"

# #6465 ---- date-bound tasks, with a fake gh
class Gh:
    """The REST paths the watch reads, and the issues tools/file.py creates."""
    def __init__(self): self.issues, self.runs, self.jobs, self.notes, self.down, self.n = [], [], {}, {}, "", 100
    def night(self, rid, files30=(), files90=(), conclusion="success", job_conclusion="success", note=True):
        self.runs.insert(0, {"id": rid, "status": "completed", "conclusion": conclusion, "html_url": f"https://x/runs/{rid}"})
        self.jobs[rid] = [{"id": rid * 10 + 1, "name": "tools", "conclusion": "success"}]
        for k, (days, files) in enumerate(((30, files30), (90, files90))):
            jid = rid * 10 + 2 + k
            self.jobs[rid].append({"id": jid, "name": f"moved-clock ({days})", "conclusion": job_conclusion})
            self.notes[jid] = [{"title": "", "message": "Node 20 is deprecated"}] + ([{"title": "date-bound", "message": f"offset={days} files={','.join(files)}"}] if note else [])
    def get(self, path):
        if self.down and self.down in path: return None
        if path.startswith("actions/workflows/"): return {"workflow_runs": self.runs}
        m = re.match(r"actions/runs/(\d+)/jobs", path)
        if m: return {"jobs": self.jobs[int(m[1])]}
        m = re.match(r"check-runs/(\d+)/annotations", path)
        if m: return self.notes[int(m[1])]
        m = re.match(r"issues/(\d+)$", path)
        if m: return next((i for i in self.issues if i["number"] == int(m[1])), None)
        if path.startswith("issues?state=open"): return [i for i in self.issues if i["state"] == "open"]
        raise AssertionError(path)
    def file(self, title, body, labels):
        self.n += 1
        self.issues.append({"number": self.n, "title": title, "body": body, "labels": [{"name": l} for l in labels], "state": "open"})
        return self.n

def night(gh, state_file, now, alarms=None):
    """One watchdog pass after a restart: a fresh in-memory state, only the disk and GitHub remember."""
    N.tick({}, gh.get, (alarms if alarms is not None else []).append, now=now * 10_000, file=gh.file, state_file=state_file)

def fresh(): return Gh(), os.path.join(tempfile.mkdtemp(), "nightly_dated.json")
A, B = "tools/test_a.py", "tools/runner/test_b.py"
gh, sf = fresh(); said = []
gh.night(1, [A], [A, B]); night(gh, sf, 1, said)
assert [i["title"] for i in gh.issues] == [f"Date-bound test: {B} (run 1)", f"Date-bound test: {A} (run 1)"] and said == [], (gh.issues, said)
b, a = gh.issues
assert A in a["body"] and "+30, +90 days" in a["body"] and "+90 days" in b["body"] and "+30" not in b["body"].split("## Acceptance")[0], b["body"]
for i in (a, b):
    lines = i["body"].splitlines()
    assert "https://x/runs/1" in i["body"] and {"ready-for-agent", "pack", "P1"} <= set(lines) and "## Acceptance" in lines and "- [ ] " in i["body"], i["body"]
    assert {l["name"] for l in i["labels"]} >= {"ready-for-agent", "pack", "P1"}
night(gh, sf, 2); assert len(gh.issues) == 2, "the same run after a watchdog restart files nothing"
gh.night(2, [A], [A, B]); night(gh, sf, 3); assert len(gh.issues) == 2, "the next night: the tasks are open"
os.remove(sf); night(gh, sf, 4); assert len(gh.issues) == 2, "also with the state file lost"
a["state"] = "closed"; gh.night(3, [A], [B]); night(gh, sf, 5)
assert [i["title"] for i in gh.issues][2:] == [f"Date-bound test: {A} (run 3)"], "closed and still date-bound = a new task"

# more than 5 files: one task that lists them all; its files are covered on the next night
many = [f"tools/test_{k}.py" for k in range(6)]
gh, sf = fresh(); gh.night(1, many[:4], many[2:]); night(gh, sf, 1)
assert len(gh.issues) == 1 and all(f in gh.issues[0]["body"] for f in many) and "6 files" in gh.issues[0]["title"], gh.issues
gh.night(2, many, many + ["tools/test_new.py"]); night(gh, sf, 2)
assert len(gh.issues) == 2 and gh.issues[1]["title"] == "Date-bound test: tools/test_new.py (run 2)", gh.issues
gh, sf = fresh(); gh.night(1, many[:5]); night(gh, sf, 1); assert len(gh.issues) == 5, "5 files = 5 tasks"

# an unreadable result files nothing and is read again on the next pass
for down in ("actions/runs/", "check-runs/", "issues?state=open"):
    gh, sf = fresh(); gh.night(1, [A], [A]); gh.down = down; night(gh, sf, 1); assert gh.issues == [], down
    gh.down = ""; night(gh, sf, 2); assert len(gh.issues) == 1, down
gh, sf = fresh(); gh.night(1, note=False); night(gh, sf, 1); assert gh.issues == []      # a green job whose notice cannot be read yet
gh.night(1, [A]); night(gh, sf, 2); assert len(gh.issues) == 1, "read again"
# a filing that fails, or answers with another issue (the intake cap's rolling list), is tried again, and nothing is doubled
gh, sf = fresh(); gh.night(1, [A, B]); real = gh.file
gh.file = lambda t, body, l: None if A in t else real(t, body, l); night(gh, sf, 1); assert len(gh.issues) == 1
gh.issues.append({"number": 7, "title": "Rolling list: main-red", "body": "", "state": "open"})
gh.file = lambda t, body, l: 7; night(gh, sf, 2); assert len(gh.issues) == 2
gh.file = real; night(gh, sf, 3); assert [i["title"] for i in gh.issues if A in i["title"]] == [f"Date-bound test: {A} (run 1)"] and len(gh.issues) == 3, gh.issues
# a broken mechanism: the run is red -> the existing alarm; the job with no result files nothing, the other offset still counts
gh, sf = fresh(); said = []
gh.night(1, conclusion="failure", job_conclusion="failure", note=False); night(gh, sf, 1, said)
assert gh.issues == [] and len(said) == 1 and "NIGHTLY CI FAILED" in said[0], said
gh.night(2, [A], conclusion="failure"); gh.jobs[2][2].update(conclusion="failure"); gh.notes[23] = []; night(gh, sf, 2)
assert len(gh.issues) == 1 and "+30 days" in gh.issues[0]["body"], gh.issues
# only the known notice counts, never a path from another line
gh, sf = fresh(); gh.night(1); gh.notes[12] = [{"title": "other", "message": f"offset=30 files={A}"}, {"title": "date-bound", "message": "offset=30 files="}]; night(gh, sf, 1); assert gh.issues == []
print("test_nightly_ci_watch: ok")
