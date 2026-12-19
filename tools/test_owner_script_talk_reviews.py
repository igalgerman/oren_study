"""Owner scripts talk_rule.py and reviews_to_plan.py (#1486, #1673): --check changes nothing, backup first, run twice = one line / same value, unexpected text = nothing changed,
the REAL kid role files (CLAUDE.md, ORCHESTRATOR.md, docs/roles/EXECUTOR.md, INSPECTOR_HANDOFF.template.md) are accepted, both are owner-only in the registry.
Works on temp copies only. Run: python3 tools/test_owner_script_talk_reviews.py"""
import importlib.util, json, shutil, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent
def load(name):
    sp = importlib.util.spec_from_file_location("os_" + name, HERE / "owner_scripts" / (name + ".py"))
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
t, r = load("talk_rule"), load("reviews_to_plan")
reg = {e["id"]: e for e in json.loads((HERE / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"]}
for i in ("talk_rule", "reviews_to_plan"):
    assert reg[i]["kind"] == "owner-only" and reg[i]["reason"] == "settings" and reg[i]["status"] in ("pending", "done", "blocked", "retired"), i

# --- talk_rule: the real files of this repo, 16 targets, every real path exists
assert len(t.TARGETS) == 16, len(t.TARGETS)
kid = [x for x in t.TARGETS if str(x[0]).startswith(str(REPO))]
assert [x[0].relative_to(REPO).as_posix() for x in kid] == ["CLAUDE.md", "ORCHESTRATOR.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md"]
tmp = Path(tempfile.mkdtemp(prefix="ttr-")); tg = []
for p, h, n in kid:
    d = tmp / p.relative_to(REPO); d.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, d); tg.append((d, h, n))
jv = "# x\n\n## JARVES: one manager, the workflow ledger decides\n- a\n- b\n\n## PRs\n- c\n"
(tmp / "j").mkdir(); (tmp / "j" / "CLAUDE.local.md").write_text(jv, encoding="utf-8", newline="\n"); tg.append((tmp / "j" / "CLAUDE.local.md", t.JHEAD, t.JNEXT))
before = {p: p.read_bytes() for p, _, _ in tg}; bak = tmp / "bak"
assert t.main(check=True, targets=tg, backup_dir=bak) == 0 and {p: p.read_bytes() for p in before} == before and not bak.exists(), "--check changes nothing"
assert t.main(targets=tg, backup_dir=bak) == 0
for p, b in before.items():
    got = p.read_text(encoding="utf-8")
    assert got.count(t.MARKER) == 1 and got.replace("\n" + t.LINE, "", 1) == t.trim(b.decode("utf-8"), p.name), p   # #3690: the same run also cuts examples (TRIMS)
assert len(list(bak.iterdir())) == len(tg), "every file backed up first"
snap = {p: p.read_bytes() for p in before}
assert t.main(targets=tg, backup_dir=tmp / "bak2") == 0 and {p: p.read_bytes() for p in before} == snap and not (tmp / "bak2").exists(), "second run changes nothing"
bad = tmp / "bad.md"; bad.write_text("# nothing here\n", encoding="utf-8"); good = tmp / "good.md"; good.write_text(jv, encoding="utf-8", newline="\n")
assert t.main(targets=[(good, t.JHEAD, t.JNEXT), (bad, t.JHEAD, t.JNEXT)], backup_dir=tmp / "bak3") == 1 and good.read_text(encoding="utf-8") == jv, "unexpected file: nothing changed, not even the good one"
assert t.main(targets=[tmp / "missing.md"]) == 1

# --- reviews_to_plan
root = Path(tempfile.mkdtemp(prefix="trp-")); loc = root / "tools" / "runner" / "config.local.toml"; loc.parent.mkdir(parents=True)
txt = "x = 1\n\n[credit_review]\nautoreload_off_confirmed = true\nenabled = true  # owner\n\n[other]\nenabled = true\n"; loc.write_text(txt, encoding="utf-8", newline="\n")
b = root / "bk"
assert r.main(check=True, root=root, backup_dir=b) == 0 and loc.read_text(encoding="utf-8") == txt and not b.exists(), "--check changes nothing"
assert r.main(root=root, backup_dir=b) == 0
assert loc.read_text(encoding="utf-8") == txt.replace("enabled = true  # owner", "enabled = false"), "only the credit_review enabled line changes"
assert (b / "config.local.toml").read_text(encoding="utf-8") == txt, "backup first"
now = loc.read_bytes(); assert r.main(root=root, backup_dir=root / "bk2") == 0 and loc.read_bytes() == now and not (root / "bk2").exists(), "already done"
assert r.main(restore=True, root=root, backup_dir=root / "bk3") == 0 and "[credit_review]\nautoreload_off_confirmed = true\nenabled = true\n" in loc.read_text(encoding="utf-8"), "--restore"
for bad_txt in ("x = 1\n", "[credit_review]\nenabled = maybe\n", "[credit_review\n"):
    loc.write_text(bad_txt, encoding="utf-8"); assert r.main(root=root, backup_dir=root / "bk4") == 1 and loc.read_text(encoding="utf-8") == bad_txt and not (root / "bk4").exists(), bad_txt
crlf = "[credit_review]\r\nenabled = true\r\n"; loc.write_bytes(crlf.encode()); assert r.main(root=root, backup_dir=root / "bk5") == 0 and loc.read_bytes() == b"[credit_review]\r\nenabled = false\r\n", "Windows line endings kept"
for mod in (t, r):
    try: mod.parse(["--nope"]); raise AssertionError("unknown flag must stop")
    except SystemExit as e: assert e.code == 2
print("ok owner scripts talk_rule + reviews_to_plan")
