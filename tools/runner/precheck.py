"""#1755: a cheap deterministic pre-check that runs BEFORE the Opus review (no model, never approves anything).
A failing PR goes back to the worker as a `VERDICT: FIX ...` text without a review being started; a pass changes nothing about the review that follows.
Checks (all from `gh pr view --json isDraft,labels,body,files,statusCheckRollup`):
  1. no CI check of the PR has failed already (#2061: the runner waits for a pending `tools` check before this, runner.wait_tools_green; red = FIX at once)
  2. size cap: added+deleted lines, built index.html copies left out (config `precheck_max_lines`, default 6000; 0 = off)
  3. file rules: no node_modules / package*.json / tests/.tmp, and the two built index.html copies change together
     In an added project's PR (#5832, pr["project"], set by runner.precheck_text) package*.json is allowed and `__tests__/`, `*.spec.*`, `*.test.*` are tests too
  4. the PR body names its issue (`Fixes #n` / `Closes #n` / `Refs #n`); an issue with a live or owner step in its Acceptance, or a `main-red` issue,
     must be named with `Refs`, never a closing word (#4037: only the runner, or main_red.py, closes it after that step)
  5. (#6838) a PR with the `blocked` label is a hold, not a failure: a wait (review_gate), no verdict, no fix round
  6. (#5282) at most 10 changed files (tests, docs and built files not counted), else a `Cannot split: <why>` line in the PR body
  7. (#5282) a proof line in the PR body for each `## Acceptance` point of the issue (`new_fails`; LIVE points are proven after the merge)
  8. (#5904) the PR does not quietly test less (weakened.py: a deleted test file, a net loss of checks, a new skip), else a `Tests removed: <why>` line in the PR body,
     which the reviewer judges. Follows config `precheck_tests`: "log" (default: only recorded, stats event precheck_weak), "on" or "off".
  6 and 7 follow `precheck_files` and `precheck_proof`, each falling back to `precheck_new`: "log" (default: the would-be refusal is only recorded, stats event precheck_would), "on" (refused) or "off".
#5349: when the only finding is a closing word where `Refs` is needed (rule 4), the runner rewrites the word itself (`refs_rewrite`) and reviews; no fix round.
Config: `precheck = false` switches it off. `python3 tools/runner/precheck.py <pr-json-file> <issue>` or `--pr <n> <issue>` (#2455, the worker's own check) prints the result (exit 0 pass, 1 fail)."""
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import merge_rules, weakened
import severity
from severity import FP_TOKEN

BUILT = ("oren2/index.html", "oren2/cf/public/index.html")   # game-tree-ok: path names matched against a PR file list, nothing is read
FORBIDDEN = re.compile(r"(^|/)node_modules/|(^|/)package(-lock)?\.json$|(^|/)tests/\.tmp/")
FORBIDDEN_PROJECT = re.compile(r"(^|/)node_modules/|(^|/)tests/\.tmp/")      # #5832: an added project owns its package.json and lock file
# #4359: a nameless STARTUP_FAILURE / CANCELLED entry is no red the worker can fix or even name (a run cancelled by the concurrency group): the fix round found
# nothing to push and BLOCKED the issue ("pushed no new commit", #4291 #4331 #4336)
NAMELESS_SKIP = {"STARTUP_FAILURE", "CANCELLED"}
FAILED = {"FAILURE", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"}
DEFAULT_MAX_LINES = 6000
TEST_CHECKS = ("tools", "tests", "check")       # #2061/#3676: the CI jobs that are the tests (.github/workflows/tests.yml: python tool tests, game suites, build check); no review starts while one is pending
DRAFT_CHECK = "tests-draft"       # #2468: tests.yml names its summary job so on a draft game PR, whose shards wait until the PR is ready
DONE = {"COMPLETED", "SUCCESS", "FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "SKIPPED", "NEUTRAL", "STALE", "STARTUP_FAILURE", "ACTION_REQUIRED"}
CONFLICT_POINT = "the PR conflicts with main: merge origin/main (keep main's side of files you did not change), run build_talents.py in oren2/, push"   # game-tree-ok: message text only

def is_test_check(c):
    """Pure (#5547): a check of TEST_CHECKS; a matrix job's check is named "tools (2)"."""
    return (c.get("name") or c.get("context") or "").split(" (")[0] in TEST_CHECKS

def only_draft_run(pr):
    """Pure (#2468): the head has its draft run (DRAFT_CHECK) and no `tests` check yet."""
    names = {c.get("name") or c.get("context") for c in pr.get("statusCheckRollup") or []}
    return DRAFT_CHECK in names and "tests" not in names

def tests_pending(pr):
    """Pure (#2061, #3676): True while any test check of the head (TEST_CHECKS) has not finished (queued or running). A red one is not pending: review_gate sends it back at once.
    #2468: a head with only its draft run (DRAFT_CHECK, no `tests` yet) is pending too: the full run starts when the PR is marked ready."""
    if only_draft_run(pr): return True
    for c in pr.get("statusCheckRollup") or []:
        if is_test_check(c) and (c.get("status") or c.get("state") or "").upper() not in DONE: return True
    return False

def ci_green(pr):
    """Pure (#5600): True when a test check of the head (TEST_CHECKS) succeeded, none is still running and no check failed. No check read = not green."""
    ran = any(is_test_check(c) and (c.get("conclusion") or c.get("state") or "").upper() == "SUCCESS" for c in pr.get("statusCheckRollup") or [])
    return ran and not tests_pending(pr) and not failed_names(pr)

HOLD_WHY = "the PR has the `blocked` label (a hold): no verdict and no fix round; the review follows when the label comes off"

def held(pr):
    """Pure (#6838): the PR's own `blocked` label is a deliberate hold."""
    return any((l.get("name") if isinstance(l, dict) else l) == "blocked" for l in pr.get("labels") or [])

def review_gate(pr, issue, max_lines=DEFAULT_MAX_LINES, info=None, new="log", tests="log", pending_ok=False):
    """Pure (#3676, cheap gates first): may a reviewer start on this head? -> ('fix', FIX text) a red check or a failed rule goes to the worker, no reviewer;
    ('wait', why) the PR is held (#6838) or a test check is still running; ('start', '') the tests are green and the rules pass."""
    if held(pr): return "wait", HOLD_WHY
    if failed_names(pr): return "fix", verdict_text(check(pr, issue, max_lines, info, new, tests))
    if not pending_ok and only_draft_run(pr): return "wait", "the full test run (game shards) has not finished since the PR was a draft"
    if not pending_ok and tests_pending(pr): return "wait", "a test check is still running: " + ", ".join(sorted({c.get("name") or c.get("context") for c in pr.get("statusCheckRollup") or [] if is_test_check(c)}))
    fails = check(pr, issue, max_lines, info, new, tests)
    return ("fix", verdict_text(fails)) if fails else ("start", "")

def gate_logged(pr, issue, cfg, info, record, record_weak=None, pending_ok=False):
    """#5282: review_gate with the config's size cap and `precheck_new`; in log mode `record(rule names, text)` gets the would-be refusal of a head that is not waiting."""
    new = cfg_new_mode(cfg)
    tests = cfg.get("precheck_tests", "log")
    gate, text = review_gate(pr, issue, cfg_max_lines(cfg), info=info, new=new, tests=tests, pending_ok=pending_ok)
    if tests == "log" and gate != "wait" and record_weak and (weak := weak_fails(pr)): record_weak(weak[0])
    if gate != "wait" and (would := findings_in_mode(pr, info, new, "log")):
        record([k for k, _ in would], "; ".join(t for _, t in would))
    return gate, text

def failed_names(pr):
    """Pure: the names of the CI checks of the PR that failed (a nameless STARTUP_FAILURE cannot be fixed by the worker: left out, #3269).
    #4119: only the newest run per check counts (merge_rules.latest_checks, #2893): a run cancelled by the workflow's concurrency group (a push and a
    label event at once) is not red when the newer run of the same check passed."""
    return sorted({c.get("name") or c.get("context") or c.get("workflowName") or "unnamed check" for c in merge_rules.latest_checks(pr.get("statusCheckRollup") or [])
                   if (c.get("conclusion") or c.get("state") or "").upper() in FAILED | {"ERROR"}
                   and not (not (c.get("name") or c.get("context") or c.get("workflowName")) and (c.get("conclusion") or "").upper() in NAMELESS_SKIP)})

def without_failed(pr, names):
    """Pure (#3676): the PR as the pre-check sees it once the checks in `names` were quarantined as flaky (they passed on a rerun): those checks read as green."""
    return {**pr, "statusCheckRollup": [{**c, "conclusion": "SUCCESS", "status": "COMPLETED"} if (c.get("name") or c.get("context") or c.get("workflowName")) in set(names or ()) else c
                                       for c in pr.get("statusCheckRollup") or []]}

def ci_rule_fix(text):
    """Pure (#2061): is this FIX text a failed CI check (the share the daily FIX-SHARE line counts)?"""
    return "CI check failed" in (text or "")

def fix_share_line(events):
    """Pure (#2061): the daily line from stats events: how many review FIX rounds came from a CI rule (event review_fix with ci_rule)."""
    fixes = [e for e in events if e.get("event") == "review_fix"]
    if not fixes: return "FIX-SHARE: none: no review FIX rounds in 24 h (target under 30 for 3 days, #2061)"
    n = sum(1 for e in fixes if e.get("ci_rule"))
    return f"FIX-SHARE: {n} of {len(fixes)} review FIX rounds came from a CI rule ({round(100 * n / len(fixes))} percent; target under 30 for 3 days, #2061)"

REPRODUCE = {"tools": "python3 tools/run_tool_tests.py, and for the build check python3 oren2/ci/buildcheck.py after python3 build_talents.py", "shard": "bash oren2/tests/run.sh", "console": "bash tools/console/tests/run.sh"}   # #2455: the local command per red CI job of tests.yml (`tests` only sums them up)   # game-tree-ok: message text only

GENERIC_HINT = "run the check's own step from .github/workflows locally, or read its log: gh run view <run> --log-failed"   # #2771

# #4037: a point only a live read or a person can finish. Built from named parts (#4870) so each rule reads on its own line:
_LIVE_NOUN = r"(?:reads?|checks?|proofs?|site|url|page|game|deploy\w*|smoke|runs?|tests?|measur\w*|verif\w*)"   # #4883: 'live' + one of these nouns
_LIVE_END = r"(?=[ \t]*(?:[.,;!)\n]|$))"                                                                   # '... is live.' / 'LIVE:' at a clause end
_LIVE_ADVERB = r"\b(?:goes|went|shown|works|proven|seen|tested)\s+live\b|\b(?:is|are|be|been|stays?)\s+(?:now\s+)?live\s+(?:on|in|after)\b|\blive\s+\((?:on|in|after)\b"     # #4870: 'goes live', 'is live on/in/after', 'live (on ...)'; #5177: never the verb ('the scripts live in tools/')
_PERSON = r"owner[- ](?:key )?(?:step|action)|(?<![-\w])phone(?![-\w])|real (?:card|device)"                 # an owner or phone step (#4222: never 'console-phone')
STEP_RE = re.compile(rf"\blive(?:[- ]{_LIVE_NOUN}\b|:|{_LIVE_END})|{_LIVE_ADVERB}|\bproduction\b|{_PERSON}", re.I)   # never the adjective alone (`live tab`)

SUITE_NAME = re.compile(r"`\w+(?:-\w+)* phone`")       # #6217: a CI suite name of oren2/tests/run.sh (`flow phone`): one word, hyphens allowed, only in backticks   # game-tree-ok: comment only

def has_step(text):
    """Pure: does the Acceptance text name a live, owner or phone step (STEP_RE)? A suite name in backticks (SUITE_NAME) is a name, never a step (#6217)."""
    return bool(STEP_RE.search(SUITE_NAME.sub("`suite`", text or "")))

def needs_refs(labels, body):
    """Pure (#4037): why the PR must say `Refs` (not Fixes/Closes) for this issue: '' = no reason. A `main-red` issue, or a point in its `## Acceptance` section
    that needs a live read or an owner/phone step: the merge must not close it, the runner closes it after that step (main_red.py for main-red)."""
    if "main-red" in (labels or []): return "the issue is main-red (main_red.py closes it when main is green)"
    m = re.search(r"(?ims)^##\s*Acceptance\b(.*?)(?=^##\s|\Z)", body or "")
    points = "\n".join(l for l in m[1].split("\n") if not FP_TOKEN.search(l)) if m else ""   # #5173: a rolling list keeps its review findings (fp: lines) here; a quoted word there is no step
    return "an Acceptance point needs a live or owner step" if has_step(points) else ""

# #5282: the size and proof rules. Pure text rules, no model.
MAX_FILES = 10
TEST_PATH = re.compile(r"(^|/)(tests?/|scenarios_5523/|test_[^/]*$|[^/]*\.test\.m?js$)")      # #3557: a factory scenario file is a test
PROJECT_TEST = re.compile(r"(^|/)(tests?/|__tests__/|test_[^/]*$|[^/]*[._](test|spec)\.\w+$)")      # #5832: the test names of an added project
DOC_PATH = re.compile(r"(^|/)(docs|reports)/|\.md$")
CANNOT_SPLIT = re.compile(r"(?im)^[ \t>*-]*Cannot split:\**[ \t]*[^\s*]")
PROOF = re.compile(
    r"[\w./-]+\.(?:py|m?js|sh|md|toml|json|ya?ml|html|css|ps1|png|txt)\b|\btest_\w+"
    r"|`(?:[\w.-]+/)+(?:[\w.-]+)?`"
    r"|(?<![\w./-])(?:tools|oren2|docs|\.github|\.claude)/(?:[\w.-]+/)*[\w.-]+"
)
POINT = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]+(?:\[[ xX]\][ \t]*)?(.*\S)")                                  # a top-level item of the issue's Acceptance
NUMBERED = re.compile(r"^[ \t]*(?:[-*|][ \t]*)?\**(?:(?:Acceptance|point)[ \t]*)?(\d+)\**[ \t]*[.):|]", re.I)   # `1. x`, `- 1) x`, `| 1 | x |`
NAMED = re.compile(r"^[ \t]*(?:[-*][ \t]*)?\**Acceptance[ \t]+(\d+)\b", re.I)                                  # `Acceptance 1: x`, anywhere in the body
ACCEPTANCE_HEADING = re.compile(r"^[ \t]*(?:#+[ \t]*)?\**Acceptance\b(?![ \t]+\d)", re.I)
LIVE_PROOF = re.compile(r"\bLIVE-PROOF:[ \t]*\S", re.I)
STANDALONE_LIVE_PROOF = re.compile(r"^[ \t]*(?:[-*][ \t]+)?\**LIVE-PROOF:[ \t]*[^\s*]", re.I)
SAME_PROOF = re.compile(r"\bsame[ \t]+(?:test(?:[ \t]*/[ \t]*file)?|file)\b", re.I)
RELATED = re.compile(r"^[*_ \t]*Related(?:[*_ \t]*:|[ \t]+(?:issues?\b|#))", re.I)
PROOF_HOW = "write under an `Acceptance:` heading one numbered line per point (`1. <test or file>`)"

def acceptance_points(body):
    """Pure: the top-level items of the issue's `## Acceptance` section (review-finding `fp:` lines left out, #5173)."""
    m = re.search(r"(?ims)^##\s*Acceptance\b[^\n]*$(.*?)(?=^##\s|\Z)", body or "")
    return [p[1] for l in (m[1].split("\n") if m else []) if not FP_TOKEN.search(l) and (p := POINT.match(l))]

def proven(pr_body, point_numbers=()):
    """Pure: the point numbers that have a proof (a test or a file) in the PR body."""
    out, inside, num = set(), False, None
    standalone_live = 0
    for line in (pr_body or "").splitlines():
        if STANDALONE_LIVE_PROOF.match(line):
            standalone_live += 1
            num = None
            continue
        if heading := ACCEPTANCE_HEADING.match(line):
            inside, num = True, None
            if PROOF.search(SAME_PROOF.sub("", line[heading.end():])):
                out.update(point_numbers)
            continue
        if line.lstrip().startswith("#"):
            inside, num = False, None
            continue
        m = NAMED.match(line) or (NUMBERED.match(line) if inside else None)
        live = LIVE_PROOF.search(line)
        if m:
            num = int(m[1])
            evidence = line[m.end():]
        elif not line.strip():
            continue
        elif num is not None and (line[:1].isspace() or live):
            evidence = line
        else:
            num = None
            continue
        same = SAME_PROOF.search(evidence)
        if PROOF.search(SAME_PROOF.sub("", evidence)) or live or (same and any(i < num for i in out)):
            out.add(num)
    out.update([i for i in point_numbers if i not in out][:standalone_live])
    return out

def new_rules(pr, info=None):
    """Pure (#5282): [(rule name, failure line)] of the size and proof rules; [] = pass. No issue info = no proof rule."""
    out, body = [], pr.get("body") or ""
    paths = [f.get("path") or "" for f in pr.get("files") or [] if isinstance(f, dict)]
    test_path = PROJECT_TEST if pr.get("project") else TEST_PATH
    n = sum(1 for p in paths if p not in BUILT and not test_path.search(p) and not DOC_PATH.search(p))
    if n > MAX_FILES and not CANNOT_SPLIT.search(body):
        out.append(("files", f"PR changes {n} files (cap {MAX_FILES}; tests, docs and built files not counted): split it, or add one line `Cannot split: <why>` to the PR body"))
    points = {i: t for i, t in enumerate(acceptance_points((info or {}).get("body")), 1)
              if not RELATED.match(t) and not t.lstrip("*_ ").startswith("LIVE") and not has_step(t)}
    have = proven(body, points)
    missing = [f"{i} ({t[:60].rstrip()})" for i, t in points.items() if i not in have]
    if missing: out.append(("proof", f"no proof line (a test or a file) for Acceptance point {', '.join(missing)}: {PROOF_HOW}"))
    return out

NEW_RULES = ("files", "proof")

def findings_in_mode(pr, info, modes, mode):
    """Select findings for a single mode. A legacy string applies to both rules."""
    active = {rule for rule in NEW_RULES if (modes if isinstance(modes, str) else modes[rule]) == mode}
    return [(rule, line) for rule, line in new_rules(pr, info) if rule in active] if active else []

def new_fails(pr, info=None): return [line for _, line in new_rules(pr, info)]

TESTS_REMOVED = re.compile(r"(?im)^[ \t>*-]*Tests removed:\**[ \t]*[^\s*]")
TESTS_NOTE = (" #5904: if the PR body has a `Tests removed: <why>` line, judge the reason against the diff: a reason that does not justify every deleted test, "
              "lost check or new skip is a RED point.")

def weak_fails(pr):
    """Pure (#5904): [one line] when the PR tests less and its body gives no `Tests removed:` reason. pr["test_files"] = the REST file list (test_files); none = []."""
    if TESTS_REMOVED.search(pr.get("body") or ""): return []
    found = weakened.findings(pr.get("test_files"))
    if not found: return []
    return [f"the PR tests less: {'; '.join(found[:5])}{f' (+{len(found) - 5} more)' if len(found) > 5 else ''}: put the tests back, or add one line `Tests removed: <why>` to the PR body"]

def with_test_files(n, pr, repo, call, cfg=None):
    """#5904: `pr` plus test_files = the REST file list (with status and patch) of PR `n`, read only when the rule is on or logging and a changed path can make
    it test less; else or unreadable: `pr` as it is."""
    if (cfg or {}).get("precheck_tests", "log") == "off" or not any(weakened.relevant(f.get("path") or "") for f in pr.get("files") or [] if isinstance(f, dict)): return pr
    import pr_rest
    try: return {**pr, "test_files": pr_rest._pages(call, f"repos/{repo}/pulls/{n}/files")}
    except (OSError, ValueError, TypeError): return pr

def would_counts(events, since, rules=NEW_RULES):
    """Pure (#5282): the log-mode record since `since` -> (PRs with a would-be refusal, {rule: PRs}); each PR counts once per rule."""
    seen = {(e.get("pr"), r) for e in events if e.get("event") == "precheck_would" and e.get("ts", 0) >= since for r in e.get("rules") or [] if r in rules}
    return len({p for p, _ in seen}), {r: sum(1 for _, x in seen if x == r) for r in rules}

def check(pr, issue, max_lines=DEFAULT_MAX_LINES, info=None, new="log", tests="log"):
    """Pure: pr = `gh pr view --json ...` dict -> list of one-line failures ([] = pass). info (#4037) = {labels: [names], body} of the issue, or None (unknown)."""
    out = []
    bad = failed_names(pr)
    if bad: out.append("CI check failed: " + ", ".join(bad[:5]) + "".join(f" (reproduce: {REPRODUCE.get(b.split(' (')[0], GENERIC_HINT)})" for b in bad[:5]))   # #2771: every failed check names a way to reproduce it
    if pr.get("mergeable") == "CONFLICTING": out.append(CONFLICT_POINT)
    files = [f for f in pr.get("files") or [] if isinstance(f, dict)]
    lines = sum(f.get("additions", 0) + f.get("deletions", 0) for f in files if f.get("path") not in BUILT)
    if max_lines and lines > max_lines: out.append(f"PR too big: {lines} changed lines (cap {max_lines}); split it")
    paths = [f.get("path") or "" for f in files]
    project = pr.get("project")          # #5832
    nope = [p for p in paths if (FORBIDDEN_PROJECT if project else FORBIDDEN).search(p)]
    if nope: out.append("files that must not be committed: " + ", ".join(nope[:5]))
    if sum(p in BUILT for p in paths) == 1: out.append("only one of oren2/index.html and oren2/cf/public/index.html changed: run build_talents.py and commit both")   # game-tree-ok: message text only
    if issue is not None:
        link = lambda words: re.search(r"\b(?:%s)\b[^\n]{0,40}#%d\b" % (words, int(issue)), pr.get("body") or "", re.I)
        why = needs_refs(info.get("labels"), info.get("body")) if info else ""
        if not link(r"fix(?:es)?|close[sd]?|resolve[sd]?|refs?|part\s+of"): out.append(f"the PR body has no `Fixes #{issue}` line")
        elif why and link(r"fix(?:es|ed)?|close[sd]?|resolve[sd]?"): out.append(f"the PR body closes #{issue} but {why}: write `Refs #{issue}` (no Fixes / Closes / Resolves); the runner closes it after that step (#4037)")
    is_test = (PROJECT_TEST if project else TEST_PATH).search
    code = [p for p in paths if re.search(r"\.(py|js)$", p) and p not in BUILT and not is_test(p)]
    if code and not any(is_test(p) for p in paths):
        out.append("no test in the PR: code changed (" + ", ".join(code[:3]) + ") and no test file; add the test that fails without the change (#2879)")   # the commonest first-FIX reason is a missing test
    out += [line for _, line in findings_in_mode(pr, info, new, "on")]
    if tests == "on": out += weak_fails(pr)
    return out

def refs_rewrite(pr, issue, info, max_lines=DEFAULT_MAX_LINES, new="log"):
    """Pure (#5349): the PR body with the closing word(s) of `issue` turned into `Refs`, only when that fixes the ONLY finding of check(); else None.
    Only a word standing right before the reference is rewritten, so another issue's `Fixes` is never touched."""
    if held(pr) or len(check(pr, issue, max_lines, info, new)) != 1: return None
    old = pr.get("body") or ""
    ref = r"(?:[\w.-]+/[\w.-]+)?#%d\b|https://github\.com/[\w.-]+/[\w.-]+/issues/%d\b" % (int(issue), int(issue))
    body = re.sub(r"(?i)\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\b[ \t]*:?[ \t]*(?=%s)" % ref, "Refs ", old)
    return body if body != old and not check({**pr, "body": body}, issue, max_lines, info, new) else None

def verdict_text(fails):
    """The text that goes back to the worker in place of a review (same shape as a RED review, so the normal FIX loop runs)."""
    pts = "; ".join(f.strip() for f in fails if f and f.strip())
    if not pts: raise ValueError("#2771: a pre-check FIX text never carries an empty point list")
    return (f"VERDICT: FIX pre-check (no review was started): {pts}\n"
            "Fix these points, leave the build green and push; the review follows when the pre-check passes. The pre-check never approves a PR.")

CONFLICT_RE = re.compile(r"conflicts? with (?:origin/)?main|merge conflict|\bmerge (?:origin/)?main\b", re.I)

def conflict_only(text):
    """Pure (#5829, #6056): every point in the FIX verdict and its blocking findings must name a conflict with main."""
    line = next((l.strip() for l in (text or "").splitlines() if re.match(r"\s*(?:VERDICT:\s*)?FIX\b", l)), "")
    pts = re.sub(r"^(?:VERDICT:\s*)?FIX\b(?: pre-check \(no review was started\))?[:\s-]*", "", line)
    points = [pts.replace(CONFLICT_POINT, "the PR conflicts with main")]
    points.extend(f["text"] for f in severity.blockers(severity.parse_findings(text or "")))
    separators = r"[,;]|:(?!\d|//)|\.\s+|\s+(?:and|also) (?=(?:add|fix|remove|change|write|test|update)\b)"
    parts = [p for point in points for p in re.split(separators, point) if p.strip()]
    return bool(parts) and all(CONFLICT_RE.search(p) for p in parts)

BOUNCE_FREE = 5     # #3230: pre-check bounces per run that do not count as fix rounds (a pre-check that never passes still ends in the BLOCKED line)

def is_bounce(verdict):
    """#3230: is `verdict` a pre-check FIX (no review was started)? It is no review, so it never counts as a fix round."""
    return bool(re.match(r"\s*(?:VERDICT:\s*)?FIX pre-check \(no review was started\)", verdict or ""))

def only_ci_failed(verdict):
    """#5680: is `verdict` a pre-check FIX whose every point is a failed CI check? Once the checks of that head are green it says nothing any more."""
    m = re.match(r"\s*(?:VERDICT:\s*)?FIX pre-check \(no review was started\):[ \t]*([^\n]*)", verdict or "")
    return bool(m and m[1].strip()) and all(p.startswith("CI check failed:") for p in m[1].strip().split("; "))

def count_fix(rnd, free, verdict, cap=BOUNCE_FREE):
    """#3230: pure. The fix round count after one more FIX `verdict`: (rnd, free) -> (rnd', free'). A pre-check bounce is free while fewer than `cap` are used."""
    if is_bounce(verdict) and free < cap: return rnd, free + 1
    return rnd + 1, free

def run(pr, issue, cfg=None, info=None):
    """-> None when the pre-check passes or is off (the review starts as before), else the FIX text."""
    cfg = cfg or {}
    if cfg.get("precheck", True) is False or held(pr): return None      # #6838: a hold is no verdict
    fails = check(pr, issue, int(cfg.get("precheck_max_lines", DEFAULT_MAX_LINES)), info, cfg_new_mode(cfg), cfg.get("precheck_tests", "log"))
    return verdict_text(fails) if fails else None

def cfg_max_lines(cfg=None):
    """#4427: the size cap of the CLI, from config (`precheck_max_lines`, owner override included), the same number the runner uses; unreadable config = the default."""
    try: return int(_cfg(cfg).get("precheck_max_lines", DEFAULT_MAX_LINES))
    except Exception: return DEFAULT_MAX_LINES

def cfg_new_mode(cfg=None):
    """#5282: independent modes, with the original switch as the fallback."""
    try: cfg = _cfg(cfg)
    except Exception: cfg = {}
    return {rule: cfg.get(f"precheck_{rule}", cfg.get("precheck_new", "log")) for rule in NEW_RULES}

def cfg_tests_mode(cfg=None):
    """#5904: `precheck_tests` of the CLI; unreadable config = log."""
    try: return _cfg(cfg).get("precheck_tests", "log")
    except Exception: return "log"

def _cfg(cfg):
    if cfg is not None: return cfg
    import localcfg
    return localcfg.load(Path(__file__).resolve().parent)

def main(argv):
    """CLI. `<pr-json-file> <issue>` (as before) or, #2455, `--pr <n> <issue>`: the worker reads its OWN PR over REST and runs the same rules before it says DONE.
    Exit 0 pass, 1 fail, 2 usage or unreadable (an unreadable PR is never a pass)."""
    if len(argv) == 3 and argv[0] == "--pr" and argv[1].isdigit() and argv[2].isdigit():
        import pr_rest
        rc, out = pr_rest.view(argv[1], None, ["body", "labels", "files", "statusCheckRollup", "mergeable"], lambda cmd: _gh(cmd))
        if rc: print("pre-check: unreadable: " + str(out)[:200]); return 2
        pr, issue = json.loads(out), int(argv[2])
        pr = with_test_files(argv[1], pr, pr_rest._default_repo(), _gh)
    elif len(argv) == 2 and not argv[0].startswith("-"):
        pr, issue = json.loads(open(argv[0], encoding="utf-8").read()), int(argv[1])
    else: print("usage: precheck.py <pr-json-file> <issue>  |  precheck.py --pr <pr-number> <issue>"); return 2
    info = issue_info(issue)
    mode, tests = cfg_new_mode(), cfg_tests_mode()
    f = check(pr, issue, cfg_max_lines(), info=info, new=mode, tests=tests)
    if tests == "log": print("".join(f"log mode, not refused yet (#5904): {x}\n" for x in weak_fails(pr)), end="")
    print("".join(f"log mode, not refused yet (#5282): {line}\n" for _, line in findings_in_mode(pr, info, mode, "log")), end="")
    if held(pr): print("pre-check: wait: " + HOLD_WHY)      # #6838: no verdict on a held PR, exit 0
    if f or not held(pr): print("pre-check: pass" if not f else ("points for after the hold:" if held(pr) else "pre-check: FAIL") + "\n- " + "\n- ".join(f))
    return 1 if f and not held(pr) else 0

def issue_info(issue, gh=None, repo=""):
    """#4037: {labels: [names], body} of the issue (gh issue view, in `repo` when given, #5177), or None when unreadable (the old rule then)."""
    try:
        rc, out = (gh or _gh)(["gh", "issue", "view", str(issue), "--json", "labels,body", *(["--repo", repo] if repo else [])])
        d = json.loads(out) if not rc else None
        return {"labels": [l.get("name") for l in d.get("labels") or [] if isinstance(l, dict)], "body": d.get("body") or ""} if isinstance(d, dict) else None
    except Exception: return None

def close_word(n, gh, closing="Fixes"):
    """#4266: the word a PR body of issue n uses, for the worker prompts and the runner's own line: `Refs` when `check` refuses a closing word (needs_refs),
    else `closing`. gh = the runner's gh(*args). An unreadable issue = `closing`, as before (the pre-check reads it again)."""
    info = issue_info(n, lambda cmd: gh(*cmd[1:]))
    return "Refs" if info and needs_refs(info["labels"], info["body"]) else closing

def _gh(cmd):
    import os, subprocess   # #4427: the whole runner is not loaded just for the no-window flag
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=0x08000000 if os.name == "nt" else 0)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr)

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
