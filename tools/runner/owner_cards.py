"""#2781 the owner's merge cards: ONE short list (a line per PR, one plain sentence why it is his) and the 7-day audit.
  python3 tools/runner/owner_cards.py list            open PRs that are the owner's now (Hebrew, one line each; empty = nothing waits)
  python3 tools/runner/owner_cards.py audit [days]    every PR updated in the last `days` (default 7): the rule that sent it to the owner (old rule),
                                                      and whether the narrower rule (approver.comment_only) still needs him
Read-only: GitHub REST reads only. No play data: PR numbers, titles, file paths and rule names only."""
import calendar, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

def _names(labels): return [l.get("name") if isinstance(l, dict) else l for l in labels or []]

def reason(files, labels, patches, narrow=True):
    """Pure: '' when the owner is not needed, else the english reason (the rule that triggered): the owner_reason rules, or a Tier R label."""
    import merge_rules
    why = merge_rules.owner_reason(files, labels, patches, narrow)
    if why: return why
    return "carries the owner-merge / no-automerge label" if {"owner-merge", "no-automerge"} & set(_names(labels)) else ""

def classify(rows):
    """Pure: rows [{number, title, files, patches, labels}] -> [{number, title, owner, owner_before, why, why_before, he}]; `before` = the rule without comment_only."""
    import owner_areas
    out = []
    for r in rows:
        now = reason(r.get("files"), r.get("labels"), r.get("patches"), True)
        before = reason(r.get("files"), r.get("labels"), r.get("patches"), False)
        out.append({"number": r["number"], "title": r.get("title") or "", "owner": bool(now), "owner_before": bool(before), "why": now, "why_before": before,
                    "he": owner_areas.plain_he(now, r.get("labels")) or "שינוי במנגנון המיזוג או בתהליכי העבודה" if now else ""})
    return sorted(out, key=lambda d: d["number"])

def short_list(rows):
    """Pure: one line per owner card: '#n title - אצלך כי: <plain sentence>'. No cards -> one plain line."""
    cards = [d for d in classify(rows) if d["owner"]]
    if not cards: return "אין כרגע שינויים שמחכים לאישורך."
    return "\n".join(f"#{d['number']} {d['title'][:70]} - אצלך כי: {d['he']}" for d in cards)

def audit_table(rows):
    """Pure: a markdown table, one row per PR that was the owner's under the old rule or is now: the trigger and whether the owner is still needed."""
    lines = ["| PR | title | old trigger rule | owner needed now? |", "|---|---|---|---|"]
    for d in classify(rows):
        if not (d["owner"] or d["owner_before"]): continue
        now = ("yes: " + d["why"]) if d["owner"] else "no (narrower rule: comment-only edit or test time-budget file)"
        lines.append(f"| #{d['number']} | {d['title'][:60].replace('|', '/')} | {d['why_before'] or '-'} | {now} |")
    return "\n".join(lines)

def _rows(days=None, state="open"):
    import runner as R
    cut = time.time() - days * 86400 if days else 0
    prs = []
    for page in range(1, 6):                                  # up to 500 PRs, newest update first
        rc, out = R.run(["gh", "api", f"repos/{R.REPO}/pulls?state={state}&sort=updated&direction=desc&per_page=100&page={page}"])
        batch = json.loads(out or "[]") if rc == 0 else []
        prs += batch
        if len(batch) < 100 or (cut and calendar.timegm(time.strptime(batch[-1]["updated_at"], "%Y-%m-%dT%H:%M:%SZ")) < cut): break
    rows = []
    for p in prs:
        if cut and calendar.timegm(time.strptime(p["updated_at"], "%Y-%m-%dT%H:%M:%SZ")) < cut: continue
        files, pt = R._approver_files(p["number"])
        if files is None: files = []                         # unreadable -> 'no readable file list' -> the owner (the safe answer)
        rows.append({"number": p["number"], "title": p["title"], "files": files, "patches": pt, "labels": p.get("labels") or []})
    return rows

def main(argv):
    if argv[:1] == ["list"]: print(short_list(_rows())); return 0
    if argv[:1] == ["audit"]:
        days = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 7
        print(audit_table(_rows(days, "all"))); return 0
    print(__doc__); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
