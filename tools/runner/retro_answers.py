#!/usr/bin/env python3
"""#1826: the daily retro loop. Every `RETRO:` recommendation of the 'Daily retro <date>' issue gets ONE answer line from the orchestrator:
`ANSWER <n>: #<issue>` or `ANSWER <n>: declined: <reason>` (a comment on the retro issue, or `| ANSWER: ...` at the end of the RETRO line).
The next retro opens with one `SYMPTOM: <name> | NOW: gone|still there | COUNT: a -> b` line per symptom of the night before (counts only, no play data).
#4313: the retro is ONE standing issue 'Daily retro'; each day's report is a comment starting with `<!-- retro-day YYYY-MM-DD -->`. An ANSWER comment belongs to the
newest report before it. A recommendation with no answer after DROP_DAYS days is dropped: it is listed as dropped and no longer asked for.
Pure + read-only. Usage: python3 tools/runner/retro_answers.py <retro issue number>   (prints the recommendations with no answer; exit 1 if any)"""
import re, sys, json
from datetime import date as _date

REC = re.compile(r"^\s*[-*\d.]*\s*`?RETRO:\s*(.*?)\s*(?:\|\s*EVIDENCE:\s*(.*?))?\s*(?:\|\s*ANSWER:\s*(.*?))?`?\s*$", re.M | re.I)
ANS = re.compile(r"^\s*ANSWER\s+(\d+)\s*:\s*(#\d+|declined:\s*\S.*)\s*$", re.M | re.I)
SYM = re.compile(r"^\s*SYMPTOM:\s*(.*?)\s*\|\s*NOW:", re.M | re.I)

def parse_recs(body):
    return [{"n": i, "text": m.group(1), "answer": (m.group(3) or "").strip()} for i, m in enumerate(REC.finditer(body or ""), 1)]

def answered_numbers(comments):
    return {int(m.group(1)) for c in comments or [] for m in ANS.finditer(c or "")}

def unanswered(body, comments=()):
    done = answered_numbers(comments)
    return [r for r in parse_recs(body) if not r["answer"] and r["n"] not in done]

def main_text(body, comments=()):
    """-> (exit code, text): 1 and the missing recommendations when any has no answer line."""
    miss = unanswered(body, comments)
    if not miss: return 0, "all recommendations answered"
    return 1, "no answer yet for: " + "; ".join(f"{r['n']} ({r['text'][:60]})" for r in miss)

DAY = re.compile(r"<!--\s*retro-day (\d{4}-\d{2}-\d{2})\s*-->")
DROP_DAYS = 3

def day_reports(comments):
    """Pure: comments (bodies, oldest first) of the standing issue -> [{date, body, answers [bodies after it, before the next report]}]."""
    out = []
    for c in comments or []:
        m = DAY.search(c or "")
        if m: out.append({"date": m.group(1), "body": c, "answers": []})
        elif out: out[-1]["answers"].append(c or "")
    return out

def standing_status(comments, today):
    """Pure -> (open [(date, rec)], dropped [(date, rec)]): recommendations of the day reports with no answer; those older than DROP_DAYS days are dropped, not open."""
    t = _date.fromisoformat(today); op, dr = [], []
    for r in day_reports(comments):
        age = (t - _date.fromisoformat(r["date"])).days
        for rec in unanswered(r["body"], r["answers"]): (dr if age > DROP_DAYS else op).append((r["date"], rec))
    return op, dr

def standing_text(comments, today):
    """-> (exit code, text): 1 when a recommendation of the last DROP_DAYS days has no answer; dropped ones are only listed."""
    op, dr = standing_status(comments, today)
    lines = []
    if op: lines.append("no answer yet for: " + "; ".join(f"{d} #{r['n']} ({r['text'][:60]})" for d, r in op))
    if dr: lines.append(f"dropped (older than {DROP_DAYS} days, no ANSWER): " + "; ".join(f"{d} #{r['n']} ({r['text'][:60]})" for d, r in dr))
    return (1 if op else 0), "\n".join(lines) or "all recommendations answered"

def symptom_line(name, before, after):
    return f"SYMPTOM: {name} | NOW: {'gone' if after == 0 else 'still there'} | COUNT: {before} -> {after}"

def parse_symptoms(body):
    return [m.group(1) for m in SYM.finditer(body or "")]

def symptoms_missing(names, body):
    have = set(parse_symptoms(body))
    return [n for n in names if n not in have]

def _gh(path):
    import runner as R      # R.gh: the one gh wrapper (quiet window, utf-8, scrub)
    rc, out = R.gh("api", path, "--paginate")
    if rc: raise SystemExit(f"gh api {path} failed")
    return json.loads(out.replace("][", ","))

if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].isdigit(): print("usage: retro_answers.py <retro issue number>"); sys.exit(2)
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
    import projects
    path = f"repos/{projects.repo_for('infra')}/issues/{sys.argv[1]}"
    issue, comments = _gh(path), [c["body"] for c in _gh(path + "/comments")]
    if issue.get("title") == "Daily retro": code, text = standing_text(comments, _date.today().isoformat())      # #4313
    else: code, text = main_text(issue["body"], comments)
    print(text); sys.exit(code)
