"""#3735 the console's Projects screen reads the SAME snapshot as the PC panel (board.build): the open PRs with their why, the usage with its reset times,
the API credit pace and the owner's topic rows are a cut of that one snapshot, never a second builder. Fixture: made-up names and numbers only (no money or key
of the real accounts). Run: python3 tools/runner/test_console_projects.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, shutil, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import console_now as CN
import board as BD

NOW = 1_800_000_000
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

def runs(n_prs=9, usage=True):
    d = Path(tempfile.mkdtemp(prefix="cp-runs-"))
    lab = lambda *ls: [{"name": l} for l in ls]
    op = [{"number": k, "title": f"משימה {k}", "body": "", "labels": lab("ready-for-agent", "P2")} for k in range(1, 4)]
    kinds = [dict(isDraft=True), dict(labels=lab("blocked")), dict(mergeable="CONFLICTING"), dict(statusCheckRollup=[{"state": "FAILURE"}]), dict(labels=lab("owner-merge")),
             dict(statusCheckRollup=[{"state": "PENDING"}]), dict(autoMergeRequest={"x": 1}), {}, {}]
    prs = [{"number": 100 + i, "title": f"שינוי {i} " + "x" * 120, "state": "OPEN", "body": f"Fixes #{1 + i % 3}", "labels": kinds[i % 9].get("labels", []), **{k: v for k, v in kinds[i % 9].items() if k != "labels"}} for i in range(n_prs)]
    (d / "gh_cache.json").write_text(json.dumps({"ts": NOW, "open_complete": True, "open": op, "prs": prs, "closed": []}), encoding="utf-8")
    (d / "governor.json").write_text(json.dumps({"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes | rule: ok"}), encoding="utf-8")
    if usage:
        (d / "usage.json").write_text(json.dumps({"at": NOW, "read_at": iso(NOW - 180), "buckets": [{"kind": "five_hour", "pct": 41, "reset": iso(NOW + 3600)}, {"kind": "seven_day", "pct": 63, "reset": iso(NOW + 86400)}]}), encoding="utf-8")
    return d

def snap(**kw):
    return BD.build(runs(**kw), NOW)

PACE = {"status": "behind", "left": 123.0, "per_day": 4.5, "need_per_day": 6.25, "days": 20, "ends": "2027-01-04", "unused": None, "runs_out_days": 12.5, "console_note": None}
b = snap()
b["credit"] = {"lane": "on", "pace": PACE}      # the panel's credit block (board._pace): made-up numbers
b["topics"] = [{"id": "t1", "title": "נושא א", "status": "הכול בסדר", "tone": "plain", "url": "https://example.test/a", "stale": False, "no_data": False, "age_min": 1, "needs_owner": False},
               {"id": "t2", "title": "נושא ב", "status": "מחכה לך", "tone": "need", "url": "", "stale": False, "no_data": False, "age_min": 2, "needs_owner": True}]
s = CN.payload("o/x", b, "", False, "")["state"]

# ---- the open PRs: one row per open PR of the snapshot, in its order, with the one-word why (the panel's words), the total, the project
assert len(b["prs"]) == 9 and s["open_prs"] == b["open_prs"] == 9, (len(b["prs"]), s.get("open_prs"))
assert [x["n"] for x in s["prs"]] == [x["n"] for x in b["prs"]][:CN.MAX_PRS], s["prs"]
assert [x["w"] for x in s["prs"]] == [CN.STEP_HE[x["why"]] for x in b["prs"]][:CN.MAX_PRS], "the why of a PR = the panel's pr_why word (same builder)"
assert {x["why"] for x in b["prs"]} == {"draft", "blocked", "conflict", "ci-red", "owner", "ci", "merging", "review"}, "the fixture holds every why"
assert all(len(x["t"]) <= 60 and x["project"] == b["prs"][i]["project"] for i, x in enumerate(s["prs"])), s["prs"][0]
assert set(s["prs"][0]) == {"n", "t", "w", "project"}, "no link, no body, nothing but the row"
assert len(snap(n_prs=15)["prs"]) == 15 and len(CN.payload("o/x", snap(n_prs=15), "", False, "")["state"]["prs"]) == CN.MAX_PRS and CN.payload("o/x", snap(n_prs=15), "", False, "")["state"]["open_prs"] == 15, "cut to MAX_PRS, the total stays"
# ---- usage: the panel's numbers and reset times, and how old the reading is
u = b["usage"]
assert s["usage"] == {"five_h": 41, "week": 63, "five_h_reset": u["five_h_reset"], "week_reset": u["week_reset"], "age_min": u["read_age_min"]}, s["usage"]
assert u["five_h_reset"] and u["week_reset"] and u["read_age_min"] == 3, u
# ---- credit: the panel's pace line numbers
assert s["credit"] == {k: PACE[k] for k in ("status", "left", "per_day", "need_per_day", "days", "ends", "unused", "runs_out_days")}, s["credit"]
# ---- topics: the owner's rows as the panel has them (title, status, tone, needs him, stale)
assert [(t["title"], t["status"], t["needs_owner"]) for t in s["topics"]] == [("נושא א", "הכול בסדר", False), ("נושא ב", "מחכה לך", True)], s["topics"]
# ---- no data is None (the page says 'אין נתונים'), never zeros or an empty list that looks like 'nothing open'
e = CN.payload("o/x", {}, "", False, "")["state"]
assert e["prs"] is None and e["open_prs"] is None and e["usage"] is None and e["credit"] is None and e["topics"] is None, e
nb = snap(usage=False); nb["credit"] = None
n = CN.payload("o/x", nb, "", False, "")["state"]
assert n["usage"] is None and n["credit"] is None, (n["usage"], n["credit"])
b0 = snap(n_prs=0)
z = CN.payload("o/x", b0, "", False, "")["state"]
assert z["prs"] == [] and z["open_prs"] == 0, "a snapshot with no open PR says 0, not unknown"
# ---- size: always inside 10 KB, the new parts are cut after the task lists
big = snap(n_prs=15)
big["credit"], big["topics"] = b["credit"], b["topics"] * 4
bp = CN.payload("o/x", big, "g" * 300, True, "m" * 60)["state"]
assert len(json.dumps(bp, ensure_ascii=False).encode("utf-8")) <= CN.MAX_BYTES
assert bp["usage"] is not None and bp["credit"] is not None and bp["open_prs"] == 15, "usage, credit and the PR total are never cut away"
# ---- ONE builder for the panel and the console: the panel's own view model (board.js layout) of the SAME snapshot says the same usage and credit numbers
assert shutil.which("node"), "node is needed to compare with the panel (#3942.3: never skipped in silence)"
js = ("import {layout} from '" + (HERE.parent / "herdr" / "factory-board" / "board.js").as_uri() + "';"
      "const b=JSON.parse(require('fs').readFileSync(0,'utf8'));console.log(JSON.stringify(layout(b," + str(NOW) + ")))")
out = subprocess.run(["node", "--input-type=module", "-e", js.replace("require('fs')", "(await import('node:fs'))")], input=json.dumps(b), capture_output=True, text=True)
assert out.returncode == 0, out.stderr[-400:]
lay = json.loads(out.stdout)["panel"]; budget = next(f for f in lay["folds"] if f["id"] == "budget"); lines = " ".join(l["t"] for l in budget["lines"])      # #3954: the new panel: the budget fold
assert f"{s['usage']['week']}%" in lines, (s["usage"], lines)
days = {"Sun": "ראשון", "Mon": "שני", "Tue": "שלישי", "Wed": "רביעי", "Thu": "חמישי", "Fri": "שישי", "Sat": "שבת"}
wr = s["usage"]["week_reset"]; wd, wt = days.get(wr[:3], wr[:3]), wr[3:].strip()
assert wd and wt and ("האיפוס " + wd + " " + wt in lines or "עד האיפוס ב" + wd + " ב-" + wt in lines), (wr, lines)      # review of 3984: the panel and the console say the same week reset day and time
assert f"{round(s['credit']['left'])} דולר" in lines and f"{s['credit']['per_day']:.2f} דולר" in lines and f"{s['credit']['need_per_day']:.2f} דולר" in lines, lines      # #3954: the new panel writes the amount in words, same numbers
assert [t["name"] for t in lay["table"]["extra"]] == [t["title"] for t in s["topics"]], "the panel's topic rows = the console's"      # #3954: no area rows here, so every topic is a row of its own
# ---- no money amount or key on a public page: the page file holds none (the numbers arrive from the private API only), and neither does this fixture's source of real data
page = (HERE.parent / "console" / "console_page.html").read_text(encoding="utf-8")
import re
assert not re.search(r"\$\s?\d", page), "a money amount in the page source"
assert not re.search(r"(sk-ant|api[_-]?key\s*[:=]\s*['\"][A-Za-z0-9]{8,}|Bearer\s+[A-Za-z0-9._-]{12,})", page), "a key in the page source"
assert "api_credit.json" not in Path(__file__).read_text(encoding="utf-8").replace('"api_credit.json" not in', ""), "no real credit file is read by this test"
print("ok: console_projects")

# ---- #3842.3: the health sentences on the Hebrew page carry no commit sha and no CI run name
sha = "abc1234"
hb = snap()
hb["health"] = [{"key": k, "label": k, "state": "failing", "text": t, "since_local": "10:00"} for k, t in (
    ("main_tests", "לא בשבילך: הבדיקה tests/shard 2 נכשלה בענף הראשי מאז 10:00; אין עדיין משימת תיקון"),
    ("deploy", f"לא בשבילך: הפריסה האחרונה ב-10:00 ({sha}) נכשלה"),
    ("game_site", f"לא בשבילך: הפריסה {sha} עוד לא נבדקה באתר (הבדיקה האחרונה השוותה את def5678); השומר של המחשב הזה אחראי והמתאם בודק"),
    ("usage", f"האתר באוויר תואם לפריסה {sha}"),
    ("this_pc", f"הפריסה החדשה {sha} עוד לא נבדקה באתר; הבדיקה האחרונה (def5678) הייתה תקינה"))]
txt = [r["text"] for r in CN.payload("o/x", hb, "", False, "")["state"]["health"]]
assert not re.search(r"[0-9a-f]{7}|tests/shard", " ".join(txt)), txt
assert txt[0] == "לא בשבילך: בדיקה נכשלה בענף הראשי מאז 10:00; אין עדיין משימת תיקון" and txt[1] == "לא בשבילך: הפריסה האחרונה ב-10:00 נכשלה" and txt[3] == "האתר באוויר תואם לפריסה האחרונה", txt
# ---- #3942.1: the age of the GitHub data goes with the push, so the page can say it for the projects and PR parts
assert b["gh_at"] is not None and s["gh_at"] == b["gh_at"], (b.get("gh_at"), s.get("gh_at"))
assert CN.stable(CN.payload("o/x", b, "", False, "")) == CN.stable(CN.payload("o/x", {**b, "gh_at": b["gh_at"] + 60}, "", False, "")), "only the read time moved: no push"
print("ok: console_projects health and GitHub age")
