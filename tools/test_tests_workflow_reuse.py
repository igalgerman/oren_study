"""#2468: the tests workflow keeps the runner pool from filling, without weakening a check.
Static: short jobs folded (no `ci`/`setup` job; their steps live in `tools`), every job waits for `reuse`, `tests` still fails on any failed part, the
tree status is written only after a green run that ran the game shards. Dynamic: the `reuse` step script runs against a fake `gh`:
identical green tree -> reused=true; other tree / no PR / no status / API failure -> reused=false (full run); older queued main runs are cancelled."""
import shutil
import os, re, subprocess, sys, tempfile, pathlib, stat

ROOT = pathlib.Path(__file__).resolve().parent.parent
txt = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
# No PyYAML (the `tools` CI job has none, so a yaml test would skip itself): plain text split. A job = a 2-space key under `jobs:`.
body = txt[txt.index("\njobs:\n") + 7:]
parts = re.split(r"^  ([a-z]+):\n", body, flags=re.M)
J = {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}
wfhead = txt[:txt.index("\njobs:\n")]

# --- folded jobs
assert set(J) == {"reuse", "changes", "shard", "tools", "console", "tests"}, sorted(J)
names = re.findall(r"^      - (?:id: \w+\n        )?name: (.+)$", J["tools"], re.M)
for need in ("Build check", "Game CI tests", "Python tool tests", "Panel tests", "setup.ps1 -DryRun"):
    assert any(n.startswith(need) for n in names), "folded step missing from `tools`: " + need
assert [i for i, n in enumerate(names) if n.startswith("Build check")][0] < [i for i, n in enumerate(names) if "game tree removed" in n][0], "game CI must run before the game tree is deleted"
# --- every job waits for reuse and is skipped when reused
for j in ("changes", "shard", "tools", "console"):
    m = re.search(r"^    needs: (.+)$", J[j], re.M)
    assert m and re.search(r"\breuse\b", m.group(1)), j
    cond = re.search(r"^    if: (.+)$", J[j], re.M).group(1)
    assert "needs.reuse.outputs.reused != 'true'" in cond, j
    assert "!cancelled()" in cond and "needs.reuse.result != 'failure'" in cond, j + ": must still run when `reuse` is skipped (PR runs)"
# #5547: on a PR `reuse` does nothing, so it takes no runner (it cost every PR run one more wait in the runner queue)
assert re.search(r"^    if: github\.event_name == 'push' \|\| github\.event\.action == 'ready_for_review'$", J["reuse"], re.M), "reuse runs on a push and when a draft PR is marked ready"
# --- #2468 (26 Dec): the game shards wait while the PR is a draft; marking it ready starts the full run
assert re.search(r"^    types: \[opened, synchronize, reopened, ready_for_review\]", wfhead, re.M), "marking a PR ready must start a run, or its shards never run"
assert "github.event.pull_request.draft != true" in re.search(r"^    if: (.+)$", J["shard"], re.M).group(1), "a draft PR runs no shards"
for j in ("changes", "tools", "console"):
    assert "draft" not in re.search(r"^    if: (.+)$", J[j], re.M).group(1), j + " runs on every push, draft or not"
DEFER = "github.event.pull_request.draft == true && needs.changes.outputs.game == 'true'"
assert re.search(r"^    name: \$\{\{ " + re.escape(DEFER) + r" && 'tests-draft' \|\| 'tests' \}\}", J["tests"], re.M), "a run without its shards must not report the required check `tests`"
assert "needs.changes.result == 'success'" in re.search(r"^    if: (.+)$", J["shard"], re.M).group(1)
assert 'needs.reuse.result }}" = skipped' in J["tests"] and "github.event_name }}\" = pull_request" in J["tests"], "a skipped reuse counts only on a PR"
assert "needs: [reuse, changes]" in J["shard"]
# --- tests: the one required check
t = J["tests"]
assert re.search(r"^    if: always\(\)", t, re.M) and "needs: [reuse, changes, shard, tools, console]" in t
for must in ("needs.changes.result", "needs.shard.result", "needs.tools.result", "needs.console.result", "needs.reuse.result"):
    assert must in t, "tests no longer checks " + must
rec = t[t.index("Record the green merged tree"):]
assert "!(" + DEFER + ")" in rec, "a draft run without shards must never record a green tree: the run after `ready` would reuse it"
assert "github.event_name == 'pull_request'" in rec and "steps.checks.conclusion == 'success'" in rec
assert 'GAME" = true' in rec and 'GAME" = false' in rec and "game=$GAME" in rec, "#2667: every green run records its game flag"
assert re.search(r"statuses: write", t) and re.search(r"statuses: read", J["reuse"])
assert re.search(r"cancel-in-progress: \$\{\{ github.ref != 'refs/heads/main'", wfhead)     # main runs still never cancelled by a newer main run

# --- dynamic: run the reuse step against a fake gh and a real git tree
r = J["reuse"]; r = r[r.index("      - id: reuse"):]; r = r[r.index("        run: |\n") + len("        run: |\n"):]
step = "\n".join(l[10:] for l in r.splitlines())
work = pathlib.Path(tempfile.mkdtemp())
def sh(*a, **k): return subprocess.run(a, cwd=work / "repo", check=True, capture_output=True, text=True, **k).stdout.strip()
(work / "repo").mkdir(); sh("git", "init", "-q"); sh("git", "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x")
TREE = sh("git", "rev-parse", "HEAD^{tree}"); SHA = sh("git", "rev-parse", "HEAD")
(work / "bin").mkdir(); fake = work / "bin" / "gh"
fake.write_text('''#!/bin/bash
echo "$@" >> "$FAKE_LOG"
case "$*" in
  *"-X POST"*"/cancel"*) exit 0;;
  *"actions/workflows/tests.yml/runs?head_sha"*) [ "$FAKE_PARENT" = fail ] && exit 1; echo "$FAKE_PARENT"; exit 0;;
  *"actions/workflows/tests.yml/runs"*) printf '%s\\n' $FAKE_QUEUED; exit 0;;
  *"/commits/"*"parents"*) echo parentsha; exit 0;;
  *"/commits/"*"/pulls"*) [ "$FAKE_PR" = fail ] && exit 1; echo "$FAKE_PR"; exit 0;;
  *"/pulls/"*) echo headsha; exit 0;;
  *"/actions/runs/"*"/jobs"*) id=$(echo "$*" | sed 's|.*actions/runs/\\([0-9]*\\)/jobs.*|\\1|'); case " $FAKE_STARTED " in *" $id "*) echo 3;; *) echo 0;; esac; exit 0;;
  *"/statuses"*) [ "$FAKE_STATUS" = fail ] && exit 1; case "$FAKE_STATUS" in 0) echo 0;; 1) echo 1;; *) case "$*" in *"game=$FAKE_STATUS\\\""*) echo 1;; *) echo 0;; esac;; esac; exit 0;;
esac
exit 1
''')
fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
def run(pr="12", status="1", parent="1", queued="90 95 120 130", started="", event="push"):
    out = work / "out"; out.write_text(""); log = work / "log"; log.write_text("")
    env = dict(os.environ, PATH=f"{work/'bin'}:{os.environ['PATH']}", GITHUB_OUTPUT=str(out), GITHUB_SHA=SHA, GITHUB_RUN_ID="100", REPO="o/r", EVENT=event, PR_HEAD="prhead" if event == "pull_request" else "",
               GH_TOKEN="x", FAKE_PR=pr, FAKE_STATUS=status, FAKE_PARENT=parent, FAKE_QUEUED=queued, FAKE_STARTED=started, FAKE_LOG=str(log))
    p = subprocess.run([shutil.which("bash") or "bash", "-e", "-c", step], cwd=work / "repo", env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    o = out.read_text(); return ("reused=true" in o), log.read_text()

r, log = run(); assert r, "green PR with the identical tree must be reused"
assert "--jq" in log and f"tree={TREE} game=true" in log, "the status description must carry the checked-out tree"
assert "runs/90/cancel" in log and "runs/95/cancel" in log, "older queued main runs are cancelled"
# the fake backlog is filtered by id < GITHUB_RUN_ID inside the jq (the fake ignores jq), so only check that cancel is called per listed id
# #2667: a queued run with a started job is not cancelled; one with none is
_, log = run(queued="90 95", started="95")
assert "runs/90/cancel" in log and "runs/95/cancel" not in log, "a queued run that has a started job must not be cancelled"
# #2667: a tools-only PR status (game=false) of the identical tree is accepted, and the jq filter names the tree
_, log = run(status="false"); assert f"tree={TREE} game=false" in log, "the game=false status of the identical tree is accepted"
# #2667 review: a game=false status is accepted only when main's parent has a green tests run
assert run(status="false", parent="1")[0], "game=false + green parent -> reused"
assert not run(status="false", parent="0")[0], "game=false + parent not green -> full run"
assert not run(status="false", parent="fail")[0], "game=false + parent API failure -> full run"
assert run(status="true", parent="0")[0], "game=true needs no parent check"
assert not run(status="0")[0], "no matching green status -> full run"
assert not run(pr="")[0], "no PR for the commit -> full run"
# #2468: a draft marked ready: the green result of the same head and the same merged tree is reused (a tools-only draft ran everything already)
r, log = run(event="pull_request", status="false", parent="0")
assert r and "commits/prhead/statuses" in log, "ready: the status of the PR head itself is read, the same head and tree need no parent check"
assert "/cancel" not in log, "a PR run never cancels a main run"
assert run(event="pull_request", status="true")[0]
assert not run(event="pull_request", status="0")[0], "ready with no green full run of this tree (a game draft) -> full run"
assert not run(event="pull_request", status="fail")[0], "ready + API failure -> full run"
assert not run(pr="fail")[0] and not run(status="fail")[0], "an API failure -> full run, never a reuse"
# --- #2160: a hung or slow first checkout of `changes` does not fail the run: own limit, a second one only when it failed, job limit with room for both
C = J["changes"]
steps = re.split(r"^      - ", C, flags=re.M)[1:]
co = [x for x in steps if "uses: actions/checkout@" in x]
assert len(co) == 2 and steps[:2] == co, "two checkouts, before anything that needs the tree"
limit = [int(re.search(r"^        timeout-minutes: (\d+)", x, re.M).group(1)) for x in co]
assert re.search(r"^id: first\b", co[0], re.M) and re.search(r"^        continue-on-error: true", co[0], re.M), "a failed first checkout must not fail the job"
assert re.search(r"^if: steps\.first\.outcome == 'failure'$|^        if: steps\.first\.outcome == 'failure'$", co[1], re.M), "the second runs only if the first failed"
assert "continue-on-error" not in co[1], "a failed second checkout fails the job"
assert all("fetch-depth: 0" in x for x in co) and co[0].count("actions/checkout@") == 1
job = int(re.search(r"^    timeout-minutes: (\d+)", C, re.M).group(1))
assert min(limit) >= 3 and job >= sum(limit) + 2, (limit, job)
print("ok")
