"""#4315 / #4343 part 1A: creator tag on every issue + daily creator score + the one alarm. Run: python3 tools/runner/test_creators.py"""
import os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent; TOOLS = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(TOOLS))
import creator as C

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))

# ---- 1. every filer carries a creator tag (the list of filers that do not) ----
CALL = re.compile(r'"issue",\s*"create"|\["issue", "create"|repos/[^"]*/issues"')
def filers_without_tag():
    bad = []
    for p in sorted(TOOLS.rglob("*.py")):
        if p.name.startswith("test_") or p.name in ("creator.py", "mission.py") or p == TOOLS / "file.py": continue
        lines = p.read_text(encoding="utf-8").splitlines()
        for n, l in enumerate(lines):
            if not CALL.search(l) or l.lstrip().startswith(("#", '"""')): continue
            if "repos/" in l and "POST" not in " ".join(lines[max(0, n - 2):n + 2]): continue   # a read, not a filing
            if '"pulls"' in l or "/pulls" in l: continue
            if not re.search(r"creator\.label\(|creator:|--creator", " ".join(lines[max(0, n - 3):n + 6])): bad.append(f"{p.relative_to(TOOLS)}:{n + 1}")
    return bad
check("filers without creator tag", not filers_without_tag(), filers_without_tag())

# ---- the alarm goes to the inspector only (Acceptance 3) ----
import alerts, tempfile as _tf
told, pushed, insp = [], [], []
out = alerts.raise_alarm("CREATOR-SCORE", "daily", "x", path=Path(_tf.mkdtemp()) / "a.json", journal_runs=Path(_tf.mkdtemp()),
                         tell=lambda t: told.append(t) or 0, inspector=lambda t: insp.append(t) or 0, push=lambda *a, **k: pushed.append(a) or 0)
check("creator alarm routes to the inspector", out == "inspector" and insp and not told and not pushed, (out, told, pushed, insp))

# the one filing path: file.py plan() tags issues and questions, never PRs, exactly one tag
import file as F
labels = lambda **kw: F.plan("issue", "infra", "t", "b", **kw)["labels"]
check("default creator agent", "creator:agent" in labels(), labels())
check("named creator", "creator:groom" in labels(creator_name="groom") and "creator:agent" not in labels(creator_name="groom"))
check("one creator tag only", sum(l.startswith("creator:") for l in labels(labels=("creator:retro",), creator_name="health")) == 1)
check("question tagged", "creator:agent" in F.plan("question", "infra", "t", "b")["labels"])
check("pr not tagged", not any(l.startswith("creator:") for l in F.plan("pr", "infra", "t", "b", head="x")["labels"]))
try: F.plan("issue", "infra", "t", "b", creator_name="nobody"); check("unknown creator refused", False)
except ValueError: pass
for who, path in (("main-red", HERE / "main_red.py"), ("health", TOOLS / "game_health_file.py")):
    check(f"{who} filer names its creator", f'"--creator", "{who}"' in path.read_text(encoding="utf-8"))

# ---- 2. the score ----
NOW = 1_800_000_000
def iss(n, labels, age_d, state="closed", np=False): return {"number": n, "state": state, "created": NOW - age_d * 86400, "labels": labels, "not_planned": np}
issues = [iss(1, ["creator:diagnosis"], 3), iss(2, ["creator:diagnosis"], 3, np=True), iss(3, ["creator:diagnosis"], 3, "open"),
          iss(4, ["creator:diagnosis"], 0.5, "open"),                                  # young and open: not counted against it
          iss(5, ["creator:deploy"], 2, np=False), iss(6, ["creator:groom", "ready-for-agent"], 1, "open"),
          iss(7, ["creator:retro"], 20)]                                               # outside the 7 days
sc = C.score(issues, merged={1}, starts={1: 2}, now=NOW)
d = sc["diagnosis"]
check("filed counts the window", d["filed"] == 4 and "retro" not in sc, sc.keys())
check("score = merged / (filed - young open)", d["score"] == 33, d["score"])           # 1 / (4 - 1)
check("no-change share", d["no_change_share"] == 25, d["no_change_share"])
check("starts per merged", d["starts_per_merged"] == 2.0, d["starts_per_merged"])
check("deploy scored apart", sc["deploy"]["kind"] == "deploy" and sc["deploy"]["alarm_closed_share"] == 100, sc["deploy"])
check("groom scored apart", sc["groom"]["kind"] == "groom" and sc["groom"]["ready"] == 1)

# ---- 3. the alarm ----
many = [iss(100 + k, ["creator:followup"], 3) for k in range(9)] + [iss(200, ["creator:agent"], 3)]
sc2 = C.score(many, merged={200}, starts={}, now=NOW)
m = C.alarms(sc2, many, {200}, NOW)
check("low share alarm names the creator", any("followup" in x and "Next step" in x for x in m), m)
check("quiet when productive", C.alarms(sc, issues, {1, 2, 3}, NOW) == [], C.alarms(sc, issues, {1, 2, 3}, NOW))
few = [iss(300 + k, ["creator:followup"], 3) for k in range(7)]
check("low share needs 8 filed", not [x for x in C.alarms(C.score(few, set(), {}, NOW), few, set(), NOW) if "Only" in x])
burst = [iss(400 + k, ["creator:trendx"], 0.2, "open") for k in range(5)]
mb = C.alarms(C.score(burst, set(), {}, NOW), burst, set(), NOW)
check("burst alarm: 5 in 24 h, none merged", len(mb) == 1 and "trendx" in mb[0], mb)
check("burst quiet when one merged", C.alarms(C.score(burst, {400}, {}, NOW), burst, {400}, NOW) == [])
sent = []
txt, msgs = C.run_daily(now=NOW, issues=many, events=[{"event": "merged", "issue": 200, "ts": NOW - 100}], send=sent.append)
check("daily run sends ONE alarm message to the sender", len(sent) == 1 and msgs, sent)
sent.clear(); C.run_daily(now=NOW, dry=True, issues=many, events=[], send=sent.append)
check("dry run sends nothing", not sent)

# ---- the daily tick: once per day ----
sent2 = []; rd = Path(tempfile.mkdtemp())
t1 = C.tick(NOW, rd, issues=many, events=[], send=sent2.append)
t2 = C.tick(NOW + 3600, rd, issues=many, events=[], send=sent2.append)
check("tick runs once a day", t1 and t2 is None and len(sent2) == 1, (t1, t2, sent2))
check("tick is silent under tests without issues", C.tick(NOW + 5 * 86400, rd) is None)

# ---- #4343 1A: alarm and report creators are scored by their own measure, not by merges ----
rep = [iss(500 + k, ["creator:retro"], 3, np=(k < 2)) for k in range(9)] + [iss(600 + k, ["creator:main-red"], 3) for k in range(9)]
scr = C.score(rep, merged=set(), starts={}, now=NOW)
check("retro/main-red/canary are alarm-report kinds", all(scr[c]["kind"] == c for c in ("retro", "main-red")) and {"retro", "canary", "main-red"} <= set(C.SEPARATE), scr)
check("no merges does not trip the low-share alarm for them", not [x for x in C.alarms(scr, rep, set(), NOW) if "Only" in x], C.alarms(scr, rep, set(), NOW))
check("their own measure is the no-change share", scr["retro"]["no_change_share"] == 22 and scr["retro"]["own_measure"], scr["retro"])
# every name a filer can use has a filer that sets it (the list the test prints on failure)
used = {m for p in TOOLS.rglob("*.py") if not p.name.startswith("test_") for m in re.findall(r'"--creator",\s*"([a-z-]+)"|creator\.label\("([a-z-]+)"\)', p.read_text(encoding="utf-8")) for m in m if m}
check("every filer names a known creator", used <= set(C.NAMES), used - set(C.NAMES))

# ---- 4. the one-off backfill: exact titles, last 15 days, dry run first ----
bf = [{"number": 1, "title": "Daily retro", "created": NOW - 3 * 86400, "labels": []},
      {"number": 2, "title": "Daily retro 2026-12-01", "created": NOW - 3 * 86400, "labels": []},       # not an exact script title
      {"number": 3, "title": "Deploy failed", "created": NOW - 20 * 86400, "labels": []},              # too old
      {"number": 4, "title": "Deploy failed", "created": NOW - 1 * 86400, "labels": ["creator:deploy"]}, # already tagged
      {"number": 5, "title": "Deploy failed", "created": NOW - 1 * 86400, "labels": []}]
calls = []
check("backfill dry run picks exact titles", C.backfill(bf, now=NOW) == [(1, "retro"), (5, "deploy")], C.backfill(bf, now=NOW))
check("dry run changes nothing", not calls)
C.backfill(bf, apply=True, run=lambda a: calls.append(a), now=NOW)
check("apply tags", ["gh", "issue", "edit", "1", "--add-label", "creator:retro"] in calls)

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")
