"""#2049: an owner script that sets a runner setting writes the UNTRACKED tools/runner/config.local.toml, never the tracked config.toml
(a dirty config.toml stops the main sync). Static check over every script in tools/owner_scripts/; fails with the script name.
Allowed exceptions: 862_merge_secrets.py, 1837_config_local.py (moves edits out), 2067_game_checkout_key.py (restores config.toml).
Run: python3 tools/test_owner_scripts_config.py"""
import re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ALLOWED = {"862_merge_secrets.py", "1837_config_local.py", "2067_game_checkout_key.py", "TEMPLATE.py"}
WRITE = re.compile(r"write_text|write_bytes|\.write\(|open\([^)]*[\"'][wa]\+?b?[\"']|shutil\.(copy|move)|os\.(replace|rename)|git[\"', ]+(checkout|restore)")

def edits_tracked_config(src):
    """True if the script binds a name to the tracked config.toml path and then writes through that name (or writes the literal)."""
    names = set(re.findall(r"^\s*(\w+)\s*=\s*[^#\n]*[\"'][^\"'\n]*(?<!local\.)config\.toml[\"']", src, re.M))
    for line in src.splitlines():
        code = line.split("#")[0]
        if not WRITE.search(code): continue
        if re.search(r"(?<!local\.)config\.toml", code) and "config.local.toml" not in code: return True
        if any(re.search(rf"\b{n}\b", code) for n in names): return True
    return False

def offenders(folder):
    return [p.name for p in sorted(Path(folder).glob("*.py")) if p.name not in ALLOWED and edits_tracked_config(p.read_text(encoding="utf-8"))]

if __name__ == "__main__":
    import tempfile
    # the checker catches a bad script and passes a good one
    bad = 'from pathlib import Path\nCFG = Path("tools/runner/config.toml")\nCFG.write_text("x")\n'
    good = 'from pathlib import Path\nLOC = Path("tools/runner/config.local.toml")\nLOC.write_text("x")\n'
    assert edits_tracked_config(bad), "must flag a script that writes config.toml"
    assert not edits_tracked_config(good), "must not flag config.local.toml"
    d = Path(tempfile.mkdtemp()); (d / "9999_bad.py").write_text(bad); (d / "9998_ok.py").write_text(good)
    assert offenders(d) == ["9999_bad.py"], offenders(d)
    bad_real = offenders(HERE / "owner_scripts")
    assert not bad_real, f"owner scripts that edit the tracked tools/runner/config.toml (write config.local.toml instead): {bad_real}"
    tpl = (HERE / "owner_scripts" / "TEMPLATE.py").read_text(encoding="utf-8")
    assert "config.local.toml" in tpl.splitlines()[2] or any("config.local.toml" in l for l in tpl.splitlines()[:8]), "TEMPLATE must state the rule"
    print("ok #2049 owner scripts never edit tracked config.toml")
