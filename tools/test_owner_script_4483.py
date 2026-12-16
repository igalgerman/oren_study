#!/usr/bin/env python3
"""#4483 owner script: adds the groomer rule, stays under the CLAUDE.md cap, undo gives the old text back, a dry run changes nothing,
unknown flags are refused, the real run works on a throwaway repo and it is registered. Run: python3 tools/test_owner_script_4483.py"""
import importlib.util, json, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "tools/owner_scripts/4483_groomer_rule.py"
spec = importlib.util.spec_from_file_location("s4483", P)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

cap = int(re.search(r'\("CLAUDE.md", (\d+)\)', (ROOT / "tools/runner/startup.py").read_text(encoding="utf-8")).group(1))
assert m.CAP == cap
if m.RULE not in text:
    new, err = m.apply(text)
    assert not err, err
    assert new.count(m.RULE) == 1 and len(new) <= cap, len(new)
    back, err = m.revert(new)
    assert not err and back == text, err or "undo does not give the old text back"
    assert m.apply("x")[1]                                          # a changed file: nothing is done

def sh(cwd, *a): subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
t = Path(tempfile.mkdtemp(prefix="t4483-")); bare, work = t / "bare.git", t / "work"
sh(t, "init", "-q", "--bare", "-b", "main", str(bare)); sh(t, "clone", "-q", str(bare), str(work))
for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("core.autocrlf", "false")): sh(work, "config", k, v)
(work / "CLAUDE.md").write_text(text, encoding="utf-8", newline="\n"); sh(work, "add", "CLAUDE.md"); sh(work, "commit", "-qm", "c"); sh(work, "push", "-q", "origin", "HEAD:main"); sh(work, "fetch", "-q", "origin")
if m.RULE not in text:
    sent = []
    fake = lambda root, branch, title, body: (sent.append(branch) or (True, True))
    assert m.main(root=work, check=True, send=fake, tmp=t / "a") == 0 and not sent and not (t / "a").exists()
    assert m.main(root=work, diff=True, send=fake, tmp=t / "b") == 0 and not sent and not (t / "b").exists()
    assert m.main(root=work, undo=True, send=fake, tmp=t / "c") == 0 and not sent                      # nothing to undo
    assert m.main(root=work, send=fake, tmp=t / "d") == 0 and sent == [m.BASE]
    assert (t / "d/CLAUDE.md.bak-4483").read_text(encoding="utf-8") == text
    got = subprocess.run(["git", "show", f"{m.BASE}:CLAUDE.md"], cwd=bare, capture_output=True, text=True, encoding="utf-8").stdout
    assert m.RULE in got and (work / "CLAUDE.md").read_text(encoding="utf-8") == text                   # pushed; the working copy untouched
    assert m.main(root=work, send=lambda *a: (True, False), tmp=t / "e") == 2                           # auto-merge refused: says so

assert subprocess.run([sys.executable, str(P), "--nope"], capture_output=True).returncode == 2
reg = json.loads((ROOT / "tools/owner_scripts/registry.json").read_text(encoding="utf-8"))["scripts"]
e = next(x for x in reg if x["id"] == "4483")
assert e["file"] == P.name and e["kind"] == "owner-only" and e["reason"] == "settings"
print("ok #4483 groomer rule script")
