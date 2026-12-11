"""#3537: the owner rule-text scripts (3295, 3290, talk_rule, 2885) never push a rules file over its cap (tools/runner/startup.py), each alone and all together;
--check changes nothing; each script keeps its rule's key words. Works on temp copies of the real files. Run: python3 tools/test_owner_scripts_caps_3537.py"""
import importlib.util, itertools, os, shutil, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="oh-")
sys.path.insert(0, str(HERE / "runner")); sys.path.insert(0, str(HERE / "owner_scripts"))
import startup
def load(f):
    sp = importlib.util.spec_from_file_location("o" + f[:6].replace(".", "_"), HERE / "owner_scripts" / f); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
S3295, S3290, TALK, W2885 = load("3295_owner_load.py"), load("3290_claude_privacy_not_merge_reason.py"), load("talk_rule.py"), load("2885_wake_rule_text.py")
FILES = ["CLAUDE.md", "FLOW.md", "ORCHESTRATOR.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md"]
CAP = {f: c for rows in startup.CAPS.values() for f, c in rows}
def fresh():
    r = Path(tempfile.mkdtemp(prefix="r3537-"))
    for n in FILES: (r / n).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(REPO / n, r / n)
    return r
def run(name, r):
    if name == "3295":
        p = r / "CLAUDE.md"; t = p.read_text(encoding="utf-8")
        if S3295.OLD in t: p.write_text(t.replace(S3295.OLD, S3295.NEW), encoding="utf-8", newline="\n")
    elif name == "3290": assert S3290.main(root=r) in (0, 1)
    elif name == "talk":
        tg = [(r / f, h, n) for f, h, n in ((str(p.relative_to(REPO)), h, n) for p, h, n in TALK.TARGETS if str(p).startswith(str(REPO)))]
        assert TALK.main(targets=tg, backup_dir=r / "bak") == 0
    else: assert W2885.main(root=r) == 0
def sizes_ok(r, label):
    for n in FILES:
        got = len((r / n).read_text(encoding="utf-8")); assert got <= CAP[n], f"{label}: {n} is {got} chars, cap {CAP[n]}"
ALL = ["3295", "3290", "talk", "2885"]
for k in range(1, 5):
    for combo in itertools.permutations(ALL, k):
        if k < 4 and combo != tuple(sorted(combo, key=ALL.index)): continue
        r = fresh()
        for n in combo: run(n, r)
        sizes_ok(r, "+".join(combo))
r = fresh()
for n in ALL: run(n, r)
c, f = (r / "CLAUDE.md").read_text(encoding="utf-8"), (r / "FLOW.md").read_text(encoding="utf-8")
for w in ("#3295", "#3290", "Talk rule (owner 9 Dec 2026)", "Opus approver"): assert w in c, w
for w in ("## When to wake an agent", "NEEDS OWNER:", "No `FYI:` lines", "3-hour digest (#2885)", "`hc run --no-notify`", "re-sends Dot text", "failed refresh wakes"): assert w in f, w
for n in ("ORCHESTRATOR.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md"): assert "Talk rule (owner 9 Dec 2026)" in (r / n).read_text(encoding="utf-8"), n
# --check changes nothing
r = fresh(); before = {n: (r / n).read_bytes() for n in FILES}
assert S3290.main(check=True, root=r) == 0 and W2885.main(check=True, root=r) == 0
tg = [(r / str(p.relative_to(REPO)), h, n) for p, h, n in TALK.TARGETS if str(p).startswith(str(REPO))]
assert TALK.main(check=True, targets=tg, backup_dir=r / "bak") == 0 and not (r / "bak").exists()
assert {n: (r / n).read_bytes() for n in FILES} == before
print("ok #3537 owner scripts keep every rules file within its cap")
