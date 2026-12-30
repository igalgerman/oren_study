"""#904 merge-OK for Tier R PRs (labels `no-automerge` / `owner-merge`): one owner-card item instead of the owner hunting for the PR on GitHub.
Flow: independent Opus review PASS on the head + green `tests` -> ONE owner question (card item, kind merge-ok) with the options
'מאשר מיזוג' / 'לא עכשיו'. His tap goes through the normal answer path (App only, #800): qwin.answer writes the owner-answer record on the
PR's issues. The merge (runner.merge_block, tools/runner/merge.py) lets such a PR through ONLY when an owner-answer record with the
answer 'מאשר מיזוג' exists for a merge-ok question of THIS head sha; a new head is a new question, so the gate closes again.
The labels never come off by any other path. Review and CI stay required: this only changes where the owner clicks.
Pure functions here; runner.py wires them in (merge_block, ci_integrate).
#875, #4488: the question is answered on the console card OR in the chat with the inspector (`qwin.py chat-answer`, exactly one of the two options; his own words
go in --quote), whether the console is up or not: both count. #4488: a standing approval he gave in the chat for NAMED tasks (`qwin.py chat-standing`) counts for a PR
whose every issue is named (`standing_open`); #6493: only while no merge card is up for it, until its end date or the end of the task, and never for a change of his fixed list or of who approves (`card_only`). There is no PC question page any more (it was the fallback of #1301)."""
import contextlib, json, os, re, sys, threading, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import trust

PREFIX = "אישור מיזוג"                      # the first words of every merge-ok question (qwin.is_merge_ok keys on it)
OK = "מאשר מיזוג"
LATER = "לא עכשיו"
REVIEW_NAME = "סקירת הקוד"                # #3500: the two checks have two names on the card: the code review (a reviewer run) ...
APPROVER_NAME = "מאשר המיזוג (Opus)"      # ... and the merge approver (a separate Opus run, #1607)
RECOMMENDED = "(מומלץ)"
WHY_REJECTED = f"{APPROVER_NAME} דחה את השינוי"      # the card that SAYS the approver rejected (runner.APPROVER_WHY_HE) is the deliberate escalation (#2644): it stays
LEGACY_REJECTED = "הבודק העצמאי (Opus) דחה את השינוי"  # the wording of the cards posted before #3500: still the rejection card
OWNER_LABELS = ("no-automerge", "owner-merge")
MARK_RE = re.compile(r"merge-ok PR #(\d+) head ([0-9a-f]{40})")

def owner_labels(labels):
    """Pure: the Tier R labels among `labels` (names or {name:} dicts)."""
    names = [l.get("name") if isinstance(l, dict) else l for l in labels or []]
    return [n for n in names if n in OWNER_LABELS]

# ---- #6529: a task that says its PR merges only with the owner's recorded answer ----
TASK_GATE = "task-owner-answer"      # the mark label_names puts next to an issue's labels (it is no GitHub label), so every reader of the issue's labels sees the task's gate
TASK_GATE_RE = re.compile(r"\bmerges?\s+only\s+with\s+the\s+owner['\u2019]s\s+(?:own\s+)?(?:recorded\s+)?(?:answer|yes)\b", re.I)
WHY_TASK = "המשימה עצמה אומרת שהשינוי מתמזג רק עם תשובה שלך"
_CHANGE = r"(?:ה-?\s?)?(?:PR\b|שינוי\b|תיקון\b)"      # what is merged: the PR itself, never 'merge the two buttons'
PLAIN_MERGE_RE = re.compile(rf"^\W*(?:האם\s+)?(?:(?:אתה|אתם)\s+)?(?:מאשר(?:ים)?\s+|אפשר\s+|מותר\s+)?(?:למזג|(?:לאשר\s+)?(?:את\s+)?ה?מיזוג(?:\s+של)?)\s+(?:את\s+)?{_CHANGE}"
                            r"|^\W*(?:(?:is\s+it\s+)?ok(?:ay)?\s+to\s+|(?:may|can|should)\s+(?:we|i)\s+)?merge\s+(?:this\s+|the\s+)?(?:PR|change)\b|^\W*(?:may|can|should)\s+(?:this\s+|the\s+)?(?:PR|change)\b[^?,.]*\bbe\s+merged\b", re.I)
DOUBT_RE = re.compile(r"למרות|בכל זאת|אף על פי|אף ש|אבל|\bאו\b|\b(?:anyway|despite|although|though|but|or|even)\b|[?.!;]\s+\S", re.I)      # a reservation, a second choice or a second sentence: more than 'merge it?'
GATE_ASKS = "הבודק שואל אותך: "      # on the merge card, before the reviewer's own question


def label_names(issue):
    """Pure: the label names of an issue row {labels, body}, plus TASK_GATE when its text says the PR merges only with the owner's (recorded) answer."""
    return [l.get("name") for l in issue.get("labels") or []] + ([TASK_GATE] if TASK_GATE_RE.search(issue.get("body") or "") else [])

def has_task_gate(labels):
    """Pure: TASK_GATE is among `labels` (names or {name:} dicts)."""
    return any((l.get("name") if isinstance(l, dict) else l) == TASK_GATE for l in labels or [])

def task_gated(issues):
    """True when a task of the PR has the gate, False when none has, None when one could not be read (never 'no gate'). Never raises."""
    try:
        import runner as R
        got = [R.ISSUE_LABELS(int(n)) for n in issues or []]
        return True if any(has_task_gate(g) for g in got) else None if None in got else False
    except Exception: return None

def plain_merge_question(text):
    """Pure: the reviewer's question asks only whether to merge this PR, so the merge card (which shows it too) replaces the review question. Unsure = False: the review question is posted as well."""
    return bool(PLAIN_MERGE_RE.search(text or "")) and not DOUBT_RE.search(text)

def gate_verdict(verdict, issues=(), gated=None):
    """A reviewer's PURPLE on a task-gated PR, whatever its wording, is a review with nothing left to fix that waits for the owner: the merge card comes, with the reviewer's own question on it.
    -> `VERDICT: PASS <GATE_ASKS><question>` then, else `verdict` unchanged. gated: known already (None = read the tasks, only for a PURPLE)."""
    import runner as R
    kind, text, _ = R.parse_verdict(verdict)
    if kind != "purple" or not (task_gated(issues) if gated is None else gated): return verdict
    return f"VERDICT: PASS {GATE_ASKS}{re.sub(r'([0-9])[)]', r'\1:', text) or 'האם למזג?'}"      # '1)' marks the card's own two answers

def owner_only_rejected(pr, head, issues, cs=None):
    """#5680: True when this runner's approver rejected exactly this head as the owner's decision (#5299: severity.owner_card; or such a REJECT carries to it, #4962). No GitHub
    read without an approver run for the head. Never raises (unreadable = False)."""
    try:
        import runner as R, approver, severity
        judged = R._approver_rcarry_of(pr, head, issues) or head
        codes = R._head_codes(pr, judged, issues)
        if codes and cs is None: cs = R._pr_comments(pr)
        return any(approver.approval_state(pr, judged, cs, c, R._trusted) == "rejected" and severity.owner_card((approver.approver_comment(c, cs, R._trusted) or {}).get("body"))
                   for c in (codes if cs else ()))
    except Exception: return False

def owner_only_why(pr, head, issues):
    """#5680: the card's why for a head rejected as owner-only, else None. ensure_item refuses a rejected head that comes without this reason."""
    import runner as R
    return R.approver_why(pr, head, issues, "rejected") if owner_only_rejected(pr, head, issues) else None

NOT_HIS = "the Opus approver decides this change, not the owner (#5299)"

def card_allowed(pr, head, issues):
    """#5299 (owner, 24 Dec 2026): the ONE rule of every merge owner card: may this head be asked of him? True only for a change of his fixed list, secret-looking text or a file list
    GitHub cuts (approver.needs_owner), for an approver REJECT that found a real secret or a changed paid limit (severity.owner_card), (#5685) for a head the approver approved
    after his own 'no' to an older version (only he can lift his 'no'), or (#6529) for a PR whose task says it merges only with his answer (task_gated), whatever its files. False = the approver decides, whatever label or approver state it has. None = unreadable now (no card, asked again next pass)."""
    try:
        import runner as R, approver
        files, pt, state = R._approver_files_read(pr)
        if state == "failed": return None
        if approver.needs_owner(files, (), pt): return True
        issues = [int(n) for n in issues or []]
        if (gate := task_gated(issues)): return True
        cs = None
        if R._head_codes(pr, R._approver_rcarry_of(pr, head, issues) or head, issues):
            cs = (pr_field(pr, "comments") or {}).get("comments")
            if cs is None: return None
            if owner_only_rejected(pr, head, issues, cs): return True
        st = after_no(pr, head, issues)
        if st == AFTER_NO: return True
        return None if st == UNREAD or gate is None else False      # #6529: a task that could not be read is never 'no gate'
    except Exception: return None
CARD_ALLOWED = card_allowed          # tests swap in a fake (#5299)

def not_owners(pr, head, issues=None, repo=None):
    """#5299: True when an OPEN merge card is no owner decision any more: it leaves his list. The empty 'stays with the owner' mark of the head goes too, so the next pass starts the Opus approver."""
    try:
        import runner as R
        if repo and repo != R.cur_repo(): return False      # another repo's PR cannot be judged from here
        if CARD_ALLOWED(pr, head, issues) is not False: return False
        mark = R._approver_mark(pr, head, [int(n) for n in issues or []])
        if mark.exists() and not mark.read_text(encoding="utf-8").strip(): mark.unlink()
        return True
    except Exception: return False

def sweep_labels(p, labels, issues):
    """#5680: the labels merge_ok_sweep judges PR `p` (a `gh pr list` row) by: when the approver rejected its head as owner-only and no owner label is
    there, `owner-merge` is added on GitHub, so the whole owner flow holds (card, wait, his yes merges). A failed add is tried again next pass."""
    if owner_labels(labels) or not owner_only_rejected(p["number"], p.get("headRefOid"), issues, p.get("comments")): return labels
    import runner as R
    if R.gh("api", "-X", "POST", f"repos/{R.cur_repo()}/issues/{p['number']}/labels", "-f", "labels[]=owner-merge")[0]:
        R.log_line(f"#5680: PR #{p['number']}: label owner-merge not added (tried again next pass)"); return labels
    return list(labels) + [{"name": "owner-merge"}]

WHERE = " - answer the merge-OK question on the console card, or in the chat with the inspector, console up or down (#875, #4488)"

def refusal_hint(why):
    """Pure (#1301): the merge refusal for a Tier R label also says where the owner answers ('' stays '')."""
    return why + WHERE if (why or "").startswith("PR has label ") and why.split()[-1] in OWNER_LABELS else why

def is_merge_ok(text):
    """#3015: a leading `QUESTION:` (owner_q.replace used to add it) does not hide a merge card."""
    return re.sub(r"^\s*QUESTION:\s*", "", text or "").lstrip().startswith(PREFIX)

STACKED_NOTE = "מתמזג לענף פתוח אחר, לא לאתר החי."      # #4386: the card of a PR whose base is not main says so
READ_FAIL_ALARM = 3      # #4242: this many tries in a row (a try = one ask of the card, whoever asks) with the file list unreadable for one head -> ONE alarm to the orchestrator

def card_info(pr):
    """#2644, #4242: how the PR's files and labels read NOW -> (state, why_he, plain_he). state 'ok' | 'cut' (GitHub lists fewer files than the PR changed:
    the owner decides, the card says the list cannot be read) | 'failed' (a read failed: NO card is made from it, the caller tries again next pass).
    why_he = the plain Hebrew area (owner_areas) why this PR is the owner's; plain_he = what it changes (plain_change). Never raises."""
    try:
        import json, runner as R, owner_areas, merge_rules
        files, pt, state = R._approver_files_read(pr)
        if state == "failed": return "failed", "", ""
        rc, out = R.gh("pr", "view", str(pr), "--json", "labels,baseRefName,headRefOid")
        if rc: return "failed", "", ""
        d = json.loads(out or "{}")
        labels = d.get("labels") or []
        stacked = d.get("baseRefName") not in (None, "", R.BRANCH)
        if stacked and files is not None:                      # #4386: a stacked PR (base = another open branch): drop the files main brought in, keep only what differs from main
            rc, o = R.run(["gh", "api", f"repos/{R.REPO}/compare/{R.BRANCH}...{d.get('headRefOid')}", "--paginate", "--jq", ".files[].filename"])
            if rc: return "failed", "", ""
            on_main = set(o.split())
            files = [f for f in files if (f.get("path") if isinstance(f, dict) else f) in on_main]
        why = owner_areas.plain_he(merge_rules.owner_reason(files, labels, pt), labels) or "קובץ של מנגנון המיזוג או תהליכי העבודה"
        plain = plain_change(files)
        return state, why, (STACKED_NOTE + " " + plain).strip() if stacked else plain
    except Exception: return "failed", "", ""

def has_record(pr, head):
    """#4382: True when a card for this head is recorded locally (owner_q state file): no gh read."""
    import owner_q as OQ
    return bool((OQ._state().get("merge_ok") or {}).get(f"{pr}:{head}"))

def _read_failed(pr, head, state):
    """#4242: the file list could not be read for this head: count the try; at READ_FAIL_ALARM tries in a row ONE alarm (a read that works clears the count, `_read_ok`) (never a card that blames the list). Logs the gh budget left."""
    import owner_q as OQ
    rec = f"{pr}:{head}"
    try: import runner as R; left = R.ghcache.quick_left()
    except Exception: left = None
    if left is not None and left < 1:                              # #4609: the pass's gh quick budget is spent: gh was never asked, so this is no failed try (no count, no alarm); the next pass reads again with a fresh budget
        OQ._log(f"merge-OK card for PR #{pr} head {head[:7]}: file list not read, gh quick budget spent (not counted, next pass)")
        return
    s = OQ._state(); m = s.setdefault("merge_ok_read_fail", {}); n = int((m.get(rec) or {}).get("n", 0)) + 1
    told = bool((m.get(rec) or {}).get("told"))
    OQ._log(f"merge-OK card for PR #{pr} head {head[:7]} not made: the file list could not be read ({state}, pass {n}, gh quick budget left {None if left is None else round(left, 1)} s)")
    if n >= READ_FAIL_ALARM and not told:
        try:                                                          # told only when the alarm really reached someone (a busy lock or a dropped rule is tried again next time)
            import alerts
            told = _alarm(pr, head, f"WATCHDOG (#4242): PR #{pr} head {head[:7]}: its file list could not be read {n} tries in a row (gh read failed or the gh time budget ran out), so its owner merge card is NOT made; "
                                    f"the card is made as soon as the list reads. Who must act: the orchestrator (check the gh budget and the PR's files).") in alerts.ACTED
        except Exception: pass
    m[rec] = {"n": n, "told": told}; s["merge_ok_read_fail"] = dict(list(m.items())[-200:]); OQ._save(s)

def _read_ok(pr, head):
    """#4242: the file list read fine: the failed-tries count of this head starts again."""
    import owner_q as OQ
    s = OQ._state(); m = s.get("merge_ok_read_fail") or {}
    if m.pop(f"{pr}:{head}", None) is not None: s["merge_ok_read_fail"] = m; OQ._save(s)

def _alarm(pr, head, text):
    """#4242: the ONE path of a merge-gap line. #5068: a log line + the gate text for the stuck ladder's one alarm (watchdog.merge_gap_note), no alarm of its own."""
    import watchdog
    return watchdog.merge_gap_note("MERGE-GAP", f"pr-{pr}", text)

def short_head(head):
    """#2869: the short head id the owner sees on the card (7 characters of the head sha)."""
    return (head or "")[:7]

PLAIN_AREAS = (("oren2/", "המשחק של הילד"), ("tools/console/", "הקונסולה שלך"), ("tools/runner/", "כלי העבודה של המערכת"), (".github/", "בדיקות ופריסה אוטומטיות"),      # game-tree-ok: a path prefix that classifies a PR's files, nothing is read from the game tree
               ("tools/", "כלי עבודה"), ("docs/", "מסמכים"), (".claude/", "הוראות העבודה של הסוכנים"))
RULES_AREA = "הכללים של הסוכנים"      # the root rule files (CLAUDE.md, FLOW.md, ORCHESTRATOR.md, ...): a Tier R PR, never 'only documents'
DOCS_ONLY = "משנה רק מסמכים, בלי שינוי במשחק או בכלים"

def _area(path):
    for pre, he in PLAIN_AREAS:
        if path.startswith(pre): return he
    if "/" not in path and path.endswith(".md"): return RULES_AREA
    return ""

def plain_change(files):
    """#3737 Pure: the plain Hebrew sentence of what a PR changes for the owner, from its file list (not the PR title, which is English and about the code).
    'משנה את <areas>' (at most three); only documents under docs/ -> DOCS_ONLY. A path in no known area (projects.toml, config files ...) -> '' for the WHOLE card: the caller keeps the PR title (nothing invented)."""
    paths = [((f.get("path") if isinstance(f, dict) else f) or "").replace("\\", "/") for f in files or []]
    paths = [p for p in paths if p]
    if not paths: return ""
    seen = []
    for p in paths:
        he = _area(p)
        if not he: return ""
        if he not in seen: seen.append(he)
    if seen == ["מסמכים"]: return DOCS_ONLY
    seen = [a for a in seen if a != "מסמכים"][:3]
    return "משנה את " + (seen[0] if len(seen) == 1 else ", ".join("את " + a if i else a for i, a in enumerate(seen[:-1])) + " ואת " + seen[-1])

def card_plain(pr, repo=None):
    """#3737: plain_change of PR `pr` read from GitHub now; never raises ('' = unknown: the card keeps the PR title).
    #4129: runner reads only its own repo, so a card of another repo gets '' (never the files of a same-numbered PR here)."""
    try:
        import runner as R
        if repo and repo != R.REPO: return ""
        files, _pt = R._approver_files(pr)
        return plain_change(files)
    except Exception: return ""

REST_IN_PR = "המשך ההערות בבקשת המיזוג"      # #4034: said after the whole sentences a card kept, when the rest of a review note did not fit

def whole_sentences(text, limit):
    """Pure (#4034): `text` as whole sentences from its start that fit `limit` chars, then REST_IN_PR when anything was left out; never a cut word.
    A sentence ends at . ! ? followed by a space or the end (so merge_ok.py, 3.12 stay whole). A short text is unchanged (its last dot removed: the card adds its own).
    Even the first sentence too long -> only its first word (the verdict word) stays, then REST_IN_PR. A text that already ends with REST_IN_PR (a card read back) gives the same result."""
    t = re.sub(r"\s+", " ", text or "").strip()
    had = t.rstrip(".").endswith(REST_IN_PR)
    if had: t = t.rstrip(".")[:-len(REST_IN_PR)].strip()
    sents = [x for x in re.split(r"(?<=[.!?])\s+", t) if x]
    kept = []
    for x in sents:
        if len(" ".join(kept + [x]).rstrip(".")) > limit: break
        kept.append(x)
    cut = had or len(kept) < len(sents)
    body = " ".join(kept).rstrip(".")
    if not cut: return body
    if not kept: body = t.split(" ")[0] if (sents and len(t.split(" ")[0]) <= limit and " " in t) else ""
    return f"{body.rstrip('.')}. {REST_IN_PR}" if body else REST_IN_PR

def question(pr, head, title, verdict, repo, why="", plain=""):
    """The question text: ONE Hebrew line (what it changes, the reviewer's verdict, the tests, the short head id, the options), then the link and the machine marker of the head.
    #2869: the caller posts it only with a review PASS and green tests on `head`, so the line says the tests passed; the one action 'מאשר מיזוג' merges ONLY this head."""
    v = re.sub(r"^VERDICT:\s*", "", verdict or "PASS").strip()
    v = re.sub(r"\s+", " ", v).rstrip(".") if GATE_ASKS in v else whole_sentences(v, 120)      # #6529: the reviewer's question to the owner is never cut
    t = re.sub(r"\s+", " ", plain or title or "").strip()[:100]      # #3737: the plain Hebrew sentence of the change replaces the PR title when it is known
    rej = is_rejection(why)      # #3500: a rejected change lists 'not now' first and marks it recommended; the answer is the option's text, so the order never changes what an answer means
    opts = f"1) {LATER} {RECOMMENDED} 2) {OK}" if rej else f"1) {OK} 2) {LATER}"
    return (f"{PREFIX}: PR #{pr} - {t}. {REVIEW_NAME}: {v}. בדיקות אוטומטיות: עברו. גרסה {short_head(head)}.{(' אצלך כי: ' + whole_sentences(why, 230 if rej else 120) + '.') if why else ''} {opts}\n"
            f"https://github.com/{repo}/pull/{pr}\nmerge-ok PR #{pr} head {head}")

CHAT_SUFFIX = " (inspector chat)"           # owner_q.gate reads a chat answer back with this suffix (#803); qwin.chat_answer allows only the two options here

def plain_answer(a):
    """Pure (#1299): an answer without the read-back suffix of the inspector chat, so a chat OK equals OK."""
    for suf in (CHAT_SUFFIX, " (inspector chat, local)"):     # #2780: owner_q.gate marks a local chat record ", local"
        if a.endswith(suf): return a[:-len(suf)]
    return a

def chain(pr, head, carried):
    """Pure (#1784): the heads whose owner question counts for `head`: itself and, one by one, the head it was carried forward from
    (carried = {"pr:new head": "old head"}, written only by carry() after mechsync.pr_files_unchanged proved the PR's files are the same)."""
    out = [head]
    while len(out) < 20 and (o := (carried or {}).get(f"{pr}:{out[-1]}")) and o not in out and not _declined(pr, o): out.append(o)      # #4546: a declined head (no / not now) is never part of a later head's chain, so the new head gets its own card
    return out

def _declined(pr, head):
    """#4546: True when the owner's noted answer for exactly this head is a refusal. Never raises."""
    try:
        import owner_q as OQ
        r = (OQ._state().get("merge_answers") or {}).get(f"{pr}:{head}")
        return isinstance(r, dict) and OQ.refusal(r.get("answer"))
    except Exception: return False

def carry_map():
    try:
        import owner_q as OQ; m = OQ._state().get("merge_carry"); return m if isinstance(m, dict) else {}
    except Exception: return {}

def carry(pr, old, new):
    """(#1784) Record that `new` is `old` plus main only (the caller proved the PR files are unchanged): its merge-OK card/answer carries over
    and no new card is posted. Never an owner answer by itself: the answer must exist for `old`."""
    if not (re.fullmatch(r"[0-9a-f]{40}", old or "") and re.fullmatch(r"[0-9a-f]{40}", new or "")) or old == new: return False
    import owner_q as OQ
    s = OQ._state(); m = s.setdefault("merge_carry", {}); m[f"{pr}:{new}"] = old
    s["merge_carry"] = dict(list(m.items())[-200:]); OQ._save(s); return True

def card_heads(pr, qcs):
    """Pure (#3596): the heads PR `pr` has a merge-OK card for, newest card first (trusted question comments only; the marker, not the wording, says the head)."""
    out = []
    for c in reversed(list(trust.only(qcs or []))):
        m = mark_of(c.get("body"))
        if m and m[0] == int(pr) and m[1] not in out: out.append(m[1])
    return out

def auto_carry(pr, head, qcs, git, main_ref):
    """(#3596) The head moved by a merge that the runner did not make (a worker or resolver session merged main; carry() was only called by the runner's own
    mech_update, so the owner was asked again): when an earlier card's head is an ancestor of `head` and the PR's OWN diff is the same
    (mechsync.pr_diff_unchanged: main may have changed other lines, even in the same files), the card carries to `head`. No owner answer is invented: the
    answer must exist for the old head. git(args) -> (rc, out) runs in a checkout of the PR; True only when a carry was recorded now."""
    import mechsync
    if f"{pr}:{head}" in carry_map(): return False
    import owner_q as OQ
    for old in card_heads(pr, qcs):
        if old == head: return False       # this head has its own card
        if (n := noted(pr, old)) and OQ.refusal(n["answer"]): continue     # #4546: the owner declined (no / not now) that card: it never carries, the head gets its own new card
        try: same = mechsync.pr_diff_unchanged(git, old, head, main_ref)
        except Exception: same = False
        if same and carry(pr, old, head): return True
    return False

def harmless_path(path):
    """Pure (#4719): True for a file whose change keeps the owner's yes: a test file or a doc, and NOT a path of the approval rules, a gate file, settings, hooks, workflows,
    CLAUDE.md / FLOW.md, any .md under tools/ (an agent prompt, #4731), a privacy or owner area, or a name with a money / secret / key word (all of those ask the owner again)."""
    import approver
    p = (path or "").replace("\\", "/"); b = p.rsplit("/", 1)[-1]
    if approver.approval_path(p) or approver.moved_path(p) or approver.keep_word_path(p, False): return False
    if p.startswith((".github/", ".claude/", "tools/owner_scripts/")) or b in ("CLAUDE.md", "FLOW.md", "registry.json", "tiers.json") or b.startswith("config.") and b.endswith(".toml"): return False   # the runner's settings files (#1837: named by pattern, not read here)
    if "settings" in b.lower() or "permission" in p.lower(): return False
    if p.startswith(("docs/agents/", "docs/adr/", "docs/roles/")) or b in ("HOWTO.md", "GLOSSARY.md"): return False      # rule docs (the approval rules among them) ask again
    if "/" not in p or b.endswith("CLAUDE.md") or any(part.startswith(".") for part in p.split("/")): return False   # root rule files (ORCHESTRATOR.md, ...), any CLAUDE.md copy, hidden files
    if p.startswith("tools/") and b.endswith((".md", ".rst")): return False      # #4731: an .md under tools/ is an agent prompt (a rule), not a doc
    scenario = p.startswith("tools/runner/scenarios_5523/") and b.endswith(".py")      # #3557: a factory scenario is a test
    is_test = b.startswith("test_") or ".test." in b or scenario      # test infrastructure (run.sh, walk.js, other helpers in a tests/ folder) is code, not a test
    is_doc = p.startswith("docs/") or b.endswith((".md", ".rst"))
    return is_test or is_doc

CARRIED_LINE = "הועבר, שונו רק בדיקות"      # #4719: the one line the card gets (carried over, only tests changed); the console table shows it (owner_cards.day_table)

def _note_carried(pr, head, text):
    """#4719: remember the card line of a carried head (owner_q state `merge_carry_note`, shown on the card by the console); never raises."""
    try:
        import owner_q as OQ
        s = OQ._state(); m = s.setdefault("merge_carry_note", {}); m[f"{pr}:{head}"] = text; s["merge_carry_note"] = dict(list(m.items())[-200:]); OQ._save(s)
    except Exception: pass

def carry_note(pr):
    """#4719: the card line of the newest carried head of PR `pr` ('' when none); never raises."""
    try:
        import owner_q as OQ
        m = OQ._state().get("merge_carry_note") or {}
        return next((t for k, t in reversed(list(m.items())) if k.split(":")[0] == str(pr)), "")
    except Exception: return ""

def soft_carry(pr, head, qcs, git, main_ref, approved, green):
    """#4719 (owner yes 18 Dec): the owner's merge yes of an earlier head carries to `head` when the head differs only in tests / docs (mechsync.harmless_delta + harmless_path; a
    merge of main is no difference), the Opus approver approved THIS head (`approved()`: same scope, nothing new) and CI is green (`green()`). Anything else asks again as now.
    No owner answer is invented: the answer must exist for the old head. True only when a carry was recorded now."""
    import mechsync
    if f"{pr}:{head}" in carry_map(): return False
    for old in card_heads(pr, qcs):
        if old == head: return False
        try: same = mechsync.harmless_delta(git, old, head, main_ref, harmless_path)
        except Exception: same = False
        if not same or not approved() or not green(): continue
        if carry(pr, old, head): _note_carried(pr, head, CARRIED_LINE); return True
    return False

_TRIED = set()

def auto_carry_live(pr, head, qcs):
    """(#3596) auto_carry in the runner's own checkout of the PR's repo (fetch first; the old heads are fetched by sha). Never raises: False = nothing carried."""
    tried = (pr, head, tuple(card_heads(pr, qcs)))
    if tried in _TRIED: return False       # the gate reads this on every check: one try (and its git fetches) per head and set of cards
    _TRIED.add(tried)
    pending = []       # #4719: the approver or CI is not ready yet: a later check must try again (the head is not marked as tried)
    def _ready(f):
        try: r = f()
        except R.pr_rest.ChecksUnread as e: R.log_line(f"[merge-ok] PR #{pr}: the owner's yes is not carried now, the next check tries again: {e}"); r = False   # #5949
        (r or pending.append(1)); return r
    try:
        import runner as R
        root, err = R.mech_root()
        if not root: return False
        git = lambda a: R.run(["git", *a], cwd=root)
        git(["fetch", "-q", R.REMOTE, R.BRANCH])
        for h in [head] + card_heads(pr, qcs):
            if git(["cat-file", "-e", h + "^{commit}"])[0]: git(["fetch", "-q", R.REMOTE, h])
        main = f"{R.REMOTE}/{R.BRANCH}"
        if not auto_carry(pr, head, qcs, git, main):
            issues = R.pr_issues(R.pr_field(R.gh("pr", "view", str(pr), "--json", "body")[1], "body"))      # #4719: tests / docs only + approver same scope + green CI
            if not soft_carry(pr, head, qcs, git, main, lambda: _ready(lambda: R._approved_for(pr, head, issues)),
                              lambda: _ready(lambda: R.checks_green(R.read_checks(pr)))):
                if pending: _TRIED.discard(tried)
                return False
        old = chain(pr, head, carry_map())[1]
        try: import review_log; review_log.carry(pr, old, head, R.RUNS)       # like mech_update (#2644): the Opus review of the old head stays
        except Exception: pass
        return True
    except Exception: return False

def gate_open(pr, head, issues, ics_by_issue, qcs, answers, carried=None):
    """Pure: True when on EVERY issue of the PR the owner's LATEST answer to the merge-ok questions of exactly this head is 'מאשר מיזוג' (#5701: a yes and then 'not now', or any other words, is closed).
    ics_by_issue {n: comments of issue n}; qcs = the question comments; answers(n, ics, qcs) -> owner_q.gate (the answers to the questions about n)."""
    if not issues or not re.fullmatch(r"[0-9a-f]{40}", head or ""): return False
    mine = cards_of(pr, head, qcs, carried)
    if not mine: return False
    return all([plain_answer(a) for a in answers(n, ics_by_issue.get(n), mine)][-1:] == [OK] for n in issues)

def cards_of(pr, head, qcs, carried=None):
    """Pure: the merge-ok question comments of exactly this head (#1784: or of the head it was carried forward from)."""
    heads = chain(pr, head, carried)
    return [c for c in qcs or [] if (m := MARK_RE.search(c.get("body") or "")) and m[1] == str(pr) and m[2] in heads]

def note_answer(pr, head, answer, key="", via=""):
    """#3935: remember in the local owner_q state that the owner answered (yes, no or 'not now') the merge card of exactly this head, whatever happens to the card
    afterwards (retired by the runner before his console answer reached GitHub, relayed late): the head is never asked again until it changes. `key` = the card he answered.
    #4790: `via` = the channel of the answer (CONSOLE_VIA only = his own console login): owner_q.repost_lost reposts a lost record only on that proof."""
    import owner_q as OQ
    s = OQ._state(); m = s.setdefault("merge_answers", {}); k = f"{pr}:{head}"
    m.pop(k, None); m[k] = {"answer": answer, "key": key, "at": time.time(), **({"via": via} if via else {})}      # pop first: a re-answered head moves to the end, the cap below drops the oldest answer
    s["merge_answers"] = dict(list(m.items())[-200:]); OQ._save(s)

def noted(pr, head, skip=""):
    """#3935: the note_answer record of this head (or of the head it was carried from), None when there is none; a record of the card `skip` is left out. The record dict."""
    import owner_q as OQ
    m = OQ._state().get("merge_answers") or {}
    for h in chain(pr, head, carry_map()):
        r = m.get(f"{pr}:{h}")
        if isinstance(r, dict) and r.get("answer") and not (skip and r.get("key") == skip): return r
    return None

def noted_not_ok(pr, head):
    """#5701: True when the owner's noted answer to this head (his latest one, in any channel) is not the merge-OK: its GitHub record may still be queued behind an older yes."""
    n = noted(pr, head)
    return bool(n) and plain_option(plain_answer(n["answer"])) != OK

def last_refusal(pr):
    """#3952: the head of the owner's LATEST noted answer on PR `pr` when it is a 'no' / 'not now'; "" when that answer is another one; None with no noted answer."""
    try:
        import owner_q as OQ
        mine = [(k, r) for k, r in (OQ._state().get("merge_answers") or {}).items() if k.startswith(f"{pr}:") and isinstance(r, dict) and r.get("answer")]
        return (mine[-1][0].split(":", 1)[1] if OQ.refusal(mine[-1][1]["answer"]) else "") if mine else None
    except Exception: return None

def noted_refusals():
    """#3935: {'pr:head'} of the heads the owner answered 'no' / 'not now' (note_answer): the console and the 'card still open' reminder leave them alone."""
    try:
        import owner_q as OQ
        return {k for k, r in (OQ._state().get("merge_answers") or {}).items() if isinstance(r, dict) and OQ.refusal(r.get("answer"))}
    except Exception: return set()      # never raises: an unreadable record suppresses nothing

def answered_head(pr, head, issues, read=None, skip=""):
    """#3935: True when the owner already answered (yes, no or 'not now') a merge card of exactly this head (or the head it was carried from), in ANY channel: the local note
    (note_answer), an answer record / chat answer / reaction on GitHub, or an answer given elsewhere (console, chat) whose record is not on GitHub yet. A card the runner
    retired is no answer. `skip` = a card key to leave out (the open card a caller is about to replace or retire). None = unreadable (decide nothing, retry)."""
    import owner_q as OQ
    if noted(pr, head, skip): return True
    if not issues: return False        # no issue named: no answer record can be read (only the local note counted above)
    r = _reads(pr, head, issues, read)
    if r is None: return None
    ics, qcs, ans, local = r
    for c in cards_of(pr, head, qcs, carry_map()):
        m = OQ.KEY_RE.search(c.get("body") or "")
        if not m or m[1] == skip: continue
        if OQ.owner_reacted(c) or OQ.answered_elsewhere(m[1]) or m[1] in local or any(ans(n, ics.get(n), [c]) for n in issues): return True
    return False

def retire_duplicates(open_qs, mark, answered=None):
    """#3935: each OPEN merge-OK card whose head the owner already answered (a recorded answer on another card of the head, or the local note of an answer to a different card) or that is
    a second open card for the same PR head (the oldest stays) is marked done with `mark(key, text)`: the ANSWERED line with `retired:` only, NEVER an owner answer, so it leaves his list
    and the gate is untouched. `answered(pr, head, issues, skip) -> True|False|None` (default: answered_head; unreadable = keep the card). -> the retired keys."""
    answered = answered or (lambda pr, head, issues, skip: answered_head(pr, head, issues, skip=skip))
    out, seen = [], set()
    for q in open_qs or []:
        try:
            mk = mark_of(q.get("text")) if isinstance(q, dict) and isinstance(q.get("text"), str) and is_merge_ok(q["text"]) else None
            if not mk: continue
            why = "a second card for the same head" if mk in seen else ""
            seen.add(mk)
            if not why and (noted(mk[0], mk[1], q["key"]) or answered(mk[0], mk[1], q.get("gates"), q["key"]) is True): why = "the owner already answered this head"
            if why and mark(q["key"], f"retired: duplicate merge card, {why} (#3935)"): out.append(q["key"])
        except Exception as e:
            try: import owner_q as OQ; OQ._log(f"retire_duplicates {q.get('key')}: {type(e).__name__}: {e}")
            except Exception: pass
    return out

def standing_issues(records, now=None):
    """Pure (#4488): the issue numbers the owner named in his standing chat approvals. Only a record that is a dict, not revoked, with his quote (his words) counts, and only with the
    question it answered and an end date (`until`) that has not passed (#6493: an entry of before that rule opens nothing); anything else in the list is skipped, never raised on."""
    import owner_q as OQ
    now, out = time.time() if now is None else now, set()
    said = lambda r, k: isinstance(r.get(k), str) and r[k].strip()
    for r in records if isinstance(records, list) else []:
        if not isinstance(r, dict) or r.get("revoked") or not said(r, "quote") or not said(r, "question") or OQ._iso(r.get("until")) <= now: continue
        for n in r.get("issues") if isinstance(r.get("issues"), list) else []:
            if isinstance(n, bool): continue
            if isinstance(n, str) and n.strip().isdigit(): n = int(n.strip())
            if isinstance(n, int) and n > 0: out.add(n)
    return out

def standing_open(pr, head, issues, qcs, records):
    """Pure (#4488): True when the owner's standing chat approval names EVERY issue of the PR (a changed scope, e.g. a batch with one more member, is not covered) and no merge card was
    put up for this PR. #6493: once a card is up (any head, answered or not), only his answer on a card counts: the standing approval never replaces it."""
    if not issues or not re.fullmatch(r"[0-9a-f]{40}", head or "") or not set(issues) <= standing_issues(records): return False
    return not any(pr_card(pr, c) for c in qcs or [])

def card_put_up(pr):
    """#6493: a merge card of PR `pr` (any head) is in the local owner_q state: posted, or queued and not on GitHub yet."""
    import owner_q as OQ
    s = OQ._state()
    return any(k.startswith(f"{pr}:") for k in s.get("merge_ok") or {}) or any((mark_of(p.get("question")) or ("",))[0] == int(pr) for p in s.get("pending") or [])

def task_state(n):
    """#6493: 'open' | 'ended' | None (unreadable): a standing approval ends when its task closes. A task that was closed and opened again stays 'ended'. Never raises."""
    try:
        import runner as R
        rc, out = R.gh("api", f"repos/{R.cur_repo()}/issues/{int(n)}")
        d = json.loads(out) if rc == 0 else {}
        return None if d.get("state") not in ("open", "closed") else "open" if d["state"] == "open" and d.get("state_reason") != "reopened" else "ended"
    except Exception: return None
TASK_STATE = task_state          # tests swap in a fake (#6493)

def refused(n, ics, qs, answers):
    """Pure (#4523): True when the owner's LATEST answer on ANY ONE of the questions qs is a 'no' / 'not now' (owner_q.answer_kind; #5701: also a picked option that means no), each question read on its own:
    a later yes on another question never hides it. answers(n, ics, qcs) -> owner_q.gate."""
    import owner_q as OQ
    key = lambda c: m[1] if (m := OQ.KEY_RE.search(c.get("body") or "")) else ""
    return any((a := answers(n, ics, [c])) and OQ.answer_kind(a[-1], OQ.card_text(key(c))) == "no" for c in qs)

def pr_card(pr, c):
    """Pure: True for a merge-ok card of PR pr (any head)."""
    return bool((m := MARK_RE.search(c.get("body") or "")) and m[1] == str(pr))

def gated_on(n, pr, qcs):
    """Pure (#4523): the questions gated on issue n (`--gates n`) and every merge card of PR pr (any head, carried or not); a card marked not-a-gate is left out (owner_q.notgate_keys)."""
    import owner_q as OQ
    ng = OQ.notgate_keys(qcs)
    return [c for c in qcs or [] if (m := OQ.KEY_RE.search(c.get("body") or "")) and m[1] not in ng and (n in OQ.gates_of(c.get("body")) or pr_card(pr, c))]

def _reads(pr, head, issues, read):
    """(issues' comments, question comments, answers fn, local chat record) or None when unreadable; the one read behind gate_state and standing_state (#4523)."""
    import owner_q as OQ
    read = read or OQ.gate_read
    ics, qcs = {}, None
    for n in issues:
        i, q = read(n)
        if i is None or q is None: return None
        ics[n], qcs = i, q
    if f"{pr}:{head}" not in carry_map() and qcs: auto_carry_live(pr, head, qcs)      # #3596: a head moved by a session's own merge of main: carry when the PR's own diff is the same
    local = OQ.local_chat()      # #2780: the same local chat record as owner_q.merge_state (#2634): the GitHub record may still be queued
    return ics, qcs, (lambda n, i, q: OQ.gate(n, i, q, local)), local

def _standing(pr, head, issues, ics, qcs, ans, local, merged=False):
    """#4523: the ONE standing decision of gate_state and standing_state (runner.merge_block) -> 'open' | 'closed' | 'error' (unreadable: looked at again, no card for it).
    Open = standing_open (every issue named, no merge card put up for this PR), no owner 'no' / 'not now' as the latest answer of ANY question gated on an issue (each read on its
    own; #5701: nor any other words that are no approval), owner_q.merge_state over the questions none/open (an unanswered one still waits), and (#6493) every task still open and
    no change that only his card opens. `merged` = asked after the merge: the merge itself closed the task, so that is not looked at."""
    import owner_q as OQ
    if not standing_open(pr, head, issues, qcs, OQ.local_standing()) or card_put_up(pr): return "closed"
    if (gate := task_gated(issues)) is not False: return "error" if gate is None else "closed"      # #6529: such a task: only his answer on the card opens it
    for n in issues:
        if any(OQ.verdict(n, ics[n], [c], local) == "closed" for c in gated_on(n, pr, qcs)): return "closed"
        if OQ.merge_state(n, ics[n], qcs, local) not in ("none", "open"): return "closed"
    tasks = [] if merged else [TASK_STATE(n) for n in issues]
    if "ended" in tasks: return "closed"
    why = CARD_ONLY(pr)      # last: the one check that reads the PR's files
    return "closed" if why else "error" if why is None or None in tasks else "open"

def card_only(pr):
    """#6493: why the standing chat approval never opens PR `pr` (approver.card_only), '' = it may, None = its files could not be read. Never raises."""
    try:
        import runner as R, approver
        files, pt, state = R._approver_files_read(pr)
        return None if state == "failed" else approver.card_only(files, pt)
    except Exception: return None
CARD_ONLY = card_only          # tests swap in a fake (#6493)

def _manager_may(pr, head, issues, ics, qcs, local):
    """The manager may decide this PR only while no merge card of it (any head) was put up (then it is the owner's to answer) and no question of a task waits or was answered with anything but yes."""
    import owner_q as OQ
    if not issues or qcs is None: return False
    if card_put_up(pr) or any(pr_card(pr, c) for c in qcs) or cards_of(pr, head, qcs, carry_map()): return False
    if any(OQ.verdict(n, ics[n], [c], local) == "closed" for n in issues for c in gated_on(n, pr, qcs)): return False
    return all(OQ.merge_state(n, ics[n], qcs, local) in ("none", "open") for n in issues)

def manager_may(pr, head, issues):
    """_manager_may, read now; an unreadable gate = False (the card path reads it again itself)."""
    r = _reads(pr, head, issues, None)
    return bool(r) and not noted_not_ok(pr, head) and _manager_may(pr, head, issues, r[0], r[1], r[3])

def gate_state(pr, head, issues, read=None):
    """'open' | 'closed' | 'error' (unreadable): reads the questions issue and each issue of the PR (owner_q, retried like every gate read)."""
    r = gate_record(pr, head, issues, read)
    return r if r == "error" else "open" if r else "closed"

def gate_record(pr, head, issues, read=None, merged=False):
    """#6493: the owner's record that opens the merge gate of this head: {"how": "card", "key", "head" (the head that card asked about), "at"} | {"how": "standing", "at"} (#4488: his standing chat
    approval for these named tasks) | {"how": "manager", "kind", "at"} (the manager's own decision under his order of 30 Dec 2026, not his answer); None = closed, "error" = unreadable. `at` = epoch seconds, 0 = no readable time. No words of his. The ONE decision behind gate_state."""
    import owner_q as OQ
    r = _reads(pr, head, issues, read)
    if r is None: return "error"
    ics, qcs, ans, local = r
    if noted_not_ok(pr, head): return None      # #5701
    if gate_open(pr, head, issues, ics, qcs, ans, carry_map()):
        rows = [(a[0], OQ.KEY_RE.search(c["body"])[1], mark_of(c["body"])[1]) for n in issues for c in cards_of(pr, head, qcs, carry_map())
                for a in OQ.answer_rows(n, ics.get(n), [c], local) if plain_answer(a[1]) == OK]
        at, key, asked = max(rows, default=(0, "", head))
        return {"how": "card", "key": key, "head": asked, "at": at}
    st = _standing(pr, head, issues, ics, qcs, ans, local, merged)
    if st != "open":
        import manager_answer      # the manager's own decision (off without root's switch file); only this gate reads it, never as his answer
        d = manager_answer.approves(pr, head, issues, was=merged) if _manager_may(pr, head, issues, ics, qcs, local) else None
        return {"how": "manager", "kind": d["kind"], "at": d["at"]} if isinstance(d, dict) else "error" if "error" in (st, d) else None
    return {"how": "standing", "at": max((OQ._iso(x.get("at")) for x in OQ.local_standing() if standing_issues([x]) & set(issues)), default=0)}

def record_line(pr, head, rec):
    """Pure (#6493): the one line a merged PR gets: which record of the owner opened its gate, and when (Israel time)."""
    import israel_time
    if rec["how"] == "manager":
        return f"MANAGER-GATE: PR #{pr} head {short_head(head)} was approved by the manager alone (kind {rec['kind']}, the owner's order of 30 Dec 2026), {israel_time.fmt(rec['at'])}. This is not an answer of the owner."
    what = (f"his answer on merge card owner-q:{rec['key']}" + (f" (asked for head {short_head(rec['head'])}, only main was merged in since)" if rec["head"] != head else "")
            if rec["how"] == "card" else "his standing chat approval that names the task")
    return f"OWNER-GATE: PR #{pr} head {short_head(head)} was opened by {what}, given {israel_time.fmt(rec['at']) if rec['at'] else 'at an unknown time'}."

_CHANGED = {}      # #5685: (pr, head he answered on, head now) -> changed? (a fact about two commits: never read twice)

def changed_after_no(pr, head, issues, read=None):
    """#5685: True when the merge gate of an issue is closed ONLY by the owner's 'no' (e.g. to one option of a design question) and the PR's own work changed after that answer:
    `head` is new work he did not judge, so it gets one merge card. The gate itself stays closed until he says yes on that card. False: no such 'no', another question of his is still
    open (he has that card), he said 'not now' on this head's own card, or only main was merged in since. None = unreadable (decide nothing, ask again).
    An answer with no readable time counts as older than the work: a card, never a silent wait."""
    import json, owner_q as OQ, runner as R
    try:
        r = _reads(pr, head, issues, read)
        if r is None: return None
        ics, qcs, ans, local = r
        times = []
        for n in issues:
            if OQ.merge_state(n, ics[n], qcs, local, approver_ok=True, pr=pr, head=head) != "closed": continue
            got = OQ.answer_rows(n, ics[n], qcs, local)
            if not got or got[-1][2] != "no" or refused(n, ics[n], cards_of(pr, head, qcs, carry_map()), ans): return False
            waiting = {q["key"] for q in OQ.open_questions(qcs) if n in q["gates"] and not q.get("mark")}
            if any(OQ.KEY_RE.search(c.get("body") or "")[1] in waiting and not ans(n, ics[n], [c]) for c in gated_on(n, pr, qcs)): return False
            times.append(got[-1][0])
        if not times: return False
        if 0 in times: return True
        rc, out = R.gh("pr", "view", str(pr), "--json", "commits")
        if rc: return None
        rows = json.loads(out)["commits"]
        seen = [c["oid"] for c in rows if OQ._iso(c.get("committedDate")) <= max(times)]
        if not seen: return bool(rows)            # every commit is newer than his answer
        old = seen[-1]
        if old == head: return False
        k = (pr, old, head)
        if k not in _CHANGED:
            git = R._pr_git(pr)
            if any(git(["cat-file", "-e", h + "^{commit}"])[0] for h in (old, head)): return None
            _CHANGED[k] = not R.held_main_only_rule(git, old, head, f"{R.REMOTE}/{R.BRANCH}")
        return _CHANGED[k]
    except Exception: return None

AFTER_NO = "approved after his no"      # runner.approver_first_stuck's state (one of CARD_STUCK)
UNREAD = "unreadable now"               # #5685: runner.approver_first_stuck's state when the approval or changed_after_no could not be read: no card, no retire, no release; the next pass reads again
WHY_AFTER_NO = "העבודה השתנתה אחרי שענית ״לא״ על גרסה קודמת"

def after_no(pr, head, issues):
    """#5685: AFTER_NO when the Opus approver approved this head but the owner's 'no' to an older version holds the gate (changed_after_no), UNREAD when one of the two
    could not be read (never the same as '' = the approver works on this head), else ''. Never raises."""
    import runner as R
    try:
        ok = R._approved_for(pr, head, issues)
        if ok is not None and not ok: return ""
        new = changed_after_no(pr, head, issues) if ok else None
        return UNREAD if new is None else AFTER_NO if new else ""
    except Exception: return UNREAD

def no_card_yet(st, pr, unread=None):
    """#5685: True when approver_first_stuck's state `st` gives PR `pr` no owner card now (merge_ok_sweep); a failed read (UNREAD) puts the PR in the caller's `unread` list: never 'the approver has this head'."""
    import runner as R
    if st == UNREAD and unread is not None: unread.append(pr)
    return st not in R.CARD_STUCK

def refused_gate(pr, head, issues, read=None):
    """#4408: True when the owner's latest answer on a card gated on one of the issues is a 'no' / 'not now' (nothing to ask until the head moves); False when unreadable,
    and (#5685) when the work changed after his 'no' (or that is not readable now): that head gets a card."""
    r = _reads(pr, head, issues, read)
    if r is None: return False
    ics, qcs, ans, _ = r
    return any(refused(n, ics[n], gated_on(n, pr, qcs), ans) for n in issues) and changed_after_no(pr, head, issues, read) is False

def declined(pr, head, issues, read=None):
    """#3451: True when the owner's LATEST answer on a merge card of exactly this head (or the head it was carried from) is a 'no' / 'not now', on any issue of the PR
    (owner_q.refusal, each card read on its own: a later yes on another card never hides it). A new head has no such card, so it is a new question. Unreadable -> None (falsy: decide nothing; #3952: never read as 'no refusal')."""
    try:
        import owner_q as OQ
        if (n := noted(pr, head)) and OQ.refusal(n["answer"]): return True      # #3935: his answer was noted when it reached the runner, whatever became of the card
        r = _reads(pr, head, issues, read)
        if r is None: return None
        ics, qcs, ans, _local = r
        mine = cards_of(pr, head, qcs, carry_map())
        return bool(mine) and any(refused(n, ics[n], mine, ans) for n in issues)
    except Exception: return None

def answered_unclear(pr, head, issues, read=None):
    """#5701: True when his latest answer to this head's card is neither the merge-OK nor a clear no (any other words): it opened nothing, his clear answer is still wanted."""
    r = _reads(pr, head, issues, read)
    if r is None: return False
    ics, qcs, ans, _local = r
    last = [a[-1] for n in issues if (a := ans(n, ics[n], cards_of(pr, head, qcs, carry_map())))]
    return noted_not_ok(pr, head) or any(plain_answer(a) != OK for a in last)

def declined_card(ref, read=None):
    """#5406: the merge card the owner answered 'no' / 'not now' (#5701: or in unclear words), for a LATER yes of his in the chat (qwin._record): `ref` = its key, or the PR number / url (the PR's newest card).
    -> the card as an open-list entry {key, gates, text, window}; None when there is no such card, the head is no longer declined, or it cannot be read. It posts nothing."""
    try:
        import owner_q as OQ
        ref = (ref or "").strip().lstrip("#")
        if m := PR_URL_RE.search(ref): ref = m[2]
        for c in reversed(sorted(trust.only(OQ.question_comments() or []), key=lambda c: c.get("createdAt") or "")):      # newest first (archive issues come after the pinned one)
            body = c.get("body") or ""
            mk, k = mark_of(body), OQ.KEY_RE.search(body)
            if not (mk and k) or ref not in (k[1], str(mk[0])): continue
            gates = OQ.gates_of(body)
            if not gates or declined(mk[0], mk[1], gates, read) is not True and not answered_unclear(mk[0], mk[1], gates, read): return None
            text = (OQ._state().get("texts", {}).get(k[1]) or {}).get("text") or f"{PREFIX}: PR #{mk[0]}\nmerge-ok PR #{mk[0]} head {mk[1]}"
            return {"key": k[1], "gates": gates, "text": text, "window": f"#{gates[0]}"}
    except Exception: pass
    return None

def refused_card_head(pr, head, issues, read=None):
    """#3952: for a 'not now' with no local record: the older head of the newest ANSWERED merge card of PR `pr` when that answer is a 'no' / 'not now'; "" when it is not
    (or no older card is answered); None when unreadable (ask again later). The caller still proves that the head moved only by merges of main (mergegap.carry_not_now)."""
    try:
        import owner_q as OQ
        r = _reads(pr, head, issues, read)
        if r is None: return None
        ics, qcs, ans, _local = r
        for h in card_heads(pr, qcs):
            if h in chain(pr, head, carry_map()): continue
            mine = cards_of(pr, h, qcs)
            got = [a[-1] for n in issues for c in mine if (a := ans(n, ics[n], [c]))]
            if got: return h if any(OQ.refusal(a) for a in got) else ""
        return ""
    except Exception: return None

def standing_state(pr, head, issues, read=None):
    """#4523: 'open' only through the owner's standing chat approval (_standing); else 'closed'; 'error' when unreadable.
    The merge guard (runner.merge_block) asks this where owner_q.merge_state says CLOSED: ONE decision with gate_state."""
    r = _reads(pr, head, issues, read)
    if r is None: return "error"
    return "closed" if noted_not_ok(pr, head) else _standing(pr, head, issues, *r)

PR_URL_RE = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
CLOSED_BY_RUNNER = "closed by the runner: PR merged/closed/new head (#1619)"   # the ANSWERED text: never an owner answer

def stale_why(text, pr_state, pr_head):
    """Pure (#1619): why a merge-OK question is moot, '' while it is live. `text` = the question; pr_state/pr_head = the PR now
    (state OPEN|MERGED|CLOSED, headRefOid). Moot = the PR is merged or closed, or its head is no longer the head in the question's marker."""
    m = MARK_RE.search(text or "")
    if not m: return ""
    if (pr_state or "").upper() in ("MERGED", "CLOSED"): return f"PR #{m[1]} is {pr_state.lower()}"
    if pr_head and pr_head != m[2]: return f"PR #{m[1]} has a new head"
    return ""

def mark_of(text):
    """Pure (#1252): (pr, head) of the machine marker of a merge-ok question text, else None. The marker, not the wording, says which head it asks about."""
    m = MARK_RE.search(text or "")
    return (int(m[1]), m[2]) if m else None

URL_RE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")

_PASS = threading.local()   # #4587: .on = the dict of the retire pass running in THIS thread (pass_reads()); unset/None = every read is live, as before

@contextlib.contextmanager
def pass_reads():
    """#4587: inside this block pr_live reads each PR ONCE and keeps its body and labels, so approver_working of the same card needs no second `gh pr view`
    (the watchdog's retire pass asked 2 reads per open card per loop). Never used by the merge path or a chat answer: they call pr_live outside it."""
    prev = getattr(_PASS, "on", None); _PASS.on = {}
    try: yield
    finally: _PASS.on = prev

def pr_field(pr, field):
    """#4605: `gh pr view <pr> --json <field>` (field: 'comments' or 'body') -> the parsed dict, or None when unreadable. Inside pass_reads() each (repo, pr, field) is read ONCE
    (the repo is the runner's current PR repo, so two repos with the same PR number never mix); outside a pass every call reads live, nothing is kept."""
    import json, runner as R
    seen = getattr(_PASS, "on", None); key = ("field", R.cur_repo(), str(pr), field)
    if seen is not None and key in seen: return seen[key]
    r = R.gh("pr", "view", str(pr), "--json", field); rc, out = r[0], r[1]
    d = json.loads(out or "{}") if rc == 0 else None
    if seen is not None and d is not None: seen[key] = d
    return d

def prime_field(pr, field, d):
    """#5068: inside pass_reads() hand pr_field the already-read `d` ({field: ...}) of this PR (e.g. from the list snapshot), so it makes no `gh pr view`. Outside a pass: nothing."""
    import runner as R
    seen = getattr(_PASS, "on", None)
    if seen is not None and d is not None: seen[("field", R.cur_repo(), str(pr), field)] = d

def _open_pr(seen, pr):
    """#4745: the open PR `pr` of the runner's current repo from the pass's one list read (light fields only), or None (not in it, or the list was unreadable: the caller reads that PR itself)."""
    import json, runner as R
    key = ("open_list", R.cur_repo())
    if key not in seen:
        rc, out = R.gh("pr", "list", "--state", "open", "--limit", "100", "--json", "number,headRefOid,body,labels,mergeable")
        try: lst = json.loads(out) if rc == 0 and (out or "").strip() else None
        except ValueError: lst = None
        seen[key] = {str(d.get("number")): d for d in lst if isinstance(d, dict) and d.get("headRefOid")} if isinstance(lst, list) else None
    m = seen[key]
    return m.get(str(pr)) if m else None     # trade-off: the list's `mergeable` is often UNKNOWN, then #4417's conflict retire waits for a later pass (a weaker check, never a wrong retire)

def _pass_entry(d, mergeable):
    """The pass's one read of a PR: what approver_working and pr_conflicting need."""
    return {"body": d.get("body") or "", "labels": d.get("labels") or [], "_mergeable": mergeable}

def pr_live(pr, repo=None):
    """(state, head) of PR `pr` read from GitHub now: ('OPEN'|'MERGED'|'CLOSED', head sha), or None when it cannot be read (never a guess).
    `repo` names the PR's repo; None = the runner's current PR repo (`gh pr view`)."""
    import json, runner as R
    seen = getattr(_PASS, "on", None)
    here = not repo or repo == R.cur_repo()
    if seen is not None and here:                    # #4745: inside a pass the open-PR list is read ONCE per repo; an open PR in it needs no read of its own (a real card carries its repo URL: the current repo counts too)
        d = _open_pr(seen, pr)
        if d:
            m = d.get("mergeable")
            if repo: m = {"CONFLICTING": "dirty", "MERGEABLE": "clean"}.get(str(m).upper(), "unknown")     # pr_conflicting reads `mergeable_state` for a card with a repo
            seen[(repo or "", pr)] = _pass_entry(d, m)
            return ("OPEN", d["headRefOid"])
    try:
        if repo: rc, out = R.run(["gh", "api", f"repos/{repo}/pulls/{pr}"])
        else: rc, out = R.gh("pr", "view", str(pr), "--json", "state,headRefOid" + (",body,labels,mergeable" if seen is not None else ""))
        d = json.loads(out) if rc == 0 and (out or "").strip() else None
    except (ValueError, OSError): return None
    if not isinstance(d, dict): return None
    if repo: state = "MERGED" if d.get("merged") else (d.get("state") or "").upper(); head = (d.get("head") or {}).get("sha") or ""
    else: state, head = (d.get("state") or "").upper(), d.get("headRefOid") or ""
    if seen is not None and state and head: seen[(repo or "", pr)] = _pass_entry(d, d.get("mergeable_state" if repo else "mergeable"))
    return (state, head) if state and head else None

def stale_reason(live, head):
    """Pure (#1389): why a merge-ok question for `head` must not be asked / stay open: '' = still valid, None = the PR was unreadable (decide nothing, retry)."""
    if not isinstance(live, (tuple, list)) or len(live) != 2 or not all(isinstance(x, str) for x in live): return None     # #2560: a string/odd read = unreadable
    state, now = live
    if state != "OPEN": return f"PR is {state.lower()}"
    return "" if now == head else f"PR head moved to {now[:7]}"

def pr_conflicting(pr, repo=None):
    """(#4417) True when GitHub reports PR `pr` as conflicting with main, False when it reports it mergeable, None when unknown or unreadable (UNKNOWN changes nothing)."""
    import json, runner as R
    key = "mergeable_state" if repo else "mergeable"
    hit = (getattr(_PASS, "on", None) or {}).get((repo or "", pr))
    if hit is not None and "_mergeable" in hit: d = {key: hit["_mergeable"]}      # #4587: the retire pass's one read of this PR, no second read
    else:
        try:
            if repo: rc, out = R.run(["gh", "api", f"repos/{repo}/pulls/{pr}"])
            else: rc, out = R.gh("pr", "view", str(pr), "--json", "mergeable")
            d = json.loads(out) if rc == 0 and (out or "").strip() else None
        except (ValueError, OSError, TypeError): return None
    if not isinstance(d, dict): return None
    v = str(d.get(key) or "").upper()
    if repo and v: v = "CONFLICTING" if v == "DIRTY" else ("MERGEABLE" if v != "UNKNOWN" else "UNKNOWN")
    return True if v == "CONFLICTING" else (False if v == "MERGEABLE" else None)

def pending_stale(question, live=None):
    """(#1389) a queued merge-ok question: -> '' (post it), a reason (drop it) or None (unreadable: keep it queued). Not a merge-ok question -> ''."""
    mk = mark_of(question) if is_merge_ok(question) else None
    if not mk: return ""
    u = URL_RE.search(question or "")
    return stale_reason((live or pr_live)(mk[0], u[1] if u else None), mk[1])

def retire_stale(open_qs, live, mark, carried=None, rejected=None, escalate=None, rerouted=None, declined_head=None, conflicting=None, fixed=None, not_owners=None):
    """(#4417: `conflicting(pr, repo) -> True|False|None`: an open card whose PR conflicts with main is retired too; None/False changes nothing.) (#1389) each OPEN merge-ok question whose PR is merged/closed, or whose head is no longer the PR head, is marked done with `mark(key, text)`
    (the ANSWERED line only: no answer is recorded for the owner, the gate is untouched) and leaves the owner's list. An unreadable PR leaves it.
    #3015: `rejected(pr, head, issues) -> bool`: an approver REJECT for the card's head replaces the card that says PASS: `escalate(q, pr, head)` posts the deliberate card that says the
    approver rejected (#2644: never parked silently; the old one gets its ANSWERED line, never an owner answer). Without `escalate` it is only retired. A card that says the approver rejected stays.
    #4165: `declined_head(pr, head, issues)` -> bool: the owner already answered 'not now' on a card of this head, so an open duplicate is retired by itself (ANSWERED line only, no answer invented).
    #3295: `rerouted(pr, head, issues, repo=)` -> bool. live(pr, repo) -> (state, head)|None. -> the retired keys.
    #4850: `fixed(pr, head, issues)` -> bool (reject_to_fix): an open card that says the approver rejected, for a REJECT that went back to the worker, is retired.
    #5299: `not_owners(pr, head, issues, repo=)` -> bool: an open card that is no owner decision any more (card_allowed) is retired; the approver decides."""
    out = []
    for q in open_qs or []:
        if not isinstance(q, dict) or not isinstance(q.get("text"), str): continue      # #2560: a string where an object is expected: skip it, never raise
        try:
            mk = mark_of(q["text"]) if is_merge_ok(q["text"]) else None
            if not mk: continue
            u = URL_RE.search(q["text"])
            lv = live(mk[0], u[1] if u else None)
            why = stale_reason(lv, mk[1])
            if why is None: continue
            if not why:
                if conflicting and conflicting(mk[0], u[1] if u else None) is True:      # #4417: the owner cannot act on an OK for a PR that cannot merge
                    if mark(q["key"], "retired: PR conflicts with main (#4417)"): out.append(q["key"])
                    continue
                if declined_head and declined_head(mk[0], mk[1], q.get("gates")):      # #4165
                    if mark(q["key"], "retired: duplicate of a card he answered 'not now' for this head (#4165)"): out.append(q["key"])
                    continue
                if rerouted and rerouted(mk[0], mk[1], q.get("gates"), repo=u[1] if u else None):      # #3295; #4587: the card's repo (the in-pass read is keyed by it): a card of a kind that moved to the Opus approver while it waited: the approver decides, the card leaves the owner's list
                    if mark(q["key"], f"retired: rerouted to the Opus approver (#3295)"): out.append(q["key"])
                    continue
                if is_rejection(q["text"]) and fixed and fixed(mk[0], mk[1], q.get("gates")):      # #4850: an open rejection card whose REJECT is fixable went back to the worker
                    if mark(q["key"], f"retired: {REJECT_FIXED}"): out.append(q["key"])
                    continue
                if rejected and not is_rejection(q["text"]) and rejected(mk[0], mk[1], q.get("gates")):      # #3015: the card says PASS, the approver said REJECT
                    if (escalate(q, mk[0], mk[1]) if escalate else mark(q["key"], f"retired: the approver rejected head {mk[1][:7]} (#3015)")): out.append(q["key"])
                    continue
                if not_owners and not_owners(mk[0], mk[1], q.get("gates"), repo=u[1] if u else None):      # #5299
                    if mark(q["key"], f"retired: {NOT_HIS}"): out.append(q["key"])
                continue
            if lv[0] == "OPEN" and mk[1] in chain(mk[0], lv[1], carry_map() if carried is None else carried): continue      # #1784: carried forward (PR files unchanged): still the live question
            if mark(q["key"], f"retired: {why}"): out.append(q["key"])
        except Exception as e:
            try: import owner_q as OQ; OQ._log(f"retire_stale {q.get('key')}: {type(e).__name__}: {e}")
            except Exception: pass
    return out

def closed_stale(card, cs):
    """Pure (#1989): True when the runner closed this question comment as stale (an ANSWERED line with CLOSED_BY_RUNNER or `retired:` written by the App bot, trust.answer_ok #3913; never an owner answer).
    Such a card is gone from the owner's list, so it is not the carried card of a later head: ensure_item posts a fresh one."""
    import owner_q as OQ
    m = OQ.KEY_RE.search(card.get("body") or "")
    if not m: return False
    pat = re.compile(rf"(?m)^\s*ANSWERED owner-q:{m[1]}\s+(?:{re.escape(CLOSED_BY_RUNNER)}|retired:)")
    if any(pat.search(c.get("body") or "") for c in trust.only(cs) if trust.answer_ok(c)): return True     # #3913: only the App bot writes a closing line (trust.answer_ok), never the owner login
    return any(pat.search(x.get("text") or "") for x in OQ._state().get("pending_answers", []))     # a closing line still queued (post_or_queue) counts too

_POST_LOCK = globals().get("_POST_LOCK") or threading.Lock()      # #5690: survives a reload (a post may hold it)

@contextlib.contextmanager
def post_lock(wait_s=60.0):
    """#1957: ONE ask at a time across threads AND processes (the runner and the watchdog both post cards; key 9feb786d643d went out twice in one second).
    Taken around the check-then-post of ensure_item, so the second asker sees the first card. A lock file of a dead pid is taken over; after wait_s it goes on anyway."""
    import runner as R
    path = R.RUNS / "merge-ok-post.lock"; end = time.time() + wait_s
    with _POST_LOCK:
        got = False
        while True:
            try:
                R.RUNS.mkdir(exist_ok=True); fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, str(os.getpid()).encode()); os.close(fd); got = True; break
            except FileExistsError:
                try: pid = int(path.read_text(encoding="utf-8").strip())
                except (OSError, ValueError): pid = 0
                if pid == os.getpid() or not pid or not R.pid_alive(pid): path.unlink(missing_ok=True); continue
                if time.time() >= end: break
                time.sleep(0.1)
            except OSError: break
        try: yield
        finally:
            if got: path.unlink(missing_ok=True)

def old_head_cards(pr, head, cs, carried):
    """Pure (#1957): the OPEN merge-OK cards of PR `pr` that ask about another head than `head` (and are not its carried-forward ancestors) -> [(key, their head)]."""
    import owner_q as OQ
    keep = set(chain(pr, head, carried))
    out = []
    for q in OQ.open_questions(trust.only(cs)):
        mk = mark_of(q.get("text"))
        if mk and mk[0] == pr and mk[1] not in keep: out.append((q["key"], mk[1]))
    return out

def is_rejection(text):
    """Pure (#3500): True when `text` (a card's why, or a whole card) is the rejection card: it names the approver's rejection (the old wording too)."""
    return WHY_REJECTED in (text or "") or LEGACY_REJECTED in (text or "")

def plain_option(o):
    """Pure (#3500): an option of a card without the '(מומלץ)' mark: the answer that counts is the option's own text, never its position."""
    return re.sub(r"\s*" + re.escape(RECOMMENDED) + r"\s*$", "", (o or "").strip()).strip()

def rejection_why(reason=""):
    """Pure (#3500): the card's why for a rejected change: who rejected, then the approver's reason as ONE plain sentence ('' = no reason: the first part alone, nothing invented)."""
    r = re.sub(r"(\d)[.)]\s", r"\1 ", re.sub(r"\s+", " ", reason or "")).strip().rstrip(".!?").strip()
    r = whole_sentences(r, 170)
    return f"{WHY_REJECTED}: {r}" if r else WHY_REJECTED

def rejection_reason(pr, head, issues):
    """(#3500) the approver's reason for rejecting exactly this head, as one sentence, read from its own PR comment (found by the run's one-time code); '' when unreadable (never invented)."""
    try:
        import json, runner as R, approver
        code = R._approver_code(pr, head, [int(n) for n in issues or []])
        if not code and (old := R._approver_rcarry_of(pr, head, [int(n) for n in issues or []])): code = R._approver_code(pr, old, [int(n) for n in issues or []])      # #4962: a carried REJECT: the reason is the older head's
        if not code: return ""
        cs = json.loads(R.gh("pr", "view", str(pr), "--json", "comments")[1] or "{}").get("comments", [])
        return approver.reason_sentence(approver.approver_comment(code, cs, R._trusted))
    except Exception: return ""

def carried_reject_why(pr, head, issues):
    """(#5267) the rejection card's why when an OWNER-ONLY approver REJECT is carried to `head` (#4962: only main moved), else None."""
    import runner as R
    return rejection_why(rejection_reason(pr, head, issues)) if R._approver_rcarry_of(pr, head, [int(n) for n in issues]) else None

def verdict_passes(verdict):
    """Pure (#3015): True only for a PASS / PASS-NOTES (or the bare GREEN) verdict line. A FIX (also the pre-check FIX), PURPLE, empty or unknown text is no PASS."""
    import runner as R
    v = (verdict or "").strip()
    if v and not v.upper().startswith("VERDICT:"): v = "VERDICT: " + v
    return R.parse_verdict(v)[0] in ("pass", "notes")

def approver_rejected(pr, head, issues=None):
    """(#3015) True when the Opus approver this runner started posted REJECT for exactly this head. `issues` (the PR's issues, e.g. the card's gates) saves the
    PR-body read; the runner's approver state needs no GitHub read at all when no approver run was started for the head. Any unreadable input -> False (decide nothing)."""
    try:
        import json, runner as R
        if not issues: issues = R.pr_issues(((pr_field(pr, "body") or {}).get("body")) or "")
        return R.APPROVER_STUCK(pr, head, [int(n) for n in issues]) == "rejected"
    except Exception: return False

REJECT_FIXED = "the approver's REJECT went back to the worker as a fix, not to the owner (#4850)"

def reject_fix_text(head, body):
    """Pure (#4850): the PR comment that sends a fixable approver REJECT of `head` back to the worker: a `VERDICT: FIX head <sha7>: <reason>` line (resume_of -> fix,
    has_points -> a real point), then the approver's own words. Its FINDING lines become plain bullets and its code line is left out, so the
    review verdict rules (severity.normalize_verdict) never turn this FIX into a PASS-NOTES."""
    import approver, severity
    reason = approver.reason_sentence({"body": body}) or "the merge approver rejected this head"
    words = [l.strip() for l in (body or "").splitlines() if l.strip() and not approver.RE_APPROVE.search(l) and not severity.RE_OWNER_FLAG.match(l)
             and not re.match(r"[\s>*_`-]*(FINDING|VERDICT)\b", l, re.I) and l.strip() != "---" and "Generated by" not in l]
    words += [f"- [{f['level']}] {f['text']}" for f in severity.parse_findings(body)]
    return (f"VERDICT: FIX head {head[:7]}: {reason}\n\nThe merge approver (Opus) rejected head {head[:7]} and named no real secret or paid limit (OWNER-CARD), so it goes back to the worker "
            "as a fix round, not to the owner (#4850, #5299). Its words:\n" + "\n".join("> " + w for w in words))

def reject_to_fix(pr, head, issues=None, post=None):
    """#4850, #5299: True when the Opus approver this runner started REJECTED exactly this head (or an older head whose REJECT was carried to it) without `OWNER-CARD: secret-or-money`
    (severity.owner_card), whatever its OWNER-ONLY line says. Then its reason goes back to the worker as ONE `VERDICT: FIX` comment on the PR (once per head: marker
    .runs/<n>/approver_fix_<sha12>) and no owner card is made. False = no such REJECT (none, approved, a real secret or paid limit = the owner's card, unreadable, the post failed). Never raises."""
    try:
        import runner as R, approver, severity
        issues = [int(n) for n in issues or []]
        judged = R._approver_rcarry_of(pr, head, issues) or head
        code = R._approver_code(pr, judged, issues)
        if not code or not re.fullmatch(r"[0-9a-f]{40}", head or ""): return False
        mark = R._resume_file(issues[0] if issues else pr, f"approver_fix_{head[:12]}")
        if mark.exists(): return True
        cs = (pr_field(pr, "comments") or {}).get("comments")
        if not cs or approver.approval_state(pr, judged, cs, code, R._trusted) != "rejected": return False
        body = (approver.approver_comment(code, cs, R._trusted) or {}).get("body") or ""
        if severity.owner_card(body): return False
        text = R.redact(R.scrub.scrub(reject_fix_text(head, body)))
        if (post or (lambda t: R.gh("pr", "comment", str(pr), "--body", t)[0]))(text): return False
        mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(code, encoding="utf-8")
        try: import owner_q as OQ; OQ._log(f"merge-OK card for PR #{pr} head {head[:7]} not made: the approver's REJECT went back to the worker as a FIX (#4850, #5299)")
        except Exception: pass
        return True
    except Exception: return False
REJECT_FIX = reject_to_fix          # tests swap in a fake (#4850)

def approver_working(pr, head, issues=None, repo=None):
    """(#3295) True when this open card's PR is now an approver-first kind (the owner's card for it was removed) and the Opus approver works on exactly this head
    (not rejected, not stuck). Then the card is moot. Any unreadable input -> False (the card stays);
    None (falsy: the card stays too) when the approver state or his 'no' could not be read now (#5685, UNREAD): _ensure_locked then posts no new card either.
    #4587: inside pass_reads() the body and labels pr_live just read for this card's PR (`repo` = the card's repo, the same key pr_live stored it under) are used (no second `gh pr view`)."""
    try:
        import json, runner as R
        hit = (getattr(_PASS, "on", None) or {}).get((repo or "", pr))
        if hit is not None: d = {k: v for k, v in hit.items() if k != "_mergeable"}
        else:
            rc, out = R.gh("pr", "view", str(pr), "--json", "body,labels")
            if rc != 0: return False
            d = json.loads(out or "{}")
        if not issues: issues = R.pr_issues(d.get("body") or "")
        kind = R.APPROVER_FIRST(pr, d.get("labels") or [])
        if not kind or (kind == "owner-label" and not R._approver_code(pr, head, [int(n) for n in issues])): return False      # #5937: the PR's own labels miss a keep-owner on the issue: moot only while a run of ours works
        if (g := task_gated(issues)) or g is None: return None if g is None else False      # #6529: no approver decides it: the card stays
        st = R.approver_first_stuck(pr, head, [int(n) for n in issues])
        return None if st == UNREAD else st in ("", "not started")   # #3615: no approver PASS on this head and not rejected / silent: the card is moot (the sweep starts the approver)
    except Exception: return False

def log_verdict(pr, head, runs=None):
    """(#3015, #2943) the verdict line of the review_log row for EXACTLY (pr, head): a head that only merged main carries the PASS of the reviewed head there (review_log.carry),
    but no PR comment. 'VERDICT: PASS' / 'VERDICT: PASS-NOTES' when the LAST review row of this head is a pass, else '' (never invented)."""
    try:
        import review_log, runner as R
        last = [r for r in review_log.rows(runs or R.RUNS) if r.get("pr") == int(pr) and r.get("head") == head and r.get("kind") in ("review", "rereview")]
        return {"pass": "VERDICT: PASS", "notes": "VERDICT: PASS-NOTES"}.get(last[-1].get("verdict"), "") if last else ""
    except Exception: return ""

def post_refusal(pr, head, verdict, why, live, rejected, conflicting=None, issues=None):
    """(#3015) the ONE pre-check of every new card (ensure_item and reissue): '' = the card may be posted, a reason = it must not, None = the PR could not be read.
    The verdict must be PASS / PASS-NOTES; an approver REJECT stops it unless `why` is the deliberate rejection escalation; the PR must be open at `head` (read now).
    #4850: the rejection card is no card when the REJECT is fixable: REJECT_FIX sent it back to the worker as a FIX.
    #5299: last, no card at all for a change that is not the owner's to decide (CARD_ALLOWED)."""
    import runner as R
    if R.approver_cap_wait(pr, issues or ()): return R.APPROVER_CAP
    if not verdict_passes(verdict): return f"the verdict is not PASS ({(verdict or '')[:60]!r})"
    if why and is_rejection(why) and REJECT_FIX(pr, head, issues): return REJECT_FIXED
    if not (why and is_rejection(why)) and rejected(): return "the approver rejected this head"
    r = stale_reason(live(), head)
    if r == "" and conflicting is not None and conflicting() is True: return "PR conflicts with main (#4417)"      # no card for a PR GitHub reports as conflicting
    if r == "": return {True: "", False: NOT_HIS}.get(CARD_ALLOWED(pr, head, issues))
    return r

def open_card(pr, head, open_qs=None):
    """(#3015) True when an OPEN merge-OK card asks about exactly this PR head now (owner_q.open_list; None = it could not be read)."""
    import owner_q as OQ
    qs = OQ.open_list() if open_qs is None else open_qs
    if qs is None: return None
    return any(mark_of(q.get("text")) == (pr, head) or mark_of(q.get("en")) == (pr, head) for q in qs if isinstance(q, dict))

FINAL_FIELDS = "headRefOid,body,isDraft,mergeable,statusCheckRollup,comments,commits,files"

def not_final(pj, head, carried=""):
    """Pure (#4864): '' when PR `pj` (`gh pr view --json FINAL_FIELDS`) is final for a merge card on `head`, else the plain reason: the head moved, a draft,
    a conflict with main, a check not green (red, pending or none), the head's last verdict is no PASS / PASS-NOTES (a FIX after the PASS), a TEST: FAIL
    on the head, or no TEST: PASS where the review level needs the tester. `carried` = the head's PASS line from the review log (only main merged in, #2943)."""
    import runner as R, merge_rules, tester
    if not isinstance(pj, dict) or not pj.get("headRefOid"): return "the PR could not be read"
    if pj["headRefOid"] != head: return f"PR head moved to {pj['headRefOid'][:7]}"
    if pj.get("isDraft"): return "PR is a draft"
    if (pj.get("mergeable") or "").upper() == "CONFLICTING": return "PR conflicts with main"
    if not merge_rules.rollup_green(pj.get("statusCheckRollup")): return "CI is not all green on this head (red, pending or none)"
    info = R.pr_resume_info(pj)
    v = gate_verdict(info.get("verdict") or carried, R.pr_issues(pj.get("body")))      # #6529
    if not verdict_passes(v): return f"the head's last verdict is not PASS ({(v or 'none')[:60]!r}): a fix is pending"
    if tester.parse_result(info.get("test"))[0] == "fail": return "TEST: FAIL on this head"
    level = tester.effective_level(info.get("review"), "".join(f"diff --git a/{f.get('path')} b/{f.get('path')}\n" for f in pj.get("files") or []))
    if tester.needs_test(level) and tester.parse_result(info.get("test"))[0] != "pass": return "no TEST: PASS yet for a review level that needs the tester"
    return ""

def _final(pr, head):
    """#4864: one live read of the PR -> not_final ('' = final), None when unreadable (no card now, the next pass asks again). Never raises."""
    try:
        import json, runner as R
        rc, out = R.gh("pr", "view", str(pr), "--json", FINAL_FIELDS)
        pj = json.loads(out) if rc == 0 and (out or "").strip() else None
        if not isinstance(pj, dict): return None
        return not_final(pj, head, log_verdict(pr, head))
    except Exception: return None
FINAL = _final          # tests swap in a fake (#4864)

def ensure_item(pr, issues, head, title, verdict, repo, post=None, live=None, existing=None, retire=None, why=None, rejected=None, answered=None, conflicting=None, working=None):
    """Post the merge-ok question once per (PR, head). The caller calls this ONLY with a review PASS on `head` and green tests.
    #1252: nothing is posted when a question with the same PR and head marker already exists (open or answered, posted or queued), whatever its wording.
    #1389: nothing is posted unless the PR is open and its head is `head`, read now (`live`: () -> (state, head)|None; default reads GitHub).
    #3015: nothing is posted unless `verdict` (the latest verdict of THIS head) is a PASS / PASS-NOTES, and not for a head the approver rejected (`rejected`: () -> bool;
    default reads the approver state; a card whose `why` names the rejection is the deliberate escalation and is posted).
    -> the comment url when posted, '' when nothing is to be posted, None when something could not be read (retried by the caller's next pass)."""
    import owner_q as OQ
    if not issues: return None
    verdict = gate_verdict(verdict, issues)      # #6529
    if why is None: why = carried_reject_why(pr, head, issues)      # #5267: a carried REJECT: the sweep and the held head ask with no why, and this card is the only one the owner gets
    why_not = post_refusal(pr, head, verdict, why, live or (lambda: pr_live(pr, repo)), rejected or (lambda: approver_rejected(pr, head, issues)), conflicting or ((lambda: pr_conflicting(pr, repo)) if live is None else None), issues=issues)     # #2644: `why` is its own name, so the card's `why` reaches the card
    if why_not is None: return None
    if why_not: OQ._log(f"merge-OK question for PR #{pr} head {head[:7]} not posted: {why_not}"); return ""
    if why is None and (held := __import__("manager_answer").card_waits(pr, head, issues)) is not False: return held      # the manager decides first (at most 20 minutes a head), then the card
    if why is None and task_gated(issues): why = WHY_TASK           # #6529: the card says why it is his, not the area of its files
    with post_lock():                                               # #1957: check + post + record as ONE step: two asks at once post ONE card
        return _ensure_locked(pr, issues, head, title, verdict, repo, post, existing, retire, why, answered, working)

def _ensure_locked(pr, issues, head, title, verdict, repo, post, existing, retire, why=None, answered=None, working=None):
    import owner_q as OQ
    cs = existing() if callable(existing) else (OQ.question_comments() if existing is None else existing)
    if cs is None: return None
    mine = (pr, head)
    rec = f"{pr}:{head}"
    if f"{pr}:{head}" not in carry_map() and not any(mark_of(c.get("body")) == mine for c in trust.only(cs)): auto_carry_live(pr, head, cs)      # #3596
    olds = chain(pr, head, carry_map())[1:]
    if olds and any(mark_of(c.get("body")) == (pr, o) and not closed_stale(c, cs) for c in trust.only(cs) for o in olds): return ""     # #1784: PR files unchanged since the asked head: the card stays, none is re-posted
    gone, nret = cards_gone(pr, head, cs)     # #4004: every card of this head was retired by the runner (rerouted, stale) and the owner never answered it: it is off the owner's list, so it neither holds the record nor blocks a new card
    if noted(pr, head): return ""     # #3935: the owner answered this head (yes, no or 'not now'; a card the runner retired before his answer reached GitHub is no reason to ask again)
    if gone:                           # #3935: every card of this head was retired: but an answer record he gave on one of them is still his answer
        a = (answered or (lambda: answered_head(pr, head, issues)))()
        if a is None: return None
        if a: return ""
        w = (working or (lambda: approver_working(pr, head, issues) if post is None else False))()      # #4963: the cards were retired as 'rerouted to the Opus approver' (retire_stale) and the approver still works on / has approved this head: a new card would be retired again by the next owner_q pass and posted again by the next sweep (35 posts for one head on 20 Dec)
        if w is None: return None      # #5685: unreadable now: the next pass reads again
        if w: OQ._log(f"merge-OK card for PR #{pr} head {head[:7]} not re-posted: the Opus approver works on this head, its earlier cards were retired (#4963)"); return ""
    mine_cs = [c for c in trust.only(cs) if mark_of(c.get("body")) == mine]
    known = None if gone else (OQ._state().get("merge_ok") or {}).get(rec)   # #1664: the local record of this head: a second post (other title, verdict or caller) returns the first card
    if known: return known
    if (mine_cs and not gone) or any(mark_of(p.get("question")) == mine for p in OQ._state().get("pending", [])): return ""
    for key, oh in old_head_cards(pr, head, cs, carry_map()):       # #1957: the head moved: the card of the old head leaves the list now (an answer to it never counts), ONE card stays: this head's
        try: (retire or (lambda k, t: OQ.mark_answered(k, t)))(key, f"retired: PR #{pr} has a new head")
        except Exception: pass
    after = why == WHY_AFTER_NO
    if (why is None or after) and post is None:                     # #2644: the card names the area; #3737: and says in plain Hebrew what the change does
        state, area, plain = card_info(pr)
        if state == "failed": _read_failed(pr, head, state); return None      # #4242: a failed read is no reason to ask the owner: nothing is recorded, the next pass reads again
        _read_ok(pr, head)
        why_text = ". ".join(x for x in (WHY_AFTER_NO, area) if x) if after or changed_after_no(pr, head, issues) else area      # #5685: the card says why he is asked after a 'no', and why this kind of PR is his
    else: why_text, plain = (why or ""), (card_plain(pr, repo) if post is None else "")
    if post is None:                                                # #4864: a NEW card only for a final PR (PASS on this head, all checks green, no FIX or failed test after it); read only here, after every early return and the file-list read
        fin = FINAL(pr, head)
        if fin is None: return None
        if fin: OQ._log(f"merge-OK card for PR #{pr} head {head[:7]} not made: not final: {fin}"); return ""
    text = question(pr, head, title, verdict, repo, why_text, plain=plain)
    if gone: text += f"\n(card re-posted after the retired one, #{nret})"     # #4004: same text = same key = owner_q._post answers '' (key already in `posted`): a re-posted card needs a new key
    r = (post or OQ.post)(f"#{issues[0]}", text, gates=tuple(issues), keep="merge-system")
    if r is not None:                                               # posted or queued: remember it so no other wording or caller asks again
        s = OQ._state(); s.setdefault("merge_ok", {})[rec] = r or "posted"; s["merge_ok"] = dict(list(s["merge_ok"].items())[-200:]); OQ._save(s)
    return r

def owner_answered_line(key, cs):
    """Pure (#4165): True when the questions issue holds the owner's own answer for card `key`: an `ANSWERED owner-q:<key> <answer>` line (the layout the runner writes, owner_q.mark_answered)
    whose text is one of the card's two answers (OK / LATER). The runner's closing lines (`retired:`, CLOSED_BY_RUNNER, a bare marker) are never an owner answer."""
    pat = re.compile(rf"(?m)^\s*ANSWERED owner-q:{re.escape(key)}\s+(?:{re.escape(OK)}|{re.escape(LATER)})")
    return any(pat.search(c.get("body") or "") for c in trust.only(cs or []))

def cards_gone(pr, head, cs):
    """Pure-ish (#4004): (True, n) when this head has n >= 1 cards and EVERY one was retired by the runner (closed_stale: an ANSWERED line with CLOSED_BY_RUNNER / `retired:`)
    and none was answered by the owner (a thumbs-up/down reaction, or an answer in the console / chat not yet written to GitHub): such a head has no card on the owner's list.
    An owner decline is never 'gone': it is never reopened. (False, 0) otherwise, also when `cs` is unreadable."""
    import owner_q as OQ
    mine = [c for c in trust.only(cs or []) if mark_of(c.get("body")) == (pr, head)]
    if not mine: return False, 0
    for c in mine:
        m = OQ.KEY_RE.search(c.get("body") or "")
        if not m or not closed_stale(c, cs) or OQ.owner_reacted(c) or OQ.answered_elsewhere(m[1]) or m[1] in OQ.local_chat() or owner_answered_line(m[1], cs): return False, 0     # #4165: his answer (an ANSWERED line with his text) stays his answer after the runner retired the card
    return True, len(mine)

def recorded(pr, head, cs=None):
    """(#1816) True when a card for this PR head was already asked (the local record ensure_item keeps in the owner_q state file).
    #4004: a record whose every card the runner retired (off the owner's list, never answered by him) does not count: the head needs a new card.
    `cs` = the question comments (read now when None); unreadable = the record stands."""
    import owner_q as OQ
    if not (OQ._state().get("merge_ok") or {}).get(f"{pr}:{head}"): return False
    if cs is None:
        try: cs = OQ.question_comments()
        except Exception: cs = None
    return not cards_gone(pr, head, cs)[0]


# ---- #2869: the owner console merge card: refusals and receipts (the answer path is the console card only) ----
CONSOLE_VIA = ("console", "chat-card")      # the owner's own console login: the page (his session) or the card in the Claude chat (OAuth + one-time code)
VIA_SINCE = 1797732424.0                    # #4882: 2026-12-20 02:07 UTC, when note_answer began keeping `via` (#4792 merged); a note with no via written after it is a relayed answer
WHY_RELAY = "התשובה לא הגיעה מהקונסולה של הבעלים ולכן לא נספרה"
WHY_MOVED = "הגרסה השתנתה אחרי הכרטיס; כרטיס חדש יישלח אחרי שהגרסה החדשה נבדקת"
WHY_CLOSED = "ה-PR נסגר"

def card_refusal(via, live, head):
    """Pure (#2869): why an answer to the merge card of `head` must not count, '' = it counts, None = the PR could not be read (decide nothing, retry).
    via = how D1 says the answer came; live = (state, head) of the PR now or None. Only the owner's console (CONSOLE_VIA) counts; a relayed answer never does."""
    if via not in CONSOLE_VIA: return WHY_RELAY
    if not isinstance(live, (tuple, list)) or len(live) != 2 or not all(isinstance(x, str) for x in live): return None
    state, now = live
    if state.upper() == "MERGED": return ""             # already merged: nothing to refuse, the receipt says merged
    if state.upper() != "OPEN": return WHY_CLOSED
    return "" if now == head else WHY_MOVED

def forget(pr, head):
    """#2869: drop the local record that this head was asked, so the next sweep may ask it again (used only when the answer was refused as relayed)."""
    import owner_q as OQ
    s = OQ._state(); m = s.get("merge_ok") or {}
    if m.pop(f"{pr}:{head}", None) is not None: s["merge_ok"] = m; OQ._save(s); return True
    return False

def receipt_for(answer, live, head):
    """Pure (#2869): the receipt after an accepted OK tap: ('merged', short head) once the PR is merged, ('refused', why) when it closed or its head moved, None while it waits.
    A 'not now' tap has no receipt (nothing is merged, nothing is refused)."""
    if answer != OK or not isinstance(live, (tuple, list)) or len(live) != 2: return None
    state, now = live
    if (state or "").upper() == "MERGED": return ("merged", short_head(head))
    if (state or "").upper() == "CLOSED": return ("refused", WHY_CLOSED)
    if (state or "").upper() == "OPEN" and now != head: return ("refused", WHY_MOVED)
    return None


def reissue(key, pr, head, title, verdict, repo, live=None, why="", gh=None, issues=None, rejected=None, answered=None, conflicting=None):
    """#3015: the safe way to replace an open card for the SAME head (old wording, or the approver rejected it: why=WHY_REJECTED): the same pre-check as ensure_item (post_refusal),
    then owner_q.replace (the old card is retired with an ANSWERED line, never an owner answer; the new text is a merge card and keeps its gates).
    -> (the new card url, '') or (None, why nothing was done)."""
    import owner_q as OQ
    why_not = post_refusal(pr, head, verdict, why, live or (lambda: pr_live(pr, repo)), rejected or (lambda: approver_rejected(pr, head, issues)), conflicting or ((lambda: pr_conflicting(pr, repo)) if live is None else None), issues=issues)
    if why_not is None: return None, "the PR could not be read"
    if why_not: return None, why_not
    a = (answered or (lambda: answered_head(pr, head, issues)))()      # #3935: a head the owner answered gets no replacement card (no skip: an answer still being relayed to the card being replaced counts)
    if a is None: return None, "the owner's answers could not be read"
    if a: return None, "the owner already answered this head"
    r, err = OQ.replace(key, question(pr, head, title, verdict, repo, why or "", plain=card_plain(pr, repo) if gh is None else ""), gh=gh)
    if r:
        s = OQ._state(); s.setdefault("merge_ok", {})[f"{pr}:{head}"] = r if isinstance(r, str) else "posted"; OQ._save(s)
    return (r or None), err

FIRST_LINE_RE = re.compile(r"PR #(\d+) - (.*?)\. (?:בדיקה עצמאית|" + REVIEW_NAME + r"): (.*?)\. בדיקות", re.S)      # #3500: the cards posted before the rename say 'בדיקה עצמאית' 

def escalate_rejected(q, pr, head, gh=None, live=None, answered=None):
    """(#3015, #2644) the approver rejected the head of the open card `q`: replace it with the deliberate card that SAYS so (the owner decides, never parked silently).
    Title, verdict and repo are read back from the old card's own first line and link. -> the new card url, or None (nothing done: unreadable text, no PASS, PR moved)."""
    if REJECT_FIX(pr, head, q.get("gates")):                       # #4850: a fixable REJECT went back to the worker as a FIX: the PASS card leaves the owner's list, no rejection card
        import owner_q as OQ
        return OQ.mark_answered(q["key"], f"retired: {REJECT_FIXED}", gh) or None
    text = re.sub(r"^\s*QUESTION:\s*", "", q.get("text") or "")
    m = FIRST_LINE_RE.search(text.split("\n")[0])
    if not m or m[1] != str(pr): return None
    u = URL_RE.search(text)
    if u: repo = u[1]
    else:
        import runner as R; repo = R.cur_repo()
    return reissue(q["key"], pr, head, m[2], "VERDICT: " + m[3], repo, live=live, why=rejection_why(rejection_reason(pr, head, q.get("gates"))), gh=gh, issues=q.get("gates"), answered=answered)[0]

def escalate_head(pr, issues, head, title, verdict, repo, post=None, live=None, answered=None, conflicting=None):
    """(#3015) a rejected head with NO open card (the merge-gap watchdog found none): post the deliberate card that says the approver rejected, once (owner_q de-dups the same text).
    -> the card url, '' when nothing is to be posted (a card is open, no PASS, the PR moved), None when something could not be read."""
    import owner_q as OQ
    if not issues: return None
    why = rejection_why(rejection_reason(pr, head, issues))      # #3500: the approver's reason on the card
    why_not = post_refusal(pr, head, verdict, why, live or (lambda: pr_live(pr, repo)), lambda: False, conflicting or ((lambda: pr_conflicting(pr, repo)) if live is None else None), issues=issues)
    if why_not is None: return None
    if why_not: return ""
    with post_lock():
        oc = open_card(pr, head)
        if oc is None: return None
        if oc: return ""
        a = (answered or (lambda: answered_head(pr, head, issues)))()       # #3935: an ANSWERED card is not an open one: the owner's answer to this head still counts
        if a is None: return None
        if a: return ""
        r = (post or OQ.post)(f"#{issues[0]}", question(pr, head, title, verdict, repo, why, plain=card_plain(pr, repo) if post is None else ""), gates=tuple(issues))
        if r is not None: s = OQ._state(); s.setdefault("merge_ok", {})[f"{pr}:{head}"] = r or "posted"; OQ._save(s)
        return r
