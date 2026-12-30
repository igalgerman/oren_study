"""#1597: the skill usage check, the wired-in inventory and the visible load failure. Run: python3 tools/runner/test_skill_usage.py"""
import os, re, sys, tempfile, json
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import skill_usage as S, runner as R

ROOT = Path(__file__).resolve().parents[2]
def use(i, name): return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": "Skill", "input": {"skill": name}}]}}
def res(i, err=False): return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "is_error": err, "content": "x"}]}}
def start(text): return {"type": "user", "message": {"content": text}}

# roles come from the real runner prompts
assert S.role_of(R.remote_worker_prompt(1, "pack")) == "worker"
assert S.role_of(R.remote_worker_prompt(1, "pack", bug=True)) == "worker-bug"
assert S.role_of(R.remote_review_prompt(1, 2)) == "reviewer"
assert S.role_of(R.remote_review_prompt(1, 2, plan={"light": True})) == "reviewer-light"
assert S.role_of("hello") == ""
import review_cut      # #5615: a one-context reviewer must NOT load code-review: nothing is missing, no alarm; the even half still needs it
one = R.remote_review_prompt(1, 2) + review_cut.one_context_text("- a", 1, 3, "o/r")
assert S.role_of(one) == S.role_of(one.replace("\n", " ")) == "reviewer-light"
row1 = S.row_from_comments(S.role_of(one), ["SKILLS-USED: none\nVERDICT: PASS"]); assert row1["missing"] == [] and S.alarm_text([row1]) == "", row1
assert S.row_from_comments(S.role_of(R.remote_review_prompt(1, 2)), ["SKILLS-USED: none\nVERDICT: PASS"])["missing"] == ["code-review"]

# scan: full name or short, failed load not counted as used
assert S.scan([use("a", "mattpocock-skills:tdd"), res("a"), use("b", "pr"), res("b", True)]) == (["tdd"], ["pr"])
assert S.scan([use("a", "pr"), res("a", True), use("b", "pr"), res("b")]) == (["pr"], [])   # retry that worked

# a review without code-review is flagged; with it, not; a docs-only light review needs none
rows = [start(R.remote_review_prompt(1, 2)), use("a", "Explore")]
r = S.row_for(rows, "s1", now=10**7)
assert r["role"] == "reviewer" and r["missing"] == ["code-review"], r
assert S.row_for([start(R.remote_review_prompt(1, 2)), use("a", "mattpocock-skills:code-review"), res("a")])["missing"] == []
assert S.row_for([start(R.remote_review_prompt(1, 2, plan={"light": True}))])["missing"] == []
assert S.row_for([start(R.remote_worker_prompt(1, "pack")), use("a", "tdd"), res("a"), {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "g", "name": "Bash", "input": {"command": "gh pr create --draft"}}]}}])["missing"] == ["pr"]
assert S.row_for([start("some other session")]) is None
# #4870: a PR opened by REST (gh api .../pulls -f title=...) also needs the pr skill; a read of the pulls list does not
_b = lambda cmd: {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "g", "name": "Bash", "input": {"command": cmd}}]}}
assert S.opened_pr([_b("gh api repos/o/r/pulls -f title=x -f head=lane/1 -f base=main")])
assert S.opened_pr([_b("gh api -X POST repos/o/r/pulls -F body=@b.md")])
assert not S.opened_pr([_b("gh api repos/o/r/pulls?state=open")]) and not S.opened_pr([_b("gh api repos/o/r/pulls/7/comments -f body=x")])

# alarm text + once per 3 h
runs = Path(tempfile.mkdtemp()); S.record(r, runs); S.record(S.row_for([start(R.remote_review_prompt(1, 2))], "s2", 10**7), runs)
got = []; txt = S.tick(lambda rule, subj, t: got.append(t), now=10**7+500, runs=runs)
assert "reviewer without code-review x2" in txt and len(got) == 1, (txt, got)
S.tick(lambda rule, subj, t: got.append(t), now=10**7+600, runs=runs); assert len(got) == 1, "alarm repeated inside 3 h"
assert S.alarm_text([r], now=10**7 + 2 * S.DAY) == "", "old rows do not alarm"
assert S.alarm_text([{"ts": 1, "role": "worker", "missing": []}], now=2) == ""

# a failed load is visible: every worker/reviewer prompt says how
for p in (R.remote_worker_prompt(1, "pack"), R.worker_prompt(1, "pack"), R.remote_review_prompt(1, 2), R.api_review_prompt(1, 2)):
    assert "SKILL-LOAD-FAILED" in p, p[:80]

# inventory: every copy in docs/agents/skills is in the README table, and the table names no missing file
readme = (ROOT / "docs/agents/skills/README.md").read_text(encoding="utf-8")
files = {f.name for f in (ROOT / "docs/agents/skills").glob("*.md") if f.name != "README.md"}
named = {m for row in readme.splitlines() if row.startswith("| `") for m in re.findall(r"`([\w-]+\.md)`", row.split("|")[2])}   # the Source column only
assert files <= named, f"skill copies not wired in README: {sorted(files - named)}"
assert named <= files, f"README names missing files: {sorted(named - files)}"
for sk in S.REQUIRED["worker"] + S.REQUIRED["reviewer"] + S.REQUIRED["worker-bug"]:
    assert sk in readme, f"required skill {sk} missing in the inventory"
# #1597 round 2: every copy is referenced outside the README, and the plugin skills have a loadable project copy
import subprocess
for f in sorted(files):
    stem = f[:-3]
    hit = subprocess.run(["git", "grep", "-l", "-e", f"skills/{stem}", "-e", f, "--", ".", ":!docs/agents/skills/README.md", ":!tools/runner/test_skill_usage.py", f":!docs/agents/skills/{f}"],
                         cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert hit, f"skill copy {f} is in the README but no file outside it names it"
for sk in ("tdd", "pr", "code-review", "triage"):
    md = (ROOT / f".claude/skills/mp-{sk}/SKILL.md").read_text(encoding="utf-8")
    assert md.startswith("---\nname: mp-" + sk + "\n"), sk
    assert f"mp-{sk}" in readme
assert "mattpocock-skills@claude-plugins-official" in json.loads((ROOT / ".claude/settings.json").read_text())["enabledPlugins"]
# the prompts name the fallback order and the self-report line
for p in (R.remote_worker_prompt(1, "pack"), R.worker_prompt(1, "pack"), R.review_prompt(1, 2), R.remote_review_prompt(1, 2), R.api_review_prompt(1, 2)):
    assert "mp-<name>" in p and "SKILLS-USED:" in p and "SKILL-LOAD-FAILED" in p, p[:80]

# short names: the project copy counts like the plugin
assert S.short("mp-code-review") == "code-review" and S.short("mattpocock-skills:pr") == "pr"
# a read-only review worker needs no skill (no false alarm)
assert S.role_of(R.worker_prompt(1, "review")) == "worker-review"   # review-lane issues run as local workers
assert S.row_for([start(R.worker_prompt(1, "review"))])["missing"] == []

# one row per session: the last Stop wins, an early 'missing' row is replaced
runs2 = Path(tempfile.mkdtemp())
S.record(S.row_for([start(R.remote_review_prompt(1, 2))], "sX", 10**7), runs2)
S.record(S.row_for([start(R.remote_review_prompt(1, 2)), use("a", "code-review"), res("a")], "sX", 10**7 + 5), runs2)
rows2 = [json.loads(l) for l in (runs2 / "skill_usage.jsonl").read_text().splitlines()]
assert len(rows2) == 1 and rows2[0]["missing"] == [], rows2

# CLOUD: the session's comment is the evidence (its transcript never reaches this machine)
rv = R.remote_review_prompt(1, 2)
ok = S.row_from_comments("reviewer", ["...\nSKILLS-USED: mattpocock-skills:code-review\nVERDICT: PASS"], "https://claude.ai/code/session_a", 10**7)
assert ok["used"] == ["code-review"] and ok["missing"] == [] and ok["src"] == "comment", ok
none = S.row_from_comments("reviewer", ["Reviewed by hand.\nVERDICT: PASS"], "s", 10**7)
assert none["missing"] == ["code-review"], none                      # no self-report = used nothing
bad = S.row_from_comments("reviewer", ["SKILL-LOAD-FAILED: code-review\nSKILLS-USED: code-review\nVERDICT: PASS"], "s", 10**7)
assert bad["failed"] == ["code-review"] and bad["missing"] == ["code-review"], bad
# #1724: the plugin name failed to load, the project copy mp-code-review loaded = the accepted fallback, no alarm
fb = S.row_from_comments("reviewer", ["SKILL-LOAD-FAILED: mattpocock-skills:code-review\nSKILLS-USED: mp-code-review\nVERDICT: PASS"], "s", 10**7)
assert fb["missing"] == [] and fb["used"] == ["code-review"], fb
fb2 = S.row_from_comments("reviewer", ["SKILL-LOAD-FAILED: mp-code-review\nSKILLS-USED: mp-code-review"], "s", 10**7)
assert fb2["missing"] == ["code-review"], fb2                         # the same name failed and used is still a miss
runs4 = Path(tempfile.mkdtemp()); S.record(fb, runs4)
assert S.tick(lambda *a: 1/0, now=10**7 + 5, runs=runs4) == ""        # the alarm does not count the accepted copy
assert S.row_from_comments("worker", ["SKILLS-USED: mp-tdd, mattpocock-skills:pr"], "s")["missing"] == []
# #1939: workers write SHORT names in SKILLS-USED; a failed PLUGIN name (prefixed) never cancels that short use (the mp-<name> copy loaded)
fb3 = S.row_from_comments("worker", ["SKILL-LOAD-FAILED: mattpocock-skills:tdd, mattpocock-skills:pr\nSKILLS-USED: tdd, pr"], "s", 10**7)
assert fb3["missing"] == [] and fb3["used"] == ["pr", "tdd"], fb3
fb4 = S.row_from_comments("worker", ["SKILL-LOAD-FAILED: mattpocock-skills:tdd\nSKILLS-USED: mp-tdd, mp-pr"], "s", 10**7)
assert fb4["missing"] == [], fb4
none2 = S.row_from_comments("worker", ["SKILL-LOAD-FAILED: mattpocock-skills:tdd\nno self-report"], "s", 10**7)
assert none2["missing"] == ["tdd", "pr"], none2                       # neither loaded still alarms
assert S.row_from_comments("nobody", ["x"]) is None
# the runner hook records it (role from the task prompt) and the alarm sees it
runs3 = Path(tempfile.mkdtemp())
S.note_comments(rv, ["VERDICT: PASS"], "https://claude.ai/code/session_b", runs3, now=10**7)
S.note_comments(rv, ["VERDICT: PASS"], "https://claude.ai/code/session_b", runs3, now=10**7 + 1)      # same session twice = one row
got3 = []; txt3 = S.tick(lambda rule, subj, t_: got3.append(t_), now=10**7 + 10, runs=runs3)
assert "reviewer without code-review x1" in txt3 and len(got3) == 1, txt3
assert S.note_comments("some other prompt", ["x"], "s", runs3) is None
# a cloud-event-shaped transcript (assistant tool_use Skill + tool_result) goes through the same row_for
ev = [start(rv), use("e1", "mattpocock-skills:code-review"), res("e1")]
assert S.row_for(ev, "session_c")["missing"] == []
# the runner wiring: cloud reviewer and cloud worker both record a row
import remote as RM
seen = []; R.note_skills = lambda task, bodies, session, new_pr=None, code=None: seen.append((S.role_of(task), bodies, session))
R.remote_review(1, 2, "", lambda *a, **k: {"ok": True, "url": "u"}, lambda: {"state": "done", "line": "VERDICT: PASS", "body": "SKILLS-USED: code-review\nVERDICT: PASS"}, lambda s_: None, lambda: 0)
assert seen and seen[0][0] == "reviewer" and "SKILLS-USED" in seen[0][1][0], seen

# #2830: every required skill is asked for by the prompts of its role (cloud and local), and has a project copy
PROMPTS = {"worker": [R.remote_worker_prompt(1, "pack"), R.worker_prompt(1, "pack")],
           "worker-bug": [R.remote_worker_prompt(1, "pack", bug=True), R.worker_prompt(1, "pack", bug=True)],
           "reviewer": [R.remote_review_prompt(1, 2), R.review_prompt(1, 2)]}
for role, ps in PROMPTS.items():
    for sk in S.REQUIRED[role]:
        assert (ROOT / ".claude" / "skills" / f"mp-{sk}" / "SKILL.md").exists(), f"no project copy mp-{sk}"
        for p_ in ps: assert (f"mattpocock-skills:{sk}" in p_ or  # #3228: the reviewer names the project copy
                                             f"mp-{sk} skill" in p_), f"{role} prompt does not ask for the {sk} skill: {p_[:80]}"
# no prompt offers 'by hand' before the project copy was tried
for p_ in [x for ps in PROMPTS.values() for x in ps]:
    assert "if it cannot load, write the failing test first anyway" not in p_
    assert "do the step by hand" in p_ and p_.index("project copy") < p_.index("by hand")
# only skill names on a SKILLS-USED line count; free text (brackets, words) does not
ft = S.row_from_comments("worker", ["SKILLS-USED: tdd (pr and diagnosing-bugs done by hand: not loaded)"], "s", 10**7)
assert ft["used"] == ["tdd"] and ft["missing"] == ["pr"], ft
ft2 = S.row_from_comments("worker", ["SKILLS-USED: tdd, pr"], "s", 10**7)
assert ft2["used"] == ["pr", "tdd"] and ft2["missing"] == [], ft2
# #2830 (12 Dec alarm): a worker that decorates the line (bold, bullet, backticks, quote) still counts
for deco in ("**SKILLS-USED:** mp-tdd, mp-pr", "- SKILLS-USED: `mp-tdd`, `mp-pr`", "> SKILLS-USED: mp-tdd, mp-pr", "`SKILLS-USED: mp-tdd, mp-pr`", "SKILLS-USED : mp-tdd, mp-pr"):
    d_ = S.row_from_comments("worker", ["done\n" + deco + "\nRESULT: DONE u"], "s", 10**7)
    assert d_["used"] == ["pr", "tdd"] and d_["missing"] == [], (deco, d_)
# #2830 fix round: every project copy starts with its frontmatter on line 1, named mp-<skill>
for d in sorted((ROOT / ".claude" / "skills").glob("mp-*")):
    assert (d / "SKILL.md").read_text(encoding="utf-8").startswith(f"---\nname: {d.name}\n"), f"{d.name}: frontmatter must start on line 1"

# ---- #3836: full session ids, no false mp-pr miss without a new PR, the prompts ask for mp-pr at the `gh pr create` step ----
SID1 = "https://claude.ai/code/session_01ABCDEFGHIJKLMNOPQRSTUV"; SID2 = "https://claude.ai/code/session_01ABCDEFGHIJKLMNOPQRSTUW"   # share the first 40 chars
assert SID1[:40] == SID2[:40] and SID1 != SID2
r1 = S.row_from_comments("worker", ["SKILLS-USED: tdd, pr"], SID1, 10**7); r2 = S.row_from_comments("worker", ["no self-report"], SID2, 10**7)
assert r1["session"] == SID1 and r2["session"] == SID2, "the full session id is kept (comment rows)"
assert S.row_for([start(R.remote_worker_prompt(1, "pack"))], SID1, 10**7)["session"] == SID1, "the full session id is kept (transcript rows)"
runs5 = Path(tempfile.mkdtemp()); S.record(r1, runs5); S.record(r2, runs5)
rows5 = [json.loads(l) for l in (runs5 / "skill_usage.jsonl").read_text().splitlines()]
assert [r["session"] for r in rows5] == [SID1, SID2] and rows5[0]["missing"] == [] and rows5[1]["missing"] == ["tdd", "pr"], rows5   # two sessions, two rows, none overwritten
# rows stored by the old code (id cut to 40 chars) are still read and counted; the same session written again with its full id replaces the cut row (no double count)
cut = {"ts": 10**7, "session": SID1[:40], "role": "worker", "used": ["tdd"], "failed": [], "missing": ["pr"], "src": "comment", "new_pr": True}
runs6 = Path(tempfile.mkdtemp()); (runs6 / "skill_usage.jsonl").write_text(json.dumps(cut) + "\n", encoding="utf-8")
assert "worker without pr x1" in S.alarm_text([json.loads(l) for l in (runs6 / "skill_usage.jsonl").read_text().splitlines()], now=10**7 + 5)
S.record(r1, runs6)
rows6 = [json.loads(l) for l in (runs6 / "skill_usage.jsonl").read_text().splitlines()]
assert len(rows6) == 1 and rows6[0]["session"] == SID1 and rows6[0]["missing"] == [], rows6
# no new PR (a verify-only round on an open PR, or a task that needs no PR): no mp-pr miss; tdd is still counted
for kind in ("verify-only round on an open PR", "task that needs no PR"):
    v = S.row_from_comments("worker", ["SKILLS-USED: tdd\nRESULT: DONE"], SID1, 10**7, new_pr=False)
    assert v["missing"] == [] and v["new_pr"] is False, (kind, v)
    v2 = S.row_from_comments("worker", ["RESULT: DONE"], SID1, 10**7, new_pr=False)
    assert v2["missing"] == ["tdd"], (kind, v2)          # a missing tdd is counted correctly, not hidden and not turned into pr
    b = S.row_from_comments("worker-bug", ["RESULT: DONE"], SID1, 10**7, new_pr=False)
    assert b["missing"] == ["diagnosing-bugs", "tdd"], (kind, b)
# a run that opened a new PR without loading mp-pr is still counted (new_pr True, and unknown = True)
for np_ in (True, None):
    c = S.row_from_comments("worker", ["SKILLS-USED: tdd\nRESULT: DONE u"], SID1, 10**7, new_pr=np_)
    assert c["missing"] == ["pr"], (np_, c)
assert S.note_comments(R.remote_worker_prompt(1, "pack"), ["SKILLS-USED: tdd"], SID1, Path(tempfile.mkdtemp()), now=10**7, new_pr=False)["missing"] == []
# the runner decides new_pr: a PR that was open before the session (draft resume) or a RESULT with no PR is not a new PR
assert R.new_pr_of(False, {"pr": {"number": 5}, "line": "RESULT: DONE https://github.com/o/r/pull/5"}) is True
assert R.new_pr_of(True, {"pr": {"number": 5}, "line": "RESULT: DONE https://github.com/o/r/pull/5"}) is False
assert R.new_pr_of(False, {"line": "RESULT: DONE no PR needed (report)"}) is False
assert R.new_pr_of(False, {"line": "RESULT: DONE https://github.com/o/r/pull/9"}) is True
# the cause (#3836): the mp-pr / mp-tdd loads were asked far from the step that needs them; now each is asked AT its step, in the cloud and the local prompt
for p_ in (R.remote_worker_prompt(1, "pack"), R.worker_prompt(1, "pack")):
    i_create = p_.index("tools/file.py pr "); near = p_[max(0, i_create - 400):i_create + 600]
    assert "mp-pr" in near or "skills:pr" in near, "the pr skill load is asked at the PR step"
for p_ in (R.remote_worker_prompt(1, "pack", bug=True), R.worker_prompt(1, "pack", bug=True)):
    assert "before the first edit" in p_.lower() and ("mp-tdd" in p_ or "skills:tdd" in p_), "the tdd load is asked before the first edit"
print("OK skill usage #3836")
# #6743: every prompt that opens a PR names the one fixed command, and a session that ran it counts as "opened a PR"
import runner_projects as RP
_cloud = [R.remote_worker_prompt(1, "pack"), R.remote_worker_prompt(1, "pack", bug=True), R.remote_worker_prompt(1, "core", retry=True)]
_prompts = _cloud + [R.worker_prompt(1, "pack"), R.worker_prompt(1, "core", bug=True), R.worker_prompt(1, "pack", review_text="FIX: x"),
                     RP.project_worker_prompt(1, "o/app", "game"), RP.project_worker_prompt(1, "o/app", "game", bug=True, retry=True)]
for p_ in _prompts:
    assert "tools/file.py pr " in p_ and "--body-file <file>" in p_ and "--wait" in p_ and "gh pr create" not in p_, p_
for p_ in _cloud:
    assert "tools/file.py pr --wait --draft --head lane/1 --title" in p_, p_
assert "file.py pr --repo o/app --wait --head lane/1 " in _prompts[-1], _prompts[-1]
# no prompt source and no instruction file tells an agent to use `gh pr create`
_docs = [ROOT / "FLOW.md", ROOT / "HOWTO.md", ROOT / "CLAUDE.md", *(ROOT / "docs").rglob("*.md"), *(ROOT / ".claude").rglob("*.md")]
_NOT_TOLD = {"skill_usage.py", "credit_jobs.py"}      # the detector of the old command and a deny rule: neither tells an agent to run it
_code = [f for f in (ROOT / "tools" / "runner").glob("*.py") if not f.name.startswith("test_") and f.name not in _NOT_TOLD]
_told = [f.relative_to(ROOT).as_posix() for f in _docs + _code if f.is_file() and re.search(r"gh pr create", f.read_text(encoding="utf-8", errors="replace"))]
assert not _told, f"these still tell an agent to use `gh pr create`: {_told}"
for cmd in ('python3 tools/file.py pr --wait --draft --head lane/1 --title "t" --body-file /tmp/b.md', "python3 /x/sw/tools/file.py pr --repo o/app --wait --head lane/1 --title t --body-file b"):
    assert S.opened_pr([_b(cmd)]), cmd
print("OK skill usage #6743")
# #4630: legacy comment rows (no new_pr mark, written before #3836) never alarm for `pr`; a missing tdd still does; a row with new_pr True still does
_n = 10**7
_old = {"ts": _n, "role": "worker", "src": "comment", "used": ["tdd"], "missing": ["pr"]}
assert S.alarm_text([_old], now=_n + 1) == "", "legacy comment row: pr not counted"
assert "worker without tdd x1" in S.alarm_text([{**_old, "used": [], "missing": ["tdd", "pr"]}], now=_n + 1)
assert "worker without pr x1" in S.alarm_text([{**_old, "new_pr": True}], now=_n + 1)
assert "worker without pr x1" in S.alarm_text([{"ts": _n, "role": "worker", "used": ["tdd"], "missing": ["pr"]}], now=_n + 1), "local row unchanged"
print("OK skill usage #4630")

# #4630 round 2 (20 Dec alarm): two false "without pr" counts.
# (1) LOCAL: a transcript row required pr whatever the session did; a fix round ("no new PR") or a resume never opens a PR.
#     Now pr is required only when the session ran `gh pr create` (tdd is still counted).
def bash(i, cmd): return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": "Bash", "input": {"command": cmd}}]}}
_fix = [start(R.worker_prompt(1, "pack", review_text="FIX: x")), use("a", "mp-tdd"), res("a"), bash("b", "git push -u origin lane/1")]
assert S.row_for(_fix, "L1", 10**7)["missing"] == [], "local fix round: no new PR, no pr miss"
_new = [start(R.worker_prompt(1, "pack")), use("a", "mp-tdd"), res("a"), bash("b", "gh pr create --repo o/r --base main --head lane/1 --body-file x")]
assert S.row_for(_new, "L2", 10**7)["missing"] == ["pr"], "local session that opened a PR without mp-pr still counts"
assert S.row_for(_new + [use("c", "mp-pr"), res("c")], "L3", 10**7)["missing"] == []
assert S.row_for([start(R.worker_prompt(1, "pack")), bash("b", "git commit -m x")], "L4", 10**7)["missing"] == ["tdd"], "a missing tdd still counts"
# (2) CLOUD: only a DRAFT PR counted as 'already open', so a worker on a reopened issue whose PR was open and ready
#     reported that PR and was counted as opening a new one. Any PR open before the start (pr_open) is not new.
_seen = []; _orig = R.note_skills
R.note_skills = lambda task, bodies, session, new_pr=None, code=None: _seen.append(new_pr)
_fs = lambda n, t, cwd: {"ok": True, "url": "u"}
_done = lambda: {"state": "done", "line": "RESULT: DONE https://github.com/o/r/pull/5", "pr": {"number": 5}, "comments": ["RESULT: DONE"]}
R.remote_worker(7, "pack", False, _fs, _done, lambda s: None, lambda: 0, 60, 30, has_draft=lambda: None, pr_open=lambda: 5)
R.remote_worker(7, "pack", False, _fs, _done, lambda s: None, lambda: 0, 60, 30, has_draft=lambda: None, pr_open=lambda: None)
R.note_skills = _orig
assert _seen == [False, True], _seen
print("OK skill usage #4630 round 2")

# #4630 round 3 (20 Dec 22:10 alarm): a cloud worker ended by the quiet-PR rule (remote.BY_PR: its PR is quiet, no RESULT comment yet) was
# recorded BEFORE the grace wait for its last comment, so its row said 'used nothing' (tdd and pr missing) although the RESULT comment
# that came a minute later says SKILLS-USED: tdd, pr. Now the row is taken after the grace; when no comment came, nothing is recorded (no evidence).
_seen = []; R.note_skills = lambda task, bodies, session, new_pr=None, code=None: _seen.append(list(bodies))
_polls = [0]; _clk = [0]
def _byp():
    _polls[0] += 1
    if _polls[0] == 1: return {"state": "done", "line": f"RESULT: DONE https://github.com/o/r/pull/9 ({R.remote.BY_PR})", "pr": {"number": 9}, "comments": []}
    return {"state": "done", "line": "RESULT: DONE https://github.com/o/r/pull/9", "pr": {"number": 9},
            "comments": ["SKILLS-USED: tdd, pr\nRESULT: DONE https://github.com/o/r/pull/9\nTOKENS: input=1 output=1 cache_read=1"]}
_sl = lambda s: _clk.__setitem__(0, _clk[0] + s); _ck = lambda: _clk[0]
R.remote_worker(8, "pack", False, _fs, _byp, _sl, _ck, 10**6, 30, has_draft=lambda: None, pr_open=lambda: None)
assert len(_seen) == 1 and any("SKILLS-USED: tdd, pr" in b for b in _seen[0]), _seen
_row = S.row_from_comments("worker", _seen[0], "c8", 10**7, new_pr=True); assert _row["missing"] == [], _row
_seen.clear(); _clk[0] = 0
_quiet = lambda: {"state": "done", "line": f"RESULT: DONE https://github.com/o/r/pull/9 ({R.remote.BY_PR})", "pr": {"number": 9}, "comments": []}
R.remote_worker(8, "pack", False, _fs, _quiet, _sl, _ck, 10**6, 30, has_draft=lambda: None, pr_open=lambda: None)
assert _seen == [], "a quiet-PR end with no comment at all records no row (no evidence either way)"
_seen.clear()
R.remote_worker(8, "pack", False, _fs, _done, lambda s: None, lambda: 0, 60, 30, has_draft=lambda: None, pr_open=lambda: None)
assert _seen == [["RESULT: DONE"]], "a normal RESULT end is still recorded (a missing SKILLS-USED line still counts as used nothing)"
R.note_skills = _orig
print("OK skill usage #4630 round 3")
# ---- #5233: tdd only when the run pushed code commits (code run, fix round, verify-only, no-code run) ----
_tdd_only = lambda rows: S.row_for(rows, "T", 10**7)["missing"]
_w = start(R.worker_prompt(1, "pack"))
# local code run and local fix round: a commit without the tdd skill still counts
assert _tdd_only([_w, bash("c", 'git add -A && git commit -m "x"')]) == ["tdd"]
assert _tdd_only([start(R.worker_prompt(1, "pack", review_text="FIX: x")), bash("c", "git -C ../wt-1 commit -am fix")]) == ["tdd"]
# local verify-only / no-code run: nothing committed, or only main merged
assert _tdd_only([_w, bash("s", "git log --grep commit"), bash("g", "gh issue comment 1 --body 'RESULT: DONE'")]) == []
assert _tdd_only([_w, bash("m", "git merge --no-edit origin/main")]) == []

# cloud: the runner reads the run's PR (createdAt + commits) after the session
def _cloud(pr, line="RESULT: DONE https://github.com/o/r/pull/5", pr_open=None, skills="RESULT: DONE"):
    rows = []; orig = R.note_skills
    R.note_skills = lambda task, bodies, session, new_pr=None, code=None: rows.append(S.row_from_comments("worker", bodies, session, 10**7, new_pr, code))
    try:
        R.remote_worker(9, "pack", False, _fs, lambda: {"state": "done", "line": line, "pr": None, "comments": [skills]}, lambda s: None, lambda: 0, 60, 30,
                        has_draft=lambda: None, pr_open=lambda: pr_open, pr_info=lambda l: pr)
    finally: R.note_skills = orig
    return rows[0]
_c = lambda date, msg="Add x": {"committedDate": date, "messageHeadline": msg}
OLD, NEW = "2000-01-01T00:00:00Z", "2999-01-01T00:00:00Z"
assert _cloud({"createdAt": NEW, "commits": [_c(NEW)]})["missing"] == ["tdd", "pr"], "code run"
assert _cloud({"createdAt": OLD, "commits": [_c(OLD), _c(NEW)]}, pr_open=5)["missing"] == ["tdd"], "fix round on an open PR"
assert _cloud({"createdAt": OLD, "commits": [_c(OLD)]}, pr_open=5)["missing"] == [], "verify-only on an open PR"
assert _cloud({"createdAt": OLD, "commits": [_c(OLD), _c(NEW, "Merge branch 'main' into lane/9")]}, pr_open=5)["missing"] == [], "only main merged"
_v = _cloud({"createdAt": OLD, "commits": [_c(OLD)]})
assert _v["missing"] == [] and _v["new_pr"] is False, ("verify-only on an already MERGED PR", _v)
assert _cloud({}, line="RESULT: DONE re-specced, no PR needed")["missing"] == [], "no-code run"
assert _cloud(None)["missing"] == ["tdd", "pr"], "PR unreadable: required as before"

# the runner's PR read: any state, no start-time filter; no PR = {}; refused read = None
import remote as RM2
_orig_find = RM2.find_pr_repo
_asked = []
RM2.find_pr_repo = lambda n, run=None, state="open", line=None, fields="", **k: (_asked.append((state, line, fields, k)), ({"number": 5}, "o/r"))[1]
assert R.run_pr(9, "L") == {"number": 5} and _asked == [("all", "L", "number,createdAt,commits", {})], _asked
RM2.find_pr_repo = lambda *a, **k: (None, None)
assert R.run_pr(9, "L") == {}
def _refused(*a, **k): raise RM2.ReadRefused("no")
RM2.find_pr_repo = _refused
assert R.run_pr(9, "L") is None
RM2.find_pr_repo = _orig_find
assert "pr_info=lambda line: run_pr(n, line)" in (ROOT / "tools/runner/runner.py").read_text(encoding="utf-8"), "wired into the real run"
print("OK skill usage #5233")
print("OK skill usage")
