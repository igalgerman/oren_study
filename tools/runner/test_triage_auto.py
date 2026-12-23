"""#4834: the mechanical triage step (model/effort from the files named). Fixtures only, no network.
Run: python3 tools/runner/test_triage_auto.py"""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import triage_auto as T

M = lambda d: (d["model"], d["effort"])
# the rows the code decides
assert M(T.decide(["tools/runner/lanes.py", "tools/runner/test_lanes.py"])) == ("opus", "medium")
assert M(T.decide(["tools/runner/fixlock.py"])) == ("opus", "medium")
assert M(T.decide(["tools\\runner\\merge_ok.py"])) == ("opus", "medium")
assert M(T.decide(["tools/runner/governor.py"])) == ("opus", "medium")
assert M(T.decide(["docs/agents/models.md"])) == ("sonnet", "medium")
assert M(T.decide(["tools/runner/test_a.py", "tools/runner/test_b.py", "docs/x.md", "docs/y.md"])) == ("sonnet", "medium")   # docs/tests only: any count
assert M(T.decide(["tools/file.py", "tools/runner/triage_auto.py", "docs/agents/triage-labels.md"])) == ("sonnet", "medium")
assert M(T.decide(["./tools/runner/eta.py"])) == ("sonnet", "medium")
# left for the inbox
assert T.decide([])["model"] is None
assert T.decide(["tools/runner/watchdog.py"])["model"] is None              # big files: lock logic or not is a judgment
assert T.decide(["tools/runner/runner.py", "tools/runner/merge.py"])["model"] is None
assert T.decide(["FLOW.md"])["model"] is None                                # a rule change
assert T.decide(["oren2/talents.js"])["model"] is None                       # game: kid UI is a judgment row
assert T.decide(["oren2/tests/x.spec.js"])["model"] is None                  # game tree, even a test
assert T.decide(["tools/a.py", "tools/b.py", "tools/c.py", "tools/d.py"])["model"] is None   # > 3 tooling files
assert T.decide(["tools/runner/merge.py"], ["model:sonnet"])["model"] is None   # the filer's pick is kept
assert T.decide(["docs/x.md"], ["effort:high"])["model"] is None
# never fable
for ps in (["tools/runner/runner.py"], ["tools/runner/merge.py"], ["docs/x.md"], ["tools/a.py"], ["oren2/core.html"], []):
    assert T.decide(ps)["model"] in (None, "sonnet", "opus")

# apply swaps model/effort only on a decision
assert T.apply(["pack", "model:sonnet", "effort:high"], {"model": "opus", "effort": "medium"}) == ["pack", "model:opus", "effort:medium"]
assert T.apply(["pack"], {"model": None, "effort": None}) == ["pack"]

# file.py hook: the safety net is left for undecided issues (file.py adds it later), and a log line is written
assert T.labels_for(["tools/runner/merge_ok.py"], ["manual"], "t") == ["manual", "model:opus", "effort:medium"]
assert T.labels_for([], ["manual"], "t2") == ["manual"]
log = T.LOG.read_text(encoding="utf-8")
assert "model:opus effort:medium" in log and "left for the inbox (no files named)" in log, log
n = len(log.splitlines()); T.labels_for(["docs/x.md"], [], "t3", write=False)
assert len(T.LOG.read_text(encoding="utf-8").splitlines()) == n       # dry run: no log line

# paths from an issue body, and the comparison the dry run prints
body = "Change tools/runner/governor.py and docs/agents/models.md. See FLOW.md, not oren2game/x.js or http://x/tools/y.py."
assert T.paths_in(body) == ["tools/runner/governor.py", "docs/agents/models.md", "FLOW.md"], T.paths_in(body)
same, line = T.compare({"number": 5, "title": "t", "body": body.replace("See FLOW.md, ", ""), "labels": ["model:opus", "effort:medium"]})
assert same is True and "same" in line
same, line = T.compare({"number": 6, "title": "t", "body": "docs/a.md", "labels": ["model:sonnet", "effort:high"]})
assert same is False and "DIFFERENT" in line
same, line = T.compare({"number": 7, "title": "t", "body": "oren2/talents.js", "labels": ["model:opus", "effort:high"]})
assert same is None and "inbox" in line

# file.py: a decided issue goes out with the code's labels; an undecided one keeps the safety net
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import file as F
lab = F.with_defaults(T.labels_for(["tools/runner/governor.py"], [], write=False), ["tools/runner/governor.py"])
assert "model:opus" in lab and "effort:medium" in lab and "model:sonnet" not in lab, lab
lab = F.with_defaults(T.labels_for(["oren2/talents.js"], [], write=False), ["oren2/talents.js"])
assert "model:sonnet" in lab and "effort:medium" in lab, lab

# an existing issue (fake gh, no network): only the safety net is replaced; someone's own pick is kept; --dry-run writes nothing
import subprocess
calls = []
F.gh = lambda args, **kw: (calls.append(args), subprocess.CompletedProcess(args, 0, "[]", ""))[1]
F.duplicates = lambda repo, title, run=None: [{"number": 9, "title": title, "state": "OPEN"}, {"number": 1, "title": title, "state": "OPEN"}]
I = lambda labels: {"number": 1, "title": "x", "body": "edit tools/runner/governor.py", "labels": ["pack", "area:factory", "sub:lanes", *labels]}
line = T.run_one("o/r", I(["model:sonnet", "effort:medium"]), dry=True)
assert "+model:opus" in line and "-model:sonnet" in line and "same title as #9" in line and not calls, (line, calls)
line = T.run_one("o/r", I(["model:sonnet", "effort:high"]), dry=False)
assert "filer gave" in line and not calls, (line, calls)
line = T.run_one("o/r", I(["model:fable", "effort:high"]), dry=False)
assert "filer gave" in line and not calls
T.run_one("o/r", I(["model:sonnet", "effort:medium"]), dry=False)
assert calls[0][-1] == "labels[]=model:opus" and calls[1][2] == "DELETE" and calls[1][-1].endswith("/labels/model:sonnet"), calls
print("test_triage_auto ok")
