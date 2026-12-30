"""#3675 review severity part 2 (+ #3676 part 3: machine-checked evidence, see the end of this file): ONE machine-read 1-5 rubric for the reviewer and the approver, a security exception with a second reviewer,
levels 3-5 never get a round of their own, bounded follow-ups, a frozen review scope from round 2 and fingerprinted repeat findings.
Plain pure functions, no model, never raise on a bad comment. Wiring: runner.review_colours / severity_round / post_followup, remote.verdict_from,
approver.prompt + approval_state, rereview.RULES. Test: tools/runner/test_severity.py.

The rubric (one for both gates): 1 must-fix, 2 high, 3 medium, 4 low, 5 cosmetic. Only 1-2 block.
A finding is ONE line in the review comment:
    FINDING: <1-5> [<kind>] @<file:line> <text> [input: <x> effect: <y>] [evidence: <z>] [test: <t>]
kind = code (default) | security | data-loss | secrets | migration | acceptance (#3676: an unmet Acceptance point).
A level 1-2 finding may carry `repro: <command>` (#3676): a test of the repo that must FAIL on the PR head."""
import hashlib, json, os, re
from pathlib import Path

LEVELS = {1: "must-fix", 2: "high", 3: "medium", 4: "low", 5: "cosmetic"}
BLOCKING = (1, 2)
SECURITY_KINDS = ("security", "data-loss", "secrets", "migration")
ACCEPTANCE = "acceptance"
FOLLOWUP_LIMIT = 20                       # open follow-up issues; above it levels 4-5 are only logged on the PR (config key followup_limit)
FOLLOWUP_LABEL = "followup"
FOLLOWUP_TITLE = "Follow-up from PR #"    # the old one-issue-per-PR title: still recognised, never filed again (#4312)
FOLLOWUP_ROLL = "Follow-up ("             # #4312: ONE rolling issue per area: "Follow-up (runner): rolling list of leftover findings"
FOLLOWUP_BODY_MAX = 65000                  # #5340: GitHub refuses a body over 65536 characters: a fuller rolling issue gets a successor
FOLLOWUP_DAYS = 7                         # a finding this old that was never started is dropped by the daily cleanup
FP_TOKEN = re.compile(r"\bfp:([0-9a-f]{8})\b")

RUBRIC_S = ("Names of the five levels (#4347): S1 blocker (broken build, data loss, security, kid-facing break), S2 wrong behaviour (wrong behaviour, a spec miss, a failing or missing test), "
            "S3 should-fix (real, nothing breaks), S4 minor, S5 nit (cosmetic). S1 = level 1 ... S5 = level 5; the machine-read line stays `FINDING: <1-5> ...`.")

RUBRIC_TEXT = (
    "ONE severity rubric (#3675), machine-read: every finding is ONE line `FINDING: <1-5> [<kind>] @<file:line> <text>` with 1 = must-fix, 2 = high, 3 = medium, 4 = low, "
    "5 = cosmetic; kind = code (default), security, data-loss, secrets, migration or acceptance. Only levels 1 and 2 block (`VERDICT: FIX`); 3-5 never block, never cause a REJECT "
    "and never get a fix round of their own (the runner files them as one follow-up). A security, data-loss, secrets or irreversible-migration finding at level 1-2 blocks "
    "WITHOUT a test only when it states a concrete path in its own text: `@file:line`, `input: <what goes in>` and `effect: <what happens>`; without that path it needs a failing test "
    "(`test: <name>`) or it counts as level 3. A second reviewer then confirms or downgrades it in one run. The `VERDICT:` line must agree with the findings "
    "(any level 1-2 finding = FIX with those points; none = PASS or PASS-NOTES with the 3-5 notes). "
    "Machine-checked evidence (#3676): a level 1-2 finding blocks only when it ends with `repro: <path>`, the path of ONE test file of the repo (a python tool test tools/<dir>/test_<name>.py "
    "or a game node test oren2/tests/<name>.test.js, nothing else) that fails on the PR head; the runner runs it there: it fails = confirmed, it passes or cannot run = the finding drops to level 3. An unmet Acceptance point is `[acceptance] @file:line` "   # game-tree-ok: message text only
    "(the line where it is unmet); without a file and line it is not accepted and counts as level 3.")      # #4347: RUBRIC_S (the S1-S5 names) is added by hygiene_hooks.review_lines only while `severity-levels` is on

_FIND = re.compile(r"^\s*(?:[-*•]\s*)?FINDING:\s*([1-5])\b\s*(?:\[([a-z-]+)\])?\s*(?:@(\S+?:\d+(?:-\d+)?))?\s*(.*)$", re.I)
_PATH = re.compile(r"\S+:\d+")

def _norm(text):
    """The words of a finding without line numbers, digits and case, so the same point worded the same way after a fix matches."""
    t = re.sub(r"\b(input|effect|evidence|test|repro)\s*:.*$", "", text or "", flags=re.I)
    return " ".join(re.sub(r"[^a-z֐-׿ ]+", " ", t.lower()).split())

def fingerprint(f):
    """8 hex: file (no line) + kind + normalised text. The same point back after a fix gets the same fingerprint."""
    file = (f.get("where") or "").rsplit(":", 1)[0]
    return hashlib.sha1(f"{file}|{f.get('kind') or 'code'}|{_norm(f.get('text'))}".encode("utf-8")).hexdigest()[:8]

def _field(text, name):
    m = re.search(rf"\b{name}\s*:\s*(.+?)(?=\s+\b(?:input|effect|evidence|test|repro)\s*:|$)", text or "", re.I)
    return m.group(1).strip() if m else ""

def parse_findings(text):
    """Every `FINDING:` line of a review comment -> [{level, kind, where, text, input, effect, evidence, test, fp}], in order."""
    out = []
    for line in (text or "").splitlines():
        m = _FIND.match(line)
        if not m: continue
        kind = (m.group(2) or "code").lower()
        body = m.group(4).strip()
        f = {"level": int(m.group(1)), "kind": kind if kind in ("code", ACCEPTANCE) + SECURITY_KINDS else "code", "where": m.group(3) or "", "text": body,
             "input": _field(body, "input"), "effect": _field(body, "effect"), "evidence": _field(body, "evidence"), "test": _field(body, "test"), "repro": _field(body, "repro")}
        f["fp"] = fingerprint(f)
        out.append(f)
    return out

def concrete_path(f):
    """A security-exception finding states a concrete path: file:line, an input and an effect."""
    return bool(_PATH.fullmatch(f.get("where") or "") and f.get("input") and f.get("effect"))

def security_exception(f):
    """A security-kind finding at level 1-2 that blocks WITHOUT a test (it states a concrete path)."""
    return f["kind"] in SECURITY_KINDS and f["level"] in BLOCKING and concrete_path(f)

def effective(f):
    """The finding as the gate sees it: a security-kind 1-2 with neither a concrete path nor a test counts as level 3 (a note, never a block)."""
    if f["kind"] in SECURITY_KINDS and f["level"] in BLOCKING and not concrete_path(f) and not f.get("test") and not f.get("repro"):
        return {**f, "level": 3, "downgraded": "security finding without a concrete path or a test"}
    if f["kind"] == ACCEPTANCE and f["level"] in BLOCKING and not _PATH.fullmatch(f.get("where") or ""):
        return {**f, "level": 3, "downgraded": "unmet Acceptance without a file and line (#3676)"}
    return f

def blockers(findings, second=None):
    """The findings that block: effective level 1-2. A security-exception blocker is dropped when the second reviewer downgraded it (second = parse_second())."""
    out = []
    for f in findings or []:
        e = effective(f)
        if e["level"] not in BLOCKING: continue
        s = (second or {}).get(e["fp"])
        if s and security_exception(e) and s != "confirm": continue      # DOWNGRADE n: not a blocker any more
        out.append(e)
    return out

def needs_second(findings):
    """The security-exception blockers that need the second reviewer's run (one run for all of them)."""
    return [effective(f) for f in findings or [] if security_exception(effective(f))]

def rest_post(repo, number, name="<file>"):
    """#6463: the post command of a CLOUD session: REST, since `gh pr|issue comment` needs GraphQL and a cloud session refuses it (HTTP 403)."""
    return f"gh api repos/{repo}/issues/{number}/comments -F body=@{name}"

def post_how(post):
    """#6256: how a cloud reviewer posts its comment, in the one shape the command guard lets through (a refused post is a lost review)."""
    return (f"`{post.replace('<file>', '/FULL/PATH/review.md')}` (first write the comment file with the Write tool, never with a shell command: in your scratch dir, outside the repo, "
            "name ending in .md. Then run this command alone, the path written out in full in place of /FULL/PATH: no variable, no cd, no chain, no inline text, no other flag. "
            "The command guard can refuse other shapes)")

def stuck_how(n, pr, repo):
    """#6463: a cloud reviewer whose post is refused reports it the same file way. Near the end of the prompt, so the launch length cap keeps it."""
    return (" If that comment cannot be posted (a refused or failed command), do not put the verdict anywhere else and try no other shape: "
            f"with the Write tool put the one line `RESULT: STUCK review of PR #{pr}: <why>` in a new .md file in your scratch dir, "
            f"run `{rest_post(repo, n, '/FULL/PATH/stuck.md')}` alone (that path written out in full) and stop. "
            "<why> says in words which shape was refused; never quote the command.")

def _report(post):
    """How the answer reaches the runner: a cloud run posts ONE PR comment (the runner waits for it); a local run just ends with it."""
    return (f" Then post ONE comment on the PR ({post_how(post)}) with those lines: the runner reads ONLY that comment." if post
            else " Your final message is read by the runner.")

def second_prompt(pr, repo, found, post=""):
    """The task of the second reviewer: confirm or downgrade each security finding in ONE run (read-only). post = the `rest_post` command of a cloud
    run (the runner reads ONLY that comment); empty = a local run whose final message is read."""
    where = ", post nothing" if not post else ""
    lines = "\n".join(f"- fp:{f['fp']} level {f['level']} [{f['kind']}] @{f['where']} {f['text']}" for f in found)
    return (f"You are the SECOND reviewer (#3675) of PR #{pr} in {repo}: read-only, change nothing{where}. The first reviewer raised these security / data-loss / secrets / migration "
            f"blockers, each with a concrete path:\n{lines}\nFor each, read the code at that file:line and check that the stated input really causes the stated effect. "
            "Answer with ONE line per finding, and nothing else besides a short reason after it: `SECOND: CONFIRM fp:<id>` (the path is real, it blocks) or "
            "`SECOND: DOWNGRADE fp:<id> <3|4|5>` (the path is not real or harmless: it no longer blocks). Final line: `VERDICT: FIX <the confirmed points>` when you confirm any, "
            "else `VERDICT: PASS-NOTES downgraded: <what>` (a PASS on the head would hide the first review's blocker)." + _report(post))

def parse_second(text):
    """`SECOND: CONFIRM fp:x` / `SECOND: DOWNGRADE fp:x 4` lines -> {fp: 'confirm' | 'downgrade'}. A finding the second run does not mention stays a blocker."""
    out = {}
    for m in re.finditer(r"^\s*SECOND:\s*(CONFIRM|DOWNGRADE)\s+fp:([0-9a-f]{8})", text or "", re.I | re.M):
        out[m.group(2)] = m.group(1).lower()
    return out

def points(bl):
    """The fix points of the blockers, one line each (for the worker and `VERDICT: FIX`)."""
    return "; ".join(f"[{f['level']}{'/' + f['kind'] if f['kind'] != 'code' else ''}] {('@' + f['where'] + ' ') if f['where'] else ''}{f['text']}".strip() for f in bl)

def normalize_verdict(line, body, second=None):
    """The VERDICT line agrees with the findings of the comment: levels 3-5 never cause a REJECT or a fix round (a FIX whose findings are all 3-5 becomes
    PASS-NOTES); a level 1-2 finding makes the verdict FIX with those points. No FINDING line = the line stays as it is (an older comment)."""
    findings = parse_findings(body)
    if not findings or not (line or "").strip().upper().startswith("VERDICT:"): return line
    kind = re.match(r"VERDICT:\s*(PASS-NOTES|PASS|PURPLE|FIX)\b", line.strip(), re.I)
    kind = kind.group(1).upper() if kind else ""
    if kind == "PURPLE" or not kind: return line
    bl = blockers(findings, second)
    if bl: return line if kind == "FIX" and len(line.strip()) > len("VERDICT: FIX") + 8 else "VERDICT: FIX " + points(bl)
    if kind != "FIX": return line
    notes = "; ".join(f"[{e['level']}] {e['text']}" for e in map(effective, findings))
    return "VERDICT: PASS-NOTES " + notes if notes else "VERDICT: PASS"

# ---------- approver: one rubric, three checks
# #4130: a REJECT that says the decision is not the approver's to make (approval rules, instruction files, permissions, keys, money, privacy, deletes, 'only the owner')
# is never turned into an approval. Two layers. (1) STRUCTURED and fail-closed: every REJECT carries one line `OWNER-ONLY: yes|no`; only a single clear `no` lets the
# #3675 rubric below overrule the REJECT; `yes`, a missing line, an unreadable value or two different lines = the rejection stands.
# #5299 (owner, 24 Dec 2026): a standing REJECT goes back to the worker as a fix; only the line `OWNER-CARD: secret-or-money` (owner_card) makes it the owner's card.
# (2) a text net over the free wording (English and Hebrew; the approver writes its reason in Hebrew), for a `no` that contradicts its own reason.
RE_OWNER_FLAG = re.compile(r"^[ \t>*_`-]*OWNER-ONLY[ \t]*:[ \t]*(.*)$", re.I | re.M)
RE_OWNER_ONLY = re.compile(
    r"\bonly\s+(the\s+)?owner\b|\bthe\s+owner\s+(alone|must|has\s+to|decides)\b"
    # #6387: "owner-only" counts only about the DECISION ("this change is owner-only", "an owner-only area"), never as a word for a script, file or entry
    r"|\b(this|that|the)\s+(change|decision|call|merge|pr|approval|matter)(\s+#\d+)?\s+(is|stays|remains)\s+(an?\s+)?owner[- ]only\b"
    r"|\b(this|that)\s+is\s+(an?\s+)?owner[- ]only\b(?!\s+(script|file|entry|registry)\b)"
    r"|\bowner[- ]only\s+(decision|call|change|merge|approval|matter|area)s?\b"
    r"|\b(decision|call)\s+is\s+(the\s+)?owner'?s\b|\b(is|stays|remains)\s+the\s+owner'?s\s+(decision|call)\b"
    r"|\b(may|must|can|should)\s*(not|never)\s+(be\s+)?approve[ds]?\b|\bcannot\s+approve\b|\bcan'?t\s+approve\b|\bnot\s+(allowed|permitted)\s+to\s+approve\b|\bnot\s+(mine|my\s+(call|decision))\b"
    r"|\bnot\s+(for\s+)?the\s+approver\b|\bnot\s+the\s+approver'?s?\b|\bnot\s+(for\s+)?an?\s+(automatic|automated)\b"
    r"|רק\s+ה?בעלים|הבעלים\s+בלבד|החלטה\s+של\s+הבעלים|אסור\s+לי\s+לאשר|לא\s+(יכול|רשאי)\s+(לאשר|לאשרו)"
    r"|רק\s+אתה|רק\s+על\s+יד[יך]|בלבד\s+שלך|צריכה\s+להיות\s+שלך|להחלטה\s+שלך|נשאר(ת)?\s+אצלך|שלך\s+ולא\s+של", re.I | re.M)

def owner_flag(body):
    """Pure (#4130): 'yes' | 'no' | '' (missing, unreadable or contradicting lines) from the `OWNER-ONLY:` line(s) of the approver's comment."""
    vals = {re.sub(r"[\s*_`.!]", "", m.group(1).lower()) for m in RE_OWNER_FLAG.finditer(body or "")}
    return next(iter(vals)) if len(vals) == 1 and vals <= {"yes", "no"} else ""

RE_OWNER_CARD = re.compile(r"^[ \t>*_`-]*OWNER-CARD[ \t]*:[ \t]*secret-or-money[ \t*_`.]*$", re.I | re.M)

def owner_card(body):
    """Pure (#5299): True when the approver, reading the change itself, found a real secret or a changed paid limit (its own line `OWNER-CARD: secret-or-money`): the one REJECT the owner decides."""
    return bool(RE_OWNER_CARD.search(body or ""))

def owner_only_reject(body):
    """Pure (#4130): True when the approver's REJECT must stand (the rubric never overrules it; #5299: it is no owner card by itself): its flag is not a clear `no`, or its own words say the call is the owner's."""
    if owner_flag(body) != "no": return True
    return bool(RE_OWNER_ONLY.search(RE_OWNER_FLAG.sub("", body or "")))

def approver_decision(body):
    """-> ('approve'|'reject', why). The approver checks only: Acceptance met, tests green, blockers resolved (`CHECKS: acceptance=ok tests=ok blockers=ok`); it may add a NEW
    finding only at level 1 with evidence; a level 2-5 finding of its own never rejects. A REJECT line with no CHECKS / FINDING line at all (older run) stays a reject. #4130: and only with a clear `OWNER-ONLY: no` line (fail-closed)."""
    if owner_card(body): return "reject", "a real secret or paid limit: the owner decides (#5299)"
    if owner_only_reject(body): return "reject", "no clear `OWNER-ONLY: no` (or its words say the owner decides): the reject stands"
    m = re.search(r"^\s*CHECKS:(.*)$", body or "", re.I | re.M)
    fs = parse_findings(body)
    if not m and not fs: return "reject", "no CHECKS or FINDING line: the reject stays"
    if m:
        bad = [k for k in ("acceptance", "tests", "blockers") if not re.search(rf"\b{k}\s*=\s*ok\b", m.group(1), re.I)]
        if bad: return "reject", "check failed: " + ", ".join(bad)
    lvl1 = [f for f in fs if f["level"] == 1 and (f["evidence"] or f["test"] or concrete_path(f))]
    if lvl1: return "reject", "new level 1 finding with evidence: " + lvl1[0]["text"][:120]
    if not m: return "reject", "no CHECKS line"
    return "approve", "levels 2-5 and findings without evidence never reject"

APPROVER_RULES = ("#3675 rubric: you check ONLY three things and write them on one line `CHECKS: acceptance=ok|no tests=ok|no blockers=ok|no` (Acceptance met, the tests green, the earlier blockers resolved). "
                  "With EVERY REJECT also write one line `OWNER-ONLY: yes|no` (yes = this decision is not yours to make: Claude settings, permissions, hooks, who counts as the owner, the script gates, keys, money, deletes that cannot be brought back; a missing or unclear line counts as yes). "
                  "Every REJECT goes back to the worker as a fix. ONLY when the change itself really reads, shows, sends or stores a secret, or changes a paid limit (never because of a file name), also write the line `OWNER-CARD: secret-or-money`: that one is asked of the owner (#5299). "
                  "You may add a NEW finding only at level 1 with `evidence:` (`FINDING: 1 [kind] @file:line <text> evidence: <proof>`); a level 2-5 finding of yours never rejects. " + RUBRIC_TEXT)

# ---------- round plan: levels 3-5 never get their own round
def round_plan(findings, attempted=()):
    """-> {fix, followup, attempted}. With a level 1-2 blocker the same fix round also takes the level 3 findings that were never tried (once at most); level 4-5 and
    every level 3 without a blocker, or already tried, go to the follow-up."""
    attempted = set(attempted or ())
    eff = [effective(f) for f in findings or []]
    bl = [f for f in eff if f["level"] in BLOCKING]
    three = [f for f in eff if f["level"] == 3 and f["fp"] not in attempted] if bl else []
    fix = bl + three
    ids = {id(f) for f in fix}
    return {"fix": fix, "followup": [f for f in eff if id(f) not in ids], "attempted": sorted(attempted | {f["fp"] for f in three})}

# ---------- bounded follow-ups
def is_followup_pr(title="", labels=()):
    """A PR / issue that is itself a follow-up never spawns another."""
    t = title or ""
    return t.startswith(FOLLOWUP_TITLE) or t.startswith(FOLLOWUP_ROLL) or FOLLOWUP_LABEL in {l.get("name") if isinstance(l, dict) else l for l in labels or []}

def existing_fps(body):
    return set(FP_TOKEN.findall(body or ""))

def followup_area(findings):
    """#4312: the area (game|runner|tools|other) a PR's findings sit in, by the files they cite (run_cap.area_of_paths); 'other' when none is cited."""
    import run_cap
    return run_cap.area_of_paths([(f.get("where") or "").rsplit(":", 1)[0] for f in findings or [] if f.get("where")]) or "other"

def followup_title(area): return f"{FOLLOWUP_ROLL}{area}): rolling list of leftover findings"

def still_true(f, read, tree=None, new=()):
    """#4312/#4317: the cited file exists on main and the line is in range (the line's text is not compared). read(path) -> the file text, or None when gone.
    tree = origin/main's file list: a bare name (`severity.py:12`) is looked up in it, kept if the line is in range of ANY file with that name.
    new = files the PR under review adds (not on main yet): a finding citing one (full path or bare name) is kept. A finding that cites no file is kept."""
    where = f.get("where") or ""
    if not where: return True
    path, _, line = where.rpartition(":") if re.search(r":\d+$", where) else (where, "", "")
    new = list(new or ())
    if path in new or ("/" not in path and any(n.rsplit("/", 1)[-1] == path for n in new)): return True
    paths = [path]
    if "/" not in path and tree is not None: paths = [t for t in tree if t.rsplit("/", 1)[-1] == path] or [path]
    for p in paths:
        text = read(p)
        if text is not None and (not line or int(line) <= max(1, len(text.splitlines()))): return True
    return False

def followup_lines(findings, pr, day=""):
    return [f"- [{f['level']}/{LEVELS[f['level']]}] {('@' + f['where'] + ' ') if f['where'] else ''}{f['text']} (PR #{pr}) fp:{f['fp']}" + (f" d:{day}" if day else "") for f in findings]

def plan_followup(pr, findings, open_count, existing_body=None, from_followup=False, limit=FOLLOWUP_LIMIT, read=None, day="", tree=None, new=()):
    """Pure: -> {action: create|append|none, issue_lines, pr_log, dropped}. #4312: ONE rolling issue per area (existing_body = that area's issue body, None = none yet).
    A finding whose cited file/line is gone on main (`read`) is dropped (listed in `dropped`, one log line). At or over `limit` open follow-ups NO level is filed (all stay in the PR log).
    A follow-up PR never spawns another (everything is logged on the PR)."""
    todo = [f for f in findings or [] if f["level"] > 2]
    seen = existing_fps(existing_body)
    fresh, dup, dropped = [], set(), []
    for f in todo:
        if f["fp"] in seen or f["fp"] in dup: continue
        dup.add(f["fp"])
        if read is not None and not still_true(f, read, tree, new): dropped.append(f); continue
        fresh.append(f)
    if from_followup: return {"action": "none", "issue_lines": [], "pr_log": followup_lines(fresh, pr), "dropped": dropped}
    if open_count >= limit: return {"action": "none", "issue_lines": [], "pr_log": followup_lines(fresh, pr), "dropped": dropped}
    if not fresh: return {"action": "none", "issue_lines": [], "pr_log": [], "dropped": dropped}
    return {"action": "append" if existing_body is not None else "create", "issue_lines": followup_lines(fresh, pr, day), "pr_log": [], "dropped": dropped}

def prune_body(body, today, days=FOLLOWUP_DAYS):
    """#4312, pure: drop the finding lines (`d:YYYY-MM-DD`) older than `days` from a rolling follow-up body, add a one-line note. -> (new_body, dropped_count)."""
    import datetime
    keep, n = [], 0
    for line in (body or "").splitlines():
        m = re.search(r"\bd:(\d{4}-\d\d-\d\d)\s*$", line)
        try: old = bool(m) and (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(m[1])).days > days
        except ValueError: old = False
        if old: n += 1
        else: keep.append(line)
    if n: keep.append(f"- (cleanup {today}: dropped {n} finding(s) older than {days} days, never started)")
    return "\n".join(keep), n

# ---------- #3989: a later round of the same PR names the follow-up lines it now sees fixed; those lines are struck
_FIXED = re.compile(r"^\s*(?:[-*•]\s*)?FIXED:\s*(.*)$", re.I)

def pr_followup_lines(body, pr):
    """The finding lines of PR `pr` in a follow-up body (`(PR #<pr>) fp:<id>`)."""
    tag = re.compile(rf"\(PR #{int(pr)}\)\s+fp:[0-9a-f]{{8}}\b")
    return [l for l in (body or "").splitlines() if tag.search(l)]

def fixed_prompt(lines):
    """The prompt block for a later review round: the PR's open follow-up lines and how to name the fixed ones ('' when none)."""
    if not lines: return ""
    return ("\nOpen follow-up lines of this PR (filed by an earlier review round, #3989). If the change now fixes any of them, write ONE line "
            "`FIXED: fp:<id> fp:<id>` with their fp ids (only lines really fixed in the diff; none fixed = no FIXED line):\n" + "\n".join(lines[:40]) + "\n")

def parse_fixed(text):
    """The fp ids on the `FIXED:` lines of a review comment."""
    out = set()
    for l in (text or "").splitlines():
        m = _FIXED.match(l)
        if m: out |= set(FP_TOKEN.findall(m.group(1)))
    return out

def strike_fixed(body, fps, pr):
    """Pure: drop PR `pr`'s finding lines whose fp is in `fps`; every other line stays. -> (new_body, struck, finding lines left (any PR))."""
    mine = set(pr_followup_lines(body, pr))
    keep, n = [], 0
    for l in (body or "").splitlines():
        if l in mine and set(FP_TOKEN.findall(l)) & set(fps or ()): n += 1; continue
        keep.append(l)
    left = sum(1 for l in keep if FP_TOKEN.search(l))
    return ("\n".join(keep) if n else body), n, left

def followup_refused(labels, gv):
    """Dispatcher: a follow-up issue runs only on a budget surplus: not over the daily pace, no budget-zero, no stop (it sorts last, P3, so it only takes a lane normal work leaves free)."""
    if FOLLOWUP_LABEL not in {l.get("name") if isinstance(l, dict) else l for l in labels or []}: return ""
    gv = gv or {}
    if not gv: return "follow-up waits: no fresh governor decision (no known surplus)"
    if gv.get("pace_far") or gv.get("budget_zero") or gv.get("stop"): return "follow-up waits for a budget surplus"
    return ""

# ---------- frozen scope + fingerprint escalation
def review_scope(round_no, last_head, head, prior_blockers):
    """Round 1 (or no reviewed head recorded) = full review. From round 2: only the diff since the last reviewed head plus the prior blockers."""
    full = round_no <= 1 or not last_head or last_head == head
    return {"full": full, "base": "" if full else last_head, "head": head, "blockers": [] if round_no <= 1 else list(prior_blockers or [])}

def changed_lines(patch):
    """{file: set(new line numbers)} of a unified diff (the delta the reviewer reads)."""
    out, cur, ln = {}, None, 0
    for l in (patch or "").splitlines():
        if l.startswith("+++ "): cur = l[4:].strip(); cur = cur[2:] if cur.startswith("b/") else cur; out.setdefault(cur, set()); continue
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", l)
        if m: ln = int(m.group(1)); continue
        if cur is None or l.startswith("---"): continue
        if l.startswith("+"): out[cur].add(ln); ln += 1
        elif not l.startswith("-"): ln += 1
    return out

def scope_filter(findings, delta, prior_fps=(), full=False):
    """From round 2: -> (in_scope, old_code). A finding is in scope when the review is full, it repeats a prior blocker (by fingerprint), it sits in the delta
    (file + line when the delta has lines), or it is a VERIFIED level 1 (evidence). Everything else is about old code: it goes to the follow-up."""
    if full: return list(findings or []), []
    keep, old = [], []
    prior = set(prior_fps or ())
    for f in findings or []:
        file, _, line = (f.get("where") or "").partition(":")
        in_delta = False
        if not f.get("where"): in_delta = True                       # no location: cannot be called old code
        elif file in (delta or {}):
            lines = (delta or {}).get(file)
            ln = [int(x) for x in re.findall(r"\d+", line)]
            in_delta = not lines or not ln or any(lo in lines for lo in range(ln[0], (ln[-1] if len(ln) > 1 else ln[0]) + 1))
        if f["fp"] in prior or in_delta or (f["level"] == 1 and f.get("evidence")): keep.append(f)
        else: old.append({**f, "level": max(f["level"], 3), "scope": "old code"})
    return keep, old

def escalation(blocker_fps, history):
    """-> 'none' | 'stronger' | 'tiebreak'. history = the blocker fingerprints of each earlier review round (every round was followed by a fix). The same blocker back after
    1 fix -> a stronger model with the full history; back after 2 fixes -> a binding tie-breaker verdict."""
    worst = 0
    for fp in blocker_fps or ():
        worst = max(worst, sum(1 for r in history or [] if fp in r))
    return "tiebreak" if worst >= 2 else "stronger" if worst == 1 else "none"

EFFORT_UP = {"low": "medium", "medium": "high", "high": "xhigh", "xhigh": "max"}
def stronger_effort(e): return EFFORT_UP.get(e, e)

def tiebreak_prompt(pr, repo, blocker_text, history_text, post=""):
    return (f"You are the TIE-BREAKER (#3675) for PR #{pr} in {repo}: read-only{"" if post else ", post nothing"}. The same blocking finding came back after two fix rounds. Full history:\n---\n{(history_text or '')[-6000:]}\n---\n"
            f"Current blockers: {blocker_text}\nDecide ONCE, bindingly, on its own line: `TIEBREAK: FIX <exactly what the worker must do, concrete>` or `TIEBREAK: ACCEPT <why it is fine as it is>` "
            "or `TIEBREAK: PARK <why a person must look>`. Final line, matching your decision: `VERDICT: FIX <what to do>` (FIX or PARK) or `VERDICT: PASS-NOTES accepted: <why>` (ACCEPT). "
            "Nobody can overrule it." + _report(post))

def parse_tiebreak(text):
    """-> ('fix', instructions) | ('accept', why) | ('park', why); an unreadable answer parks (never loops)."""
    m = re.search(r"^\s*TIEBREAK:\s*(FIX|ACCEPT|PARK)\b\s*(.*)$", text or "", re.I | re.M)
    return (m.group(1).lower(), m.group(2).strip()) if m else ("park", "the tie-breaker gave no TIEBREAK line")

# ---------- state: the blocker fingerprints per round and the level 3 findings already tried, per issue
def _state_path(n, runs=None):
    return Path(runs or os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs") / f"severity-{n}.json"

def load_state(n, runs=None):
    try: d = json.loads(_state_path(n, runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return {"rounds": [list(r) for r in d.get("rounds", [])], "attempted": list(d.get("attempted", []))}

def save_state(n, st, runs=None):
    try:
        f = _state_path(n, runs); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

# ---------- #3676 part 3: machine-checked evidence, cheap gates first
MAX_REPROS = 5                  # repro runs per review round (each is one test of the repo on the PR head)
REPRO_TIMEOUT_S = 600
_REPRO_PY = re.compile(r"^python3 (tools(?:/[\w.-]+)*/test_[\w.-]+\.py)$")
_REPRO_JS = re.compile(r"^node (oren2/tests(?:/[\w.-]+)*/[\w.-]+\.test\.js)$")   # game-tree-ok: the test folder name is matched, nothing is read

def repro_argv(f):
    """The argv of a finding's repro, or None. The text comes from a review comment, so ONLY one test file of the repo runs (a python tool test under tools/, a game
    node test), with no shell, no arguments and no `..`; anything else is no repro."""
    cmd = " ".join(((f.get("repro") or f.get("test") or "")).split())
    if cmd.startswith("tools/"): cmd = "python3 " + cmd                     # the bare path of a test file is the short form
    elif cmd.startswith("oren2/tests/"): cmd = "node " + cmd                 # game-tree-ok: the test folder name is matched, nothing is read
    m = _REPRO_PY.match(cmd) or _REPRO_JS.match(cmd)
    if not m or ".." in m.group(1).split("/"): return None
    return cmd.split(" ")

def needs_repro(f):
    """A level 1-2 blocker needs a failing repro on the PR head, except the security exception (it states a concrete path) and an unmet Acceptance point
    (its file:line is its evidence)."""
    e = effective(f)
    if e["level"] not in BLOCKING or security_exception(e): return False
    return not (e["kind"] == ACCEPTANCE and _PATH.fullmatch(e.get("where") or ""))

def run_repros(findings, run):
    """Run the repro of every finding that needs one (at most MAX_REPROS distinct ones) -> {fp: 'fail' | 'pass' | 'error'}. run(argv) -> exit code, or None when it
    timed out / could not start. A finding with no allowed repro is not run (apply_repro reads it as 'none'); the ones past the cap are not run either."""
    out = {}
    for f in findings or []:
        e = effective(f)
        if e["fp"] in out or not needs_repro(e): continue
        argv = repro_argv(e)
        if argv is None or len(out) >= MAX_REPROS: continue
        try: rc = run(argv)
        except Exception: rc = None
        out[e["fp"]] = "error" if rc is None else "pass" if rc == 0 else "fail"
    return out

def apply_repro(findings, results):
    """The findings as the gate sees them after the repro runs (results = run_repros()). A level 1-2 blocker that needs a repro stays only when its repro FAILED on the
    PR head (confirmed); it passes, cannot run or is missing -> level 3. Everything else is as `effective` says."""
    out = []
    for f in findings or []:
        e = effective(f)
        if e["level"] in BLOCKING and needs_repro(e):
            r = (results or {}).get(e["fp"], "none")
            e = {**e, "confirmed": True} if r == "fail" else {**e, "level": 3, "downgraded": "repro " + ("passes on the PR head" if r == "pass" else "did not run" if r == "error" else "missing") + " (#3676)"}
        out.append(e)
    return out

def resync_scope(touched, merge_files):
    """After main was merged into the branch: of the files the merge brought, only those the PR itself touched are re-reviewed (`touched` = changed_lines of the delta)."""
    return sorted(set(touched or ()) & set(merge_files or ()))

def flaky_split(before, after):
    """-> (flaky, real): of the checks that failed at first, those green after ONE rerun are flaky (quarantined, no fix round); those red again are real."""
    return [c for c in before if c not in after], [c for c in before if c in after]

def rerun_probe(before, rerun, stamp, read, sleep, max_wait_s=1800, step_s=60):
    """Rerun the failed checks ONCE and judge them -> {flaky, real}. stamp() = id of the failed run (changes when the rerun starts: the old red is shown for a while),
    read() -> (pending, failed names); rerun() False = refused. Not finished in time, or refused = real (the worker gets it as before)."""
    old = stamp()
    if rerun() is False: return {"flaky": [], "real": list(before)}
    waited = 0
    while waited < max_wait_s:
        sleep(step_s); waited += step_s
        if stamp() == old: continue
        pending, failed = read()
        if pending: continue
        flaky, real = flaky_split(before, failed)
        return {"flaky": flaky, "real": real}
    return {"flaky": [], "real": list(before)}
