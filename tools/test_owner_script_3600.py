"""#3600: the owner script removes exactly the two sentences whose rule now has a test, from main's CLAUDE.md, via branch + PR (never touches the working copy),
backs up outside the repo, changes nothing when main is already cut or a sentence is missing, and --check changes nothing. Local git only (a bare 'origin' in a temp dir).
It also proves the cut text: only those two sentences go, the neighbouring rules stay, the cap holds, and every other pending CLAUDE.md script still finds its text.
Run: python3 tools/test_owner_script_3600.py"""
import contextlib, importlib.util, io, re, subprocess, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
def load(f, name):
    sp = importlib.util.spec_from_file_location(name, HERE / "owner_scripts" / f); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
S = load("3600_rules_to_checks.py", "owner3600")
V, G = S.CUTS

def g(cwd, *a): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
def setup(claude):
    t = Path(tempfile.mkdtemp(prefix="t3600-"))
    g(t, "init", "-q", "--bare", "-b", "main", "origin.git"); g(t, "clone", "-q", str(t / "origin.git"), "work")
    w = t / "work"; g(w, "config", "user.email", "t@example.invalid"); g(w, "config", "user.name", "t")
    (w / "CLAUDE.md").write_text(claude, encoding="utf-8"); g(w, "add", "CLAUDE.md"); g(w, "commit", "-q", "-m", "init"); g(w, "push", "-q", "origin", "HEAD:main")
    return t, w

FAKE = "# rules\n- " + V + "After adding missions run pregen.\n- File via file.py." + G + "\n"
t, w = setup(FAKE)
(w / "CLAUDE.md").write_text(FAKE + "local edit\n", encoding="utf-8")            # dirty working copy: never touched
prs = []
assert S.main(w, open_pr=lambda r: prs.append(r) or 0, tmp=t / "tmp1") == 0 and len(prs) == 1
assert (w / "CLAUDE.md").read_text(encoding="utf-8").endswith("local edit\n")
assert (t / "tmp1" / "CLAUDE.md.bak-3600").read_text(encoding="utf-8") == FAKE and not list(w.glob("CLAUDE.md.bak*"))
assert g(t / "origin.git", "show", f"{S.BRANCH}:CLAUDE.md") == "# rules\n- After adding missions run pregen.\n- File via file.py.\n"
assert g(t / "origin.git", "show", "main:CLAUDE.md") == FAKE                        # main changes only by the PR merge
assert not (t / "tmp1" / "wt").exists()
g(t / "origin.git", "update-ref", "refs/heads/main", f"refs/heads/{S.BRANCH}")      # merged: already done, nothing opened
assert S.main(w, open_pr=lambda r: prs.append(r) or 0, tmp=t / "tmp3") == 0 and len(prs) == 1
t2, w2 = setup("# rules\n- " + V + "x\n")                                           # one sentence missing: nothing changed, no branch
assert S.main(w2, open_pr=lambda r: prs.append(r) or 0, tmp=t2 / "tmp") == 1 and len(prs) == 1 and S.BRANCH not in g(t2 / "origin.git", "branch")
t3, w3 = setup(FAKE); assert S.main(w3, open_pr=lambda r: 1, tmp=t3 / "tmp") == 2   # PR failed: says what to undo
t4, w4 = setup(FAKE); g(w4, "checkout", "-q", "-b", S.BRANCH); g(w4, "push", "-q", "-u", "origin", S.BRANCH); g(w4, "checkout", "-q", "main")
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert S.main(w4, open_pr=lambda r: 1, tmp=t4 / "tmp", check=True) == 0      # --check: changes nothing, names the next branch
assert "-2" in buf.getvalue() and S.BRANCH + "-2" not in g(t4 / "origin.git", "branch") and not (t4 / "tmp").exists()
assert S.main(w4, open_pr=lambda r: 0, tmp=t4 / "tmp2") == 0 and S.BRANCH + "-2" in g(t4 / "origin.git", "branch")

# the real CLAUDE.md
text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
if all(text.count(c) == 1 for c in S.CUTS):
    new = S.cut(text)
    cap = int(re.search(r'\("CLAUDE.md", (\d+)\)', (HERE / "runner" / "startup.py").read_text(encoding="utf-8")).group(1))
    assert len(new) <= cap and len(new) < len(text) - 100, (len(text), len(new), cap)
    assert text.replace(V, "").replace(G, "") == new                                 # ONLY the two sentences go
    for keep in ("After adding/changing missions or kid text, run `node oren2/cf/tools/pregen.js`", "- File every issue, PR and owner question through `python3 tools/file.py issue|pr|question --title",
                 "runs the duplicate check and adds the standard labels.", "Never `TZ=Asia/Jerusalem date`", "Play data never goes to GitHub"):
        assert keep in new, keep
    for f in sorted((HERE / "owner_scripts").glob("*.py")):              # every other CLAUDE.md script that is not yet applied still finds its old text
        if f.name.startswith(("3600", "3295", "TEMPLATE")): continue
        s = f.read_text(encoding="utf-8")
        for old in re.findall(r'^\s*\("([^"\n]{30,})",\s*$|^\s*\("([^"\n]{30,})", "', s, re.M):
            o = old[0] or old[1]
            if o in text: assert o in new, f"{f.name}: its text '{o[:40]}' would be gone after 3600"
    print(f"CLAUDE.md {len(text)} -> {len(new)} chars (-{len(text) - len(new)})")
# registered, and one owner to-do item with the ONE command and a done check that is true only after the cut (#895, #4019)
import json
reg = {e["id"]: e for e in json.loads((HERE / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"]}
assert reg["3600"]["file"] == "3600_rules_to_checks.py" and reg["3600"]["kind"] == "owner-only" and reg["3600"]["status"] == "pending"
item = {i["slug"]: i for i in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8"))}["claude-md-rules-to-checks-3600"]
assert item["issue"] == 3600 and item["steps_he"][0] == "ONE_COMMAND:3600" and len(item["steps_he"]) <= 3
# the console refuses a check with a space (HTTP 400, #4431) and no space-free text is new after the cut, so the card closes on the script's own record (#4083)
assert item["check"] == "script-done:3600_rules_to_checks.py" and re.fullmatch(r"[\w:.=#/-]{0,80}", item["check"]), item["check"]
print("ok #3600 owner script")
