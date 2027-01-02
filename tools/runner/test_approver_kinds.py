"""#3049 fewer owner merge OKs: three kinds of PR go to the separate Opus approver instead of an owner card (owner decision 8 Dec 2026), each with a notice
the owner can override. 1 a protected file whose patch does not touch approval behaviour, 2 code changes of the Slack / notification tools (no new
kind of outward send), 3 code changes of the owner scripts and their runner. Everything else stays an owner card. Run: python3 tools/runner/test_approver_kinds.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import approver as A, merge_rules as M, owner_areas as OA, owner_cards as OC

def patch(*lines, head=""): return f"@@ -1,3 +1,3 @@ {head}\n" + "\n".join(lines) + "\n"
def F(p, st="modified"): return [{"path": p, "status": st}]
INV = {v: k for k, v in A.AREA_KIND.items()}
def owner(p, pt, st="modified", labels=()):
    """#3295: the owner's reason, or 'approver:<area>' when only the Opus approver decides it by path (not a relaxed kind)."""
    why = A.needs_owner(F(p, st), labels, {p: pt})
    if why: return why
    k = A.moved_kinds(F(p, st), {p: pt}).get(p)
    return "approver:" + INV.get(k, k) if k and A.relaxed_kinds(F(p, st), {p: pt}).get(p) is None else ""

CON, SL, OS, RUN = "tools/console/console_part.js", "tools/runner/slack_io.py", "tools/owner_scripts/3000_x.py", "tools/owner_run.py"

# ---- kind 1: console_part.js (a protected file) with a patch that does not touch approval behaviour ----
journal = patch("-  rows.sort((a, b) => a.t - b.t);", "+  rows.sort((a, b) => b.t - a.t);", head="function renderJournal(rows) {")
assert owner(CON, journal) == "" and A.relaxed_kinds(F(CON), {CON: journal}) == {CON: "protected-neutral"}
assert M.owner_reason(F(CON), (), {CON: journal}) == ""                                  # the no-card rule agrees: not an owner card
# approval behaviour touched -> the owner: a word in a changed line, in the function context, a new network call, no patch, a rename, a delete
for pt in (patch("-  a = 1", "+  answerQuestion(id)"), patch("-  a = 1", "+  card.merge = true"), patch("-  a = 1", "+  a = 2", head="function sendAnswer(q) {"),
           patch("-  a = 1", "+  headers.Authorization = x"), patch("-  a = 1", "+  fetch('/api/new').then(r => r)"), patch("-  a = 1", "+  a = receipt"),
           patch("-  verdict = 1", "+  a = 1"), patch("+  const s = localStorage.getItem('x')"), patch("-  a = 1", "+  a = 2", head="function approve(x) {")):
    assert owner(CON, pt) == "approver:merge-system", pt
    assert A.relaxed_kinds(F(CON), {CON: pt}) == {}, pt
assert A.needs_owner(F(CON)) == "" and A.needs_owner(F(CON), (), {CON: None}) == "" and A.approver_first(F(CON), (), {CON: ""}) == "merge-system"      # #4806: the approver decides, never the review alone
gone = [{"path": CON, "status": "removed"}]      # #5299: a delete is a merge like any other: the Opus approver, never the review alone
assert A.needs_owner(gone, (), {CON: journal}) == "" and A.approver_first(gone, (), {CON: journal}) == "merge-system"
for st in ("renamed", "added"):      # #4806: a rename or a new merge-system file: the Opus approver (kind merge-system), never the review alone
    fl = [{"path": CON, "previous": "tools/old.js" if st == "renamed" else "", "status": st}]
    assert A.needs_owner(fl, (), {CON: journal}) == "" and A.approver_first(fl, (), {CON: journal}) == "merge-system", st
# a fetch line that was already there (identical on a removed line) is not a NEW call
assert owner(CON, patch("-  fetch('/api/journal').then(r => r.json())", "+    fetch('/api/journal').then(r => r.json())")) == ""
# every other protected file stays owner-only, whatever the patch
neutral = patch("-  a = 1", "+  a = 2")
for p in ("tools/runner/trust.py", "tools/runner/ghauth.py", ".claude/hooks/x.py"):      # #3596: merge.py, merge_ok.py, approver.py, owner_q.py, qwin.py, console_mirror.py are narrowed (kind 4 below)
    assert "approval rules" in owner(p, neutral), p
    assert A.relaxed_kinds(F(p), {p: neutral}) == {}, p
assert owner("tools/runner/runner.py", neutral) == ""      # #5713: off the list, the merge gate is in merge.py
for p in ("tools/runner/config.toml", "tools/split/guards.py"):      # #4806: the rest of the merge system: the Opus approver (kind merge-system); #5713: config.toml when the patch does not show the setting's table
    assert owner(p, neutral) == "approver:merge-system", p
    assert A.relaxed_kinds(F(p), {p: neutral}) == {}, p
assert M.owner_reason(F(".claude/settings.json"), (), {".claude/settings.json": neutral})
for p in ("CLAUDE.md", "tools/runner/merge_rules.py", "tools/runner/tester.py"):      # #5299: the approver's, never the review alone
    pts = {} if p == "CLAUDE.md" else {p: neutral}      # #5710: a fetched instruction patch is placed in its section (test_approver.py)
    assert M.owner_reason(F(p), (), pts) == "" and A.approver_first(F(p), (), pts), p
# the audit rule (narrow=False) is the old one
assert A.needs_owner(F(CON), (), {CON: journal}, narrow=False) == ""      # #4806: not the owner's in the audit rule either
# a mixed PR: one relaxed file + one real approval file -> owner
assert "approval rules" in A.needs_owner([{"path": CON, "status": "modified"}, {"path": "tools/runner/trust.py", "status": "modified"}], (), {CON: journal, "tools/runner/trust.py": neutral})
assert A.needs_owner(F(CON), [{"name": "keep-owner"}], {CON: journal}) == "" and "owner-label" in A.approver_kinds(F(CON), [{"name": "keep-owner"}], {CON: journal})      # #5299

# ---- kind 2: code changes of the Slack / notification tools; a new kind of outward send stays an owner card ----
fix = patch("-    text = text[:3000]", "+    text = text[:3500]", head="def send(text):")
for p in ("tools/runner/slack_io.py", "tools/runner/slack_bridge.py", "tools/runner/owner_push.py", "tools/runner/roy_push.py", "tools/runner/dot_delivery.py"):
    assert owner(p, fix) == "", p
    assert A.relaxed_kinds(F(p), {p: fix}) == {p: "slack-notify"}, p
    assert M.owner_reason(F(p), (), {p: fix}) == "", p
for pt in (patch("+    requests.post(URL, json=x)"), patch("+    urllib.request.urlopen(u)"), patch("+import smtplib"), patch("+import json"), patch("+    url = 'https://example.com/hook'"),
           patch("+def notify_everyone(text):"), patch("+    subprocess.run(['curl', u])"), patch("+    channel = 'C123'"), patch("-    x = 1", "+    token = os.environ['T']"),
           patch("-    text = redact(text)", "+    text = text"), patch("+    s = 'xoxb-abcdefghij'"), patch("+    post_webhook(x)"),
           patch("+    os.system('x')"), patch("+    recipient = other"), patch("-    play = scrub(play)", "+    pass")):
    assert "outward sends" in owner(SL, pt), pt
    assert A.relaxed_kinds(F(SL), {SL: pt}) == {}, pt
assert A.approver_kinds(F(SL)) == ["outward-sends"] and A.approver_kinds(F(SL), (), {SL: None}) == ["outward-sends"]      # no patch: the generic kind, the approver decides (#3295)
assert A.needs_owner([{"path": SL, "previous": "", "status": "removed"}], (), {SL: fix}) == ""      # #5299: a delete: the approver
assert A.approver_first([{"path": SL, "previous": "", "status": "removed"}], (), {SL: fix}) == "outward-sends"
assert A.approver_kinds([{"path": SL, "previous": "tools/runner/a.py", "status": "renamed"}], (), {SL: fix}) == ["outward-sends"]      # a rename: the approver
# a new send FILE (added) in that area is a new kind of send: owner
assert "outward sends" in owner("tools/runner/dot_delivery.py", fix, "added")
# release, hardware and the cutover are never relaxed
for p in ("tools/release_stable.py", "tools/hardware/x.py", "tools/runner/three_repos.py", "tools/runner/cutover_watch.py", ".claude/skills/three-repos/SKILL.md"):
    assert owner(p, fix), p
    assert A.relaxed_kinds(F(p), {p: fix}) == {}, p

# ---- kind 3: owner scripts and their runner ----
sc = patch("-    print('done')", "+    print('done, backed up first')", head="def main(argv):")
for p, st in ((OS, "modified"), (OS, "added"), ("tools/owner_scripts/TEMPLATE.py", "modified")):
    assert owner(p, sc, st) == "", (p, st)
    assert A.relaxed_kinds(F(p, st), {p: sc}) == {p: "owner-scripts"}, p
    assert M.owner_reason(F(p, st), (), {p: sc}) == "", p
REG = "tools/owner_scripts/registry/3050.json"      # #5281: one file per script
assert owner(REG, patch('+  {"id": "3050", "file": "3050_x.py", "status": "pending", "kind": "owner-only", "reason": "gate"},')) == ""
for pt in (patch('-   "kind": "owner-only",', '+   "kind": "agent",'), patch('-   "reason": "settings",'), patch('-   "secret": true,')):
    assert "owner scripts" in owner(REG, pt), pt
for pt in (patch("+    shutil.rmtree(d)"), patch("+    os.remove(f)"), patch("+    run(['git', 'push', '--force'])"), patch("+    edit('CLAUDE.md')"), patch("+    path = '.claude/settings.json'"),
           patch("+    token = input()"), patch("+    pay(billing)"), patch("-    if '--check' in argv: return 0", "+    pass"), patch("+    DELETE FROM x"), patch("+    open('playlog.json')"),
           patch("-    sys.exit(2)", "+    pass"), patch("+    subprocess.run(['rm', '-rf', d])"), patch("+    run(['gh', 'pr', 'merge', '5'])")):
    assert "owner scripts" in owner(OS, pt), pt
    assert A.relaxed_kinds(F(OS), {OS: pt}) == {}, pt
gone = [{"path": OS, "previous": "", "status": "removed"}]      # #5299: a delete: the Opus approver
assert A.needs_owner(gone, (), {OS: sc}) == "" and A.approver_first(gone, (), {OS: sc}) == "owner-scripts"
assert A.relaxed_kinds([{"path": OS, "previous": "tools/owner_scripts/a.py", "status": "renamed"}], {OS: sc}) == {}     # a rename is never the plain kind: the approver by path
assert A.needs_owner(F("tools/owner_scripts/3000_playlog_reset.py"), (), {"tools/owner_scripts/3000_playlog_reset.py": sc}) == ""      # #3295: a privacy-named script: the approver
assert A.needs_owner(F(OS), [{"name": "keep-owner"}], {OS: sc}) == "" and "owner-label" in A.approver_kinds(F(OS), [{"name": "keep-owner"}], {OS: sc})
# scripts' gate is not part of kind 3: script_gate.py and the approval rules stay as they were
assert A.relaxed_kinds(F("tools/runner/script_gate.py"), {"tools/runner/script_gate.py": sc}) == {}

# ---- #3049 fix round: the stays-owner kinds next to a moved kind, on the APPROVER path too (needs_owner / allowed / approver_first), not only owner_reason ----
H = "a" * 40
def mixed(other, other_patch, st="modified"):
    return [{"path": SL, "status": "modified"}, {"path": other, "status": st}], {SL: fix, other: other_patch}
def stays_owner(other, other_patch, why, st="modified"):
    fl, pt = mixed(other, other_patch, st)
    assert why in A.needs_owner(fl, (), pt), (other, A.needs_owner(fl, (), pt))                       # the approver's own rule
    assert A.approver_first(fl, (), pt) == "" and A.approver_kinds(fl, (), pt) == [], other          # not approver-first
    assert not A.allowed(7, H, fl, [], pt, [], "0123456789abcdef"), other                           # and the approver alone can never merge it
    assert M.owner_reason(fl, (), pt), other                                                         # the no-card rule agrees
# settings, permissions, instruction and rule files (merge_rules.RULE_PATHS) next to a moved kind: owner (RED 2)
for other in (".claude/settings.json", ".claude/settings.local.json", ".claude/permissions.json", ".claude/hooks/x.py"):
    stays_owner(other, neutral, "rules, permissions or settings" if not other.startswith(".claude/hooks") else "approval rules")
    fl, pt = mixed(other, neutral); assert A.relaxed_kinds(fl, pt) == {}, other
    fl = [{"path": OS, "status": "modified"}, {"path": other, "status": "modified"}]; pt = {OS: sc, other: neutral}
    assert A.approver_first(fl, (), pt) == "" and not A.allowed(7, H, fl, [], pt, [], "0123456789abcdef"), other
# FLOW.md moved to the approver (#3295, kind working-rules): no owner reason, approver-first, also next to a moved kind
assert A.needs_owner(F("FLOW.md"), (), {"FLOW.md": neutral}) == "" and M.owner_reason(F("FLOW.md"), (), {"FLOW.md": neutral}) == ""
assert A.approver_kinds(F("FLOW.md"), (), {"FLOW.md": neutral}) == ["working-rules"]
# workflow permissions and the merge gate in a workflow, next to a moved kind
WF = ".github/workflows/x.yml"
for wp in (patch("+permissions: write-all"), patch("+      run: gh pr merge 5"), patch("+      KEY: ${{ secrets.NEW_KEY }}"), None):      # #5299: the approver, never the review alone
    fl, pt = mixed(WF, wp)
    assert A.needs_owner(fl, (), pt) == "" and "workflow" in A.approver_kinds(fl, (), pt), wp
    assert M.approver_first_refusal(fl, (), pt), wp
# bypassing checks, force push, irreversible deletes: in a script (never relaxed) and next to a moved kind (owner)
for pt in (patch("+    run(['git', 'commit', '--no-verify'])"), patch("+    run(['gh', 'pr', 'merge', '5', '--admin'])"), patch("+    run(['git', 'push', '-f'])"),
           patch("+    # ok\n+    run(['gh', 'repo', 'delete', 'x'])"), patch("+    run(['git', 'push', 'origin', ':old-branch'])"), patch("+    run(['git', 'reset', '--hard'])"),
           patch("+    requests.post(u, json=x)"), patch("+    bypass_checks()")):
    assert A.relaxed_kinds(F(OS), {OS: pt}) == {} and "owner scripts" in owner(OS, pt), pt
for pt in (patch("+    run(['git', 'commit', '--no-verify'])"), patch("+    bypass_checks()"), patch("+    run(['git', 'push', '--admin'])")):
    assert "outward sends" in owner(SL, pt), pt
fl, pt = mixed("tools/runner/some_tool.py", None, "removed")
assert A.needs_owner(fl, (), pt) == "" and "reversible-delete" in A.approver_kinds(fl, (), pt)      # #5299
# a money-named file (keyword path) next to a moved kind, and a money-named owner script / send file: the owner only with secret-looking text, else the approver
leak = patch('+API_TOKEN = "example123"')
for other in ("tools/runner/api_credit.py", "tools/runner/billing.py", "tools/runner/paid_limits.py"):
    stays_owner(other, leak, "secrets, keys, logins or money")
    fl, pt = mixed(other, neutral)
    assert A.needs_owner(fl, (), pt) == "" and "secrets-or-money" in A.approver_kinds(fl, (), pt), other
for named in ("tools/owner_scripts/3000_billing_fix.py", "tools/owner_scripts/3001_api_credit.py", "tools/owner_scripts/3002_paid_limit.py"):
    assert "secrets, keys, logins or money" in owner(named, leak), named
    assert A.approver_first(F(named), (), {named: leak}) == ""
    assert A.needs_owner(F(named), (), {named: sc}) == "" and "secrets-or-money" in A.approver_kinds(F(named), (), {named: sc}), named
# the kid's privacy: a privacy-named file next to a moved kind
fl, pt = mixed("tools/playlog.py", neutral); assert A.approver_kinds(fl, (), pt) == ["outward-sends", "privacy"] or set(A.approver_kinds(fl, (), pt)) == {"slack-notify", "privacy"}, A.approver_kinds(fl, (), pt)      # #3295: privacy goes to the approver too
# several kinds in one PR: the approver gets every kind's rule, not only the first
two = [{"path": SL, "status": "modified"}, {"path": OS, "status": "modified"}]
assert A.approver_kinds(two, (), {SL: fix, OS: sc}) == ["slack-notify", "owner-scripts"] and A.approver_first(two, (), {SL: fix, OS: sc}) == "slack-notify"
tp = A.prompt(3049, 7, "a" * 40, "o/r", "0123456789abcdef", "", A.approver_kinds(two, (), {SL: fix, OS: sc}))
assert A.KIND_RULES["slack-notify"] in tp and A.KIND_RULES["owner-scripts"] in tp and A.KIND_RULES["protected-neutral"] not in tp
# the registry: an entry with no "kind" is read as agent-run by tools/owner_run.py, so kind 3 needs "kind": "owner-only" on every new entry
assert owner(REG, patch('+  {"id": "3050", "file": "3050_x.py", "status": "pending", "added": "2026-12-08T00:00:00Z"},')) != ""
assert owner(REG, patch('+  {"id": "3050", "file": "3050_x.py", "status": "pending", "kind": "agent"},')) != ""
assert owner(REG, patch('+  {"id": "3050", "file": "3050_x.py", "kind": "something"},')) != ""
assert owner(REG, patch("+  {", '+   "id": "3050",', '+   "file": "3050_x.py",', '+   "status": "pending",', '+   "added": "2026-12-08T00:00:00Z"', "+  },")) != ""      # multi-line entry, no kind
assert owner(REG, patch("+  {", '+   "id": "3050",', '+   "file": "3050_x.py",', '+   "kind": "owner-only",', '+   "added": "2026-12-08T00:00:00Z"', "+  },")) == ""
assert owner(REG, patch('-   "added": "2026-12-06T05:56:00Z"', '+   "added": "2026-12-07T05:56:00Z"')) == ""     # a note on an existing entry
assert owner(REG, patch('+  {"id": "1", "file": "1_a.py", "kind": "owner-only"}, {"id": "2", "file": "2_b.py"},')) != ""   # one entry with, one without

# ---- #3049 fix round 3: floor holes ----
# console: a new bare send(, the random / digits helpers and crypto are not "neutral"
for pt in (patch("-  a = 1", "+  send(msg)"), patch("-  a = 1", "+  ws.send(msg)"), patch("-  a = 1", "+  const c = conRand(6)"), patch("-  a = 1", "+  const d = conDigits(4)"),
           patch("-  a = 1", "+  const b = crypto.getRandomValues(new Uint8Array(4))")):
    assert owner(CON, pt) == "approver:merge-system", pt
    assert A.relaxed_kinds(F(CON), {CON: pt}) == {}, pt
assert owner(CON, patch("-  rows.reverse();", "+  rows.sort((a, b) => b.t - a.t);")) == ""              # a plain journal edit still passes
# Slack / notify: a new call of an EXISTING send helper is a new outward send
for pt in (patch("+    phone_push(text)"), patch("+    _hc_send(text)"), patch("+    owner_push.send(text)"), patch("+    notify_owner(x)"), patch("+    post_message(x)")):
    assert "outward sends" in owner(SL, pt), pt
    assert A.relaxed_kinds(F(SL), {SL: pt}) == {}, pt
assert owner(SL, patch("-    phone_push(text)", "+    phone_push(text[:100])")) != ""                    # a changed call of a helper is doubt too
assert owner(SL, fix) == ""                                                                             # the plain fix still passes
# owner_run.py: it runs scripts for agents, so a change is the owner's by the approval path rule (#4130), never relaxed
for pt in (sc, patch("-    kind = e.get('kind', 'owner-only')", "+    kind = 'agent'")):
    assert "approval rules" in owner(RUN, pt), pt

# ---- #3049 fix round 4: force push and irreversible deletes in owner scripts, new network calls in the console file ----
for pt in (patch("+    run(['git', 'push', 'origin', '+main'])"), patch("+    run('git push origin +main')"), patch("+    run(['gh', 'api', '-X', 'DELETE', 'repos/o/r/git/refs/heads/x'])"),
           patch("+    run(['gh', 'api', '--method', 'DELETE', 'repos/o/r/issues/1'])"), patch("+    run(['git', 'branch', '-D', 'x'])"), patch("+    run(['git', 'push', 'origin', '--delete', 'x'])"),
           patch("+    os.rmdir(d)"), patch("+    os.removedirs(d)")):
    assert "owner scripts" in owner(OS, pt), pt
    assert A.relaxed_kinds(F(OS), {OS: pt}) == {}, pt
for pt in (patch("-  a = 1", "+  new Image().src = u + x"), patch("-  a = 1", "+  window.open(u)"), patch("-  a = 1", "+  location.href = u"), patch("-  a = 1", "+  location.assign(u)"),
           patch("-  a = 1", "+  location = u"), patch("-  a = 1", "+  const s = document.createElement('script')"), patch("-  a = 1", "+  el.innerHTML = '<img src=\"' + u + '\">'"),
           patch("-  a = 1", "+  a.href = u")):
    assert owner(CON, pt) == "approver:merge-system", pt
    assert A.relaxed_kinds(F(CON), {CON: pt}) == {}, pt
assert owner(CON, patch("-  rows.reverse();", "+  rows.sort((a, b) => b.t - a.t);")) == "" and owner(OS, sc) == ""      # the plain edits still pass

# ---- the approver is REQUIRED for these kinds: the no-card rule (review + green CI) must not merge them alone ----
assert A.approver_first(F(CON), (), {CON: journal}) == "protected-neutral" and A.approver_first(F(SL), (), {SL: fix}) == "slack-notify"
assert A.approver_first(F(OS), (), {OS: sc}) == "owner-scripts"
assert A.approver_first(F("tools/runner/watchdog.py"), (), {"tools/runner/watchdog.py": sc}) == ""        # an ordinary PR: nothing extra
assert A.approver_first(F(CON), (), {CON: patch("+  answerQuestion(1)")}) == "merge-system"               # #4806: approval behaviour: the approver judges it as merge-system
assert A.approver_first([{"path": SL, "status": "modified"}, {"path": "tools/runner/trust.py", "status": "modified"}], (), {SL: fix}) == ""      # owner card anyway, not approver-first
assert M.approver_first_refusal(F(SL), (), {SL: fix}) and "approver" in M.approver_first_refusal(F(SL), (), {SL: fix})
assert M.approver_first_refusal(F("tools/runner/watchdog.py"), (), {}) == ""
# behaviour, not source text: review PASS + green CI + standing approval is NOT enough for a moved kind, and is for an ordinary PR
M.review_refusal = lambda p, diff: ""                                  # the review / tests / CI part is fine for this head
for files, pt, kind in ((F(SL), {SL: fix}, True), (F(OS), {OS: sc}, True), (F(CON), {CON: journal}, True), (F("tools/runner/watchdog.py"), {}, False)):
    r = M.auto_merge_refusal({"labels": []}, "diff --git x", files, pt, today="2026-12-08")
    assert bool(r) == kind and (not kind or "approver" in r), (files, r)

# ---- the approver's task and the owner's notice name the kind and say it can be overridden ----
for kind in ("protected-neutral", "slack-notify", "owner-scripts"):
    t = A.prompt(3049, 7, "a" * 40, "o/r", "0123456789abcdef", "", kind)
    assert A.KIND_RULES[kind] in t and "REJECT" in t, kind
assert A.KIND_RULES["slack-notify"] != A.KIND_RULES["owner-scripts"]
assert "KIND" not in A.prompt(3049, 7, "a" * 40, "o/r", "0123456789abcdef", "")           # an ordinary PR: the old prompt
c = {"body": "מתקן סדר ביומן.\napprover PR #7 head " + "a" * 40 + " APPROVE 0123456789abcdef"}
assert A.notice_text(7, c) == "אושר ומוזג בשבילך (PR #7): מתקן סדר ביומן."                 # unchanged without a kind
n = A.notice_text(7, c, "slack-notify")
assert "PR #7" in n and A.KIND_HE["slack-notify"] in n and n.endswith("אם זה לא מתאים, אפשר לבטל בבקשה חדשה."), n
assert "יוחזר" not in n and "יוחזר" not in A.notice_text(7, c, "owner-scripts")                         # no promise of an automatic undo
for k in A.KIND_HE: assert A.KIND_HE[k] in A.notice_text(7, c, k) and "לבטל" in A.notice_text(7, c, k)

# ---- owner_cards: the moved kinds are no owner card, the stays-owner kinds still are ----
rows = [{"number": 1, "title": "journal order", "files": F(CON), "patches": {CON: journal}, "labels": []},
        {"number": 2, "title": "approval card", "files": F(CON), "patches": {CON: patch("+  answerQuestion(1)")}, "labels": []},
        {"number": 3, "title": "slack fix", "files": F(SL), "patches": {SL: fix}, "labels": []},
        {"number": 4, "title": "new slack send", "files": F(SL), "patches": {SL: patch("+    requests.post(u)")}, "labels": []},
        {"number": 5, "title": "script fix", "files": F(OS), "patches": {OS: sc}, "labels": []},
        {"number": 6, "title": "script deletes", "files": F(OS), "patches": {OS: patch("+    shutil.rmtree(d)")}, "labels": []},
        {"number": 7, "title": "cutover", "files": F("tools/runner/three_repos.py"), "patches": {"tools/runner/three_repos.py": fix}, "labels": []},
        {"number": 8, "title": "claude md", "files": F("CLAUDE.md"), "patches": {}, "labels": []},
        {"number": 9, "title": "settings", "files": F(".claude/settings.json"), "patches": {".claude/settings.json": neutral}, "labels": []}]
assert [r["number"] for r in OC.classify(rows) if r["owner"]] == [9]      # #3295: the new send, the script with a delete and the cutover moved to the approver; #4806: the approval card change too; #5299: CLAUDE.md too
# the doc says the rule
doc = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docs", "agents", "owner-only-areas.md"), encoding="utf-8").read()
assert "#3049" in doc and "approver-first" in doc and "console_part.js" in doc
print("ok #3049 approver-first kinds")

# ---- #3596 point 2: kind 4 'approval-tightening': the merge-system KEEP class is only a change that LOOSENS a gate. A change to the merge system files that removes no gate
# line and adds no bypass goes to the Opus approver first (a notice the owner can override); a loosening one, any other approval file (trust, ghauth, runner, config, guards,
# CLAUDE.md, hooks) and anything unreadable stays an owner card. ----
TI = ["tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/approver.py", "tools/runner/owner_q.py", "tools/runner/qwin.py", "tools/runner/console_mirror.py"]
alarm = patch("+    _alarm('merge card is older than 2 h')", "+    log('alarm sent')", head="def sweep(pr):")      # purely added lines
tighter = patch("+    if not head: return 'no head'", "+    if label in BLOCK: return 'blocked label'", head="def merge_block(pr):")     # an ADDED refusal: tightens
for p in TI:
    assert owner(p, alarm) == "" and A.relaxed_kinds(F(p), {p: alarm}) == {p: "approval-tightening"}, p
    assert owner(p, tighter) == "" and A.approver_first(F(p), (), {p: tighter}) == "approval-tightening", p
    assert M.approver_first_refusal(F(p), (), {p: tighter}).startswith("waits for the Opus approver"), "the no-card rule never merges it on a review alone"
    assert M.owner_reason(F(p), (), {p: tighter}) == "", p
# a removed or modified line of CODE is never tightening (review of #3596), also when only its trailing comment changes; a full-line comment may go
assert owner(TI[1], patch("-    x = 1  # old", "+    x = 1  # new")) == ""      # #4806: a comment-only change of a merge-system file: no owner reason, no approver run
assert owner(TI[1], patch("-    # old note", "+    # new note", "+    _alarm('x')")) == ""
# the loosening edits that carry no gate word: a threshold, a return flip, an early return, a condition change, an added `or True`
for gone, new in (("-    if n >= 2:", "+    if n >= 0:"), ("-    return False", "+    return True"), ("-    if x:", "+    if True or x:"), ("-    limit = 3", "+    limit = 30"),
                  ("-    for c in checks:", "+    for c in checks[:1]:"), ("-    return refusal", "+    return ''")):
    for p in TI: assert owner(p, patch(gone, new)) == "approver:merge-system", (p, gone, new)
for early in ("+    return ''", '+    return ""', "+    return", "+    return True", "+    return None", "+    if ok: return ''", "+    if n > 5: continue", "+    ok = ok or True", "+    pass", "+    except Exception: pass"):
    for p in TI: assert owner(p, patch("+    a = 1", early, head="def needs_owner(files):")) == "approver:merge-system", (p, early)       # an early-out added as a pure addition
# added code that only adds a refusal (a non-empty return) is still tightening
for ok_line in ("+    if not head: return 'no head'", "+    if age > 7200: _alarm('old card')", "+    log('x or y')"):
    for p in TI: assert owner(p, patch(ok_line)) == "", (p, ok_line)
# LOOSENING stays an owner card: a removed refusal / check / gate / owner / answer / trust line, even re-worded
for gone in ("-    if not green: return 'red checks'", "-    if verdict != 'PASS': return 'no review PASS'", "-    require_owner_ok(pr)", "-    if label in OWNER_LABELS: return refusal",
             "-    assert head == sha", "-    return gate_open(pr, head)", "-    if trusted(c): continue", "-    answer = OK"):
    for p in TI: assert owner(p, patch(gone, "+    pass")) == "approver:merge-system", (p, gone)
# an ADDED bypass / merge call / secret / answer-forging line stays an owner card
for new in ("+    gh('pr', 'merge', pr, '--admin')", "+    run(['git', 'push', '--no-verify'])", "+    auto_merge = True", "+    skip_ci = True", "+    return gate_open(pr, head) or True",
            "+    ok = ('approved')", "+    TOKEN = 'ghp_abcdefghij0123456789'", "+    OPEN_ALWAYS = 'OPEN'", "+    gh('api', '-X', 'PUT', f'repos/x/pulls/{pr}/merge')", "+    post_app(owner_answer)"):
    for p in TI: assert owner(p, patch(new)) == "approver:merge-system" or "secrets" in owner(p, patch(new)), (p, new)
# never narrowed: trust / identity, guards, CLAUDE.md, hooks, and a PR that also touches a rule / settings file
for p in ("tools/runner/trust.py", "tools/runner/ghauth.py"):
    assert "approval rules" in owner(p, alarm), p
assert A.needs_owner(F("CLAUDE.md")) == "" and A.approver_first(F("CLAUDE.md"))      # #5299
assert owner("tools/runner/runner.py", alarm) == ""      # #5713
assert owner("tools/runner/config.toml", neutral) == "approver:merge-system" and owner("tools/split/guards.py", alarm) == "approver:merge-system"      # #4806: the Opus approver
assert "who counts as the owner" in owner("tools/runner/config.toml", alarm)      # #5299: a changed line whose setting the patch does not show: owner_login cannot be ruled out
mixed = [{"path": TI[0], "status": "modified"}, {"path": "tools/runner/trust.py", "status": "modified"}]
assert "approval rules" in A.needs_owner(mixed, (), {TI[0]: alarm, "tools/runner/trust.py": alarm})
assert M.owner_reason(F(".claude/settings.json") + F(TI[0]), (), {TI[0]: alarm}) != "" and A.relaxed_kinds(F(".claude/settings.json") + F(TI[0]), {TI[0]: alarm}) == {}
# a delete, a rename, a new file, no patch, an unreadable patch: the owner
gone = [{"path": TI[0], "status": "removed"}]      # #5299: a delete: the approver
assert A.needs_owner(gone, (), {TI[0]: alarm}) == "" and A.approver_first(gone, (), {TI[0]: alarm})
for st in ("renamed", "added"):      # #4806: a rename or a new merge-system file: the Opus approver (kind merge-system), never the review alone
    fl = [{"path": TI[0], "previous": "tools/runner/old.py" if st == "renamed" else "", "status": st}]
    assert A.needs_owner(fl, (), {TI[0]: alarm}) == "" and A.approver_first(fl, (), {TI[0]: alarm}) == "merge-system", st
assert A.needs_owner(F(TI[0]), (), {}) == "" and A.approver_first(F(TI[0]), (), {TI[0]: ""}) == "merge-system"      # #4806: unreadable patch: the approver, never the review alone
assert A.needs_owner(F(TI[0]), [{"name": "keep-owner"}], {TI[0]: alarm}) == "" and "owner-label" in A.approver_kinds(F(TI[0]), [{"name": "keep-owner"}], {TI[0]: alarm})
assert A.needs_owner(F(TI[0]), (), {TI[0]: alarm}, narrow=False) == "", "#4806: the merge system is not the owner's in the audit rule either"
# tests of the merge system: new tests and edits pass; a removed assertion (a weaker test) does not
TT = "tools/runner/test_merge_ok.py"
assert owner(TT, patch("+assert gate_open(1, H, [5], {}, [], g) is False")) == "" and A.relaxed_kinds(F(TT), {TT: patch("+assert 1")}) == {TT: "approval-tightening"}
assert owner(TT, patch("-assert gate_open(1, H, [5], {}, [], g) is False", "+pass")) == "approver:merge-system"
assert owner("tools/runner/test_approver.py", patch("-x = 1", "+x = 2")) == ""
# the kind is named for the owner notice, the approver prompt and the weekly round
assert "approval-tightening" in A.KIND_HE and "approval-tightening" in A.KIND_RULES and "LOOSEN" in A.KIND_RULES["approval-tightening"].upper()
print("ok #3596 kind approval-tightening; #4806: loosening goes to the approver as merge-system")

# #6193: exercise the owner gate, the separate Opus requirement, and the task it receives.
for path in ("tools/runner/test_token_rotation.py", "tools/console/billing.test.js",
             "tools/runner/scenario_login.py", "docs/budget.md"):
    files = F(path, "added")
    patches = {path: patch("+assert tokens == 5")}
    assert M.owner_reason(files, (), patches) == "", path
    assert "waits for the Opus approver" in M.approver_first_refusal(files, (), patches), path
    task = A.prompt(1, 2, "a" * 40, "o/r", "0" * 16, kind=A.approver_kinds(files, (), patches))
    assert "file name hit" in task and "Inspect every matching file" in task, path
    for added in ("+-----BEGIN PRIVATE KEY-----", "+DB_PASSWORD=Example123",
                  '+API_TOKEN = "example123"', "+client_secret: example123",
                  '+{"password": "Example123"}'):
        assert M.owner_reason(files, (), {path: patch(added)}), (path, added)
    assert M.owner_reason(files) == "" and "secrets-or-money" in A.approver_kinds(files), path      # #5299: an unreadable patch: the approver reads the diff itself
    # #5299: a keep-owner mark, a money-named neighbour and a workflow permission change go to the approver, never to a card
    assert M.owner_reason(files, ["keep-owner"], patches) == "" and "owner-label" in A.approver_kinds(files, ["keep-owner"], patches), path
    mix = files + F("tools/runner/billing.py")
    assert M.owner_reason(mix, (), patches) == "" and "secrets-or-money" in A.approver_kinds(mix, (), patches), path
    assert M.owner_reason(files, (), patches, narrow=False), path
    ci = ".github/workflows/ci.yml"
    wf = {**patches, ci: patch("+permissions: write-all")}
    assert M.owner_reason(files + F(ci), (), wf) == "" and "workflow" in A.approver_kinds(files + F(ci), (), wf), path

for path in ("tools/runner/billing.py", "tools/secret/test_widget.py", "tools/tests/login_helper.py"):
    pt = {path: patch("+Example behavior")}
    assert M.owner_reason(F(path), (), pt) == "" and "secrets-or-money" in A.approver_kinds(F(path), (), pt), path

path = "docs/account.md"
renamed = [{"path": path, "previous": "docs/login.md", "status": "renamed"}]
patches = {path: patch("-Old example", "+New example")}
assert M.owner_reason(renamed, (), patches) == ""
assert M.approver_first_refusal(renamed, (), patches)
renamed[0]["previous"] = "tools/login.py"      # #5299: a money-named old path without secret-looking text: the approver judges it
assert M.owner_reason(renamed, (), patches) == "" and "secrets-or-money" in A.approver_kinds(renamed, (), patches)
assert M.owner_reason(renamed, (), {path: patch('+API_TOKEN = "example123"')})
path = "tools/runner/test_playlog_token.py"
patches = {path: patch("+assert tokens == 5")}
task = A.prompt(1, 2, "a" * 40, "o/r", "0" * 16, kind=A.approver_kinds(F(path), (), patches))
assert "KIND privacy" in task and "KIND sensitive-file-name" in task
comments = {path: patch("+# Explain the fixture")}
assert M.owner_reason(F(path), (), comments) == ""
assert M.approver_first_refusal(F(path), (), comments) == ""
print("ok #6193 money and secret file name hits")
