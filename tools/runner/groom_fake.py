"""#4345 test helper for the groomer tests (test_groom*.py, test_owner_classes.py): a fake GitHub with issues in memory, a fake proposer and a fake reviewer.
Never the real gh, model or owner channel. Not used by production code."""
import json, os, tempfile, time
from pathlib import Path

NOW = 1_800_000_000          # a fixed clock (Israel: 2027-01-15 10:00, a Friday)

def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

def issue(n, title=None, body="## Acceptance\n- [ ] the thing is tidy (test_x.py)\n", labels=("creator:followup", "pack", "P2"), age=3 * 86400, state="OPEN", comments=()):
    return {"number": n, "title": title or f"Follow-up: tidy thing {n}", "body": body, "labels": list(labels), "createdAt": iso(NOW - age), "state": state, "comments": list(comments), "author": {"login": "oren-study-bot[bot]"}}

class FakeGH:
    """gh(argv, input=None) -> (rc, out) over a dict of issues; every call is kept in .calls; .fail = a set of verbs that fail."""
    def __init__(self, issues):
        self.issues = {i["number"]: json.loads(json.dumps(i)) for i in issues}; self.calls = []; self.fail = set(); self.prs = []      # prs: the open PRs GitHub has now (`gh pr list`, #5704)
    def __call__(self, argv, input=None):
        self.calls.append((list(argv), input))
        if argv[:2] == ["pr", "list"]:                                              # refuses what the real gh refuses: no repo, no field list
            if "pr list" in self.fail or "--repo" not in argv or "--json" not in argv: return 1, ""
            import repos
            return 0, json.dumps(self.prs if argv[argv.index("--repo") + 1] == repos.INFRA else [])
        if argv[:1] != ["issue"]: return 1, ""
        verb, n = argv[1], int(argv[2]); i = self.issues.get(n)
        if verb in self.fail: return 1, ""
        if i is None: return 1, ""
        if verb == "view": return 0, json.dumps({**i, "labels": [{"name": l} for l in i["labels"]]})
        if verb == "close":
            i["state"] = "CLOSED"
            if "--comment" in argv: i["comments"].append({"body": argv[argv.index("--comment") + 1], "createdAt": iso(NOW)})
            return 0, ""
        if verb == "reopen": i["state"] = "OPEN"; return 0, ""
        if verb == "comment": i["comments"].append({"body": argv[argv.index("--body") + 1], "createdAt": iso(NOW)}); return 0, ""
        if verb == "edit":
            if "--body-file" in argv: i["body"] = input
            if "--add-label" in argv: i["labels"] = sorted(set(i["labels"]) | set(argv[argv.index("--add-label") + 1].split(",")))
            if "--remove-label" in argv: i["labels"] = sorted(set(i["labels"]) - set(argv[argv.index("--remove-label") + 1].split(",")))
            return 0, ""
        return 1, ""
    def writes(self): return [c for c in self.calls if c[0][1] not in ("view", "list")]

def cache_of(gh, prs=()):
    """A ghcache-shaped dict from the fake's issues."""
    opn = [{**i, "labels": [{"name": l} for l in i["labels"]]} for i in gh.issues.values() if i["state"] == "OPEN"]
    clo = [{**i, "labels": [{"name": l} for l in i["labels"]], "closedAt": iso(NOW - 3600)} for i in gh.issues.values() if i["state"] != "OPEN"]
    return {"open": opn, "closed": clo, "prs": list(prs), "ts": NOW}

def merged_pr(number, fixes, files=("tools/runner/x.py",), title="Fix it"):
    return {"number": number, "title": title, "state": "MERGED", "mergedAt": iso(NOW - 7200), "body": f"Fixes #{fixes}", "headRefName": f"lane/{fixes}",
            "closingIssuesReferences": [{"number": fixes}], "files": [{"path": f} for f in files]}

def line(**d):
    base = {"confidence": "high", "harm": "H2", "need": "N1", "evidence": [], "reason": "r"}
    base.update(d); return json.dumps(base)

def setup(G, gh, prs=(), propose=None, review=None, root=None, world=None, events=(), week=None, tokens=0, runs=None):
    """Point the groomer at fakes; returns the runs folder."""
    runs = Path(runs or tempfile.mkdtemp(prefix="groom-runs-"))
    G.IO.clear()
    G.IO.update({"runs": str(runs), "gh": gh, "cache": lambda: cache_of(gh, prs), "world": lambda: (world or {}), "root": (lambda: root) if root else (lambda: tempfile.gettempdir()),
                 "propose": propose or (lambda t: (True, "", 0)), "review": review or confirm_all, "events": lambda: list(events),
                 "week": lambda: (week if week is not None else {"week_pct": 40.0, "week_projected": 80.0}), "tokens_today": lambda now: tokens,
                 "tell": lambda t: TOLD.append(t), "alarm": lambda s, t: ALARMS.append((s, t)), "file_issue": lambda title, body, labels: FILED.append((title, body, labels)) or 9000 + len(FILED),
                 "commit_ok": lambda sha: sha.startswith("abc"), "alarm_active": lambda rule: rule != "CLEARED-RULE" and None})
    return runs

TOLD, ALARMS, FILED = [], [], []
PROMPTS = []

def confirm_all(text, effort):
    import re
    PROMPTS.append((effort, text))
    return True, "\n".join(f"CONFIRM {m}" for m in re.findall(r"=== ITEM (\w+) ===", text)), 100

def reject_all(text, effort):
    import re
    PROMPTS.append((effort, text))
    return True, "\n".join(f"REJECT {m}: the task is still needed" for m in re.findall(r"=== ITEM (\w+) ===", text)), 100

def flags(**kw):
    for k, v in kw.items(): os.environ["HYGIENE_" + k.upper().replace("-", "_")] = v
