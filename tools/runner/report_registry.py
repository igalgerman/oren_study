#!/usr/bin/env python3
"""#2435 report registry alarm. reports.toml lists every scheduled report: period, producer proof (issue title prefix or file), consumer (a named role), consumer proof
(issue closed | no recommendation line without ANSWER | a read marker). The watchdog tick checks both; a miss = ONE alert per report and period through
`notify(rule, subject, text)` (production: alerts.raise_alarm, #844: orchestrator / inspector, never an owner_q card, never Telegram; a watchdog finding never goes to the owner). Generalizes GAME-RETRO-IDLE / -ANSWERS.
Pure + injected (gh, files, notify): no network here.
  python3 tools/runner/report_registry.py read <name>   the consumer touches the read marker after acting on the report
  python3 tools/runner/report_registry.py check         print what is missing now (sends nothing)"""
import hashlib, json, re, sys, time, tomllib, urllib.parse
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import private_jobs   # #5516

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EVERY_S = 1800
KINDS = ("issue_closed", "answer_lines", "file_marker")

def load(path=None):
    return (tomllib.loads(Path(path or HERE / "reports.toml").read_text(encoding="utf-8")).get("report") or {})

def problems(reg):
    """Static check of the registry: every report has a period, a producer proof, a named consumer and a known consumer proof."""
    out = []
    for n, r in reg.items():
        p = r.get("produced") or {}
        if not r.get("period_h"): out.append(f"{n}: no period_h")
        if not (p.get("issue_title") or p.get("file")): out.append(f"{n}: no producer proof")
        if r.get("pending") and not re.fullmatch(r"#\d+", str(r["pending"])): out.append(f"{n}: pending must name an issue (#n)")
        if not str(r.get("consumer", "")).strip() or r.get("consumer") == "nobody": out.append(f"{n}: no named consumer")
        if r.get("consumed") not in KINDS: out.append(f"{n}: consumer proof must be one of {KINDS}")
    return out

def _ts(iso):
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()

def marker(name, runs): return Path(runs) / "reports" / f"{name}.read"

def read_marker(name, runs):
    m = marker(name, runs); m.parent.mkdir(parents=True, exist_ok=True); m.write_text(str(int(time.time())), encoding="utf-8")

def _issues(prefix, gh, repo):
    q = urllib.parse.quote(f'repo:{repo} is:issue in:title "{prefix.strip()}"')
    items = [i for i in (gh(f"search/issues?q={q}") or {}).get("items") or [] if str(i.get("title", "")).startswith(prefix)]
    return sorted(items, key=lambda i: _ts(i["created_at"]), reverse=True)

def check(name, r, now, gh, repo, root, runs):
    """-> list of (key, text): the misses for ONE report right now. key is stable per report, kind and period, so the caller sends each once."""
    out = []; period = float(r["period_h"]) * 3600; grace = float(r.get("grace_h", 0)) * 3600
    pr = r.get("produced") or {}; who = r.get("consumer", "?")
    if pr.get("issue_title"):
        found = _issues(pr["issue_title"], gh, repo)
        last = None
        if found: last = _ts(found[0].get("updated_at") if pr.get("touched") else found[0]["created_at"])
    else:
        f = Path(root) / pr["file"]
        last = None
        if pr.get("json_key"):      # the job writes its own time into a state file (the file's mtime is rewritten by every tick)
            try: last = float(json.loads(f.read_text(encoding="utf-8")).get(pr["json_key"]) or 0) or None
            except (OSError, ValueError, AttributeError): last = None
        elif f.exists(): last = f.stat().st_mtime
    base = last if last is not None else 0
    if now - base > period + grace:
        k = int((now - base) // period)
        out.append((f"{name}-prod-{int(base)}-{k}", f"REPORT MISSING: `{name}` did not run in its period (last proof: {'none' if last is None else 'older than ' + str(int((now - base) // 3600)) + ' h'}). Check the scheduled task; the report's consumer is {who}."))
    how = r.get("consumed")
    if how in ("issue_closed", "answer_lines") and pr.get("issue_title"):
        for old in _issues(pr["issue_title"], gh, repo)[:3]:
            if now - _ts(old["created_at"]) < period: continue      # not yet due
            body = old.get("body") or ""
            lines = [l for l in body.splitlines() if re.match(r"^[A-Z-]*RETRO:", l)]
            done = (old.get("state") == "closed") if how == "issue_closed" else all(re.search(r"\|\s*ANSWER:\s*\S", l) for l in lines)
            if not done:
                out.append((f"{name}-cons-{old.get('number')}", f"REPORT NOT ACTED ON: `{name}` #{old.get('number')} has no consumer proof ({how}); {who} acts on it."))
            break
    elif how == "file_marker" and last is not None and now - last >= period:
        m = marker(name, runs)
        if not m.exists() or m.stat().st_mtime < last:
            out.append((f"{name}-cons-{int(last)}", f"REPORT NOT ACTED ON: `{name}` has no read marker after its last run; {who} acts on it, then runs `python3 tools/runner/report_registry.py read {name}`."))
    return out

def tick(now, st, gh, repo, notify, reg=None, root=ROOT, runs=None, log=None):
    """Watchdog step, at most every 30 min. Each key is notified once (st['sent']). Never raises. -> 'gate' | 'ok' | 'error'."""
    if now - st.get("last", 0) < EVERY_S: return "gate"
    st["last"] = now
    try:
        reg = load() if reg is None else reg
        runs = runs or ROOT / "tools" / "runner" / ".runs"
        sent = st.setdefault("sent", [])
        for n, r in reg.items():
            if r.get("pending"): continue       # the job is not built yet (named issue); listed, not checked
            if n in private_jobs.REPORTS and not private_jobs.on_pc(): continue   # #5516: a server's factory does not write this report
            try: misses = check(n, r, now, gh, repo, root, runs)
            except Exception as e:              # one broken report never hides the others; say it once per kind
                if log and f"err-{n}-{type(e).__name__}" not in sent: sent.append(f"err-{n}-{type(e).__name__}"); log(f"report_registry: {n}: {type(e).__name__}: {str(e)[:120]}")
                continue
            for key, text in misses:
                if key in sent: continue
                sent.append(key); del sent[:-300]
                notify("REPORT-UNREAD" if "-cons-" in key else "REPORT-MISSING", n + "-" + hashlib.sha1(key.encode()).hexdigest()[:8], text)
        return "ok"
    except Exception:
        return "error"

if __name__ == "__main__":
    import runner as R
    if len(sys.argv) == 3 and sys.argv[1] == "read" and sys.argv[2] in load():
        read_marker(sys.argv[2], R.RUNS); print("marked", sys.argv[2])
    elif sys.argv[1:] == ["check"]:
        import health_act
        out = []
        for n, r in load().items(): out += check(n, r, time.time(), health_act._gh_rest, R.REPO, ROOT, R.RUNS)
        print("\n".join(t for _, t in out) or "all reports ok")
    else: sys.exit(2)
