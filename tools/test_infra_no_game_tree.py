#!/usr/bin/env python3
"""#1378 (#797 part): INFRA tools and CI must not depend on the game tree (`oren2/`, `oren/`), so the clean-up PR that removes the tree breaks nothing.
python3 tools/test_infra_no_game_tree.py

FAILS WITH THE LIST of every INFRA file that reads from the game tree (file:line, and the workflow steps that run without a guard).
It only looks at INFRA code (tools/, .github/, .claude/, projects.toml); the game's own files are not checked here.

What counts as a read:
  1. a line of an INFRA program or workflow that builds a path into the game tree or runs something in it
     (`ROOT / "oren2/..."`, `python3 oren2/ci/x.py`, `cd oren2`, `working-directory: oren2`) -> every file;
  2. any other mention of the game tree (a path in a prompt or in a classification list) -> only files that are NOT in MENTION_ONLY;
  3. a workflow step that runs the game (mentions oren2/ or uses the playwright action) and is not guarded with
     `if: hashFiles('oren2/...') != ''`, or sits in a job that a guarded job gates (`# game-tree-ok` on the step or job, with the reason).
Tests (test_*.py, *_test.js, test/, setup tests) may build fixture repos with `oren2/` paths freely: only rule 1 applies to them.
A line (or step) with the comment `game-tree-ok` / `game-tree-optional` and a reason is exempt: it is guarded (it checks the file is there) or reads nothing.

The proof that this list is complete is the CI job `tools` (tests.yml): it deletes `oren2/` and `oren/` first and then runs every INFRA test."""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve()
SCOPE = ("tools", ".github", ".claude", "projects.toml")
EXT = (".py", ".sh", ".cmd", ".ps1", ".js", ".mjs", ".yml", ".yaml", ".toml")
MARK = ("game-tree-ok", "game-tree-optional")

# the game tree as a path or a quoted folder name; `~/.oren/` (private data) and the herdr space "oren" are not it
MENTION = re.compile(r"""(?<![\w.~-])(?:oren2?/|oren2(?=["'\s&;]|$))""")
# a line that builds a path into the game tree from a checkout root / runs something in it
READ = re.compile(r"""(?<!\w)(?:ROOT|INTEG|root|HERE|MAIN_CHECKOUT|parents\[\d\]|\.parent)[^\n#]*?(?:/\s*|,\s*|\+\s*)["']oren2?\b""")
# a command line / working directory that runs something in the game tree (INFRA programs and workflows only; a test may run it in a fixture)
READ_CMD = re.compile(r"""(?:python3?|node|bash|sh|cd|source)\s+(?:\./)?oren2?\b|working-directory:\s*oren2?\b|cwd\s*=[^\n#]*["']oren2?\b|sparse-checkout|os\.path\.join\([^)\n]*["']oren2""")

# files that only NAME game paths as text or data (a worker prompt, a diff classifier, the registry); they read no game file.
# Rule 1 still applies to them line by line, so a new real read in one of these files is found.
MENTION_ONLY = {
    "projects.toml": "the registry: the game project's paths and commands (data, #956)",
    "tools/runner/runner.py": "worker/reviewer prompts for GAME PRs and path lists; game files are reached only through game_tree_file() (#1378)",
    "tools/runner/merge.py": "names the two built files and the rebuild command in comments and one path list (#3009); reads no game file",
    "tools/runner/tester.py": "classifies a PR diff by `oren2/` paths and names the tour in the tester prompt; reads no game file",
    "tools/runner/recover.py": "prompt text of the inbox role",
    "tools/runner/mechsync.py": "works in the worktree it is given (a GAME PR's, #1376); every game file is checked with exists() first",
    "tools/split/common.py": "the export's allowlist of game paths (data); the game name check is loaded lazily (name_check_available)",
    "tools/move_to_data.py": "the list of old game-folder reports to move to the data repo; a missing path is skipped",
}

def tracked():
    out = subprocess.run(["git", "ls-files", *SCOPE], cwd=str(ROOT), capture_output=True, text=True).stdout.split("\n")
    return [f for f in out if f.endswith(EXT) and (ROOT / f).is_file()]

def is_test(f):
    b = f.rsplit("/", 1)[-1]
    return b.startswith("test_") or b.endswith(("_test.js", "_test.py")) or "/test/" in f

def code_hits(f, text):
    """Rules 1 and 2 on a program file -> ["f:line: text", ...]."""
    only = f in MENTION_ONLY
    out = []
    for i, ln in enumerate(text.splitlines(), 1):
        if any(m in ln for m in MARK) or not MENTION.search(ln): continue
        if READ.search(ln) or (not is_test(f) and (READ_CMD.search(ln) or not only)): out.append(f"{f}:{i}: {ln.strip()[:110]}")
    return out

def workflow_hits(f, text):
    """Rule 3 on a workflow or composite action: steps that touch the game tree without a guard -> ["f: job/step", ...]."""
    lines = text.splitlines()
    if f.endswith("action.yml"):   # a composite action is one block: it must say it is only called from guarded steps
        bad = any(MENTION.search(l) or READ_CMD.search(l) for l in lines) and not any(m in text for m in MARK)
        return [f"{f}: composite action runs in oren2/ with no `game-tree-ok` note"] if bad else []
    out, job, jobmark, steps_at, blocks = [], "", False, None, []
    cur = None
    for i, ln in enumerate(lines, 1):
        m = re.match(r"^  ([\w-]+):\s*(#.*)?$", ln)
        if m and ln.startswith("  ") and not ln.startswith("   "):
            job = m.group(1); steps_at = None
            if cur: blocks.append(cur); cur = None
            jobmark = False
            cur = {"job": job, "name": "(job settings)", "line": i, "text": [], "job_mark": False}
            continue
        if re.match(r"^    steps:\s*$", ln):
            if cur: blocks.append(cur)
            cur = None; steps_at = i; continue
        if steps_at and re.match(r"^      - ", ln):
            if cur: blocks.append(cur)
            cur = {"job": job, "name": ln.strip()[2:60], "line": i, "text": [ln]}; continue
        if cur is not None: cur["text"].append(ln)
    if cur: blocks.append(cur)
    marked_jobs = {b["job"] for b in blocks if any(m in "\n".join(b["text"]) for m in MARK) and b["name"] == "(job settings)"}
    for b in blocks:
        t = "\n".join(b["text"])
        if b["name"] == "(job settings)":
            continue
        touches = MENTION.search(t) or READ_CMD.search(t) or "actions/playwright" in t
        if not touches: continue
        if re.search(r"if:.*hashFiles\('oren2/", t) or any(m in t for m in MARK) or b["job"] in marked_jobs: continue
        out.append(f"{f}:{b['line']}: job `{b['job']}` step `{b['name']}` runs in the game tree with no hashFiles('oren2/...') guard")
    # job-level lines (paths:, sparse-checkout is a step line) naming the game tree outside steps are fine: a paths filter reads nothing
    return out

def scan(files, read=lambda f: (ROOT / f).read_text(encoding="utf-8", errors="replace")):
    hits = []
    for f in files:
        if (ROOT / f).resolve() == HERE or f.rsplit("/", 1)[-1] == "test_infra_no_game_tree.py": continue
        text = read(f)
        if f.endswith((".yml", ".yaml")) and f.startswith(".github/"): hits += workflow_hits(f, text)
        else: hits += code_hits(f, text)
    return hits

# ---------- the detector itself (fixtures) ----------
def selftest():
    assert code_hits("tools/x.py", 'p = ROOT / "oren2/ci/a.py"\n') != []
    assert code_hits("tools/x.py", 'p = ROOT / "oren2/ci/a.py"  # game-tree-ok: guarded\n') == []
    assert code_hits("tools/x.py", 'run(["node", "oren2/cf/tools/pregen.js"])\n') != []                  # a mention in a program file
    assert code_hits("tools/x.py", 'x = Path.home() / ".oren" / "console.json"; y = "~/.oren/playlog"\n') == []   # private data folder is not the game
    assert code_hits("tools/x.py", 'CFG.get("console_project", "oren")\n') == []
    assert code_hits("tools/test_x.py", 'put(repo, {"oren2/a.js": "x"})\n') == []                          # a fixture repo path in a test
    assert code_hits("tools/test_x.py", 'f = Path(__file__).resolve().parents[1] / "oren2" / "ci"\n') != []   # a read of the real tree in a test
    assert code_hits("tools/test_x.py", 'f = root / "oren2/tests/budget.txt"\n') != []
    assert code_hits("tools/runner/runner.py", 'prompt = "edit oren2/talents.js"\n') == []                  # MENTION_ONLY file: text is fine ...
    assert code_hits("tools/runner/runner.py", 'rc = run([sys.executable, str(ROOT / "oren2/ci/x.py")])\n') != []   # ... a read is not
    assert code_hits("tools/x.sh", "cd oren2 && python3 build_talents.py\n") != []
    assert code_hits("tools/test_x.py", 'subprocess.run(["x"], cwd=dev / "oren2")\n') == []                  # a fixture checkout in a test
    guarded = ("jobs:\n  a:\n    steps:\n      - name: g\n        if: hashFiles('oren2/tests/run.sh') != ''\n        run: bash oren2/tests/run.sh\n"
               "      - name: free\n        run: echo hi\n")
    assert workflow_hits(".github/workflows/x.yml", guarded) == []
    bad = guarded.replace("        if: hashFiles('oren2/tests/run.sh') != ''\n", "")
    assert len(workflow_hits(".github/workflows/x.yml", bad)) == 1 and "step `name: g`" in workflow_hits(".github/workflows/x.yml", bad)[0]
    pw = "jobs:\n  a:\n    steps:\n      - name: p\n        uses: ./.github/actions/playwright\n"
    assert len(workflow_hits(".github/workflows/x.yml", pw)) == 1
    job_ok = "jobs:\n  a:\n    # game-tree-ok: never runs without the game tree\n    steps:\n      - run: node oren2/ci/x.js\n"
    assert workflow_hits(".github/workflows/x.yml", job_ok) == []   # a job-level mark is accepted too
    step_ok = "jobs:\n  a:\n    steps:\n      - run: node oren2/ci/x.js  # game-tree-ok: gated by the plan job\n"
    assert workflow_hits(".github/workflows/x.yml", step_ok) == []
    # every MENTION_ONLY entry names a file that is there and still mentions the game tree (a stale entry would hide a later read)
    for f in MENTION_ONLY:
        p = ROOT / f
        assert p.is_file(), f"MENTION_ONLY lists {f}, which is gone: remove the entry"
        assert MENTION.search(p.read_text(encoding="utf-8", errors="replace")), f"MENTION_ONLY lists {f}, which no longer names the game tree: remove the entry"

def yaml_problems(files):
    """The guards are edits of workflow text: a broken file stops the whole workflow (GitHub shows a failed run with no jobs). Checked where PyYAML is installed."""
    try: import yaml
    except ImportError: return []
    bad = []
    for f in files:
        if f.startswith(".github/") and f.endswith((".yml", ".yaml")):
            try: yaml.safe_load((ROOT / f).read_text(encoding="utf-8"))
            except yaml.YAMLError as e: bad.append(f"{f}: not valid YAML ({str(e).splitlines()[0]})")
    return bad

def main():
    selftest()
    bad = yaml_problems(tracked())
    if bad:
        print("FAIL: a workflow file is not valid YAML"); [print("  " + b) for b in bad]; return 1
    hits = scan(tracked())
    if hits:
        print(f"FAIL: {len(hits)} place(s) in {len({h.split(':')[0] for h in hits})} INFRA file(s) read from the game tree (oren2/, oren/): "
              "guard the read (check the file is there, or take it from the GAME checkout) and mark the line `game-tree-ok: <why>`")
        for h in hits: print("  " + h)
        return 1
    print("ok #1378 no INFRA file reads from the game tree (every game-tree line is guarded or only a name in a prompt/list)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
