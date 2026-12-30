"""#6733 the 'needs you' number counts only what the owner can and must do now. The six cards of 30 Dec are the cases (one waits for a purchase, one for 1 January,
two optional, two already run by him), plus: the same number on the tile, the console and the phone ring; the factory-held owner task; the red health check.
Run: python3 tools/runner/test_needs_you_6733.py"""
import os, re, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, shutil, subprocess, time
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools/herdr/factory-board"))
import runner as R, console_mirror as CM, owner_todo as T, owner_action as OA, owner_wait as W, owner_run as OR, board as B, modcache
RUNS = Path(CM.R.RUNS)
NOW = time.time()
REPO = CM.R.REPO

class Fake:      # the console behind the API
    def __init__(s): s.rows, s.waits, s.n = {}, [], 0
    def http(s, method, url, key, body=None):
        p = url.split("/api/console")[1].split("?")[0]
        if p == "/todo":
            r = s.rows.get(body["key"])
            if r:
                if r["status"] == "open": r.update({k: body[k] for k in ("title_he", "steps_he", "check", "missing", "why") if k in body})
                return 200, {"ok": True}
            s.n += 1; s.rows[body["key"]] = dict(body, status=body.get("status", "open"), created_at=int(NOW * 1000) - 1000 + s.n); return 200, {"ok": True}
        if p == "/todo-done": s.rows[body["key"]].update(status=body["status"], done_by=body["done_by"]); return 200, {"ok": True}
        if p == "/todos": return 200, {"todos": [r for r in s.rows.values() if "full" in url or r["status"] == "open"]}
        if p == "/waits": s.waits = body["waits"]; return 200, {"ok": True}
        if p == "/notices": return 200, {"notices": []}
        return 404, {}
fk = Fake(); CM.http = fk.http
C = {"url": "https://x.test", "push_key": "p", "read_key": "r"}
CARDS = [{"key": "a" * 12, "repo": CM.R.REPO, "text": "a question", "at": None}]
CM.listed_snapshot = lambda now, st=None: CARDS
T.SEED = RUNS / "seed.json"; T.SEED.write_text("[]", encoding="utf-8")
(RUNS / "gh_cache.json").write_text(json.dumps({"ts": NOW, "open": [{"number": 7, "title": "a task", "body": "Blocked by: #20"}, {"number": 20, "title": "the step's task", "body": ""}], "open_complete": True, "closed": [], "prs": []}), encoding="utf-8")
MERGED = {}      # the checks that pass
def gh(path): return (0, {"content": __import__("base64").b64encode(b"PLAN-BOUGHT: yes").decode()}) if "contents/plan.md" in path and MERGED.get("plan") else (1, None)
def ctx(t): return T.Ctx(gh=gh, cf=lambda p: (1, None), now=t, cfg={})
def card(title, waits="a task waits for this", **k): return T.build("infra", REPO, k.pop("issue", 9), title, k.pop("steps", ["do it"]), k.pop("check", "secret:" + k["slug"].upper().replace("-", "_")), slug=k.pop("slug"), keep="account-click", waits_for=waits, **k)
sent = []
def tick(t): T.tick(now=t, send=sent.append, ctx=ctx(t), c=C)
def counted(): return sorted(i["key"].rsplit(":", 1)[-1] for i in T.open_snapshot(T._st()["open_at"]))

# ---- 1. something waits for it: the card says what, or an open task is 'Blocked by:' its issue; otherwise it goes to the waiting list ----
T.add(C, card("a real step", slug="real"), ctx(NOW))
T.add(C, card("no one waits", waits="", slug="nobody"), ctx(NOW))
T.add(C, card("a task is blocked by its issue", waits="", slug="blocked-by", issue=20), ctx(NOW))
tick(NOW)
assert counted() == ["blocked-by", "real"], counted()
assert [w["key"].rsplit(":", 1)[-1] for w in fk.waits] == ["nobody"] and "מחכה" in fk.waits[0]["on"], fk.waits
assert fk.rows[T.make_key("infra", REPO, "real")]["why"]["blocks"] == {"n": 1, "titles": ["a task waits for this"]}

# ---- 2. a later moment: named when the card is made, and it enters the count by itself ----
PURCHASE = "להתקין את Antigravity בשרת ולהתחבר (כשיש לך מנוי)"
JAN = "להפעיל את המסלול ב-1 בינואר"
for t in (PURCHASE, JAN):
    try: card(t, slug="x"); raise AssertionError(f"a later card with no named moment was accepted: {t}")
    except T.NoMoment: pass
for bad in ({"on": "x"}, {"until": "2030-01-01"}, {"on": "x", "until": "2030-01-01", "issue": 3}):
    try: card("t", slug="x", later=bad); raise AssertionError(f"accepted later={bad}")
    except ValueError: pass
day = W.IL.day(NOW + 3 * 86400)
fk.rows.clear(); T._save({})
T.add(C, card(PURCHASE, slug="purchase", check="agy-set-up", later={"on": "רכישת המנוי", "check": "main-has:plan.md=PLAN-BOUGHT: yes"}), ctx(NOW))
T.add(C, card(JAN, slug="january", later={"on": "1 בינואר", "until": day}), ctx(NOW))
T.add(C, card("after the merge", slug="merge", later={"on": "המיזוג", "issue": 7}), ctx(NOW))
sent.clear(); tick(NOW + 100)
assert counted() == [] and len(fk.waits) == 3, (counted(), fk.waits)
MERGED["plan"] = True
(RUNS / "gh_cache.json").write_text(json.dumps({"ts": NOW, "open": [], "open_complete": True, "closed": [{"number": 7}], "prs": []}), encoding="utf-8")
tick(NOW + 200)
assert counted() == ["merge", "purchase"], counted()
tick(NOW + 5 * 86400)
assert counted() == ["january", "merge", "purchase"], counted()

# ---- optional (two of the six): 'only if you want' is not his; an open card that says so is retired ----
for steps in (["להריץ רק אם אתה רוצה"], ["להדביק את הפקודה (אם תרצה)"], ["run it only if you want"]):
    try: card("a step", slug="opt", steps=steps); raise AssertionError(f"accepted {steps}")
    except T.NotOwners: pass
    assert T.not_his({"title_he": "a step", "steps_he": steps, "why": {"keep": "settings"}}).startswith("optional"), steps

# ---- 3. a script or command card closes when the run is recorded; no card when the run is newer than the merge ----
CLOCK = "להריץ את שעון הענן: python tools/owner_run.py --only 5520"
oa = OA.card("infra", REPO, 5520, CLOCK)
assert oa["check"] == "script-done:5520_cloud_clock.py" and oa["why"]["blocks"]["n"] == 1, oa
assert OA.card("infra", REPO, 5520, CLOCK, waits="the alarm")["why"]["blocks"]["titles"] == ["the alarm"]
assert T.run_item(oa, ctx(NOW)) is False, "not run yet"
OR.mark_done(OR.home_dir(), "5520")
assert T.run_item(oa, ctx(NOW)) is True, "the recorded run closes it"
fk.rows.clear(); T.push(C, dict(oa, check="none", key="infra:o.r:oa-5980")); T.push(C, dict(oa, check="script-done:5520_cloud_clock.py", key="infra:o.r:other"))
import owner_run
assert sorted(owner_run.close_todos(["5520"], [{"id": "5520", "file": "5520_cloud_clock.py"}], conf=C, owner_todo=T)) == ["infra:o.r:oa-5980", "infra:o.r:other"], "both cards close at once"

def scan(merged_at):
    pr = {"number": 1, "body": "OWNER-ACTION: " + CLOCK + "\nOWNER-KEEP: secret", "author_association": "OWNER", "user": {"login": "o"}, "pull_request": {"merged_at": merged_at}, "labels": [], "title": "t"}
    return OA.scan(C, REPO, "infra", lambda p: (0, {"items": [pr]}) if p.startswith("search/") else (1, None), now=NOW)
OA.trust.ok = lambda x: True
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
fk.rows.clear()
n = scan(iso(NOW - 3600)); assert not fk.rows and n.get("done") == 1, (n, fk.rows)
e = OA.script_in(CLOCK); assert OA.ran_after(e, iso(NOW - 3600)) and not OA.ran_after(e, iso(NOW + 3600)), "a run older than the merge does not count"

# ---- 4. one number: the tile, the console and the phone ring ----
fk.rows.clear(); T._save({}); (RUNS / "owner_waits.json").unlink(missing_ok=True)
T.add(C, card("one", slug="one"), ctx(NOW)); tick(NOW + 10 * 86400)
T.add(C, card("two", slug="two", check="secret:Y"), ctx(NOW)); T.add(C, card("waiting", waits="", slug="w"), ctx(NOW))
sent.clear(); at = NOW + 10 * 86400 + 100; tick(at)
ring = [int(m[1]) for s in sent for m in [re.search(r"מחכה לך \((\d+)\)", s)] if m]
modcache.write(RUNS / "inspector_mod.json", at, 1, [], todos=modcache.todos_of(T.open_snapshot(at)), console_qs=CARDS)
tile = next(t for t in B.build(RUNS, at)["tiles"] if t["key"] == "needs_you")["value"]
src = (ROOT / "tools/console/console_part.js").read_text(encoding="utf-8")
waiting = {(w["repo"], w["key"]) for w in fk.waits}
qs = [{"repo": r["repo"], "key": r["key"], "project": "infra", "asked_at": 1, "answered_at": None, "text_he": "t", "gates": [], **({"later": 9e15} if (r["repo"], r["key"]) in waiting else {})}
      for r in [*[x for x in fk.rows.values() if x["status"] == "open"], *CARDS]]
assert shutil.which("node"), "node is needed to read the console's count"
start = src.index("function conSortCollapse("); end = src.index("\n", src.index("return {count:open.length", start))      # the console's own counting function, run as it is
js = src[start:end] +f"\nconsole.log(conSortCollapse({json.dumps(qs)},{int(at*1000)},0).count)"
out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
assert out.returncode == 0, out.stderr[-600:]
console = int(out.stdout.strip())
assert ring and tile == console == ring[-1] == 3, (tile, console, ring)

# ---- 5. an owner task that waits for the factory says so; never his colour or words ----
js = f"""import {{layout}} from '{(ROOT / "tools/herdr/factory-board/board.js").as_uri()}';
const l=layout({{at:{int(NOW)},owner_workers:{{rows:[{{issue:5,state:'parked',blocked:true,title:'t'}}]}}}},{int(NOW)});console.log(JSON.stringify(l.panel.workers.rows[0].pill))"""
out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, encoding="utf-8")
assert out.returncode == 0, out.stderr[-600:]
pill = json.loads(out.stdout)
assert pill["text"] == "תקועה אצל המפעל" and pill["tone"] != "need" and "שלך" not in pill["text"], pill

# ---- 6. the health tile never says all is well while a health check is red ----
def health(): b = B.build(RUNS, at); return next(t for t in b["tiles"] if t["key"] == "health"), b
(RUNS / "health").mkdir(exist_ok=True)
(RUNS / "health" / "state.json").write_text(json.dumps({"metrics": {f"F{i}": {"c": "r"} for i in range(5)} | {"G1": {"c": "g"}}}), encoding="utf-8")
t, b = health()
assert t["value"] == 5 and "5" in t["why"], t
js = f"""import {{layout}} from '{(ROOT / "tools/herdr/factory-board/board.js").as_uri()}';
const l=layout({json.dumps(b)},{int(at)});console.log(JSON.stringify([l.panel.tiles.find(x=>x.key==='health'),l.panel.folds[0].summary]))"""
out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, encoding="utf-8")
assert out.returncode == 0, out.stderr[-600:]
assert "הכול תקין" not in out.stdout and '"value":"5"' in out.stdout, out.stdout

# every seed card says what waits for it
for s in json.loads((HERE / "owner_todo_seed.json").read_text(encoding="utf-8")):
    assert T.seed_item(s, REPO)["why"].get("blocks"), f"seed {s['slug']}: no 'what waits for it' (owner_todo_waits.json)"

# every code path that makes a card names what waits for it
ROOT_ = HERE.parent.parent
for rel in ("tools/runner/login_watch.py", "tools/runner/credit_review.py", "tools/backup/drive.py", "tools/split/deploy_flip.py"):
    text = (ROOT_ / rel).read_text(encoding="utf-8")
    assert len(re.findall(r"\b(?:OT|T)\.build\(", text)) <= text.count("waits_for="), f"{rel}: a card without what waits for it"
for rel in ("tools/runner/owner_apply.py", "tools/runner/script_gate.py", "tools/runner/dot_ops.py"):
    assert '"--waits"' in (ROOT_ / rel).read_text(encoding="utf-8"), rel
import dot_exec
assert dot_exec._todo("infra settings | t | s | w | y | task #5")["waits"] == "task #5"
assert "waits" not in dot_exec._todo("infra settings | t | s")
print("test_needs_you_6733: ok")
