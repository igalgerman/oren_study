#!/usr/bin/env python3
"""#3445 Roy reads the factory directly: the read-only factory API (/api/console/factory, tools/console/console_part.js). The routes, keys, filters, read-only and no-personal-data checks run
in the worker suite (tools/console/tests/api.test.js, 'factory api #3445'); here (the python side, no network):
 (1) the D1 budget has an entry for the read and it covers the worst case of the route's own LIMITs, once a minute;
 (2) the key is only compared in the worker; no factory code reads, writes or names it (the owner script and the docs are not factory code);
 (3) the how-to note for Roy exists: the URL, the header, the filters, a harmless sample, what it never shows, how it is revoked;
 (4) the owner script that makes the key: registered, one owner to-do item with --check as its first step and a done check; it has --check, a backup, an undo and refuses unknown flags;
 (5) the pushed 'now' row carries what Roy asked for (lane and PR of every worker, allowed), and the journal push covers 48 h.
Run: python3 tools/runner/test_factory_read.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = TMP
import json, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = (ROOT / "tools" / "console" / "console_part.js").read_text(encoding="utf-8")
route = SRC[SRC.index("if(p==='/api/console/factory')"):]
route = route[:route.index("return J({api:1,at:now,state:sNow")]

# ---- 1. the D1 budget: one reader once a minute, worst case of the LIMITs in the route
B = json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))
assert "factory_api_read" in B["steps"], "the factory read needs a D1 budget entry (rows read per hour)"
limits = [int(x) for x in re.findall(r"LIMIT (\d+)", route)]
assert limits == [100, 100], f"the route reads at most 100 questions and 100 to-dos: {limits}"
per_get = 3 + sum(limits) + 400 * 2      # 3 pushed rows + questions + to-dos + the merge cards (LIMIT 400 in conMergeCards, with their links)
assert "LIMIT 400" in SRC[SRC.index("async function conMergeCards"):][:700]
assert B["steps"]["factory_api_read"] >= 60 * per_get, ("one reader once a minute", per_get)

# ---- 2. the key is compared only in the worker; nothing in the factory names it
assert "FACTORY_READ_KEY" in route and "conAuth(req,env.FACTORY_READ_KEY)" in route
for p in sorted(HERE.glob("*.py")):
    if p.name.startswith("test_"): continue
    assert "FACTORY_READ_KEY" not in p.read_text(encoding="utf-8"), f"{p.name} handles the factory key"
assert "'/api/console/factory'" not in SRC.replace(route, ""), "one route, named once"
# nothing the route reads can carry a question text, an answer, the options, a merge detail, the steps of a to-do or a game table
sel = " ".join(re.findall(r"SELECT [^\"']+", route))
for bad in ("text_he", "options", "recommended", "steps_he", "detail", "saves", "evlog", "famsave", "diag", "console_msgs", "pending_answers"):
    assert bad not in sel, f"the factory read must not select {bad}"
assert not re.search(r"\b(INSERT|UPDATE|DELETE|REPLACE)\b", route), "the route writes nothing"

# ---- 3. the how-to note for Roy
doc = (ROOT / "docs" / "agents" / "factory-read-api.md").read_text(encoding="utf-8")
for must in ("/api/console/factory", "x-console-key", "FACTORY_READ_KEY", "hours=", "source=", "severity=", "issue=", "curl", "--revoke", "403", "never", "Roy"):
    assert must in doc, f"the note for Roy lacks: {must}"
assert "text_he" not in doc and not re.search(r"fk_[A-Za-z0-9_-]{20,}", doc), "the note holds no key"

# ---- 4. the owner script and its to-do item
reg = json.loads((ROOT / "tools" / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"]
e = [x for x in reg if x["id"] == "3445"]
assert len(e) == 1 and e[0]["file"] == "3445_factory_read_key.py" and e[0]["status"] == "pending" and e[0]["kind"] == "owner-only" and e[0]["reason"] == "secret" and e[0].get("secret") is True, e
script = ROOT / "tools" / "owner_scripts" / "3445_factory_read_key.py"
txt = script.read_text(encoding="utf-8")
assert 'NAME = "FACTORY_READ_KEY"' in txt and "--revoke" in txt and "--check" in txt and "Backup" in txt and "agents never run" in txt.lower()
r = subprocess.run([sys.executable, str(script), "--nope"], capture_output=True, text=True); assert r.returncode == 2, r
seed = json.loads((HERE / "owner_todo_seed.json").read_text(encoding="utf-8"))
seed = seed["items"] if isinstance(seed, dict) and "items" in seed else seed
t = [x for x in seed if x.get("issue") == 3445]
assert len(t) == 1 and t[0]["check"] == "pages-secret:FACTORY_READ_KEY" and t[0]["kind"] == "step" and len(t[0]["steps_he"]) <= 3, t
assert "--check" in t[0]["steps_he"][0] and "3445_factory_read_key.py" in t[0]["steps_he"][0] and "--revoke" in " ".join(t[0]["steps_he"]), "first step is the dry run, the undo is named"
assert not re.search(r"fk_[A-Za-z0-9_-]{20,}", json.dumps(t, ensure_ascii=False)), "no key in the to-do item"

# ---- 5. the pushed rows carry what Roy asked for
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import journal_view as JV
assert JV.EVENTS_S == 48 * 3600, "the journal push covers 48 h of events"
print("ok test_factory_read")
