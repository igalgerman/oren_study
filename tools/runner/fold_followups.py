#!/usr/bin/env python3
"""#4343 part 1B (rows 1 and 13 of design section 13): fold the OLD per-PR follow-up issues ("Follow-up from PR #n: ...") into the rolling follow-up list of their area
(#4312), by script, reversibly. No model.
  python3 tools/runner/fold_followups.py            dry run: prints what would be folded (default; changes nothing)
  python3 tools/runner/fold_followups.py --apply    folds at most MAX_PER_RUN issues: for each, its finding lines go into the area's rolling issue (created when none), then the old
                                                    issue gets ONE comment and is closed; every fold is logged (hygiene_log) and written to .runs/fold_followups_undo.json
  python3 tools/runner/fold_followups.py --undo     reverses the last --apply from that file: reopens the old issues, restores the rolling bodies (closes a rolling issue made here)
Any other flag: exit 2. Never closes anything else, never in one silent sweep: one printed line per fold, a cap per run, an undo file. The gh calls go through the injected `gh(*args) -> (rc, out)`."""
import hashlib, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

MAX_PER_RUN = 25
UNDO = "fold_followups_undo.json"

def _names(labels): return [l.get("name") if isinstance(l, dict) else l for l in labels or []]

def finding_lines(body, day=""):
    """The finding lines (`- ...`) of an old per-PR follow-up body; each gets an fp: token (a hash of the text when it has none) and the fold day `d:` (so the 7-day cleanup applies)."""
    out = []
    for l in (body or "").splitlines():
        if not l.startswith("- ") or not l[2:].strip() or l.startswith("- (cleanup"): continue
        if "fp:" not in l: l += f" fp:{hashlib.sha1(l.encode('utf-8')).hexdigest()[:8]}"
        if day and not re.search(r"\bd:\d{4}-\d\d-\d\d\s*$", l): l += f" d:{day}"
        out.append(l)
    return out

def plan(issues, day=""):
    """Pure. issues = open `followup` issues [{number, title, body, labels}] -> [{old, area, lines}] for the old per-PR ones (never a rolling one, never one that runs)."""
    import severity
    out = []
    for i in sorted(issues, key=lambda x: x["number"]):
        t = i.get("title") or ""
        if not t.startswith(severity.FOLLOWUP_TITLE) or "in-progress" in _names(i.get("labels")): continue
        lines = finding_lines(i.get("body"), day)
        fs = [{"where": (re.search(r"@(\S+?:\d+)", l) or [0, ""])[1]} for l in lines]
        out.append({"old": i["number"], "area": severity.followup_area([f for f in fs if f["where"]]), "lines": lines})
    return out

def _issues(gh):
    rc, out = gh("issue", "list", "--state", "open", "--label", "followup", "--limit", "1000", "--json", "number,title,body,labels")
    try: rows = json.loads(out) if rc == 0 else None
    except ValueError: rows = None
    return rows if isinstance(rows, list) else None

def _num(out):
    m = re.search(r"/issues/(\d+)", out or ""); return int(m[1]) if m else 0

def apply(gh, runs, day=None, now=None, apply_=True, say=print, log=None):
    """-> list of folds [{old, rolling, created, rolling_old_body, lines}]. apply_=False: the dry run (nothing written, nothing sent)."""
    import severity, hygiene_log
    day = day or __import__("israel_time").day(); now = time.time() if now is None else now
    log = log or hygiene_log.log_action
    rows = _issues(gh)
    if rows is None: say("fold_followups: the follow-up list is unreadable; nothing done"); return []
    rolling = {i["title"]: i for i in rows if (i.get("title") or "").startswith(severity.FOLLOWUP_ROLL)}
    folds = []
    for p in plan(rows, day)[:MAX_PER_RUN]:
        title = severity.followup_title(p["area"]); roll = rolling.get(title)
        have = severity.existing_fps(roll.get("body") if roll else "")
        fresh = [l for l in p["lines"] if not (severity.FP_TOKEN.search(l) and severity.FP_TOKEN.search(l)[1] in have)]
        say(f"{'fold' if apply_ else 'would fold'} #{p['old']} -> {title.split(':')[0]} ({len(fresh)} of {len(p['lines'])} line(s) new)")
        if not apply_: folds.append({"old": p["old"], "area": p["area"], "lines": fresh}); continue
        created, old_body = False, (roll or {}).get("body") or ""
        if roll is None:
            gh("label", "create", "followup", "--color", "ededed", "--force")
            rc, out = gh("issue", "create", "--title", title, "--label", "followup,P3,creator:followup",
                         "--body", f"Rolling list of low-priority review findings (levels 3-5) for the {p['area']} area, one line per finding with its PR. One issue per area; it never spawns another. "
                                   f"It runs only on a budget surplus. Lines older than {severity.FOLLOWUP_DAYS} days that were never started are dropped by the daily cleanup.\n\n## Acceptance\n"
                                   "- Each line below is fixed or deliberately dropped, with the tests that prove it.\n\n" + "\n".join(fresh))
            n = _num(out)
            if rc or not n: say(f"  #{p['old']}: the rolling issue could not be made; left as it is"); continue
            roll = rolling[title] = {"number": n, "title": title, "body": "\n".join(fresh)}; created = True
        elif fresh and gh("issue", "edit", str(roll["number"]), "--body", old_body.rstrip() + "\n" + "\n".join(fresh))[0] != 0:
            say(f"  #{p['old']}: the rolling issue #{roll['number']} could not be edited; left as it is"); continue
        else: roll["body"] = old_body.rstrip() + ("\n" + "\n".join(fresh) if fresh else "")
        if gh("issue", "close", str(p["old"]), "--comment", f"Folded into the rolling follow-up list #{roll['number']} ({len(fresh)} line(s) moved) (#4343). Undo: python3 tools/runner/fold_followups.py --undo")[0] != 0:
            say(f"  #{p['old']}: could not be closed; its lines are in #{roll['number']} (the next run skips them as duplicates)"); continue
        f = {"old": p["old"], "rolling": roll["number"], "created": created, "rolling_old_body": old_body, "lines": fresh}
        folds.append(f)
        log("fold", p["old"], "fold_followups", f"per-PR follow-up folded into rolling list #{roll['number']} ({len(fresh)} line(s))",
            {"reopen": p["old"], "rolling": roll["number"], "created": created, "rolling_old_body": old_body}, now=now)
    if apply_ and folds:
        f = Path(runs) / UNDO; f.parent.mkdir(parents=True, exist_ok=True)
        prev = []
        try: prev = json.loads(f.read_text(encoding="utf-8")).get("folds", [])
        except (OSError, ValueError, AttributeError): pass
        f.write_text(json.dumps({"ts": now, "folds": prev + folds}, ensure_ascii=False), encoding="utf-8")
    return folds

def undo(gh, runs, say=print, log=None, now=None):
    """Reverse the folds in the undo file, newest first. -> how many were undone. The file is removed when every fold was undone."""
    import hygiene_log
    log = log or hygiene_log.log_action
    f = Path(runs) / UNDO
    try: folds = json.loads(f.read_text(encoding="utf-8")).get("folds", [])
    except (OSError, ValueError, AttributeError): say("fold_followups: no undo file"); return 0
    left, n = [], 0
    for x in reversed(folds):
        ok = gh("issue", "reopen", str(x["old"]), "--comment", f"Fold undone (#4343): the lines stay in #{x['rolling']} until it is cleaned.")[0] == 0
        if ok and x.get("created"): ok = gh("issue", "close", str(x["rolling"]), "--comment", f"The rolling list made by the fold is closed: the fold of #{x['old']} was undone (#4343).")[0] == 0
        elif ok: ok = gh("issue", "edit", str(x["rolling"]), "--body", x.get("rolling_old_body") or "")[0] == 0
        if ok:
            n += 1; say(f"undone: #{x['old']} reopened, #{x['rolling']} restored")
            log("rewrite", x["old"], "fold_followups", f"fold undone: #{x['old']} reopened, rolling list #{x['rolling']} restored", {"fold": x}, now=now)
        else: left.append(x); say(f"undo of #{x['old']} failed; kept in the undo file")
    if left: f.write_text(json.dumps({"ts": time.time(), "folds": list(reversed(left))}, ensure_ascii=False), encoding="utf-8")
    else:
        try: f.unlink()
        except OSError: pass
    return n

def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if any(x not in ("--apply", "--undo", "--dry-run") for x in a) or ("--apply" in a and "--undo" in a): print(__doc__); return 2
    import runner as R
    if "--undo" in a: undo(R.gh, R.RUNS); return 0
    apply(R.gh, R.RUNS, apply_="--apply" in a)
    return 0

if __name__ == "__main__": sys.exit(main())
