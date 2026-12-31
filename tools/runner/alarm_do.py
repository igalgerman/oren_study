#!/usr/bin/env python3
"""#5674 One command per alarm: `python3 tools/runner/alarm_do.py <RULE> [subject]` reads the state and does the standard action, one short line per item, so an
alarm wake-up of the orchestrator is this call and one line of answer. The watchdog puts the ready command under the alarm (hint(), called by watchdog._alarm_send).
- prs (WAITING-REVIEW, WAITING-FIX): by the verdict of the CURRENT head: PASS -> merge.py (its own guard decides), FIX -> a cloud fix round, none -> a cloud review.
- lanes (STARVE, IDLE-FREE, ZERO-LANES, LANES-COUNT, P0-NO-WORKER): a lane is free and work is startable -> one runner pass; else only the reason.
- refused (ALL-PICKS-REFUSED): each refused pick with the rule that holds it (another pass would be refused again); none refused any more -> as lanes.
- window (STUCK): an idle issue-/review- window gets one line asking for its last line; a busy one, an open dialog and a run- window are only shown.
Every action is an existing command with its own guards; nothing here merges, approves or raises a cap by itself. exit 0 = something was started, 1 = nothing started (nothing to do, or refused: the lines say why), 2 = usage."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

WIDTH = 200
RULES = {**dict.fromkeys(("WAITING-REVIEW", "WAITING-FIX"), "prs"),
         **dict.fromkeys(("STARVE", "IDLE-FREE", "ZERO-LANES", "LANES-COUNT", "P0-NO-WORKER"), "lanes"), "ALL-PICKS-REFUSED": "refused", "STUCK": "window"}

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
        return rc, (out or "").strip().splitlines()[-1] if (out or "").strip() else f"no output (rc {rc})"
    def _verdict(self, n):
        """The kind of the review verdict of the PR's CURRENT head: pass | notes | purple | fix | none (also a FIX with no points: the runner starts no round for it)."""
        rc, out = self.R.gh("pr", "view", str(n), "--json", "number,mergeable,headRefOid,commits,comments")
        if rc: raise OSError(f"the reviews of PR #{n} cannot be read")
        info = self.R.pr_resume_info(json.loads(out)); kind = self.R.parse_verdict(info["verdict"])[0]
        return "none" if kind == "fix" and not self.R.has_points(info["review"] or info["verdict"]) else kind
    def pr(self, n):
        import lookup, watchdog
        p = lookup.gh_api("repos/{owner}/{repo}/pulls/%d" % n)
        sha = p["head"]["sha"]
        c = lookup.checks_summary((lookup.gh_api("repos/{owner}/{repo}/commits/%s/check-runs?per_page=100" % sha) or {}).get("check_runs"))
        return {"state": p.get("state"), "draft": bool(p.get("draft")), "red": c["failed"], "pending": c["pending"], "conflict": p.get("mergeable") is False,
                "verdict": self._verdict(n),
                "issue": watchdog._gap_issue({"headRefName": p["head"].get("ref"), "body": p.get("body")})}
    def merge(self, n):      # -> (done, line), as review and fix
        rc, line = self._py(HERE / "merge.py", n); return rc == 0, line
    def _cloud(self, issue, n, flag):
        rc, line = self._py(HERE / "runner.py", issue, flag, f"--pr={n}"); return rc == 0 and line.startswith("started "), line      # runner.cloud_job: exit 0 also when it refuses
    def review(self, issue, n): return self._cloud(issue, n, "--cloud-review")
    def fix(self, issue, n): return self._cloud(issue, n, "--cloud-fix=")
    def refused(self):
        """{issue: rule} of the picks the runner refuses now (pass.json); {} when that is too old to say."""
        import reason
        try:
            d = json.loads((self.R.RUNS / "pass.json").read_text(encoding="utf-8"))
            return dict(d.get("refused") or {}) if time.time() - (d.get("refused_at") or d.get("at", 0)) <= reason.MAX_AGE_S else {}
        except (OSError, ValueError, TypeError, AttributeError): return {}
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
    """-> (line, True for started, False for refused or failed, None for no work)."""
    p = io.pr(n)
    if (p["state"] or "").lower() != "open": return "closed: nothing to do", None
    if p["draft"]: return "draft: nothing to do", None
    if p["conflict"]: return "conflicts with main: the resolve session starts by itself", None
    verdict = p["verdict"]
    if verdict in ("pass", "notes"):
        ok, out = io.merge(n)
        return f"PASS -> merge.py: {out}", ok
    if verdict == "purple": return "PURPLE: its question decides, nothing to start", None
    if verdict == "fix":
        if not p["issue"]: return "FIX, but the PR names no issue: add its Fixes line", False
        ok, out = io.fix(p["issue"], n)
        return f"FIX -> fix round for #{p['issue']}: {out}", ok
    if p["red"]: return "no verdict for this head, red checks: " + ", ".join(p["red"]), None
    if p["pending"]: return f"no verdict for this head, {p['pending']} checks still run: wait", None
    if not p["issue"]: return "the PR names no issue: add its Fixes line", False
    ok, out = io.review(p["issue"], n)
    return f"no verdict for this head -> review for #{p['issue']}: {out}", ok

def pr_action(n, io):
    """Run the standard guarded action for one PR and report its outcome."""
    try:
        text, acted = _one_pr(n, io)
    except Exception as e:
        text, acted = f"not done: {e}", False
    return clip(f"PR #{n}: {text}"), acted

def _prs(subject, io):
    if not re.fullmatch(r"(prs?-)?\d+(-\d+)*", subject): return ["no PR number in the subject (prs-7-8)"], False
    results = [pr_action(n, io) for n in map(int, re.findall(r"\d+", subject))]
    return [line for line, _ in results], any(acted for _, acted in results)

def _lanes(subject, io):
    s = io.lanes(); w, m, ready = s["working"], s["allowed"], s["ready"]
    lines = [f"working {'unknown' if w is None else w}, allowed {m}, startable {len(ready)}" + (f" ({', '.join(f'#{n}' for n in ready[:8])})" if ready else "") + (f"; reason: {s['why']}" if s["why"] else "")]
    no = "frozen" if s["frozen"] else "the governor allows 0 lanes" if not m else "the working count is unknown (watchdog or GitHub cache)" if w is None else "all lanes are busy" if w >= m else "nothing is startable" if not ready else ""
    if no: return lines + [f"no pass started: {no}"], False
    ok, text = io.start_pass()
    return lines + [text], ok

def _refused(subject, io):
    held = io.refused()
    if not held: return _lanes(subject, io)
    return [f"#{n}: {why}" for n, why in sorted(held.items(), key=lambda x: int(x[0]))] + ["no pass started: clear the rule that holds each pick first"], False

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
    lines, acted = {"prs": _prs, "lanes": _lanes, "refused": _refused, "window": _window}[kind](subject, io)
    return [clip(l) for l in lines], acted

def main(argv):
    if not 1 <= len(argv) <= 2 or argv[0].startswith("-"): print("usage: alarm_do.py <RULE> [subject]", file=sys.stderr); return 2
    rule, subject = argv[0].upper(), argv[1] if len(argv) > 1 else ""
    lines, acted = do(rule, subject, Factory())
    from view import _emit
    _emit("\n".join(lines))
    if acted:
        import alerts
        alerts.mark_acted(rule, subject) or alerts.mark_acted(rule, "#" + subject)      # hint() drops the '#' (a shell comment): P0-NO-WORKER is stored as '#50'
    return 0 if acted else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
