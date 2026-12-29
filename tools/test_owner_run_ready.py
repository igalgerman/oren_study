"""#4113 / #4108 / #4100: tools/owner_run.py --ready and the held-script guard.
Fake registry + fake scripts (no network, nothing real is touched): skip reasons (held, already done, failed check, needs), the y/N per script that says what it changes,
a failed check never stops the run, a failed apply stops it, the end summary (ran / skipped / failed / left) as a table that is also saved outside the repo, and a secret value
never reaches that file. Held scripts are refused in every mode (plain, --only, --ready, --cmd) and when run directly. The real registry: held and retired entries, no
pending script whose own check says it is already done, every script works from another folder.
Run: python3 tools/test_owner_run_ready.py"""
import contextlib, io, json, os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import owner_run as R

SECRET = "Zk9fQ2xhdWRlU2VjcmV0VmFsdWUxMjM0NTY3ODk"      # a fake key a secret script prints on screen: it must never reach a file
CFG = {"owner_python": "P:/py.exe", "main_checkout": "M:/repo"}

def fake(n, check_rc=0, check_out="", apply_rc=0, apply_out="", secret_out=False):
    return (f"import sys\nif '--check' in sys.argv:\n    print({check_out!r}); sys.exit({check_rc})\n"
            f"open('log', 'a').write('{n}')\nprint({apply_out!r})\n" + (f"print({SECRET!r})\n" if secret_out else "") + f"sys.exit({apply_rc})\n")

def setup(scripts, reg):
    """scripts: {id: source}; reg: registry entries (dicts). -> t, sd, root, home"""
    t = Path(tempfile.mkdtemp(prefix="t4113-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; (root / "tools/runner").mkdir(parents=True); home = t / "home"; home.mkdir()
    (root / "CLAUDE.md").write_text("orig\n", encoding="utf-8")
    for i, src in scripts.items(): (sd / f"{i}_x.py").write_text(src, encoding="utf-8")
    (sd / "registry.json").write_text(json.dumps({"scripts": reg}), encoding="utf-8")
    return t, sd, root, home

E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "agent", "added": "2026-12-06T00:00:00Z"}, **k)
OWN = lambda i, **k: E(i, kind="owner-only", reason="settings", **k)
SEC = lambda i, **k: E(i, kind="owner-only", reason="secret", secret=True, **k)

def go(t, sd, root, home, answers=(), check=False, only=None, ready=True):
    asked, ran, ans = [], [], list(answers)
    def run(p, flags, cwd, env=None, interactive=False):
        ran.append((p.name, tuple(flags), interactive)); return R.run_script(p, flags, cwd, env)
    ask = lambda q: asked.append(q) or (ans.pop(0) if ans else "n")
    with contextlib.redirect_stdout(io.StringIO()) as out:
        if ready: rc = R.ready(check=check, root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=ask, run=run, cfg=CFG)
        else: rc = R.main(check=check, root=root, scripts_dir=sd, home=home, backup_root=t / "bak", ask=ask, run=run, only=only)
    return rc, asked, ran, out.getvalue()

applied = lambda ran: [n for n, f, _ in ran if not f]

# ---- the skip reasons: held, already done, failed check, needs; one failed check never stops the run ----
scripts = {"1": fake("1", check_out="CHECK: would add one line to CLAUDE.md. Nothing changed."), "2": fake("2", check_out="x"), "3": fake("3", check_rc=1, check_out="No token. Nothing changed."),
           "4": fake("4", check_out="Already done. Nothing changed."), "5": fake("5", check_out="CHECK: would set Y."), "6": fake("6", check_out="CHECK: would set Z.")}
reg = [OWN("1"), OWN("2", status="blocked", note="held until #3538 closes the to-do cards"), OWN("3"), OWN("4"), OWN("5"), OWN("6", needs="3")]
t, sd, root, home = setup(scripts, reg); rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y"))
assert rc == 0, (rc, out)
assert applied(ran) == ["1_x.py", "5_x.py"], ran                                       # 2 held, 3 failed its check, 4 done, 6 needs 3: none of them runs
assert "2_x.py" not in [n for n, f, _ in ran], "a held script is not even checked"
assert len(asked) == 2 and "would add one line to CLAUDE.md" in asked[0] and "[y/N]" in asked[0] and "would set Y" in asked[1], asked   # each y/N says what it changes
assert R.read_state(t / "bak") == {k: v for k, v in R.read_state(t / "bak").items() if k in ("1", "4", "5")} and {"1", "4", "5"} <= set(R.read_state(t / "bak")), "ran and already-done ones are marked done"
assert "3" not in R.read_state(t / "bak") and "2" not in R.read_state(t / "bak")
for want in ("held until #3538", "No token", "already done", "needs 3"): assert want in out, (want, out)
# the summary: ran / skipped (why) / failed / left
tail = out[out.index("Summary"):]
for want in ("ran: 1, 5", "skipped", "failed: none", "left: 2, 3, 6"):
    assert want in tail, (want, tail)
# a failed check never stops the whole run: 3 failed, 5 still ran (above). The checks of everything pending ran BEFORE the first question
names = [(n, f) for n, f, _ in ran]; assert names.index(("5_x.py", ("--check",))) < names.index(("1_x.py", ())), names

# a script already marked done whose dry run exits 1 (2240, 2091 on the PC) is not checked, so it cannot stop or fail the run
t, sd, root, home = setup({"1": fake("1", check_rc=1, check_out="No token."), "2": fake("2", check_out="CHECK: b")}, [OWN("1", status="done"), OWN("2")])
rc, asked, ran, out = go(t, sd, root, home, answers=("y",)); assert rc == 0 and applied(ran) == ["2_x.py"] and "1_x.py" not in [n for n, f, _ in ran], (ran, out)

# ---- the y/N: n leaves that one pending and goes on; nothing else changes ----
t, sd, root, home = setup(scripts, reg); rc, asked, ran, out = go(t, sd, root, home, answers=("n", "y"))
assert rc == 0 and applied(ran) == ["5_x.py"] and "1" not in R.read_state(t / "bak") and "5" in R.read_state(t / "bak"), (ran, out)
assert "left: " in out and "1" in out.split("left: ")[1].splitlines()[0]
# nothing to ask: no question, no backup folder
t, sd, root, home = setup({"4": scripts["4"]}, [OWN("4")]); rc, asked, ran, out = go(t, sd, root, home)
assert rc == 0 and asked == [] and applied(ran) == [] and not list((t / "bak").glob("owner-run-*")), (asked, out)

# ---- a failed apply stops the run: the next ready script is never asked or run; it is 'left' ----
sc = {"1": fake("1", check_out="CHECK: a"), "2": fake("2", check_out="CHECK: b", apply_rc=1, apply_out="boom"), "3": fake("3", check_out="CHECK: c")}
t, sd, root, home = setup(sc, [OWN("1"), OWN("2"), OWN("3")]); rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y", "y"))
assert rc == 2 and applied(ran) == ["1_x.py", "2_x.py"] and len(asked) == 2, (rc, ran, asked)
tail = out[out.index("Summary"):]
assert "ran: 1" in tail and "failed: 2" in tail and "left: 3" in tail and "STOPPED" in out, tail
assert set(R.read_state(t / "bak")) == {"1"}, "a failed script is not marked done"
# --check = dry run: the table, no question, nothing run, no backup, nothing marked done
t, sd, root, home = setup(scripts, reg); rc, asked, ran, out = go(t, sd, root, home, check=True)
assert rc == 0 and asked == [] and applied(ran) == [] and not (t / "bak").exists() and "would add one line" in out, (rc, asked, out)

# ---- needs: the dependent runs after the script it needs (own y/N), or is skipped when that one is not run ----
sc = {"1": fake("1", check_out="CHECK: a"), "2": fake("2", check_out="CHECK: b")}
t, sd, root, home = setup(sc, [OWN("2", needs="1"), OWN("1")]); rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y"))
assert applied(ran) == ["1_x.py", "2_x.py"], ran
t, sd, root, home = setup(sc, [OWN("2", needs="1"), OWN("1")]); rc, asked, ran, out = go(t, sd, root, home, answers=("n",))
assert applied(ran) == [] and len(asked) == 1 and "left: 2, 1" in out, (asked, out)         # n on the need: the dependent is not asked, it stays pending

# ---- a secret script: interactive, its own y/N; its value is shown on screen only and never reaches the saved table ----
sc = {"1": fake("1", check_out="CHECK: would ask for the token."), "2": fake("2", check_out="CHECK: b", apply_out="Next: restart the runner.\nUndo: copy back the old file.")}
t, sd, root, home = setup(sc, [SEC("1"), OWN("2")])
sc["1"] = fake("1", check_out="CHECK: would ask for the token.", apply_out="Saved. Undo: delete the secret.", secret_out=True); (sd / "1_x.py").write_text(sc["1"], encoding="utf-8")
rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y"))
assert rc == 0 and ("1_x.py", (), True) in ran and ("2_x.py", (), False) in ran and "secret" in asked[0].lower(), (ran, asked)
assert SECRET in out, "the secret value is shown on screen"
saved = [p for p in (t / "bak").glob("owner-summary-*.txt")]; assert len(saved) == 1, list((t / "bak").iterdir())
txt = saved[0].read_text(encoding="utf-8"); assert str(saved[0]) in out, "the path of the saved table is printed"
assert SECRET not in txt, "a secret value is never written to the summary file"
for p in (t / "bak").rglob("*"):
    if p.is_file(): assert SECRET not in p.read_text(encoding="utf-8", errors="replace"), f"{p} holds the secret"
assert not SECRET[:12] in txt
assert "Next: restart the runner" in txt and "Undo" in txt and "screen only" in txt and "1" in txt, txt     # the table: script, result, what to do, undo
assert str(root) not in str(saved[0]) and Path(saved[0]).parent == t / "bak", "saved outside the repo"
# the table text itself has the four columns' content for every script
for col in ("script", "result", "what to do", "undo"): assert col in out[out.index("Summary table"):].lower(), col
# a hidden-key lookalike printed by a NON-secret script is hidden too
sc = {"1": fake("1", check_out="CHECK: a", apply_out=f"Next: paste {SECRET} into the box.")}
t, sd, root, home = setup(sc, [OWN("1")]); rc, asked, ran, out = go(t, sd, root, home, answers=("y",))
assert SECRET not in next((t / "bak").glob("owner-summary-*.txt")).read_text(encoding="utf-8")
assert R.redact("key " + SECRET + " end") == "key <hidden> end" and R.redact("tools/owner_scripts/3290_claude_privacy_not_merge_reason.py") == "tools/owner_scripts/3290_claude_privacy_not_merge_reason.py"
# ---- #4767: redact() only ADDS rules; never weaker than the #4754 version (frozen copy) ----
import re as _re
_OLDK = _re.compile(r"[A-Za-z0-9_\-]{24,}|\b(?:sk|ghp|gho|ghs|github_pat|xox[abpr]|cfut|AKIA)[-_A-Za-z0-9]{8,}")
def _old_redact(text):
    def hide(m):
        w = m.group(0)
        if _re.match(r"(sk|ghp|gho|ghs|github_pat|xox[abpr]|cfut|AKIA)[-_]", w) or _re.fullmatch(r"[0-9a-fA-F]{32,}", w): return "<hidden>"
        return "<hidden>" if _re.search(r"[a-z]", w) and _re.search(r"[A-Z]", w) and _re.search(r"\d", w) else w
    return _OLDK.sub(hide, text or "")
_CORPUS = ["xo" + "xb-123456789012-abcdefABCDEF1234", "gh" + "p_aB3dEf6hIj9kLm2nOp5qRs8tUv1wXy4Z", "sk-ant-api03-Ab1Cd2Ef3Gh4Ij5Kl6", "cfut_Ab12Cd34Ef56Gh78Ij90Kl12",
    "0123456789abcdef0123456789abcdef", "0123456789ABCDEF0123456789ABCDEF0123", "aB3dEf6hIj9kLm2nOp5qRs8tUv1wXy4Z_tail-more",
    "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0_-x", "AKIA_ABCDEFGH12345678", "AKIA-ABCDEFGH12345678", "github_pat_11ABCDEFG0abcdefgh_ijklmnop"]
for k in _CORPUS:
    for text in (k, "key " + k + " end", "k=" + k + ";"):
        old = _old_redact(text)
        if "<hidden>" not in old: continue
        new = R.redact(text)
        assert new.count("<hidden>") >= old.count("<hidden>"), (text, new)
        rest = _re.sub(r"[^A-Za-z0-9]", "", new.replace("<hidden>", ""))
        assert not any(len(x) >= 8 for x in _re.findall(r"[A-Za-z0-9]+", new.replace("<hidden>", "")) if x in k and x not in ("key", "end")), (text, new)
# the new rules
for k in ("AK" + "IAIOSFODNN7EXAMPLE", "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8", "abcdefghijklmnopqrstuvwxyz0123456789", "Ab1/Cd2+Ef3Gh4Ij5Kl6Mn7Op8Qr9St0Uv1Wx2Yz3=="):
    assert R.redact("key " + k + " end") == "key <hidden> end", (k, R.redact("key " + k + " end"))
# ordinary paths stay readable
for pth in ("C:\\Users\\Someone\\Projects\\oren_study\\tools\\owner_run.py", "oren2/tests/Run2Walk.js", "tools/owner_scripts/3290_claude_privacy_not_merge_reason.py",
            "C:\\Program Files\\Git2\\usr\\bin\\bash.exe", "tools/runner/script_gate.py and tools/test_owner_run_ready.py", "owner_scripts/registry.json"):
    assert R.redact("see " + pth + " now") == "see " + pth + " now", (pth, R.redact(pth))
print("ok --ready")

# ---- held scripts: refused in every mode, with the reason ----
sc = {"1": fake("1", check_out="CHECK: a"), "2": fake("2", check_out="CHECK: b")}
rg = [OWN("1"), OWN("2", status="blocked", note="held until #3538")]
for label, kw in (("plain", dict(ready=False)), ("--only", dict(ready=False, only="2")), ("--ready", dict(ready=True))):
    t, sd, root, home = setup(sc, rg); rc, asked, ran, out = go(t, sd, root, home, answers=("y", "y"), **kw)
    assert "2_x.py" not in [n for n, f, _ in ran], (label, ran)                        # never checked, never run
    assert "held until #3538" in out, (label, out)
    if label == "--only": assert rc == 1 and ran == [] and "Refused" in out, (rc, ran, out)
rc = None
with contextlib.redirect_stdout(io.StringIO()) as o:
    rc = R.give("2", registry=sd / "registry.json", backup_root=t / "bak", cfg=CFG, clip=lambda s: True)
assert rc == 1 and "held" in o.getvalue().lower() and "held until #3538" in o.getvalue(), o.getvalue()
# run directly: a held script refuses itself in every mode (--check, plain), from any folder, and changes nothing
HERE = Path(__file__).resolve().parent
for s in sorted((HERE / "owner_scripts").glob("[0-9a-z]*.py")):
    if s.name == "TEMPLATE.py": continue
    e = next(x for x in R.load_registry() if x["file"] == s.name)
    if e["status"] != "blocked": continue
    for flags in ([], ["--check"]):
        p = subprocess.run([sys.executable, "-B", str(s), *flags], cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=60, input="")
        assert p.returncode == 1 and "held" in (p.stdout + p.stderr).lower(), f"{s.name} {flags}: held script did not refuse: rc={p.returncode} {p.stdout}{p.stderr}"
# the guard module itself: a registry copy with one blocked entry
import importlib.util
sp = importlib.util.spec_from_file_location("_start_t", HERE / "owner_scripts" / "_start.py"); S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
t, sd, root, home = setup(sc, rg)
assert S.held_reason("2_x.py", sd / "registry.json") == "held until #3538" and S.held_reason("1_x.py", sd / "registry.json") is None and S.held_reason("nope.py", sd / "registry.json") is None
print("ok held")

# ---- the real registry (#4108, #4113) ----
reg = R.load_registry(); by = {e["id"]: e for e in reg}; assert R.problems(reg) == []
assert by["3290"]["status"] == "blocked" and "#3538" in by["3290"]["note"]
assert by["2885"]["status"] == "done" and by["2885"]["kind"] == "owner-only", "#2885: its wording is committed in FLOW.md, nothing left to run"
assert by["3295"]["status"] == "retired" and "3378" in by["3295"]["note"], "3295: the rule is already in CLAUDE.md (#3378)"
            # held until #3538
for i in ("3586", "3589"): assert by[i]["status"] == "retired" and "3730" in by[i].get("note", ""), i              # replaced by 3730
assert by["2785"]["status"] == "standing" and "6257" in by["2785"]["note"]                                      # wanted again on 26 Dec: prepared, not turned on
for i in ("2425", "3596", "talk_rule"): assert by[i]["status"] == "blocked" and "size cap" in by[i]["note"], i   # each would push a rules file over its cap
for i in ("2240", "2091"): assert by[i]["status"] == "done", "the dry runs of these two exit 1 here, so they must not be pending (the run-all would skip them anyway)"
DONE = "2422 1732 1837 2055 2067 1858 2240 2415 2091 2635 2634 2807 3503 3445 3730 3732 3972 4112".split()      # the list of #4108
assert not [i for i in DONE if by[i]["status"] != "done"], [i for i in DONE if by[i]["status"] != "done"]
assert all(by[i].get("note") for i in by if by[i]["status"] == "blocked"), "a held script names what holds it"
# no pending script whose own check says it is already done: it must be marked done (fails with the list); and every script works from another folder (#4100)
other = tempfile.mkdtemp(prefix="t4100-")
def chk(e, cwd):
    p = subprocess.run([sys.executable, "-B", str(R.SCRIPTS / e["file"]), "--check"], cwd=cwd, capture_output=True, text=True, timeout=120, input="", encoding="utf-8", errors="replace", env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return p.returncode, p.stdout + p.stderr
check_list = [e for e in reg if e["status"] in ("pending", "blocked", "standing", "done", "retired") and (R.SCRIPTS / e["file"]).is_file()]      # #3378: a removed script has no file to check
with ThreadPoolExecutor(8) as ex: results = list(ex.map(lambda e: (e, chk(e, R.HERE.parent), chk(e, other)), check_list))
BAD_WORDS = ("repo root", "not inside the repo", "open the repo folder", "not in the repo")
still_pending_done = [e["id"] for e, a, b in results if e["status"] == "pending" and R.is_done_output(a[1])]
assert not still_pending_done, f"pending in the registry but their own check says already done: {still_pending_done}"
fails = [e["id"] for e, a, b in results if a[0] != b[0] or any(w in b[1].lower() and w not in a[1].lower() for w in BAD_WORDS)]
assert not fails, f"these scripts behave differently outside the repo root (#4100): {fails}"
print("ok registry, from another folder")
# every script (new ones too) starts through _start.begin(__file__): repo root from its own file, held guard (#4100, #4113)
missing = [p.name for p in sorted(R.SCRIPTS.glob("*.py")) if not p.name.startswith("_") and "_start.begin(__file__" not in p.read_text(encoding="utf-8")]
assert not missing, f"these scripts do not call _start.begin(__file__) in their main block (copy TEMPLATE.py): {missing}"
print("ok every script calls _start.begin")
