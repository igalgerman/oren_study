"""#4313 the daily retro is ONE standing issue 'Daily retro'; each day's report is a comment on it. One shared test walks every script that finds the
retro issue and fails with the NAMES of the scripts that break. Also: the adoption check before a post, and the 3-day drop. Run: python3 tools/runner/test_retro_standing.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys, time, calendar
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R
import nightly as N, retro_answers as RA, starts_per_pr as SP, ticket_groom as GROOM, parked as P, backlog_upkeep as BU, report_registry as RR

tmp = Path(tempfile.mkdtemp()); N.STATE = tmp / "nightly.state.json"
R.CFG["inspector_handoff"] = str(tmp / "INSPECTOR_HANDOFF.md"); Path(R.CFG["inspector_handoff"]).write_text("# I\n\n## UPDATE\nold\n", encoding="utf-8")
N.LAUNCH = lambda *a, **k: {"ok": True}
DATE = "2026-12-14"
now = time.mktime(time.strptime(DATE + " 23:05", "%Y-%m-%d %H:%M"))
REPORT = (f"<!-- retro-day {DATE} -->\nDaily retro {DATE}\nRETRO: cap the core lane at two | EVIDENCE: #166\nRETRO: rerun flaky reading suite alone | EVIDENCE: #210\n"
          "HANDOFF-INSPECTOR:\nWatch #210.\nHANDOFF-ORCHESTRATOR:\nStart with #166.\n")
STAND = {"number": 900, "title": "Daily retro", "state": "OPEN", "body": "Standing", "url": "https://github.com/x/y/issues/900"}
OLD = {"number": 800, "title": "Daily retro 2026-12-01", "state": "OPEN", "body": "old", "url": "u800"}

class GH:
    """gh fake with one standing issue (+ an old dated one), its day comments, the issue list for adoption, and the writes."""
    def __init__(self, comments, items=(STAND, OLD), others=()): self.comments, self.items, self.others, self.calls = comments, list(items), list(others), []
    def __call__(self, argv, **kw):
        a = argv[1:]; self.calls.append(a)
        if a[:2] == ["issue", "list"]:
            if "number,title,state" in a: return 0, json.dumps(self.others)          # adoption: all issues
            return 0, json.dumps(self.items)
        if a[0] == "api" and "POST" in a and any(x.endswith("/comments") for x in a): return 0, json.dumps({"html_url": "https://github.com/x/y/issues/900#issuecomment-1"})
        if a[0] == "api" and "POST" in a: return 0, json.dumps({"number": 900, "html_url": "https://github.com/x/y/issues/900"})
        if a[0] == "api" and "/comments" in a[1]: return 0, json.dumps(self.comments)
        if a[0] == "api" and "contents/ORCHESTRATOR.md?ref=main" in a[-1]: return 0, json.dumps({"sha": "f1", "content": __import__("base64").b64encode(b"# Orch\n\n## Rules\nx\n").decode()})
        if a[0] == "api" and a[-1].endswith("git/ref/heads/main"): return 0, json.dumps({"object": {"sha": "abc"}})
        if a[0] == "api" and "pulls" in " ".join(a): return 0, json.dumps({"html_url": "https://github.com/x/y/pull/1"})
        return 0, "{}"
    def posted(self): return [x for c in self.calls if c[0] == "api" and "POST" in c for x in c if x.startswith("body=")]

def comments(body=REPORT): return [{"body": "intro"}, {"body": body, "html_url": "https://github.com/x/y/issues/900#issuecomment-5", "created_at": "2026-12-14T21:05:00Z"}]

# one check per script: name -> function that asserts (raises on a break)
def c_nightly_day_report():
    N.GH = GH(comments()); r = N.day_report(DATE)
    assert r and r["number"] == 900 and "RETRO: cap the core lane" in r["body"] and "issuecomment-5" in r["url"], r
    assert N.day_report("2026-12-13") is None
def c_nightly_cloud_retro_relay():      # the watchdog handoff relay
    N.GH = g = GH(comments()); told, logs = [], []
    assert N.cloud_retro(told.append, logs.append, 23, now + 600) is True, logs
    assert "Watch #210." in Path(R.CFG["inspector_handoff"]).read_text(encoding="utf-8") and told and "NIGHTLY RETRO" in told[0]
    assert [c for c in g.calls if c[:3] == ["api", "-X", "PUT"]], "orchestrator handoff PR"
def c_nightly_close_old_retros():
    N.GH = g = GH([], items=(STAND, OLD)); logs = []
    g.items = [STAND, OLD]; N.close_old_retros(N.RETRO_TITLE, logs.append)
    closed = [c[2] for c in g.calls if c[:2] == ["issue", "close"]]
    assert closed == ["800"], closed       # the dated one is closed, the standing one never
def c_retro_answers():
    ok = RA.standing_status([REPORT, "ANSWER 1: #501"], DATE)
    assert [r["n"] for _, r in ok[0]] == [2] and ok[1] == [], ok
    assert RA.standing_text([REPORT, "ANSWER 1: #501", "ANSWER 2: declined: no"], DATE)[0] == 0
def c_starts_per_pr():
    posts = []
    def gh(*a):
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": 900, "title": "Daily retro"}, {"number": 800, "title": "Daily retro 2026-12-01"}])
        if a[0] == "api" and "-X" not in a: return 0, json.dumps([{"body": REPORT}])
        posts.append(a); return 0, "ok"
    f = SP.RUNS / "starts_per_pr.json"
    if f.exists(): f.unlink()
    assert SP.comment_once(DATE, gh, [], now) and len(posts) == 1 and "issues/900/comments" in posts[0][3], posts
    f.unlink(); posts.clear()
    def gh2(*a): return (0, "[]") if a[0] == "api" and "-X" not in a else gh(*a)    # the day has no report yet: no comment (it would hide a missing retro)
    assert SP.comment_once(DATE, gh2, [], now) is None and not posts
def c_ticket_groom_exempt():
    i = {"number": 900, "title": "Daily retro", "state": "OPEN", "labels": ["retro", "P2"], "body": "Standing", "createdAt": "2026-11-01T00:00:00Z", "updatedAt": "2026-12-14T00:00:00Z"}
    res = GROOM.analyze([i], [], now + 5 * 86400)
    assert res["fixes"] == [] and res["file"] == [] and not [n for n, _ in res["left"] if n == 900], res
def c_parked_reason():
    i = {"number": 900, "title": "Daily retro", "state": "OPEN", "labels": ["retro", "P2"], "body": "Standing", "updatedAt": "2026-12-14T00:00:00Z", "createdAt": "2026-11-01T00:00:00Z"}
    assert P.reason(i, [i], [], set(), P.batch_map([i]), calendar.timegm((2026, 12, 15, 0, 0, 0))) == "retro proposals (orchestrator)"
def c_backlog_upkeep():
    iso = lambda h: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - h * 3600))
    i = {"number": 900, "title": "Daily retro", "labels": ["retro", "P2"], "createdAt": iso(900), "body": "Standing"}
    j = {**i, "number": 901, "createdAt": iso(5)}
    assert BU.duplicates([i, j]) == []
    pr = {"number": 5, "mergedAt": iso(80), "body": "Fixes #900"}
    assert BU.merged_fixes([i], [pr], now) == [], "a PR line naming the standing issue never closes it"
def c_report_registry():
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    reg = RR.load()["nightly_retro"]
    gh = lambda p: {"items": [{"number": 900, "title": "Daily retro", "created_at": iso(now - 900 * 3600), "updated_at": iso(now - 3600), "state": "open", "body": ""}]}
    assert RR.check("nightly_retro", reg, now, gh, "o/r", RR.ROOT, tmp) == [], "a comment an hour ago = produced"
    gh_old = lambda p: {"items": [{"number": 900, "title": "Daily retro", "created_at": iso(now - 900 * 3600), "updated_at": iso(now - 40 * 3600), "state": "open", "body": ""}]}
    assert any("REPORT MISSING" in t for _, t in RR.check("nightly_retro", reg, now, gh_old, "o/r", RR.ROOT, tmp))
def c_post_keeps_first_three():
    """#3761: a synthetic report with 5 RETRO lines: only the first 3 are posted."""
    N.GH = g = GH([], items=(STAND,))
    txt = "".join(f"RETRO: unique idea number {w} | EVIDENCE: #{i}\n" for i, w in enumerate(["alpha", "bravo", "charlie", "delta", "echo"])) + "HANDOFF-INSPECTOR:\nx\n"
    N.post_day_comment(txt, DATE, [].append)
    body = g.posted()[0]
    assert body.count("RETRO:") == 3 and "alpha" in body and "charlie" in body and "delta" not in body and "echo" not in body and "HANDOFF-INSPECTOR" in body, body
def c_adoption_before_post():
    covered = [{"number": 20, "title": "Cap the core lane at two", "state": "OPEN"}]
    N.GH = g = GH([], items=(STAND,), others=covered)     # no report for the day yet
    logs = []; url = N.post_day_comment(REPORT.split("HANDOFF")[0].replace(f"<!-- retro-day {DATE} -->\nDaily retro {DATE}\n", ""), DATE, logs.append)
    body = g.posted()[0]
    assert url and "RETRO: rerun flaky reading suite alone" in body and "cap the core lane" not in body and "RETRO-DEDUP: 1" in body and "#20" in body, body
    assert body.startswith(f"body=<!-- retro-day {DATE} -->")
    N.GH = g2 = GH(comments(), items=(STAND,)); assert N.post_day_comment("RETRO: x | EVIDENCE: #1", DATE, logs.append) is None and not g2.posted(), "never two reports a day"
    N.GH = g3 = GH([], items=()); N.post_day_comment("RETRO: brand new idea about voices | EVIDENCE: #1", DATE, logs.append)
    assert any(x.startswith("title=Daily retro") for c in g3.calls for x in c) and any("labels[]=retro" in c for c in g3.calls), "the standing issue is made when missing"
def c_three_day_drop():
    old = "<!-- retro-day 2026-12-09 -->\nRETRO: stale idea | EVIDENCE: #1"
    op, dr = RA.standing_status([old, REPORT], DATE)
    assert [r["text"] for _, r in dr] == ["stale idea"] and len(op) == 2, (op, dr)
    code, text = RA.standing_text([old], DATE)
    assert code == 0 and "dropped" in text and "stale idea" in text, text
    assert RA.standing_status([old, "ANSWER 1: #7"], DATE) == ([], []), "an answered one is neither open nor dropped"

CHECKS = {"nightly.day_report": c_nightly_day_report, "nightly.cloud_retro (watchdog handoff relay)": c_nightly_cloud_retro_relay, "nightly.close_old_retros": c_nightly_close_old_retros,
          "retro_answers.py": c_retro_answers, "starts_per_pr.py": c_starts_per_pr, "ticket_groom.py exempt list": c_ticket_groom_exempt, "parked.py": c_parked_reason,
          "backlog_upkeep.py": c_backlog_upkeep, "report_registry.py (nightly_retro)": c_report_registry, "adoption check before a post": c_adoption_before_post, "post keeps first 3 (#3761)": c_post_keeps_first_three, "3-day drop": c_three_day_drop}
broken = []
for name, fn in CHECKS.items():
    try: fn()
    except Exception as e: broken.append(f"{name}: {type(e).__name__}: {str(e)[:200]}")
assert not broken, "scripts that break against the standing 'Daily retro' issue:\n  " + "\n  ".join(broken)
print("OK #4313 standing retro issue:", ", ".join(CHECKS))
