#!/usr/bin/env python3
"""#2761 (epic 2756, part 5/5) the shared journal API (/api/console/journal, tools/console/console_part.js): the python side.
The routes, keys, append-only table and the add filter run in the worker suite (tools/console/tests/api.test.js, 'journal api #2761'); here:
 (1) the pushed row carries ONE historical incident (the newest resolved one) or says unknown, never invented;
 (2) the worker's add filter and the journal writer's filter refuse the same texts (one shared corpus: testdata/journal_add_corpus.json);
 (3) data only: nothing in the factory (runner, gates, dispatcher, owner_q) reads the added entries or the journal_adds table;
 (4) the D1 budget has an entry for the API read and add, and the add cap in the worker is what the budget says;
 (5) no credential is created or written anywhere by this task: the keys are only read from the environment of the worker.
Run: python3 tools/runner/test_journal_api.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, re, shutil
from pathlib import Path
import factory_journal as J, journal_events as JE, journal_view as JV

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NOW = 1_800_000_000

def reset():
    shutil.rmtree(os.path.join(TMP, "journal"), ignore_errors=True)
    for f in ("journal_state.json", "journal_view.json"):
        try: os.remove(os.path.join(TMP, f))
        except OSError: pass

# ---- 1. the historical incident in the pushed row
reset()
s = JV.build(TMP, NOW, None, None, {})
assert s["incident"] == {"state": "unknown"}, "an empty store: the incident is unknown, not invented"
JE.incident_open(TMP, "stall-1", "sos", "sos", "owner", NOW - 7200)
s = JV.build(TMP, NOW, None, None, {})
assert s["incident"] == {"state": "unknown"}, "an OPEN incident is not a historical one: no resolution is guessed"
JE.incident_action(TMP, "stall-1", "restart", NOW - 6000, {"what": "restarted"})
JE.incident_resolve(TMP, "stall-1", "worker restarted", NOW - 3600)
s = JV.build(TMP, NOW, None, None, {})
i = s["incident"]
assert i["state"] == "ok" and i["cid"].startswith("inc-stall-1-") and i["kind"] == "sos" and i["owner"] == "owner" and i["source"] == "sos", i
assert i["resolved"] == NOW - 3600 and i["opened"] == NOW - 7200 and i["resolution"] == "worker restarted" and i["open_min"] == 60 and i["repeats"] == 0, i
JE.incident_open(TMP, "stall-2", "sos", "sos", "owner", NOW - 1800); JE.incident_resolve(TMP, "stall-2", "owner answered", NOW - 900)
assert JV.build(TMP, NOW, None, None, {})["incident"]["resolution"] == "owner answered", "the newest resolved incident"
# older than the 48 h of events (#3445) is still the historical one (it is read from the whole store)
reset()
JE.incident_open(TMP, "old", "alarm", "alerts", "orchestrator", NOW - 60 * 3600); JE.incident_resolve(TMP, "old", "fixed", NOW - 59 * 3600)
s = JV.build(TMP, NOW, None, None, {})
assert s["events"] == [] and s["incident"]["state"] == "ok" and s["incident"]["resolution"] == "fixed", "a historical incident older than the 48 h of events is still shown"
body = json.dumps(JV.payload("o/x", s)["state"])
assert "incident" in body and len(body.encode()) <= JV.MAX_BYTES

# ---- 2. one filter: the worker's add filter and the journal writer agree on the shared corpus
C = json.loads((HERE / "testdata" / "journal_add_corpus.json").read_text(encoding="utf-8"))
assert len(C["refuse"]) >= 8 and len(C["accept"]) >= 3
for t in C["refuse"]:
    try: J._check_text("text", t, []); raise AssertionError(f"the journal writer accepted {t!r}")
    except J.Refused: pass
    try: J.append(source="dot-api", event="note", detail={"note": t}, runs=TMP); raise AssertionError(f"append accepted {t!r}")
    except J.Refused: pass
for t in C["accept"]: J._check_text("text", t, [])
# the worker's regex is the writer's regex, character for character (a drift fails here)
src = (ROOT / "tools/console/console_part.js").read_text(encoding="utf-8")
m = re.search(r"const CON_JADD_BAD=/(.*)/i;", src)
assert m, "the worker's add filter is missing"
js_alts = sorted(m.group(1).strip("()").split("|"))
py_alts = sorted(J.BAD_VALUE.pattern.replace("(?i)", "", 1).strip().lstrip("(").rstrip(")").split("|"))
assert js_alts == py_alts, f"the worker's add filter drifted from factory_journal.BAD_VALUE:\n{set(js_alts) ^ set(py_alts)}"

# ---- 3. data only: no factory code reads added entries
BAD = ("journal_adds", "/api/console/journal", "JOURNAL_ADD_KEY", "JOURNAL_READ_KEY", "dot-api")
hits = []
for base in (HERE, ROOT / "tools"):
    for p in base.glob("*.py"):
        if p.name.startswith("test_"): continue
        t = p.read_text(encoding="utf-8", errors="replace")
        hits += [f"{p.name}: {b}" for b in BAD if b in t]
assert not hits, f"factory code must not read or act on the added entries (data only): {sorted(set(hits))}"
gate = (HERE / "owner_q.py")
if gate.exists():   # #2895 added emit-only calls (journal_events.on_owner_*): the gate may WRITE those events, it must never read the journal
    gt = "\n".join(l for l in gate.read_text(encoding="utf-8").lower().splitlines() if "journal_events.on_owner_" not in l and "#2895" not in l)
    assert "journal" not in gt.replace("factory_journal", ""), "the owner gate must not read the journal"

# ---- 4. the D1 budget: declared per step, and the worker's cap is what the budget is computed from
B = json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))
assert "journal_api_add" in B["steps"] and "journal_api_read" in B["steps"], "the journal API steps need a D1 budget entry"
cap = int(re.search(r"CON_JOURNAL_ADDS_PER_HOUR=(\d+)", src).group(1))
reads_per_add, reads_per_get, gets_per_hour = 1, 52, 60        # add: one COUNT (index on at) + one existence check; get: one row + a list of at most 50 (LIMIT 50) + the 1-row journal row
assert "LIMIT 50" in src and "ORDER BY id DESC LIMIT 50" in src
assert B["steps"]["journal_api_add"] >= cap * (reads_per_add + 1), "rows read by the adds per hour exceed the budget"
assert B["steps"]["journal_api_read"] >= gets_per_hour * reads_per_get, "rows read by one reader per minute exceed the budget"
assert cap <= 20, "the add cap is the budget's writes per hour"

# ---- 5. no credential created: the worker only compares what the environment holds; nothing writes a key
assert "JOURNAL_READ_KEY" in src and "JOURNAL_ADD_KEY" in src
for p in (HERE / "journal_view.py", HERE / "factory_journal.py", HERE / "journal_events.py"):
    t = p.read_text(encoding="utf-8")
    assert "JOURNAL_ADD_KEY" not in t and "JOURNAL_READ_KEY" not in t, f"{p.name} handles a journal API key"
print("ok test_journal_api")
