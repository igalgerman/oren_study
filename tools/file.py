"""#956: the one filing helper. #5283: issue, pr and comment are queued (`queued <id>`, the watchdog posts); `--wait` posts at once and prints the URL.
`python3 tools/file.py comment --issue N --body B` = a plain comment. `python3 tools/file.py issue|pr|question [--project NAME] [--path PATH ...] [--area TAG] [--sub SLUG] --title T --body B [--head BRANCH] [--dry-run]` (question: --why "..." --keep <KEEP kind> is required, #3399)
A PR (#6743): write the text with the Edit or Write tool, then `python3 tools/file.py pr --wait --draft --head lane/<n> --title "..." --body-file <file>`; an open PR of the branch is printed, not opened twice.
Repo comes from projects.toml; files under a project's tree map to it (--path), else the default (INFRA). Issues get a duplicate check first."""
import time
_STARTED = time.perf_counter()

import argparse, json, os, re, subprocess, sys
from contextlib import contextmanager
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import projects as P
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import scrub
import no_lane as NL   # #5068: the one label rule
import creator   # #4315: the creator:<name> tag on every issue
import mission   # #3957: the project and sub-project tag lists
import utf8run   # #1111: one UTF-8 helper

_IMPORTS_S = time.perf_counter() - _STARTED

QUEUED_POST_S = 60   # #5309: the time limit of one gh call of the write queue: one hung post must not stop the queue until the 15 min hung-step exit

def gh(args, **kw):
    """Every gh call goes through the privacy scrub (#783)."""
    cmd, inp = scrub.scrub_cmd(["gh", *args])[0], kw.pop("input", None)
    import testguard; testguard.gh_write(cmd)   # #4343: a test never reaches the real issue filer (same guard as runner.run, #3678)
    kw.pop("text", None); kw.pop("universal_newlines", None)
    kw.setdefault("encoding", "utf-8"); kw.setdefault("errors", "replace")   # #981: never the console code page (cp1255)
    kw.setdefault("creationflags", 0x08000000 if os.name == "nt" else 0)   # #1890: no console flash in a tick
    return subprocess.run(cmd, input=inp, **kw)

def resolve(project, paths, reg=None):
    """-> (project name, warning). Explicit --project wins; else the paths (must agree); else the default."""
    reg = reg or P.load()
    if project: P.get(project, reg); return project, ""
    if not paths: return reg["default"], ""
    found = [P.project_for_path(p, reg, warn=lambda m: None) for p in paths]
    names = sorted({n for n, _ in found})
    warns = [w for _, w in found if w]
    return (names[0] if len(names) == 1 else reg["default"]), "; ".join(warns + ([f"paths span {names}: filed to default"] if len(names) > 1 else []))

CORE_FILES = {"core.html", "talents.js", "talents.css", "arcade.js", "arcade.css"}   # #3845: the core of the game (CLAUDE.md, Project layout)
LANES = ("core", "pack", "review")
ACCEPT_RE = re.compile(r"^#{2,3}\s*Acceptance\b", re.I | re.M)
ACCEPT_EXEMPT = NL.NO_LANE | {"needs-triage", "later", "P0"}

def with_defaults(lab, paths, given=None):
    """#3845: the runner's defaults on a new issue, only for a kind of label the caller did not give: model:sonnet, effort:medium, a lane (core when a path is a core file, else pack)."""
    lab = list(lab)
    if not any(l.startswith("model:") for l in lab): lab.append("model:sonnet")
    if not any(l.startswith("effort:") for l in lab): lab.append("effort:medium")
    is_core = any(Path(p).name in CORE_FILES and str(p).replace("\\", "/").startswith("oren2/") for p in paths)   # game-tree-ok: only the path text is compared, nothing is read
    if set(LANES) & set(given or ()): lab = [l for l in lab if l not in LANES or l in given]   # #5795: a lane the caller named replaces the project's standard one (one lane label)
    if is_core and given is not None and not set(LANES) & set(given): lab = [l for l in lab if l not in LANES]   # the project's standard lane label (pack) gives way to core when the caller named no lane
    if not set(LANES) & set(lab): lab.append("core" if any(Path(p).name in CORE_FILES and str(p).replace("\\", "/").startswith("oren2/") for p in paths) else "pack")   # game-tree-ok: only the path text is compared, nothing is read
    return lab

def _fields(**kv): return [x for k, v in kv.items() for x in ("-f", f"{k}={v}")]

def plan(kind, project, title, body, labels=(), head=None, reg=None, paths=(), creator_name="agent", drop=(), draft=False, pr_repo=None):
    """#1448: REST only (`gh api`): a cloud session has no GraphQL, so no `gh issue create` / `gh pr create` porcelain.
    cmd creates the issue/PR; a PR takes its labels through the issues API afterwards (label_args). pr_repo (#6743, PR only): that repo, without the project's labels."""
    pr = P.get(project, reg); repo = pr["repo"] if kind == "pr" else P.issue_repo(project, reg)   # #5832
    if pr_repo: pr, repo = {}, pr_repo
    lab = [l for l in dict.fromkeys([*pr.get("labels", []), *labels, *(["question"] if kind == "question" else [])]) if l not in drop]   # drop: standard labels the caller takes off (#4343)
    if kind == "issue":
        if pr.get("kind") != "infra" and not {project, f"area:{project}"} & set(mission.with_tags(list(lab), title, paths, project)): lab.append(project)   # #5720: the project's label: it ranks at the project rung
        lab = with_defaults(lab, paths, labels)
        if not NL.is_task({"title": title, "labels": [l for l in lab if l != "ready-for-agent" or l in labels]}):      # #5344: not work: the one mark, never picked by a lane
            lab = [l for l in lab if l != "ready-for-agent"] + [NL.NOT_TASK]
    if kind != "pr": lab = mission.with_tags(lab, title, paths, project); lab = [l for l in lab if not l.startswith(creator.PREFIX)] + [creator.label(creator_name)]   # #3957: one `area:` and (when that project has them) one `sub:` tag on every new issue; #4315: exactly one `creator:` tag
    if kind != "pr": import task_hygiene as TH; lab += TH.priority_for(title, lab)   # #5711: a P on every new issue, whatever `intake-rules` says; after the creator: tag, which the rule reads
    if kind == "pr":
        cmd = ["api", "-X", "POST", f"repos/{repo}/pulls", *_fields(title=title, body=body, base="main", head=head or current_branch()), *(["-F", "draft=true"] if draft else [])]   # -F: a JSON boolean, not the string "true"
    else:
        cmd = ["api", "-X", "POST", f"repos/{repo}/issues", *_fields(title=title, body=body), *[x for l in lab for x in ("-f", f"labels[]={l}")]]
    return {"repo": repo, "project": project, "labels": lab, "cmd": cmd}

def _alarm_state(new=None):
    """#4343: the alarm-text counts and passes, .runs/alarm_text.json (read with a default; a bad file = empty)."""
    import runner as R
    p = R.RUNS / "alarm_text.json"
    if new is not None:
        try: p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(new), encoding="utf-8")
        except OSError: pass
        return new
    try: d = json.loads(p.read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def read_body(path):
    """#6743: the text of --body-file -> (text, ''), else ('', why it is refused)."""
    try: text = Path(path).read_text(encoding="utf-8-sig") if path else None
    except UnicodeDecodeError: return "", f"--body-file {path}: not UTF-8 text"
    except OSError: text = None
    if text is None: return "", f"--body-file {path!r}: file not found or unreadable"
    return (text, "") if text.strip() else ("", f"--body-file {path}: the file is empty")

def open_pr_url(repo, head, run=None):
    """#6743: the address of the open PR of this branch, or ''. An unreadable list raises DuplicateCheckError."""
    owner_head = head if ":" in head else f"{repo.split('/')[0]}:{head}"
    r = (run or gh)(["api", f"repos/{repo}/pulls?state=open&head={owner_head}"], capture_output=True, text=True)
    try: got = json.loads(r.stdout or "") if not r.returncode else None
    except (ValueError, TypeError): got = None
    if not isinstance(got, list): raise DuplicateCheckError(f"gh api pulls failed (exit {r.returncode}): {(r.stderr or '').strip()[:200]}")
    return next((p.get("html_url") or f"https://github.com/{repo}/pull/{p.get('number')}" for p in got), "")

def current_branch():
    r = utf8run.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True)
    return r.stdout.strip()

def label_args(repo, number, labels):
    return ["api", "-X", "POST", f"repos/{repo}/issues/{number}/labels", *[x for l in labels for x in ("-f", f"labels[]={l}")]]

class DuplicateCheckError(Exception): pass

# #4354: alarm issues that need no PR (the orchestrator checks and closes them) are filed without the ready label
NO_PR_TITLES = ("Failure with no ticket", "Repeated runner failure:", "Health regression:")
NEAR_S = 600   # #4354: a near-same title filed within 10 minutes is refused

def drop_ready(title, labels):
    """Pure: labels for `title`; a no-PR alarm issue never carries ready-for-agent."""
    return [l for l in labels if l != "ready-for-agent"] if str(title).startswith(NO_PR_TITLES) else list(labels)

def _norm(t):
    import re
    return re.sub(r"[^a-z0-9\u0590-\u05ff]+", " ", str(t).lower()).strip()

def near_same(title, items, now=None):
    """Pure (#4354): issues (dicts with title, created_at ISO) created in the last NEAR_S s whose title equals ours once case, punctuation and spaces are ignored (digits are kept, so run #12 and run #13 differ)."""
    import datetime
    now = now if now is not None else datetime.datetime.now(datetime.timezone.utc).timestamp()
    out = []
    for i in items:
        try: ts = datetime.datetime.fromisoformat(str(i["created_at"]).replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError): continue
        if 0 <= now - ts <= NEAR_S and _norm(i.get("title")) == _norm(title): out.append(i)
    return out

def rest_list(repo, run=None):
    """The last 200 issues (open and closed) by REST (#1448). An unreadable read raises DuplicateCheckError (#981)."""
    items = []
    for page in (1, 2):
        r = (run or gh)(["api", f"repos/{repo}/issues?state=all&per_page=100&page={page}"], capture_output=True, text=True)
        if r.returncode: raise DuplicateCheckError(f"gh api issues failed (exit {r.returncode}): {(r.stderr or '').strip()[:200]}")
        try: got = json.loads(r.stdout or "")
        except (ValueError, TypeError): raise DuplicateCheckError("gh api issues gave empty or unreadable output")
        if not isinstance(got, list): raise DuplicateCheckError("gh api issues gave unexpected output")
        items += [{"number": i["number"], "title": i["title"], "state": str(i.get("state", "")).upper(), "created_at": i.get("created_at", ""), "body": i.get("body") or "", "labels": i.get("labels") or []} for i in got if "pull_request" not in i]
        if len(got) < 100: break
    return items

def cached_list(repo):
    """The issue list from the watchdog's gh cache (open + last closed) -> (items, cache time); None = cache stale, missing or without this repo."""
    import ghcache
    c = ghcache._usable(__import__("time").time())
    sec = ghcache._section(c, repo) if c else None
    if not sec or not sec.get("open_complete") or not (sec.get("open") or sec.get("closed")): return None
    return [{"number": i["number"], "title": i["title"], "state": state, "created_at": i.get("createdAt", ""), "body": i.get("body") or "", "labels": i.get("labels") or []}
            for state, key in (("OPEN", "open"), ("CLOSED", "closed")) for i in sec.get(key) or []], c["ts"]

def issue_list(repo, run=None, timing=None):
    """Use a fresh cache or one live list read, plus the issues queued or filed here since."""
    if timing is None:
        timing = FilingTiming()
    with timing.step("list_cache"):
        import jobq
        got = cached_list(repo)
    src = "cache" if got else "live"
    with timing.step(f"list_{src}"):
        items, since = got if got else (rest_list(repo, run), time.time())
        have = {i["number"] for i in items}
        items = items + [i for i in jobq.known_issues(repo, since - 60) if i["number"] not in have]
    return items, src

def duplicates(repo, title, run=None, items=None):
    """Open or closed issues in `repo` whose title equals ours (case-insensitive). `items` = an issue_list already read."""
    if items is None: items = rest_list(repo, run)
    exact = [i for i in items if i["title"].strip().lower() == title.strip().lower()]
    return exact or near_same(title, items)      # #4354: a near-same title within 10 min counts as a duplicate

def open_issues(repo, run=None, items=None):
    """Open issues (number, title, body) of `repo`, for the intake overlap check (#2052). Unreadable -> []."""
    if items is not None: return [i for i in items if i["state"] != "CLOSED" and isinstance(i["number"], int)]      # a queued issue has no number yet
    r = (run or gh)(["api", f"repos/{repo}/issues?state=open&per_page=100"], capture_output=True, text=True)
    try: got = json.loads(r.stdout or "") if not r.returncode else []
    except (ValueError, TypeError): return []
    return [i for i in got if isinstance(i, dict) and "pull_request" not in i]

def overlap_note(repo, title, body, run=None, items=None):
    """#2052, #5268: the open issues that name the same files, for a note to the filer; the body is never changed (the start-time rule keeps them apart)."""
    import churn
    return churn.overlaps(title, body, open_issues(repo, run, items))

FILES_WARN = ("note: the task text names no file. Add a `Files: path, path` line (the files the work will change) so a task that shares only a part with another can start while the rest waits "
              "(the groomer can split it) and the intake names only a real shared file. Not refused; the groomer may add a guessed line later.")

def files_warning(title, body, labels=(), project_kind="infra"):
    """#5068 (g4): '' or the one-line warning for a new task (issue) whose text names no file and has no Files line. Not for a game task, an owner order or a question (the caller passes issues only)."""
    import churn
    if project_kind == "game" or {"game", "area:game", "owner-order"} & set(labels): return ""
    if churn.paths_in(f"{title}\n{body}") - set(churn.BUILT) or any(churn.FILES_ANY.match(l) for l in str(body or "").split("\n")): return ""
    return FILES_WARN

SIMILAR_SHOWN = 8
def similar_matches(repo, title, items):
    """Rank both pools once. Intake's title tidy only changes whitespace and trailing periods,
    which the similarity normalizer already handles. Filter older results out for intake."""
    import ghcache, task_hygiene as TH
    have = {i["number"] for i in items}
    older = [i for i in (ghcache.closed_index() if repo == ghcache.REPO else []) if i["number"] not in have]
    return TH.similar(title, [*items, *older])

def similar_warning(repo, title, items, *, matches=None):
    """#5704: '' or ONE line naming the tasks whose title is the same or 0.8 similar: open and closed, also the closed ones older than the cache's last 300
    (ghcache.closed_index; none in a cloud session). Only a warning, whatever the intake-rules mode: a match found only in that index never refuses."""
    near = similar_matches(repo, title, items) if matches is None else matches
    if not near: return ""
    name = lambda i: f"{'#' if isinstance(i['number'], int) else 'queued '}{i['number']} ({str(i['state']).lower()})"
    more = len(near) - SIMILAR_SHOWN
    return "warning: similar tasks exist: " + ", ".join(name(i) for i in near[:SIMILAR_SHOWN]) + (f" and {more} more" if more > 0 else "") + "; if one is the same work, comment there or reopen it"

def stage1(o, pl, items, matches=None):
    """#4485 stage 1 of the task hygiene, for a new issue. Mutates o.title / o.body / o.label (tidy text, the card, a priority). -> 2 = refused (reason printed), a new plan, or None (off, or any failure: file as today)."""
    try:
        import task_hygiene as TH
        mode = TH.mode_intake()
        if mode == "off": return None
        res = TH.intake(o.title, o.body, pl["labels"], o.creator, items, mode=mode, matches=matches)
        for h in res["hints"]: print(f"hint: {h}", file=sys.stderr)
        if res["would_refuse"] and mode == "log": print(f"would refuse (log mode): {res['reason']}", file=sys.stderr)
        if not res["ok"]: print(res["reason"], file=sys.stderr); return 2
        if mode != "on": return None
        o.title, o.body, o.label = res["title"], res["body"], [*o.label, *res["add_labels"]]
        return plan(o.kind, resolve(o.project, o.path)[0], o.title, o.body, o.label, o.head, paths=o.path, creator_name=o.creator)
    except Exception: return None

_DRY_N = 0
def dry_report(kind, pl, title, body, head, dups, src="none"):
    """#2196: the one JSON object a dry run prints: a synthetic id (dry-0001 ... per run, never an issue number), what would be filed, and the duplicate check. Only GET calls ran."""
    global _DRY_N
    _DRY_N += 1
    d = {"id": f"dry-{_DRY_N:04d}", "kind": kind, "repo": pl["repo"], "project": pl["project"], "labels": pl["labels"],
         "payload": {"title": title, "body": body, **({"head": head or current_branch()} if kind == "pr" else {})}, "duplicates": dups, "duplicates_source": src}
    return json.loads(scrub.scrub(json.dumps(d, ensure_ascii=False)))

class FilingTiming:
    """One local JSON line containing only timings and fixed CLI metadata."""
    def __init__(self, cli=False):
        self.started = _STARTED if cli else time.perf_counter()
        self.steps = dict.fromkeys((
            "list_cache", "list_live", "duplicates", "value_gate", "similar_title",
            "intake_rules", "cap", "alarm", "overlap", "queue_write", "post", "prepare",
        ), 0.0)
        self.steps["imports"] = _IMPORTS_S if cli else 0.0
        self.kind = None
        self.wait = self.owner_order = self.dry_run = False
        self.outcome = "failed"

    def refuse(self):
        self.outcome = "refused"
        return 2

    @contextmanager
    def step(self, name):
        start = time.perf_counter()
        # Queue writes inside the value gate or cap have their own timing.
        nested_before = sum(self.steps.values())
        try:
            yield
        finally:
            self.steps[name] += time.perf_counter() - start - (sum(self.steps.values()) - nested_before)

    def append(self):
        try:
            import rundir
            runs = rundir.runs()
            runs.mkdir(parents=True, exist_ok=True)
            row = {
                "at": time.time(), "kind": self.kind, "wait": self.wait,
                "owner_order": self.owner_order, "dry_run": self.dry_run,
                "outcome": self.outcome, "total_s": time.perf_counter() - self.started,
                "steps_s": self.steps,
            }
            with (runs / "file-timing.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps(row) + "\n")
        except Exception:
            pass


def main(argv=None, *, cli=False):
    timing = FilingTiming(cli)
    try:
        return _main(argv, timing)
    finally:
        timing.append()


def _main(argv, timing):
    a = argparse.ArgumentParser(prog="file.py")
    a.add_argument("kind", choices=["issue", "pr", "question", "comment"])
    a.add_argument("--wait", action="store_true", help="#5283: post now and print the URL (default: queue, print `queued <id>`; the watchdog posts)")
    a.add_argument("--issue", type=int, help="comment only: the issue or PR number")
    a.add_argument("--project"); a.add_argument("--path", action="append", default=[])
    a.add_argument("--title", default=""); a.add_argument("--body"); a.add_argument("--label", action="append", default=[])
    a.add_argument("--body-file", help="pr only (#6743): the PR text is read from this file (write it with the Edit or Write tool), so no text is in the command")
    a.add_argument("--draft", action="store_true", help="pr only (#6743): open it as a draft")
    a.add_argument("--repo", help="pr only (#6743): owner/name, when the PR goes to a repo this checkout's registry does not name")
    a.add_argument("--head"); a.add_argument("--dry-run", action="store_true")
    a.add_argument("--creator", default="agent", help="issue / question (#4315): who files it, one of " + ", ".join(creator.NAMES) + " (becomes the label creator:<name>)")
    a.add_argument("--area", default="", help="issue / question (#3957): the project tag (a key of [mission.areas] in tools/runner/config.toml); none = picked from --sub, the paths and the title")
    a.add_argument("--sub", default="", help="issue / question (#3957): the sub-project tag (a slug of [mission.subs.<area>]); none = picked from the title, else the project's default")
    a.add_argument("--round", help="question only (#1079): voice|story|screen|weekly-report, a judgment item for the owner round"); a.add_argument("--min", type=int, help="with --round: minutes it takes")
    a.add_argument("--why", default="", help="question only (#3399): one or two sentences: why he is asked")
    a.add_argument("--keep", default="", help="question only (#3399): money|secret|privacy|delete|account-click|merge-system|judgment; none = refused")
    a.add_argument("--owner-order", choices=["A", "B", "C"], help="issue only (#3359): lane of the owner order (A read-only, B owner script, C repo code); needs --quote")
    a.add_argument("--quote", default="", help="with --owner-order: the owner's words")
    try:
        o = a.parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            timing.outcome = "help"
        raise
    timing.kind, timing.wait = o.kind, o.wait
    timing.owner_order, timing.dry_run = bool(o.owner_order), o.dry_run
    if o.kind != "pr" and (o.draft or o.body_file is not None or o.repo): print("--draft / --body-file / --repo are only for `pr`", file=sys.stderr); return timing.refuse()
    if o.body_file is not None:
        if o.body is not None: print("give --body or --body-file, not both", file=sys.stderr); return timing.refuse()
        o.body, why = read_body(o.body_file)
        if why: print(f"refused, nothing filed: {why}", file=sys.stderr); return timing.refuse()
    o.body = o.body or ""
    if o.kind == "comment":
        if not o.issue or not o.body.strip(): print("comment needs --issue N and --body", file=sys.stderr); return timing.refuse()
        repo = P.issue_repo(resolve(o.project, o.path)[0])
        cmd = ["api", "-X", "POST", f"repos/{repo}/issues/{o.issue}/comments", *_fields(body=o.body)]
        if o.dry_run: timing.outcome = "dry-run"; print(scrub.scrub(json.dumps({"repo": repo, "issue": o.issue, "body": o.body}, ensure_ascii=False))); return 0
        with timing.step("queue_write"):
            q = queue({"args": cmd, "repo": repo, "comment": {"n": o.issue, "body": o.body}}, o.wait)
        if q:
            timing.outcome = "queued"
            return 0
        with timing.step("post"):
            r = gh(cmd, capture_output=True, text=True)
        if not r.returncode: timing.outcome = "posted"
        if r.stdout: print(_url(r.stdout))
        if r.stderr: print(r.stderr, file=sys.stderr, end="")
        return r.returncode
    with timing.step("prepare"):
        if not o.title.strip(): print(f"{o.kind} needs --title", file=sys.stderr); return timing.refuse()
        if o.owner_order or o.quote:
            if o.kind != "issue" or not o.owner_order or not o.quote.strip(): print("--owner-order A|B|C needs --quote '<owner words>' and is only for `issue`", file=sys.stderr); return timing.refuse()
            import owner_order
            o.label = [*o.label, owner_order.LABEL, *LANE_LABELS[o.owner_order]]
            o.body = (o.body + "\n\nOwner order (his words): " + o.quote.strip()).strip()
        if o.kind == "question":                              # #3399: the Owner load rule in code: no KEEP kind = no owner question
            import owner_why
            if owner_why.check(o.keep): print(owner_why.REFUSAL, file=sys.stderr); return timing.refuse()
            o.body = (o.body + "\n\n" + "\n".join(owner_why.lines_he({"why": owner_why.plain(o.why), "why_you": owner_why.KEEP[o.keep]}))).strip()
        elif o.why or o.keep: print("--why / --keep are only for `question`", file=sys.stderr); return timing.refuse()
        if o.round or o.min is not None:
            if o.kind != "question" or not o.round: print("--round KIND [--min N] is only for `question`", file=sys.stderr); return timing.refuse()
            import owner_round
            try: o.body = (o.body + "\n\n" + owner_round.marker(o.round, o.min)).strip()
            except ValueError as e: print(e, file=sys.stderr); return timing.refuse()
        if o.kind == "issue": o.label = drop_ready(o.title, o.label)
        if o.kind == "issue" and not ACCEPT_RE.search(o.body) and not ACCEPT_EXEMPT & set(o.label):   # #3845: nothing is filed without the list triage needs
            print("refused, nothing filed: the body has no '## Acceptance' heading. Add `## Acceptance` with one checkable line per point (or label needs-triage / manual / later / P0).", file=sys.stderr); return timing.refuse()
        proj, warn = resolve(o.project, o.path)
        if warn: print(warn, file=sys.stderr)
        if o.area: o.label = [*o.label, mission.AREA + o.area]
        if o.sub: o.label = [*o.label, mission.SUB + o.sub]
        if o.kind == "issue":                                 # #4834: model/effort for the rows the named files decide; the rest stays for the inbox
            import triage_auto; o.label = triage_auto.labels_for(o.path, o.label, o.title, write=not o.dry_run)
        try: pl = plan(o.kind, proj, o.title, o.body, o.label, o.head, paths=o.path, creator_name=o.creator, draft=o.draft, pr_repo=o.repo)
        except ValueError as e: print(e, file=sys.stderr); return timing.refuse()
        items = []
        if o.kind == "issue" and not o.owner_order:           # #5068 (g4): asks for a Files line, never refuses, never changes the exit code
            try: w = files_warning(o.title, o.body, pl["labels"], P.get(proj).get("kind", "infra"))
            except Exception: w = ""
            if w: print(w, file=sys.stderr)
    if o.kind != "pr":
        src, d = "live", None
        try:
            items, src = issue_list(pl["repo"], timing=timing)
            with timing.step("duplicates"):
                d = duplicates(pl["repo"], o.title, items=items)
        except DuplicateCheckError as e:
            if o.dry_run: print(json.dumps({**dry_report(o.kind, pl, o.title, o.body, o.head, [], src), "duplicates_check": {"error": str(e)[:200]}}, ensure_ascii=False)); return 0
            print(f"duplicate check failed, nothing filed: {e}", file=sys.stderr); return 3
        if o.kind == "issue" and not d and not o.owner_order:
            with timing.step("value_gate"):
                done = value_gate_step(o, pl, items, timing)                 # #5716: a factory task an agent opens shows its value, else parked or dropped
            if done is not None: return done
        if o.kind == "issue" and not d:
            matches = None
            with timing.step("similar_title"):
                try:
                    matches = similar_matches(pl["repo"], o.title, items)
                    w = similar_warning(pl["repo"], o.title, items, matches=matches)
                    if w: print(w, file=sys.stderr)
                except Exception:
                    # An unavailable older index must leave the intake check working.
                    pass
            with timing.step("intake_rules"):
                import task_hygiene as TH
                why = TH.measured_refusal(pl["labels"], o.creator, o.body, o.title)
                if why:
                    if not o.dry_run: __import__("hygiene_flags").acted("measured")
                    print(why, file=sys.stderr); return timing.refuse()
                current_ids = {id(i) for i in items}
                current_matches = None if matches is None else [i for i in matches if id(i) in current_ids]
                st1 = stage1(o, pl, items, current_matches)
                if st1 == 2:
                    if not o.dry_run: __import__("hygiene_flags").acted("intake-rules")
                    return timing.refuse()
                if st1: pl = st1
        if o.dry_run: timing.outcome = "dry-run"; print(json.dumps(dry_report(o.kind, pl, o.title, o.body, o.head, [{"number": i["number"], "state": i["state"]} for i in d], src), ensure_ascii=False)); return 0
        if d: print(f"duplicate of #{d[0]['number']} ({d[0]['state']}) in {pl['repo']}: comment there instead", file=sys.stderr); return timing.refuse()
    if o.kind == "issue" and not o.dry_run:
        with timing.step("cap"):
            try:                                              # #4343 1D: the cap on machine-made issues (log mode: counts only); any failure = file as today
                import intake_cap
                cap = intake_cap.for_filing(pl["repo"], o.creator, o.title, o.body, pl["labels"], gh, fetch=lambda: created_today(items),
                                            defer=lambda line, reason: queue_list(o, pl, line, timing, cap_reason=reason))
            except Exception: cap = None
            if cap and cap["action"] == "queued": return 0
            if cap and cap["action"] == "list":
                timing.outcome = "listed"
                print(cap["ref"]); print(f"over the intake cap ({cap['reason']}): the finding is a line on its rolling list, no issue filed", file=sys.stderr); return 0
            if cap and cap["action"] == "low":      # #5068: over the intake cap = the normal low priority, never a shelf label
                o.label = [*(l for l in o.label if not re.fullmatch(r"P[0-3]", str(l))), *cap["labels"]]; pl = plan(o.kind, proj, o.title, o.body, o.label, o.head, paths=o.path, creator_name=o.creator); print(f"priority P3: {cap['reason']}", file=sys.stderr)
        with timing.step("alarm"):
            try:                                              # #4343 1B row 8: an alarm text is one open issue per cause (a repeat = a comment); made ready only after the still-true check passed twice
                if o.creator == "alarm":
                    import alarm_text
                    if alarm_text.HF.on("alarm-text"):   # by WHO files (watchdog, inspector, observer pass --creator alarm), not by the title
                        st = _alarm_state()
                        res = alarm_text.for_filing(o.title, open_issues(pl["repo"], items=items), lambda n, t: gh(["api", "-X", "POST", f"repos/{pl['repo']}/issues/{n}/comments", "-f", f"body={t}"], capture_output=True, text=True).returncode == 0, st)
                        if res[0] == "comment":
                            if res[2] and gh(label_args(pl["repo"], res[1], ["ready-for-agent"]), capture_output=True, text=True).returncode == 0: st.setdefault("readied", {})[str(res[1])] = True; print(f"#{res[1]}: the alarm is still true on the second look: made ready", file=sys.stderr)
                            timing.outcome = "posted"; _alarm_state(st); print(f"same alarm cause as open #{res[1]}: a comment, no new issue", file=sys.stderr); return 0
                        _alarm_state(st)
                        if not res[1] and "ready-for-agent" in pl["labels"]:
                            pl = plan(o.kind, proj, o.title, o.body, o.label, o.head, paths=o.path, creator_name=o.creator, drop=("ready-for-agent",)); print("not ready yet: the still-true check has not passed twice", file=sys.stderr)
            except Exception: pass
            try:                                              # #4345 3C: a spamming creator is paused (stop the line, 6 h at most by the clock): filed, not ready
                import groom_events
                if "ready-for-agent" in pl["labels"] and groom_events.creator_paused(o.creator, labels=pl["labels"]):
                    pl = plan(o.kind, proj, o.title, o.body, o.label, o.head, paths=o.path, creator_name=o.creator, drop=("ready-for-agent",)); print(f"creator {o.creator} is paused for spamming: filed, not ready", file=sys.stderr)
            except Exception: pass
        with timing.step("overlap"):
            near = overlap_note(pl["repo"], o.title, o.body, items=items)
            if near: print(f"note: overlaps open {', '.join(f'#{n}' for n in near)}; no Blocked by added (Blocked by is only for a real dependency)", file=sys.stderr)
    if o.dry_run: timing.outcome = "dry-run"; print(json.dumps(dry_report(o.kind, pl, o.title, o.body, o.head, []), ensure_ascii=False)); return 0
    if o.kind == "pr":                                       # #6743: one open PR per branch
        try: url = open_pr_url(pl["repo"], next(f[5:] for f in pl["cmd"] if f.startswith("head=")))
        except DuplicateCheckError as e: print(f"open PR check failed, nothing filed: {e}", file=sys.stderr); return 3
        if url:
            timing.outcome = "posted"; print(url)
            print("a PR of this branch is already open: none opened", file=sys.stderr); return 0
    if o.kind != "question" and not o.owner_order:      # owner questions and owner orders (their triage line needs the number) are never queued
        payload = {"args": pl["cmd"], "repo": pl["repo"], "title": o.title, "labels": pl["labels"],
                   **({"pr": True} if o.kind == "pr" else {"body": o.body})}
        with timing.step("queue_write"):
            q = queue(payload, o.wait)
        if q:
            timing.outcome = "queued"
            value_gate_count(o)
            return 0
    with timing.step("post"):
        r = gh(pl["cmd"], capture_output=True, text=True)
        if not r.returncode:
            timing.outcome = "posted"
            value_gate_count(o)
        if r.stdout: print(_url(r.stdout))
        if r.stderr: print(r.stderr, file=sys.stderr, end="")
        if o.kind == "issue" and not r.returncode:
            try:                      # only a cached list can lag behind a filing just made
                if src == "cache": import jobq; jobq.record_filed(pl["repo"], json.loads(r.stdout)["number"], o.title, o.body)
            except (ValueError, KeyError, TypeError): pass
        if o.owner_order and not r.returncode: return triage(pl["repo"], r.stdout, o.owner_order)
        if r.returncode or o.kind != "pr" or not pl["labels"]: return r.returncode
        try: n = json.loads(r.stdout)["number"]
        except (ValueError, KeyError, TypeError): print("PR created but its number is unreadable: labels not added", file=sys.stderr); return 4
        return gh(label_args(pl["repo"], n, pl["labels"]), capture_output=True, text=True).returncode

def value_gate_step(o, pl, items, timing):
    """#5716 (value_gate.py, flag `value-gate`). -> None = file it (an accepted one gets its `value:` label and the priority of its rung, #5712), else the exit code: 2 dropped, 0 parked on the creator's rolling list
    (no worker starts a list). A parked line that cannot be written is filed as a task that is not ready, never lost. Any fault in the gate = file as today."""
    try:
        import hygiene_flags, value_gate as VG, intake_cap
        if not hygiene_flags.on("value-gate"): return None
        given, asked = [l for l in o.label if l != "ready-for-agent"], o.body
        v = VG.judge(o.title, o.body, pl["labels"], o.creator, used=VG.used_today(items), short=VG.short())
        if v is None: return None
        record = (lambda *a: None) if o.dry_run else VG.record
        def relabel(labels):                                  # o.label and o.body too: a later re-plan keeps them
            o.label, o.body = labels, VG.with_reason(o.body, labels)
            pl.clear(); pl.update(plan(o.kind, resolve(o.project, o.path)[0], o.title, o.body, o.label, o.head, paths=o.path, creator_name=o.creator))
        if v["verdict"] == "accepted":
            o.vg_tier = v["tier"]
            relabel([*VG.rung_labels(o.label, v["tier"], o.title), VG.LABEL + v["tier"]])      # #5712: the verdict sets the rung of the ladder
            return None
        if v["verdict"] == "dropped":
            record("dropped", "")
            if not o.dry_run: hygiene_flags.acted("value-gate")
            print(f"refused, nothing filed: {v['why']} (#5716; an owner order: --owner-order A|B|C --quote)", file=sys.stderr); return timing.refuse()
        record("parked", v["tier"])
        if not o.dry_run: hygiene_flags.acted("value-gate")
        print(f"parked, no task filed: {v['why']} (#5716)", file=sys.stderr)
        relabel(VG.rung_labels(o.label, v["tier"], o.title))
        if o.dry_run: return None                            # the dry run report still follows
        line = intake_cap.list_line(o.creator, o.title, o.body, time.time())
        if v.get("cap"):                                      # #6534: week_fill.promote() files it again when the queue runs low
            clean = scrub.scrub_all                           # scrubbed here: the JSON escapes would hide a name from the gh scrub
            line += " " + VG.cap_marker({"title": clean(o.title), "body": clean(asked), "labels": given, "creator": o.creator, "project": pl["project"], "paths": o.path})
        if queue_list(o, pl, line, timing): return 0
        ref = intake_cap.gh_append_line(pl["repo"], gh)(o.creator, line)
        if ref:
            timing.outcome = "parked"
            print(ref)
            return 0
        if "labels[]=ready-for-agent" in pl["cmd"]:
            i = pl["cmd"].index("labels[]=ready-for-agent"); del pl["cmd"][i - 1:i + 1]; pl["labels"].remove("ready-for-agent")
        o.label = [l for l in o.label if l != "ready-for-agent"]
        return None
    except Exception as e:
        print(f"value gate failed ({e!r}): filed without it (#5716)", file=sys.stderr); return None

def value_gate_count(o):
    """#5716: an accepted task is counted (weekly number, daily cap) only after it was queued or created."""
    tier = getattr(o, "vg_tier", "")
    if not tier: return
    try:
        import value_gate
        value_gate.record("accepted", tier)
    except Exception as e: print(f"value gate count failed ({e!r}) (#5716)", file=sys.stderr)

def queue(payload, wait):
    """Return the printed id, or an empty string when the caller posts now."""
    import jobq
    if wait: return ""
    if not jobq.alive(): return ""
    jid = jobq.enqueue("gh", payload)
    print(f"queued {jid}")
    print("the watchdog posts it (#5283); add --wait when you need the number or URL at once", file=sys.stderr)
    return jid


def queue_list(o, pl, line, timing, *, cap_reason=None):
    """Queue the rolling-list line with a complete, non-ready fallback issue."""
    if o.wait or o.owner_order: return ""
    import jobq
    with timing.step("queue_write"):
        if not jobq.alive(): return ""
        args = list(pl["cmd"])
        if "labels[]=ready-for-agent" in args:
            i = args.index("labels[]=ready-for-agent")
            del args[i - 1:i + 1]
        jid = jobq.enqueue("gh", {
            "args": args, "repo": pl["repo"], "title": o.title, "body": o.body,
            "rolling_list": {"creator": o.creator, "line": line, "cap_reason": cap_reason},
        })
    timing.outcome = "listed" if cap_reason else "parked"
    print(f"parked: queued {jid}")
    if cap_reason:
        print(f"over the intake cap ({cap_reason}): the finding was queued for its rolling list", file=sys.stderr)
    return jid


def created_today(items):
    """The issues of the last 24 h in the shape intake_cap counts (from the list already read)."""
    import calendar, time, intake_cap
    out = []
    for i in items:
        try: at = calendar.timegm(time.strptime(i["created_at"], "%Y-%m-%dT%H:%M:%SZ"))
        except (KeyError, ValueError): continue
        if at >= time.time() - 86400: out.append({"number": i["number"], "title": i["title"], "created": at, "labels": intake_cap._names(i["labels"])})
    return out

LANE_LABELS = {"A": ["review"], "B": [NL.HAND], "C": ["pack"]}    # #3359: the labels of each owner-order lane (owner_order.lane reads them back)

def eta_line(n):
    """eta.py's one line for issue n (it logs the ETA too)."""
    import eta, time
    issues = eta.load_issues(); now = time.time(); r = eta.eta(n, issues, eta.stats.read_events(), now); eta.log_eta(r, now)
    return eta.format_eta(r, now)

def split_eta(line):
    """'#n: today ~21:00 (basis)...' -> (eta text, basis); no data -> ('no time given', the line's reason)."""
    import re
    line = line.strip()
    m = re.match(r"#\d+: no data \((.*?)\) -> no time given(?: \[(.*?)\])?", line)
    if m: return "no time given", m.group(1) + ("; " + m.group(2) if m.group(2) else "")
    m = re.match(r"#\d+: (.*?) \((.*)\)(?:; separately.*)?$", line)
    return (m.group(1), m.group(2)) if m else ("no time given", line)

def triage(repo, out, lane):
    """#3359: after filing an owner order: eta.py, then the ONE triage message (owner_order.triage_line) as a comment on it."""
    import owner_order
    try: n = json.loads(out)["number"]
    except (ValueError, KeyError, TypeError): print("order filed but its number is unreadable: no triage message", file=sys.stderr); return 4
    try: eta_text, basis = split_eta(eta_line(n))
    except Exception as e: eta_text, basis = "no time given", f"eta.py failed: {str(e)[:120]}"
    msg = owner_order.triage_line(n, lane, eta_text, basis)
    c = gh(["api", "-X", "POST", f"repos/{repo}/issues/{n}/comments", *_fields(body=msg)], capture_output=True, text=True)
    print(msg); return c.returncode

def _url(out):
    try: return json.loads(out).get("html_url") or out.strip()
    except (ValueError, AttributeError): return out.strip()

if __name__ == "__main__": sys.exit(main(cli=True))
