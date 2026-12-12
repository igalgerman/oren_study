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

# scan: full name or short, failed load not counted as used
assert S.scan([use("a", "mattpocock-skills:tdd"), res("a"), use("b", "pr"), res("b", True)]) == (["tdd"], ["pr"])
assert S.scan([use("a", "pr"), res("a", True), use("b", "pr"), res("b")]) == (["pr"], [])   # retry that worked

# a review without code-review is flagged; with it, not; a docs-only light review needs none
rows = [start(R.remote_review_prompt(1, 2)), use("a", "Explore")]
r = S.row_for(rows, "s1", now=10**7)
assert r["role"] == "reviewer" and r["missing"] == ["code-review"], r
assert S.row_for([start(R.remote_review_prompt(1, 2)), use("a", "mattpocock-skills:code-review"), res("a")])["missing"] == []
assert S.row_for([start(R.remote_review_prompt(1, 2, plan={"light": True}))])["missing"] == []
assert S.row_for([start(R.remote_worker_prompt(1, "pack")), use("a", "tdd"), res("a")])["missing"] == ["pr"]
assert S.row_for([start("some other session")]) is None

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
seen = []; R.note_skills = lambda task, bodies, session: seen.append((S.role_of(task), bodies, session))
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
print("OK skill usage")
