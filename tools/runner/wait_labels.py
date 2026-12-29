"""#6594 (owner, 29 Dec 2026): `blocked` means one thing, "waits for another open task". Everything else that stops a task has its own label:
  verifying      merged code that only waits for a live reading (it blocks nothing, #6445);
  stuck          a guard refusal, failed runs or a due decision: one body line says what ends it and who does it;
  waiting-owner  the owner's answer or step: the same kind of line.
None of them (no_lane.HELD) is ever started by the picker. Writers still park with `blocked`; this pass, run by watchdog.auto_wait_pass every minute, gives each task its
own label. A release (ready-for-agent back, or a run going) drops the label and its line. auto_wait.py owns the tasks it marked (`auto-wait`).
The one-time relabel of the open tasks is once(): the watchdog runs it at the first pass, and by hand:
  python3 tools/runner/wait_labels.py [--check | --undo]
--check writes nothing. Each edit of the one-time run goes to .runs/wait_relabel_undo.json before the next one; --undo puts the labels and bodies back."""
import json, re, sys
from pathlib import Path

import atomic_io, auto_wait as AW, blocker_hygiene as BH, due, no_lane as NL, trust

UNDO = "wait_relabel_undo.json"
MERGES = "wait_merges.json"
LOOKUPS_MAX, MERGED_TTL_S, UNMERGED_TTL_S = 10, 86400, 3600      # a merge stays a merge (re-read for a reopen); a new one shows up in the PR cache
EDITS_MAX = 10
STATE_LINE = re.compile(r"^(?:Stuck|Waiting for the owner): .*\(auto\)\s*$")
OWNER_LABELS = {NL.OWNER_STEP, "ready-for-human", "needs-info", "owner-decision"}
OWNER_KINDS = {"owner", "permission", "money", "privacy", "secrets"}
COLORS = {"verifying": "1D76DB", "stuck": "B60205", "waiting-owner": "0E8A16"}
ABOUT = {"verifying": "merged: waits for a live reading (#6594)", "stuck": "stopped: the body says what ends it (#6594)",
         "waiting-owner": "waits for the owner's answer or step (#6594)"}

def strip_state(body):
    """The body without this module's line."""
    lines = (body or "").split("\n")
    keep = [ln for ln in lines if not STATE_LINE.match(ln)]
    return "\n".join(keep).rstrip() if len(keep) < len(lines) else body or ""

def named(i, by, edges):
    """The open tasks this one names: 'Blocked by' (blocker_hygiene.live_edges) or 'Waits for #n'."""
    n = i["number"]
    waits = [b for ln in (i.get("body") or "").splitlines() if AW.LINE.match(ln) or ln.startswith("Waits for #")
             for b in BH.refs(ln) if b != n and b in by and not BH.never_blocks(by[b])]
    return edges.get(n, []) + waits

def merge_time(R, n):
    """The merge time of issue n's PR read live, 0 = none (or an open PR resumes). Raises when it cannot be told."""
    if R.remote.find_pr_repo(n, R.run)[0]: return 0
    pr = R.remote.find_pr_repo(n, R.run, "merged", merged_since=R.reopened_at(n, 1, strict=True) or None,
                               fields="number,headRefName,mergedAt")[0]
    if not pr: return 0
    at = BH.event_time(pr.get("mergedAt"))
    if at is None: raise ValueError(f"#{n}: merged PR with no merge time")
    return at

def recall(cache, runs, lookup, now, limit=LOOKUPS_MAX):
    """The PR cache holds the last 100 PRs only, so 'not in it' is not 'never merged'. For each held task that may wait for a reading and has no PR
    in the cache: the kept record, else a live lookup(n). -> ({n: merge time}, {n that cannot be told now}); both go to blocker_hygiene.with_readings."""
    if not cache or cache.get("prs") is None: return {}, set()
    import world_map as WM      # here, not at the top: a broken world_map must not stop this module from loading (#6209)
    cached = {WM._pr_issue(p) for _, p in WM.all_prs(cache)}
    path = Path(runs) / MERGES
    try: kept = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): kept = {}
    old, found, unknown, asked = dict(kept), {}, set(), 0
    for i in cache.get("open", []):
        n, L, body = i["number"], BH.names(i), i.get("body") or ""
        if (n in cached or "in-progress" in L or not L & (NL.HELD | AW.DEPENDENCY_HOLDS) or not trust.ok(i)
                or not ("verifying" in L or due.due_of(body) or BH.READING.search(body)
                        or any("The issue stays open:" in (c.get("body") or "") for c in trust.only(i.get("comments"))))):
            continue
        row = kept.get(str(n))
        if not row or now - row["checked"] >= (MERGED_TTL_S if row["at"] else UNMERGED_TTL_S):
            if asked < limit:
                asked += 1
                try: row = kept[str(n)] = {"at": lookup(n), "checked": now}
                except Exception: pass      # an older record stands; with none it is unknown
        if not row: unknown.add(n)
        elif row["at"]: found[n] = row["at"]
    if kept != old:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(path, json.dumps(kept))
    return found, unknown

def _state(i, by, edges, active_prs):
    """-> (the one label the held or merged task should carry or None, what ends it)."""
    L, body = BH.names(i), i.get("body") or ""
    if named(i, by, edges): return ("blocked" if L & NL.HELD else None), ""
    if i.get("merge_unknown"): return None, ""      # merged or not cannot be told: the hold stays as it is
    held = BH.comment_hold(i) is not None or bool(BH.BODY_HOLD.search(body))
    merged = i.get("reading_only") or ("last_merge" in i and i["number"] not in active_prs and due.due_of(body))
    if merged and not L & OWNER_LABELS and not held and NL.is_task(i) and (L & NL.HELD or "ready-for-agent" not in L):
        return "verifying", ""
    if "verifying" in L and not L & (OWNER_LABELS | {"blocked"}) and not held: return "verifying", ""
    if not L & NL.HELD: return None, ""
    kind = AW.held_kind(i)
    if L & OWNER_LABELS or kind in OWNER_KINDS:
        return "waiting-owner", AW.STEPS[kind if kind in OWNER_KINDS else "owner"]
    if kind == "guard": return "stuck", AW.STEPS["guard"]
    if "parked-final" in L: return "stuck", "the orchestrator decides on the run cap: release, split or close"
    if steps := AW.NEXT_STEP.findall(body): return "stuck", re.sub(r"(?i)^.*?next step:\s*", "", steps[-1].strip())
    if kind: return "stuck", AW.STEPS[kind]
    return "stuck", "the orchestrator reads it and releases, splits or closes it"

def plan(i, by, edges, active_prs=frozenset()):
    """-> (add, remove, new body or None) for one open issue."""
    L, old = BH.names(i), i.get("body") or ""
    if AW.MARK in L: return [], [], None
    if "in-progress" in L or ("ready-for-agent" in L and "blocked" not in L and L & set(NL.WAIT_STATES)):
        want, step = None, ""      # it runs, or somebody released it
        remove = L & set(NL.WAIT_STATES)
        add = set()
        if not remove: return [], [], None
    else:
        want, step = _state(i, by, edges, active_prs)
        if want is None: return [], [], None
        add = {want} - L
        remove = (L & NL.HELD) - {want}
        if want != "blocked": remove |= L & {"ready-for-agent"} if L & NL.HELD else set()
    body = strip_state(old)
    if want in ("stuck", "waiting-owner"):
        body = AW.strip(body)
        head = "Stuck" if want == "stuck" else "Waiting for the owner"
        body = (body.rstrip() + f"\n\n{head}: {step.replace(chr(10), ' ')} (auto)").lstrip("\n")
        kept = [ln for ln in old.splitlines() if STATE_LINE.match(ln)]
        if not add and kept and kept[0].startswith(head + ":"): body = old      # written once
    return sorted(add), sorted(remove), None if body == old else body

def tick(open_issues, read, edit, active_prs=frozenset(), skip=frozenset(), limit=EDITS_MAX, log=lambda t: None, record=lambda row: None):
    """One pass over the FULL open list (with reading_only / last_merge from blocker_hygiene.with_readings). Each edit is decided again on the live issue. -> the numbers changed."""
    by = {i["number"]: {**i, "labels": sorted(BH.names(i))} for i in open_issues}
    edges = BH.live_edges(by)
    done = []
    for n, i in sorted(by.items()):
        if len(done) >= limit: break
        if n in skip or not trust.ok(i) or not any(plan(i, by, edges, active_prs)): continue
        live = read(n)
        if not live or live.get("state", "OPEN") != "OPEN" or not BH.comments_read(live): continue
        cur = {**i, **live, "labels": sorted(BH.names(live)), "body": live.get("body") or ""}
        add, remove, body = plan(cur, {**by, n: cur}, BH.live_edges({**by, n: cur}), active_prs)
        if not (add or remove or body is not None) or not edit(n, add, remove, body): continue
        record({"n": n, "added": add, "removed": remove, "old": cur["body"], "new": body})
        done.append(n); log(f"wait labels: #{n} +{add} -{remove}")
    return done

def counts(issues):
    return {s: sum(s in BH.names(i) for i in issues) for s in ("blocked", *NL.WAIT_STATES)}

def _text(c): return ", ".join(f"{k} {v}" for k, v in c.items())

def once(open_issues, read, edit, runs, active_prs=frozenset(), check=False, say=print):
    """The one-time relabel. check: only say what would change. -> the numbers."""
    after = {i["number"]: {**i, "labels": sorted(BH.names(i))} for i in open_issues}
    before, rows = counts(after.values()), []

    def keep(row):
        rows.append(row)
        if not check: atomic_io.write_text(Path(runs) / UNDO, json.dumps(rows, ensure_ascii=False))

    def apply(n, add, remove, body):
        if not check and not edit(n, add, remove, body): return False
        after[n]["labels"] = sorted((set(after[n]["labels"]) - set(remove)) | set(add))
        return True

    if not check: Path(runs).mkdir(parents=True, exist_ok=True)
    done = tick(open_issues, read, apply, active_prs, limit=len(after), record=keep, log=say if check else lambda t: None)
    say(f"{'would change' if check else 'changed'} {len(done)} tasks; before: {_text(before)}; after: {_text(counts(after.values()))}")
    return done

def undo(read, edit, runs, say=print):
    """Put back what once() changed. A body somebody changed since stays."""
    try: rows = json.loads((Path(runs) / UNDO).read_text(encoding="utf-8"))
    except (OSError, ValueError): say("nothing to undo"); return []
    done = []
    for row in rows:
        live = read(row["n"])
        if not live: continue
        body = row["old"] if row["new"] is not None and (live.get("body") or "").strip() == row["new"].strip() else None
        if edit(row["n"], row["removed"], row["added"], body): done.append(row["n"])
    say(f"undone {len(done)} of {len(rows)}")
    return done

def main(argv):
    if argv not in ([], ["--check"], ["--undo"]):
        print(__doc__); return 2
    import runner as R, startup, tempfile

    def read(n):
        rc, out = R.gh("issue", "view", str(n), "--json", "state,body,labels,title,comments,author")
        try: return json.loads(out) if rc == 0 else None
        except ValueError: return None

    def edit(n, add, remove, body):
        args = ["issue", "edit", str(n)] + [x for a in add for x in ("--add-label", a)] + [x for a in remove for x in ("--remove-label", a)]
        for a in add:
            if a in COLORS: R.gh("label", "create", a, "--color", COLORS[a], "--description", ABOUT[a], "--force")
        if body is None: return R.gh(*args)[0] == 0
        with tempfile.TemporaryDirectory(prefix="relabel-") as d:
            f = Path(d) / "body.md"; f.write_text(body, encoding="utf-8", newline="\n")
            return R.gh(*args, "--body-file", str(f))[0] == 0

    if argv == ["--undo"]:
        undo(read, edit, R.RUNS); return 0
    c = startup._cache()
    if not c or not c.get("open_complete"):
        print("the open list is not complete in the GitHub cache: try again after the next watchdog tick"); return 1
    import ready_hold
    import time
    found, unknown = recall(c, R.RUNS, lambda n: merge_time(R, n), time.time(), limit=len(c.get("open", [])))
    issues, _ = BH.with_readings(c, found, unknown)
    once(issues, read, edit, R.RUNS, ready_hold.open_pr_issues(c.get("prs")) | ready_hold.open_pr_issues(ready_hold.game_prs(c)), check=argv == ["--check"])
    return 0

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
