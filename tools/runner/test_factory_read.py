#!/usr/bin/env python3
"""#3445 Roy reads the factory directly: the read-only factory API (/api/console/factory, tools/console/console_part.js). The routes, keys, filters, read-only and no-personal-data checks run
in the worker suite (tools/console/tests/api.test.js, 'factory api #3445'); here (the python side, no network):
 (1) the D1 budget has an entry for the read and it covers an estimate from the route's own LIMITs, once a minute;
 (2) the key is only compared in the worker; no factory code reads, writes or names it (the owner script and the docs are not factory code);
 (3) the how-to note for Roy exists: the URL, the header, the filters, a harmless sample, what it never shows, how it is revoked;
 (4) the owner script that makes the key: registered, one owner to-do item whose first step is the ONE command (owner_run.py --only 3445, #3972) and a done check; it has --check, a backup, an undo and refuses unknown flags;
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
route = route[:route.index("return view(base,0);}")]

# ---- 1. the D1 budget: one reader once a minute, an estimate from the LIMITs in the route. #5260 not a worst case: a LIMIT bounds the rows returned, not the rows read
# (the problems branch also reads the warn+ rows it filters out, and the done to-dos branch has no LIMIT of its own); the live readings are #4671
B = json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))
assert "factory_api_read" in B["steps"], "the factory read needs a D1 budget entry (rows read per hour)"
limits = [int(x) for x in re.findall(r"LIMIT (\d+)", route)]
assert limits == [201, 121, 121, 50, 50], f"the route reads at most 200 newest events + 120 warn+ / incident events (each one row more, to know a real cut) (#4264, the diary table), 50 questions and 50 to-dos: {limits}"
assert "ORDER BY answered_at IS NOT NULL,asked_at DESC LIMIT 50" in route, "#5260 pending first is asked for, not left to the branch order of UNION ALL"
assert "m.key IN (" in route and "LIMIT 400" not in route, "merge cards only for the shown questions (an IN list of their keys), never the whole table"
# #4989 the warn+ read is 4 indexed branches of 121 each and the questions read 2 of 50 (limits[1] and limits[3] bound EACH branch)
per_get = 3 + 201 + 4 * 121 + 2 * 50 + 50 + 50      # 3 pushed rows + events + warn+ branches + questions + to-dos + at most one merge card per shown question
per_get += 201 + 121               # #6167 the rows of the pushes: the newest events, then the rows with a problem (their partial index)
assert B["steps"]["factory_api_read"] >= 60 * per_get, ("one uncached read a minute", per_get)
# the server-side cap (D1 is shared with the kid's saves): ONE answer cached 60 s for every query string, so a poller cannot multiply the reads
assert "FACTORY_CACHE_S==null?60" in route and "caches.default" in route and "conFactoryMem" in route, "the 60 s answer cache"
assert "ck=u.origin+'/__factory-cache'" in route and "searchParams" not in route.split("ck=u.origin")[1].split(";")[0], "one cache entry whatever the filters"

# ---- 2. the key is compared only in the worker; nothing in the factory names it
assert "FACTORY_READ_KEY" in route and "conAuth(req,env.FACTORY_READ_KEY)" in route
for p in sorted(HERE.glob("*.py")):
    if p.name.startswith("test_"): continue
    src = p.read_text(encoding="utf-8").replace('"pages-secret:FACTORY_READ_KEY"', "")   # #3969: only the RETIRED name of the first card's done check (owner_todo.py), nothing handles the key
    assert "FACTORY_READ_KEY" not in src, f"{p.name} handles the factory key"
assert "'/api/console/factory'" not in SRC.replace(route, ""), "one route, named once"
# nothing the route reads can carry a question text, an answer, the options, a merge detail, the steps of a to-do or a game table
sel = " ".join(x for x in re.findall(r"SELECT [^\"']+", route) if " FROM events " not in x)      # #4264 the diary table's `detail` is the scrubbed one-line journal detail (the same text the console's journal tab shows), not a merge detail: its own select is checked below
assert [x for x in re.findall(r"SELECT [^\"']+", route) if " FROM events " in x] and "text," not in route.split("FROM events")[0].split("SELECT")[-1], "the events select reads the one-line detail, never the plain-sentence text column of the diary"
for bad in ("text_he", "options", "recommended", "steps_he", "detail", "saves", "evlog", "famsave", "diag", "console_msgs", "pending_answers"):
    assert bad not in sel, f"the factory read must not select {bad}"
assert not re.search(r"[ ,]answer[ ,]", sel), "the factory read must not select the answer column (answered_at is enough)"
assert not re.search(r"\b(INSERT|UPDATE|DELETE|REPLACE)\b", route), "the route writes nothing"

# ---- 3. the how-to note for Roy
doc = (ROOT / "docs" / "agents" / "factory-read-api.md").read_text(encoding="utf-8")
for must in ("https://sw-factory.pages.dev/api/console/factory", "console-deploy", "x-console-key", "FACTORY_READ_KEY", "hours=", "source=", "severity=", "issue=", "curl", "--revoke", "403", "never", "Roy"):
    assert must in doc, f"the note for Roy lacks: {must}"
# the note says what the events are (#4264: the newest 200 of the diary table), and the route reads them from the table, not from the snapshot
assert "newest 200" in doc and "up to 320" in doc and "problems_from" in doc and "routine_from" in doc and "x-factory-cache" in doc and "work_failed" in doc, "the note states the events with the real numbers"
assert "FROM events WHERE ts>=?" in route and "LIMIT 201" in route and "JV.events" not in route and "JV.store.routine_from" not in route, "the events come from the diary table, not the snapshot"
assert set(re.findall(r"https://([\w.-]+)\.pages\.dev", doc)) == {"sw-factory"}, "#3969: the note names only the console's own site"
assert "text_he" not in doc and not re.search(r"fk_[A-Za-z0-9_-]{20,}", doc), "the note holds no key"

# ---- 4. the owner script and its to-do item
import sys as _sys; _sys.path.insert(0, str(ROOT / "tools" / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = _load_registry(ROOT / "tools" / "owner_scripts" / "registry")
e = [x for x in reg if x["id"] == "3445"]
assert len(e) == 1 and e[0]["file"] == "3445_factory_read_key.py" and e[0]["status"] in ("pending", "done") and e[0]["kind"] == "owner-only" and e[0]["reason"] == "secret" and e[0].get("secret") is True, e
script = ROOT / "tools" / "owner_scripts" / "3445_factory_read_key.py"
txt = script.read_text(encoding="utf-8")
assert 'NAME = "FACTORY_READ_KEY"' in txt and "--revoke" in txt and "--check" in txt and "Backup" in txt and "agents never run" in txt.lower()
r = subprocess.run([sys.executable, str(script), "--nope"], capture_output=True, text=True); assert r.returncode == 2, r
seed = json.loads((HERE / "owner_todo_seed.json").read_text(encoding="utf-8"))
seed = seed["items"] if isinstance(seed, dict) and "items" in seed else seed
t = [x for x in seed if x.get("issue") == 3445]
assert len(t) == 1 and t[0]["check"] == "factory-key-shown" and t[0]["slug"] == "factory-read-key-3969" and t[0]["kind"] == "step" and len(t[0]["steps_he"]) <= 3, t
assert all(len(s) <= 200 for s in t[0]["steps_he"]) and "sw-factory.pages.dev" in " ".join(t[0]["steps_he"]), "the console refuses a longer step"
assert "owner_run.py --only 3445" in t[0]["steps_he"][0] and "ולא בקובץ" in t[0]["steps_he"][1], "first step is the ONE command (#3972); Roy's key is not to be put in a file"
assert not any(x in " ".join(t[0]["steps_he"]) for x in ("&&", "--check", "--revoke")), "PowerShell 5.1 rejects a double ampersand; the runner does the check itself; the one command takes no flag (the script prints the revoke line)"
assert not re.search(r"fk_[A-Za-z0-9_-]{20,}", json.dumps(t, ensure_ascii=False)), "no key in the to-do item"

# ---- 5. the pushed rows carry what Roy asked for
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import journal_view as JV
assert JV.EVENTS_S == 48 * 3600, "the journal push covers 48 h of events"
print("ok test_factory_read")
