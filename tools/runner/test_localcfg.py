"""#1837: the owner's overrides live in the untracked tools/runner/config.local.toml and win over config.toml (table by table),
so config.toml stays clean and fast-forwardable. A broken or missing local file never stops the runner/watchdog.
Run: python3 tools/runner/test_localcfg.py"""
import os, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229
import sys
from pathlib import Path
import localcfg as L

d = Path(tempfile.mkdtemp(prefix="localcfg-"))
(d / "config.toml").write_text('model = "sonnet"\nremote_lanes = 6\n[credit_review]\nenabled = false\nautoreload_off_confirmed = false\nmax_turns = 60\n', encoding="utf-8")

# no local file: config.toml as it is
c = L.load(d)
assert c["model"] == "sonnet" and c["credit_review"]["enabled"] is False, c
assert not L.local_error(d)

# local wins for the same keys; other keys of the same table keep the config.toml value; new keys come in
(d / "config.local.toml").write_text('remote_lanes = 3\n[credit_review]\nenabled = true\nautoreload_off_confirmed = true\n', encoding="utf-8")
c = L.load(d)
assert c["remote_lanes"] == 3 and c["model"] == "sonnet", c
assert c["credit_review"] == {"enabled": True, "autoreload_off_confirmed": True, "max_turns": 60}, c

# a key that only config.toml gained later (origin changed config.toml) is visible next to the local override
(d / "config.toml").write_text("new_key_from_origin = true\n" + (d / "config.toml").read_text(encoding="utf-8"), encoding="utf-8")
assert L.load(d)["new_key_from_origin"] is True

# a broken local file is ignored (config.toml alone), and the error is readable for an alarm
(d / "config.local.toml").write_text("this is = = not toml\n", encoding="utf-8")
c = L.load(d)
assert c["remote_lanes"] == 6 and c["credit_review"]["enabled"] is False, c
assert "config.local.toml" in L.local_error(d)

# an unchanged text is parsed once, each call gets its own copy, and an edit is read at once
(d / "config.local.toml").write_text("[credit_review]\nenabled = true\n", encoding="utf-8")
L.load(d)["credit_review"]["enabled"] = "changed by a caller"
misses = L._parsed.cache_info().misses
assert L.load(d)["credit_review"]["enabled"] is True and L._parsed.cache_info().misses == misses
(d / "config.local.toml").write_text("[credit_review]\nenabled = false\n", encoding="utf-8")
assert L.load(d)["credit_review"]["enabled"] is False

# the real runner reads through it
sys.argv.append("--dry-run")
import runner as R
assert R.CFG["repo"] and (Path(R.HERE) / ".." / ".." / ".gitignore").resolve().read_text(encoding="utf-8").count("tools/runner/config.local.toml") == 1
print("test_localcfg: ok")
