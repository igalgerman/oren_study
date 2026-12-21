"""#5061 the console's work screen: each running row says provider, model and effort (from the task's record, nothing invented), and the push carries one row per
enabled provider (the panel's own rows: providers.view()). Pure payload tests: no tick, no network. Run: python3 tools/runner/test_console_providers.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="cprov-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = TMP
os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, tomllib
from pathlib import Path
import console_now as CN, providers as P

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

NOW = 1_800_000_000.0
C = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8"))
RUNS = Path(TMP)
P.note_record(11, "worker", {"provider": "codex", "mode": "local", "model": "sol", "effort": "low"}, RUNS, NOW)
P.note_record(12, "worker", {"provider": "claude", "mode": "online", "model": "opus", "effort": "high"}, RUNS, NOW)
P.note_record(12, "reviewer", {"provider": "codex", "mode": "local", "model": "astra", "effort": "high"}, RUNS, NOW)
b = {"running": [{"n": 11, "title": "a", "state": "running"}, {"n": 12, "title": "b", "state": "review"}, {"n": 13, "title": "c", "state": "running", "own": True}, {"n": 14, "title": "d", "state": "running"}],
     "counts": {"working": 1, "allowed": 2, "can_start": 0, "extra": 2}, "work": None}
P.note_record(14, "worker", {"provider": "claude", "mode": "online", "model": "opus", "effort": ""}, RUNS, NOW)      # a field is missing: the console would refuse the whole push over it
rec = lambda n: P.who(n, RUNS)
(RUNS / "15").mkdir(); (RUNS / "15" / "record.json").write_text('{"implementer": "x"}', encoding="utf-8"); check(P.who(15, RUNS) is None, "a broken record is no name, never a crash")
P.note_record(16, "worker", {"provider": "claude", "mode": "online", "model": "\u05d0", "effort": "low"}, RUNS, NOW); check(P.who(16, RUNS) is None, "a name the console would refuse is left out")
v = P.view(C, RUNS, NOW, {"claude": {"pct": 28}, "codex": {"pct": None}})
s = CN.payload("o/x", b, "", False, "", prov=v, rec=rec)["state"]
by = {r["n"]: r["who"] for r in s["running"]}
check(by[11] == {"p": "codex", "m": "local", "d": "sol", "e": "low"}, f"a running row says provider, mode, model, effort: {by}")
check(by[12]["p"] == "claude" and by[12]["d"] == "opus", f"a task in review still shows who built it, as on the panel: {by[12]}")
check(by[14] is None, f"a record with a missing field is left out, the push stays valid: {by[14]}")
age = lambda u: P.view(C, RUNS, NOW, {"claude": {"pct": 28, "at": NOW}, "codex": u})["rows"][1]["week"]
check(age({"pct": 4, "at": NOW - 9000, "read": NOW - 60}) == 4 and age({"pct": 4, "at": NOW - 9000, "read": NOW - 3600}) is None, "Codex not used for hours but looked at a minute ago = its number; not looked at for an hour = unknown")
check(by[13] is None, f"no record: nothing invented: {by[13]}")
check(len(s["running"]) == 4, "the rows are all there (the count and the rows are one list)")
rows = {r["name"]: r for r in s["providers"]}
check(set(rows) == {"claude", "codex"} and rows["claude"]["week"] == 28 and rows["claude"]["mode"] == "online" and rows["codex"]["mode"] == "local", f"one row per enabled provider with its mode: {rows}")
check(rows["codex"]["week"] is None and rows["claude"]["state"] in ("working", "no new tasks", "blocked", "off"), f"an unknown week is None, never 0; a state word: {rows}")
check(all(r["name"] not in ("agy", "opencode") for r in s["providers"]), "a disabled provider has no row")
none = CN.payload("o/x", b, "", False, "")["state"]
check(none["providers"] is None and all(r["who"] is None for r in none["running"]), "no router data: no rows, no invented names")
check(len(json.dumps(s, ensure_ascii=False).encode("utf-8")) <= CN.MAX_BYTES, "inside 10 KB")
if fails: raise SystemExit(1)
print("test_console_providers: OK")
