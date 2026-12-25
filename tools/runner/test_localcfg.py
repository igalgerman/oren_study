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

# #5858: a temporary override carries its own end time (.runs/temp_overrides.json); the watchdog's tick puts the previous value back once
import tomllib
T0 = 1_800_000_000.0; END = T0 + 3600
def fresh(local=None):
    """A config folder + an empty run folder; `local` = the text of config.local.toml (None = no file)."""
    h = Path(tempfile.mkdtemp(prefix="tmpo-")); (h / "runs").mkdir()
    (h / "config.toml").write_text("budget_zero = true\n", encoding="utf-8")
    if local is not None: (h / "config.local.toml").write_text(local, encoding="utf-8")
    return h, h / "runs"
said, alarmed = [], []
def tick(h, runs, now):
    del said[:], alarmed[:]
    return L.temp_tick(now, h, runs, said.append, lambda subject, text: alarmed.append((subject, text)))
def local(h): return tomllib.loads((h / "config.local.toml").read_text(encoding="utf-8"))

ORIGINAL = "# mine\nremote_lanes = 3\n[slack.channels]\nbudget_zero = \"C1\"\n"
h, runs = fresh(ORIGINAL)
L.temp_set("budget_zero", False, END, h, runs, now=T0)
assert local(h)["budget_zero"] is False and L.load(h)["budget_zero"] is False and (runs / L.TEMP).exists()
for now in (T0, END - 1):                                       # before the end: untouched
    tick(h, runs, now); assert local(h)["budget_zero"] is False and not said and not alarmed
tick(h, runs, END)                                              # at the end: the previous state (no such key) is back, comments and tables kept
assert (h / "config.local.toml").read_text(encoding="utf-8") == ORIGINAL, (h / "config.local.toml").read_text(encoding="utf-8")
assert len(said) == 1 and "budget_zero" in said[0] and "\n" not in said[0] and not alarmed, (said, alarmed)
(h / "config.local.toml").write_text("budget_zero = false\n", encoding="utf-8")   # once: a later hand edit is nobody's business
tick(h, runs, END + 60); assert local(h) == {"budget_zero": False} and not said and not alarmed

# a previous value comes back; after a restart (only the files are left) long past the end
h, runs = fresh('governor_week_stop = 97  # why\n')
L.temp_set("governor_week_stop", 99, END, h, runs, now=T0)
L.temp_set("governor_week_stop", 100, END + 100, h, runs, now=T0)    # set again while running: the first previous value stays
import importlib; L = importlib.reload(L)
tick(h, runs, END); assert local(h)["governor_week_stop"] == 100 and not said   # the newer end time counts
tick(h, runs, END + 99999); assert local(h) == {"governor_week_stop": 97} and len(said) == 1

# changed by hand meanwhile (another value, or removed): not overwritten, one alarm
for hand, previous in (("governor_week_stop = 55\n", "governor_week_stop = 97\n"), ("", "governor_week_stop = 97\n")):
    h, runs = fresh(previous)
    L.temp_set("governor_week_stop", 100, END, h, runs, now=T0)
    (h / "config.local.toml").write_text(hand, encoding="utf-8")
    tick(h, runs, END)
    assert (h / "config.local.toml").read_text(encoding="utf-8") == hand and len(alarmed) == 1 and not said, (alarmed, said)
    tick(h, runs, END + 60); assert not alarmed and not said

# an unreadable end-time file alarms and changes nothing (and no new override is written over it)
for junk in ("{not json", "[1]", '{"budget_zero": {"value": false}}'):
    h, runs = fresh("budget_zero = false\n"); (runs / L.TEMP).write_text(junk, encoding="utf-8")
    tick(h, runs, END)
    assert len(alarmed) == 1 and not said and local(h) == {"budget_zero": False} and (runs / L.TEMP).read_text(encoding="utf-8") == junk, (junk, alarmed)
    try: L.temp_set("budget_zero", True, END, h, runs, now=T0); raise AssertionError("written over an unreadable end-time file")
    except ValueError: pass
    assert local(h) == {"budget_zero": False}
# an unreadable config.local.toml at the end: alarm, nothing changed, tried again later
h, runs = fresh(); L.temp_set("budget_zero", False, END, h, runs, now=T0)
(h / "config.local.toml").write_text("= broken\n", encoding="utf-8")
tick(h, runs, END); assert alarmed and not said and (h / "config.local.toml").read_text(encoding="utf-8") == "= broken\n"
(h / "config.local.toml").write_text("budget_zero = false\n", encoding="utf-8")
tick(h, runs, END + 60); assert local(h) == {} and len(said) == 1

# the command: an Israel time as israel_time.py prints it; a past end, a bad value or a table key is refused with nothing written
h, runs = fresh()
assert L.main(["temp", "budget_zero", "false", "--until", "2099-12-25 09:54"], h, runs) == 0
import json, israel_time
assert local(h) == {"budget_zero": False} and israel_time.fmt(json.loads((runs / L.TEMP).read_text(encoding="utf-8"))["budget_zero"]["until"]) == "2099-12-25 09:54"
for bad in (["temp", "x", "false", "--until", "2001-01-01 00:00"], ["temp", "x", "nope", "--until", "2099-01-01 00:00"], ["temp", "a.b", "1", "--until", "2099-01-01 00:00"]):
    assert L.main(bad, h, runs) == 1, bad
assert local(h) == {"budget_zero": False}

# the real runner reads through it
sys.argv.append("--dry-run")
import runner as R
assert R.CFG["repo"] and (Path(R.HERE) / ".." / ".." / ".gitignore").resolve().read_text(encoding="utf-8").count("tools/runner/config.local.toml") == 1
print("test_localcfg: ok")
