"""#4344 part 2D: the ONE glue between runner.py and the task-hygiene parts of Build 2. runner.py carries only hook calls into this module and prompt lines from it
(the epic's one owner-merge-OK PR, so its diff stays small); everything that decides lives here, in skeptic.py, task_class.py and start_gate.py.
Every hook never raises: an error means the task starts as today. No owner card, question or message is sent from here (CI: test_start_gate.py, test_skeptic.py).
Hooks: begin_pass(issues, gv, now) / refuse(n) = the start gate in the start-refusal list; worker_result(issue, res) = NOT-NEEDED / NEEDS-UPDATE;
prompt_lines(n, labels) = the worker's step 0 + skeptic hint + done line; review_lines(n) = SCOPE rule + done line + severity lines (all but the SCOPE rule off);
gate_tick(now, runs, send) = the watchdog's one HYGIENE alarm; note() = the skeptic and gate part of the nightly HYGIENE line."""
import json, re, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hygiene_flags as HF
import task_class as TC
import start_gate as SG

STATE, NU, GLOG = "start_gate_state.json", "needs_update.json", "start_gate_log.jsonl"
CTX = {}                       # the pass's context (begin_pass); empty = no gate this pass
IO = {}                        # tests inject: gh, stat, set_labels, tell, root, runs, commit_ok

DONE_WORKER = "Done line: list each Acceptance point with its proof (the test or the file that shows it) in the PR body, by number."
DONE_REVIEW = "Done line: name EVERY missed Acceptance point in round one, by number; keep none back for a later round."
SEVERITY = ("Severity levels (Build 4, S1 blocker: broken build, data loss, security, kid-facing break; S2 wrong behaviour, spec miss or failing test; S3 should-fix; S4 minor; S5 nit). "
            "The machine-read line stays `FINDING: <1-5> [kind] @file:line text`. Only S1 and S2 cause a `VERDICT: FIX`. Round 2 fixes S1 and S2 only; there is no round 3.")

def _runs():
    if IO.get("runs"): return Path(IO["runs"])
    import runner as R
    return R.RUNS
def _read(p, default):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default
def _write(p, d):
    try: Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass
def _names(labels): return sorted({(l.get("name") if isinstance(l, dict) else l) for l in labels or [] if l})
def _day(now): return __import__("israel_time").day(now)
def _ep(s): return __import__("world_map")._ep(s)
def _io(name):
    if name in IO: return IO[name]
    import runner as R
    return {"gh": R.gh, "stat": R.stat, "set_labels": R.set_labels, "tell": R.tell_orchestrator, "root": lambda: R.MAIN_CHECKOUT,
            "log": R.log_line, "close_windows": R.close_windows}.get(name)
def _logf(text):
    try: (_io("log") or (lambda t: None))(text)
    except Exception: pass

def mode(): return HF.state("start-gate")

# ---------- done lines and severity lines (Build 4 switches them on; they land off) ----------
def done_active(n):
    s = HF.state("done-lines")
    return s == "on" or (s == "split" and isinstance(n, int) and n % 2 == 1)

# ---------- the prompt lines ----------
def prompt_lines(n, labels=()):
    """Appended to both worker prompts: the step 0 (only when the gate is `on`), the skeptic's one hint line for an owner's or careful task, the done line (off)."""
    try:
        out = []
        if mode() == "on": out.append(SG.STEP0)
        try:
            import skeptic; h = skeptic.hint_for(n, _runs())
            if h: out.append(h)
        except Exception: pass
        if done_active(n): out.append(DONE_WORKER); HF.acted("done-lines", key=n)
        return (" " + " ".join(out) + "\n") if out else ""
    except Exception: return ""

def review_lines(n=None):
    """Appended to the review colours: the SCOPE rule (gate `on`), the done line and the severity lines (both off until Build 4)."""
    try:
        out = []
        if mode() == "on": out.append(SG.SCOPE_REVIEW)
        if done_active(n): out.append(DONE_REVIEW)
        if HF.state("severity-levels") != "off": HF.acted("severity-levels", key=n); out.append(SEVERITY + " " + __import__("severity").RUBRIC_S + (" SHADOW: write the level, change nothing." if HF.state("severity-levels") == "shadow" else ""))
        return (" " + " ".join(out)) if out else ""
    except Exception: return ""

# ---------- the pass: groups, lines, startable ----------
def begin_pass(issues, gv, now=None, runs=None, cache=None):
    """Called once per pass before the refusal list is built. Never raises (CTX stays empty: no gate)."""
    CTX.clear()
    try:                                                    # #4485: stage 2 of the task hygiene (rules 12, 30) has its own switch and its own state
        import task_hygiene; task_hygiene.begin_pass(issues, now, runs, cache)
    except Exception: pass
    try:
        now = time.time() if now is None else now
        m = mode()
        if m == "off": return
        runs = Path(runs) if runs else _runs(); st = _read(runs / STATE, {})
        m = SG.effective_mode(m, st, now)
        by = {i["number"]: i for i in issues or [] if isinstance(i, dict) and "number" in i}
        ready = [i for i in by.values() if "ready-for-agent" in _names(i.get("labels")) and not {"in-progress", "blocked", "verifying", "stuck", "waiting-owner"} & set(_names(i.get("labels")))]
        lines = {}
        try:
            import skeptic
            for d in skeptic.read_log(runs, now - 2 * 86400):
                k = d.get("issue")
                if k and d.get("ts", 0) >= lines.get(k, {}).get("ts", 0): lines[k] = d
        except Exception: lines = {}
        CTX.update({"now": now, "mode": m, "runs": runs, "st": st, "issues": by, "ready": len(ready), "lanes": (gv or {}).get("lanes") if isinstance((gv or {}).get("lanes"), int) else 1,
                    "lines": lines, "nu": _read(runs / NU, {}), "cache": cache, "asked": {}, "world": None, "spent": 0.0})
    except Exception as e: CTX.clear(); _logf(f"#4344 gate: begin_pass failed ({e!r}): starts as today")

def _cache():
    if CTX["cache"] is None:
        import ghcache; CTX["cache"] = ghcache.load() or {}
    return CTX["cache"]

def _world():
    if CTX["world"] is None:
        import skeptic; CTX["world"] = skeptic.world_from_cache(_cache(), CTX["now"])
    return CTX["world"]

FIX_WORD = re.compile(r"\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+(?:[\w./-]+)?#(\d+)", re.I)
def _fixes(p):
    """The issues a PR really fixes: GitHub's closing references, a `Fixes #n` line, or its lane branch. NOT a #n that only appears in the title (that may just name it)."""
    out = {x.get("number") for x in p.get("closingIssuesReferences") or [] if isinstance(x, dict)} | {int(m) for m in FIX_WORD.findall(p.get("body") or "")}
    b = re.match(r"(?:lane/|claude/github-issue-)(\d+)", p.get("headRefName") or "")
    return out | ({int(b.group(1))} if b else set())

def _facts(n, issue):
    """The facts of the six questions, from the shared cache and the checkout; a fact that cannot be read is simply absent (= RUN)."""
    import world_map as WM, skeptic
    c = _cache(); f = {"state": "open"}
    prs = WM.all_prs(c)
    f["merged_fix"] = sorted(p.get("number") for _, p in prs if (p.get("mergedAt") or p.get("state") == "MERGED") and n in _fixes(p))
    f["open_pr"] = any(p.get("state") == "OPEN" and WM._pr_issue(p) == n for _, p in prs)
    names = _names(issue.get("labels"))
    if "creator:main-red" in names:
        ci = (_read(CTX["runs"] / "main_ci.json", {}) or {}).get("state")
        if ci in ("SUCCESS", "FAILURE", "ERROR"):
            import still_true as ST; f["still_true"] = ST.check("main-red", {"kind": "red", "failed": 0 if ci == "SUCCESS" else 1})
    try:
        root = Path(_io("root")()); cited = {}
        for p, _ in SG.cited_lines(issue.get("body")):
            top = p.split("/")[0]
            if "/" in p and (root / top).is_dir(): cited[p] = (root / p).exists()      # another repo's path (its top directory is not here) is unknown, never "gone"
        f["cited"] = cited
    except Exception: pass
    if str(issue.get("title") or "").startswith("Batch:"):
        st = {i["number"]: "open" for i in c.get("open") or [] if isinstance(i, dict)}; st.update({i["number"]: "closed" for i in c.get("closed") or [] if isinstance(i, dict)})
        mem = [m for m in WM.refs(issue.get("body"), n) if m not in WM.blockers(issue.get("body"))]
        f["batch"] = [(m, st.get(m, "open")) for m in mem] or None
    line = CTX["lines"].get(n)
    if line and line.get("fp"):
        try: f["fp_changed"] = _world()["fingerprint"]({**issue, "labels": names}) != line["fp"]
        except Exception: pass
    return f

def _log(kind, n, **kw):
    try:
        p = CTX["runs"] / GLOG
        with open(p, "a", encoding="utf-8") as fh: fh.write(json.dumps({"ts": CTX["now"], "kind": kind, "issue": n, **kw}) + "\n")
    except Exception: pass

def refuse(n):
    """True = the start gate refuses this pick for this pass (a hold, a needs-update wait, or a script close). False = starts as today (also on any error, a slow check,
    mode off or log). Asked at most once per issue per pass."""
    c = CTX
    try:
        import task_hygiene
        if task_hygiene.refuse(n): return True              # #4485: queued for the groomer's two-AI check; waits 30 minutes at most
    except Exception: pass
    if not c or c.get("mode") in (None, "off"): return False
    if n in c["asked"]: return c["asked"][n]
    c["asked"][n] = False
    try:
        issue = c["issues"].get(n)
        if not issue: return False
        issue = {**issue, "labels": _names(issue.get("labels"))}
        now, m = c["now"], c["mode"]; group = TC.classify(issue); created = _ep(issue.get("createdAt")) or None
        stopped = why = None
        rec = c["nu"].get(str(n))                                   # 1. a NEEDS-UPDATE wait (60 minutes at most, text fix ends it)
        if rec:
            fp = None
            try: fp = _world()["fingerprint"](issue)
            except Exception: pass
            held, stuck = SG.needs_update_hold(rec, now, fp)
            if stuck:
                rec["sent"] = True; _write(c["runs"] / NU, c["nu"])
                try: _io("tell")(f"STUCK #{n}: the worker said NEEDS-UPDATE ({rec.get('point', '')[:120]}) and the text was not fixed in 60 minutes; starts again as today (#4344).")
                except Exception: pass
            if held: stopped, why = "needs-update", "waits for a text fix (60 min at most)"
        if not stopped:                                             # 2. the clock holds
            h = SG.hold(issue, now, line=c["lines"].get(n), startable=c["ready"], lanes=c["lanes"], skeptic_on=HF.state("skeptic") != "off",
                        groomer_live=HF.state("flag-holds") == "on", group=group, created=created)
            if h["held"]: stopped, why = "hold", h["why"]
        if not stopped and c["spent"] < SG.PICK_BUDGET_S:                   # 3. the six questions (a slow read = start as today; the pass spends at most 2 s on them)
            t1 = time.time(); ans = SG.questions(_facts(n, issue)); took = time.time() - t1; c["spent"] += took
            if took > SG.PICK_BUDGET_S: ans = {"result": "RUN", "q": 0, "evidence": "", "recheck": False}; _logf(f"#4344 gate: the pick check of #{n} took over 2 s: starts as today")
            if ans.get("recheck"):
                try:
                    p = c["runs"] / "skeptic_recheck.json"; cur = _read(p, []); (cur.append(n) if n not in cur else None); _write(p, cur[-50:])
                except Exception: pass
            old = [a for a in __import__("hygiene_log").read(0, c["runs"] / "groom_log.jsonl") if a.get("issue") == n and a.get("source") == "start_gate" and a.get("kind") == "close"]
            needed = any(re.search(SG.NEEDED, str(x.get("body") or "")) and __import__("trust").ok(x) for x in (_issue_comments(n) or []))
            d = SG.decide_pick(group, m, ans, reopened=bool(old), needed_line=needed, immune=n in __import__("hygiene_log").immune(c["runs"] / "groom_log.jsonl"))
            if d["action"] in ("close", "would-close"): stopped, why = "close", f"question {d['q']}: {d['evidence']}"
        try: n_p, n_s = SG.record_pick(c["st"], _day(now), n, bool(stopped))
        except Exception: n_p = n_s = 0
        if SG.runs_away(c["st"], _day(now)) and m == "on" and not c["st"].get("forced_log_until", 0) > now:
            c["st"]["forced_log_until"] = now + SG.FORCED_LOG_S; c["st"]["alarm"] = "HYGIENE: the start gate stopped over 15 percent of a day's picks; the check is log-only for 7 days. Owner: inspector. Action: read .runs/start_gate_log.jsonl and fix the cause."
        if stopped:
            key = f"{stopped}:{n}"
            if m == "on" and stopped in ("hold", "needs-update"): c["asked"][n] = True
            if stopped == "close":
                if m == "on": c["asked"][n] = bool(_close(n, issue, group, why, ans))
                else: _log("would-close", n, why=why)
            elif m != "on": _log("would-" + stopped, n, why=why)
            if m == "on" and not c["st"].setdefault("skipped", {}).get(str(n)) == key:
                c["st"]["skipped"][str(n)] = key; _io("stat")(n, "pack", "skip_start", why=why[:120], group=group)
            _logf(f"#4344 gate ({m}): #{n} {stopped}: {why}")
        _write(c["runs"] / STATE, c["st"])
    except Exception as e: c["asked"][n] = False; _logf(f"#4344 gate: #{n} check failed ({e!r}): starts as today")
    return c["asked"].get(n, False)

def _issue_comments(n):
    for i in (_cache().get("open") or []):
        if isinstance(i, dict) and i.get("number") == n: return [x for x in i.get("comments") or [] if isinstance(x, dict)]
    return []

def _close(n, issue, group, why, ans):
    """The script close of an ordinary factory task: ONE comment (evidence + undo), one action-log line, one stat event. -> True when GitHub took it."""
    text = SG.close_text(ans["q"], ans["evidence"], issue)
    rc, _ = _io("gh")("issue", "close", str(n), "--reason", "not planned", "--comment", text)
    if rc: return False
    import hygiene_log
    hygiene_log.log_action("close", n, "start_gate", f"not needed (question {ans['q']}): {ans['evidence']}", undo={"reopen": n}, title=issue.get("title") or "", path=_runs() / hygiene_log.NAME)
    _io("stat")(n, "pack", "not_needed", by="script", q=ans["q"])
    return True

# ---------- the worker's NOT-NEEDED and NEEDS-UPDATE ----------
def _checks():
    def merged(k):
        import world_map as WM
        import ghcache
        c = ghcache.load() or {}
        return any((p.get("number") == k) and (p.get("mergedAt") or p.get("state") == "MERGED") for _, p in WM.all_prs(c)) or None
    def commit(sha):
        if "commit_ok" in IO: return IO["commit_ok"](sha)
        import runner as R
        r = subprocess.run(["git", "cat-file", "-e", sha + "^{commit}"], cwd=str(_io("root")()), capture_output=True, creationflags=R.no_window())
        return r.returncode == 0
    def file_line(path, line):
        p = Path(_io("root")()) / path
        try: return p.is_file() and len(p.read_text(encoding="utf-8", errors="replace").splitlines()) >= int(line)
        except OSError: return None
    return {"merged": IO.get("merged") or merged, "commit": commit, "file_line": file_line}

def _end(n):
    try: (_io("close_windows") or (lambda k: None))(n)
    except Exception: pass

def worker_result(issue, res, lane="pack"):
    """-> a result string (the run ends here) or None (today's path: a RESULT that is not DONE becomes the STUCK path to the orchestrator).
    NOT-NEEDED with a script-verified evidence line closes an ORDINARY factory issue with no review and no PR; a careful, owner's or hands-off task is not closed here;
    a false or missing line is today's STUCK path (once, to the orchestrator). NEEDS-UPDATE: the task waits at most 60 minutes for a text fix, once per task, on an ordinary
    factory task only: an owner order is never held or delayed by this (it goes the STUCK path at once)."""
    try:
        kind, text = SG.parse_result(res)
        if not kind or mode() == "off": return None
        n = issue["number"]; names = _names(issue.get("labels")); group = TC.classify({**issue, "labels": names})
        runs = _runs(); nu = _read(runs / NU, {})
        if kind == "not-needed":
            ok, what = SG.verify_evidence(text, _checks()) if group == "ordinary" else (False, "")
            _io("stat")(n, lane, "not_needed", by="worker", ok=bool(ok), group=group)
            if not ok or mode() != "on": return None
            body = (f"Runner (start gate, #4344): the worker found it not needed, closed as not planned. Evidence (checked by script: {what}): {text[:300]}. "
                    "Undo: reopen this issue, or comment `NEEDED: <evidence dated after this close>`; it is then never closed by script again.")
            rc, _ = _io("gh")("issue", "close", str(n), "--reason", "not planned", "--comment", body)
            if rc: return None
            import hygiene_log
            hygiene_log.log_action("close", n, "start_gate", f"not needed (worker, verified {what}): {text[:200]}", undo={"reopen": n}, title=issue.get("title") or "", path=_runs() / hygiene_log.NAME)
            _io("set_labels")(n, remove=["in-progress"]); _end(n)
            return f"DONE not needed: closed ({what})"
        if group != "ordinary" or str(n) in nu or mode() != "on": return None
        fp = None
        try:
            import skeptic, ghcache; fp = skeptic.world_from_cache(ghcache.load() or {}, time.time())["fingerprint"]({**issue, "labels": names})      # a text fix changes it and ends the wait
        except Exception: pass
        nu[str(n)] = {"at": time.time(), "fp": fp, "point": text[:200], "sent": False}; _write(runs / NU, nu)
        _io("stat")(n, lane, "needs_update", point=text[:120])
        _io("gh")("issue", "comment", str(n), "--body", f"Runner (start gate, #4344): the worker says a point is stale or cannot be built as written: {text[:300]}. Fix the text within 60 minutes; the task waits (once per task), then it starts again as today.")
        _io("set_labels")(n, remove=["in-progress"]); _end(n)
        return "WAITING: needs-update (text fix within 60 min)"
    except Exception as e:
        _logf(f"#4344 worker_result failed: {e!r}"); return None

# ---------- the watchdog's alarm and the nightly note ----------
def gate_tick(now, runs=None, send=None):
    """ONE HYGIENE alarm (inspector only) when the check ran away (over 15 percent of a day's picks stopped). Never raises. -> the text or None."""
    try:
        runs = Path(runs) if runs else _runs(); st = _read(runs / STATE, {}); t = st.pop("alarm", None)
        if not t: return None
        _write(runs / STATE, st)
        if send: send(t)
        return t
    except Exception: return None

def note(now=None, runs=None):
    """The skeptic and start-gate part of the nightly HYGIENE line ('' when neither ever ran)."""
    try:
        now = time.time() if now is None else now; runs = Path(runs) if runs else _runs(); out = ""
        try:
            import skeptic; out += skeptic.note(now, runs)
        except Exception: pass
        ev = [json.loads(l) for l in (runs / GLOG).read_text(encoding="utf-8").splitlines() if l.strip()] if (runs / GLOG).exists() else []
        ev = [e for e in ev if e.get("ts", 0) >= now - 86400]
        st = _read(runs / STATE, {}); seen = ((st.get("days") or {}).get(_day(now)) or {}).get("seen") or {}
        if ev or seen: out += f" | start gate {mode()}: {len(seen)} picks, {sum(seen.values())} stopped, {sum(e['kind'].startswith('would-') for e in ev)} would-stop"
        try:
            import loop_gate; out += loop_gate.note(now, runs)      # #4324: the re-spend gate's stops and Acceptance holds
        except Exception: pass
        try:
            import loops, severity_levels; out += loops.note(now, runs) + severity_levels.note(runs, now)      # #4347: the split test, repair and learning, severity S1-S5
        except Exception: pass
        return out
    except Exception: return ""
