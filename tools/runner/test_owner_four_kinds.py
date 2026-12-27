"""#3295 the owner's merge OK stays only for: money / paid limits, secrets / keys / logins, irreversible deletes and the merge system itself (approval rules, gate,
approver, their workflows). Every other owner reason goes to the Opus approver with a notice he can override; open cards of removed kinds are re-routed.
Run: python3 tools/runner/test_owner_four_kinds.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import approver as A, merge_rules as M, merge_ok as MO, owner_cards as OC

def patch(*lines): return "@@ -1,3 +1,3 @@\n" + "\n".join(lines) + "\n"
code = patch("-x = 1", "+x = 2")
def F(p, st="modified"): return [{"path": p, "status": st}]
def route(p, st="modified", pt=code, labels=()):
    """-> 'owner' | 'approver:<kind>' | 'none' for one changed file."""
    fl, pts = F(p, st), {p: pt}
    if M.owner_reason(fl, labels, pts): return "owner"
    k = A.approver_first(fl, labels, pts)
    return "approver:" + k if k else "none"

# ---- KEPT: the four kinds go to the owner, one test each ----
assert route("tools/runner/api_credit.py") == "owner"                       # money / paid limits
assert route("tools/runner/paid_limits.py") == "owner" and route("tools/runner/billing.py") == "owner"
assert route("tools/vapid_secrets.py") == "owner" and route("tools/runner/login_helper.py") == "owner"      # secrets / keys / logins
assert route("tools/runner/some_token.py") == "owner"
assert route("tools/x.py", "removed", None) == "owner"                      # an irreversible delete
assert route("tools/runner/trust.py") == "owner" and route("tools/runner/ghauth.py") == "owner"      # who counts as the owner, the GitHub sign-in (logins)
# #4806 (owner, 19 Dec 2026): the rest of the merge system goes to the Opus approver (kind merge-system), also a change that loosens a gate
loosen = patch("-    if not green: return 'red checks'", "+    pass")
assert all(route(f"tools/runner/{n}.py", pt=loosen) == "approver:merge-system" for n in ("merge", "approver", "merge_ok", "owner_q", "qwin", "console_mirror"))
assert route("tools/runner/runner.py", pt=loosen) == "none"      # #5713: off the list (the merge gate is in merge.py); config.toml: only its approval, cap and money settings (test_approver.py)
assert route("tools/runner/config.toml", pt=patch("-owner_login = 1", "+owner_login = 2")) == "approver:merge-system" and route("tools/split/guards.py") == "approver:merge-system" and route("tools/console/console_part.js", pt=patch("+  answerQuestion(1)")) == "approver:merge-system"
added = patch("+    _alarm('merge card is older than 2 h')")
assert route("tools/runner/merge.py", pt=added) == "approver:approval-tightening" and route("tools/runner/approver.py", pt=added) == "approver:approval-tightening"
assert route("tools/runner/merge.py") == "approver:merge-system", "#4806: a modified line of the merge system: the approver judges it"
assert route("CLAUDE.md") == "owner" and route(".claude/hooks/x.py") == "owner"
assert route(".github/workflows/merge.yml", pt=patch("+      KEY: ${{ secrets.NEW }}")) == "owner"           # their workflows
assert route(".github/workflows/merge.yml", pt=patch("+      run: gh pr merge 5")) == "owner"
assert route("tools/runner/merge_rules.py") == "owner" and route("tools/runner/tester.py") == "owner"   # the no-card gate itself
assert route(".claude/settings.json") == "owner"                           # agents cannot loosen their own permissions
assert route("tools/x.py", labels=[{"name": "keep-owner"}]) == "owner"      # the owner's own mark
# a moved kind next to a kept kind: the owner keeps the whole PR
fl = [{"path": "tools/runner/three_repos.py", "status": "modified"}, {"path": "tools/runner/trust.py", "status": "modified"}]
assert M.owner_reason(fl, (), {}) and A.approver_first(fl, (), {}) == ""

# ---- REMOVED: these go to the Opus approver, not the owner, one test each ----
for p, kind in (("tools/playlog.py", "privacy"), ("tools/runner/scrub.py", "privacy"), ("tools/release_stable.py", "stable-release"), ("tools/hardware/led.py", "hardware"),
                ("tools/runner/three_repos.py", "cutover"), ("tools/runner/cutover_watch.py", "cutover"), ("FLOW.md", "working-rules")):
    assert route(p) == "approver:" + kind, (p, route(p))
    assert A.KIND_RULES[kind] and A.KIND_HE[kind]                          # the approver has its rule, the notice has a name
assert route("tools/runner/slack_io.py", pt=patch("+    requests.post(u)")) == "approver:outward-sends"      # a new send: the approver, no card
assert route("tools/runner/dot_delivery.py", "added", patch("+x = 1")) == "approver:outward-sends"
assert route("tools/owner_scripts/3000_x.py", pt=patch("+    shutil.rmtree(d)")) == "approver:owner-scripts"
assert route("tools/owner_scripts/3000_playlog_reset.py") == "approver:owner-scripts"
assert route("tools/runner/some_tool.py") == "none"                          # an ordinary PR is untouched
# a delete of a removed-kind file is still an irreversible delete: the owner
assert route("tools/release_stable.py", "removed", None) == "owner"
# the approver never clears it by itself when a kept kind is also there; unreadable / no files stays the owner
assert M.owner_reason(None) and M.owner_reason([])
# the no-card rule (review + green CI) never merges a removed kind alone: the approver's APPROVE of the exact head is a must
M.review_refusal = lambda p, diff: ""
for p in ("tools/playlog.py", "tools/release_stable.py", "FLOW.md", "tools/hardware/a.py"):
    r = M.auto_merge_refusal({"labels": []}, "diff --git x", F(p), {p: code}, today="2026-12-10")
    assert r and "approver" in r, (p, r)
# the Tier R label is what routes them through the merge-OK / approver machinery
import runner as R
for p in ("tools/playlog.py", "FLOW.md", "tools/release_stable.py", "tools/hardware/a.py", "tools/runner/three_repos.py"): assert R.tier_r_path(p), p
assert not R.tier_r_path("oren2/talents.js")

# ---- the notice names the kind and says he can override it ----
c = {"body": "מתקן.\napprover PR #7 head " + "a" * 40 + " APPROVE 0123456789abcdef"}
for k in ("privacy", "working-rules", "stable-release", "hardware", "outward-sends", "cutover"):
    n = A.notice_text(7, c, k)
    assert A.KIND_HE[k] in n and "לבטל" in n, k
    assert A.prompt(3295, 7, "a" * 40, "o/r", "0123456789abcdef", "", k).count("REJECT") >= 2 and A.KIND_RULES[k] in A.prompt(3295, 7, "a" * 40, "o/r", "0123456789abcdef", "", k)

# ---- the owner's list: only the kept kinds are cards ----
rows = [{"number": n, "title": t, "files": F(p), "patches": {p: code}, "labels": []} for n, t, p in (
    (1, "money", "tools/runner/api_credit.py"), (2, "privacy", "tools/playlog.py"), (3, "release", "tools/release_stable.py"), (4, "flow", "FLOW.md"),
    (5, "gate", "tools/runner/trust.py"), (6, "cutover", "tools/runner/three_repos.py"))]
assert [r["number"] for r in OC.classify(rows) if r["owner"]] == [1, 5]

# ---- open merge cards of removed kinds are re-routed (retired, not asked of the owner) ----
H = "a" * 40
def card(n, key): return {"key": key, "text": MO.question(n, H, "t", "VERDICT: PASS", "r/x"), "gates": [n]}
done = []
mark = lambda key, text="": done.append((key, text)) or True
live = lambda pr, repo=None: ("OPEN", H)
open_qs = [card(11, "k11"), card(12, "k12"), card(13, "k13")]
out = MO.retire_stale(open_qs, live, mark, carried={}, rerouted=lambda pr, head, issues, repo=None: pr in (11, 13))
assert out == ["k11", "k13"] and [d[0] for d in done] == ["k11", "k13"], (out, done)       # 12 is a kept kind: its card stays
assert all("Opus approver" in d[1] for d in done)
done.clear(); assert MO.retire_stale(open_qs, live, mark, carried={}) == []                   # without the hook nothing changes
# approver_working: only a PR that is now approver-first AND whose approver is working (not rejected / stuck) gives its card up
import json
gh_orig, first_orig, stuck_orig = R.gh, R.APPROVER_FIRST, R.approver_first_stuck
R.gh = lambda *a, **k: (0, json.dumps({"body": "Fixes #5", "labels": []}))
R.APPROVER_FIRST = lambda pr, labels: "privacy"
R.approver_first_stuck = lambda pr, sha, issues, d=None, log=None: ""
assert MO.approver_working(11, H) is True
R.approver_first_stuck = lambda pr, sha, issues, d=None, log=None: "rejected"
assert MO.approver_working(11, H) is False                                                    # the approver rejected: the owner card stays
R.approver_first_stuck = lambda pr, sha, issues, d=None, log=None: ""
R.APPROVER_FIRST = lambda pr, labels: ""
assert MO.approver_working(11, H) is False                                                    # a kept kind: the card stays
R.gh = lambda *a, **k: (1, "")
R.APPROVER_FIRST = lambda pr, labels: "privacy"
assert MO.approver_working(11, H) is False                                                    # unreadable: the card stays
R.gh, R.APPROVER_FIRST, R.approver_first_stuck = gh_orig, first_orig, stuck_orig
# the watchdog's card retirement uses the hook
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "owner_q.py"), encoding="utf-8").read()
assert "rerouted=MO.approver_working" in src
print("ok #3295 owner merge OK only for money, keys, deletes, settings and CLAUDE.md (#4806: the merge system goes to the approver)")
# #3615: an open card whose head has no approver run yet is moot too (the sweep starts the approver)
R.gh = lambda *a, **k: (0, json.dumps({"body": "Fixes #5", "labels": []}))
R.APPROVER_FIRST = lambda pr, labels: "privacy"
R.approver_first_stuck = lambda pr, sha, issues, d=None, log=None: "not started"
assert MO.approver_working(11, H) is True
R.gh, R.APPROVER_FIRST, R.approver_first_stuck = gh_orig, first_orig, stuck_orig
print("ok #3615 card with no approver run on the head is retired")
