#!/usr/bin/env python3
"""#5674 One command per alarm: `python3 tools/runner/alarm_do.py <RULE> [subject]` reads the state and does the standard action, one short line per item, so an
alarm wake-up of the orchestrator is this call and one line of answer. The watchdog puts the ready command under the alarm (hint(), called by watchdog._alarm_send).
- prs (WAITING-REVIEW, WAITING-FIX, MERGE-GAP): a review PASS -> merge.py (its own guard decides; no PASS for this head -> a cloud review); FIX -> a cloud fix round; no verdict -> a cloud review.
- lanes (STARVE, IDLE-FREE, ZERO-LANES, LANES-COUNT, ALL-PICKS-REFUSED, P0-NO-WORKER): a lane is free and work is startable -> one runner pass; else only the reason.
- window (STUCK): an idle issue-/review- window gets one line asking for its last line; a busy one, an open dialog and a run- window are only shown.
Every action is an existing command with its own guards; nothing here merges, approves or raises a cap by itself. exit 0 = acted, 1 = nothing to do (the lines say why), 2 = usage."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

WIDTH = 200
RULES = {**dict.fromkeys(("WAITING-REVIEW", "WAITING-FIX", "MERGE-GAP"), "prs"),
         **dict.fromkeys(("STARVE", "IDLE-FREE", "ZERO-LANES", "LANES-COUNT", "ALL-PICKS-REFUSED", "P0-NO-WORKER"), "lanes"), "STUCK": "window"}

def clip(text, width=WIDTH):
    t = " ".join(str(text).split())
    return t if len(t) <= width else t[:width - 1] + "…"

def hint(rule, subject):
    """The line under an alarm that names its command; '' for a rule with no standard action (a stuck run- window has none) or a subject that is no plain word."""
    if rule not in RULES or (rule == "STUCK" and not re.match(r"(issue|review)-\d", subject or "")) or not re.fullmatch(r"[\w#.-]*", subject or ""): return ""
    return f"\nDo: python3 tools/runner/alarm_do.py {rule} {(subject or '').replace('#', '')}".rstrip()

class Factory:
    """The real state and actions (tests pass their own)."""
    def __init__(self):
        import runner as R
        self.R = R
    def _py(self, *args, timeout=300):
        rc, out = self.R.run([sys.executable, *map(str, args)], cwd=str(HERE.parent.parent), timeout=timeout)
        return (out or "").strip().splitlines()[-1] if (out or "").strip() else f"no output (rc {rc})"
    def pr(self, n):
        import lookup, watchdog
        p = lookup.gh_api("repos/{owner}/{repo}/pulls/%d" % n)
        sha = p["head"]["sha"]
        c = lookup.checks_summary((lookup.gh_api("repos/{owner}/{repo}/commits/%s/check-runs?per_page=100" % sha) or {}).get("check_runs"))
        return {"state": p.get("state"), "draft": bool(p.get("draft")), "red": c["failed"], "pending": c["pending"], "conflict": p.get("mergeable") is False,
                "verdict": lookup.last_verdict(lookup.gh_api("repos/{owner}/{repo}/issues/%d/comments?per_page=100" % n)),
                "issue": watchdog._gap_issue({"headRefName": p["head"].get("ref"), "body": p.get("body")})}
    def merge(self, n): return self._py(HERE / "merge.py", n)
    def review(self, issue, n): return self._py(HERE / "runner.py", issue, "--cloud-review", f"--pr={n}")
    def fix(self, issue, n): return self._py(HERE / "runner.py", issue, "--cloud-fix=", f"--pr={n}")
    def lanes(self):
        import freeze, lane_count, reason
        now, runs = time.time(), self.R.RUNS
        try: gv = json.loads((runs / "governor.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): gv = {}
        w = lane_count.read_working(runs, now) or {}
        return {"working": w.get("n"), "ready": w.get("ready_nums") or [], "allowed": lane_count.allowed_of(gv), "why": reason.alarm_why(runs, "") or gv.get("why") or "", "frozen": freeze.is_frozen(runs)}
    def start_pass(self):
        if self.R.FileLock("pass").held_by_other(): return False, "a pass is already running"
        rc, out = self.R.spawn_out([])
        return rc == 0, "runner pass started" if rc == 0 else f"the pass did not start (rc {rc}): {out}"
    def tab(self, name):
        import stuck_wire
        row = self.R.hc_json("get", name, "--json") or {}
        row = row.get("terminal") if isinstance(row.get("terminal"), dict) else row
        st = row.get("status"); st = st.get("state") if isinstance(st, dict) else st
        if stuck_wire.safe_tab(self.R, name): st = "blocked" if st else ""      # an open dialog, or a window that cannot be read
        return st or "", stuck_wire._tail(self.R, name) or ""
    def send(self, name, text): return self.R.hc("send", name, text, timeout=30)[0] == 0

def _one_pr(n, io):
    """-> (one line, acted)."""
    p = io.pr(n)
    if (p["state"] or "").lower() != "open": return "closed: nothing to do", False
    if p["draft"]: return "draft: nothing to do", False
    if p["conflict"]: return "conflicts with main: the resolve session starts by itself", False
    verdict = p["verdict"]
    if re.search(r"VERDICT:\W*PASS", verdict):
        out = io.merge(n)
        if "no review PASS" not in out: return f"PASS -> merge.py: {out}", True
        verdict = ""      # the PASS was for an older head
    if re.search(r"VERDICT:\W*FIX", verdict):
        if not p["issue"]: return "FIX, but the PR names no issue: add its Fixes line", False
        out = io.fix(p["issue"], n)
        if "run --cloud-review first" not in out: return f"FIX -> fix round for #{p['issue']}: {out}", True
    if p["red"]: return "no verdict for this head, red checks: " + ", ".join(p["red"]), False
    if p["pending"]: return f"no verdict for this head, {p['pending']} checks still run: wait", False
    if not p["issue"]: return "the PR names no issue: add its Fixes line", False
    return f"no verdict for this head -> review for #{p['issue']}: {io.review(p['issue'], n)}", True

def _prs(subject, io):
    lines, acted = [], False
    for n in map(int, re.findall(r"\d+", subject)):
        try: text, a = _one_pr(n, io)
        except Exception as e: text, a = f"not done: {e}", False
        lines.append(f"PR #{n}: {text}"); acted |= a
    return lines or ["no PR number in the subject"], acted

def _lanes(subject, io):
    s = io.lanes(); w, m, ready = s["working"], s["allowed"], s["ready"]
    lines = [f"working {'unknown' if w is None else w}, allowed {m}, startable {len(ready)}" + (f" ({', '.join(f'#{n}' for n in ready[:8])})" if ready else "") + (f"; reason: {s['why']}" if s["why"] else "")]
    no = "frozen" if s["frozen"] else "the governor allows 0 lanes" if not m else "the working count is unknown (watchdog or GitHub cache)" if w is None else "all lanes are busy" if w >= m else "nothing is startable" if not ready else ""
    if no: return lines + [f"no pass started: {no}"], False
    ok, text = io.start_pass()
    return lines + [text], ok

def _window(subject, io):
    status, tail = io.tab(subject)
    lines = [f"{subject}: {status or 'cannot be read'}"] + [l for l in tail.splitlines() if l.strip()][-6:]
    m = re.fullmatch(r"(issue|review)-\d+", subject)
    if not m or status not in ("idle", "done"): return lines + ["nothing sent: " + ("only issue- and review- windows are asked" if not m else "the window is busy, asks something or cannot be read")], False
    mark = "RESULT:" if m[1] == "issue" else "VERDICT:"
    ok = io.send(subject, f"You stopped without your {mark} line. Finish the open step (push, PR, comment), then end with your {mark} line, or post a QUESTION: comment.")
    return lines + [f"asked for its {mark} line" if ok else "the message was not delivered"], ok

def do(rule, subject, io):
    """-> ([lines], True when an action was started)."""
    kind = RULES.get(rule)
    if not kind: return [f"{rule}: no standard action; decide by the alarm text"], False
    lines, acted = {"prs": _prs, "lanes": _lanes, "window": _window}[kind](subject, io)
    return [clip(l) for l in lines], acted

def main(argv):
    if not 1 <= len(argv) <= 2 or argv[0].startswith("-"): print("usage: alarm_do.py <RULE> [subject]", file=sys.stderr); return 2
    rule, subject = argv[0].upper(), argv[1] if len(argv) > 1 else ""
    lines, acted = do(rule, subject, Factory())
    from view import _emit
    _emit("\n".join(lines))
    if acted:
        import alerts
        alerts.mark_acted(rule, subject)
    return 0 if acted else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
