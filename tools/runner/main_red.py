"""#1177 Main red for more than `main_red_min` (30) minutes -> ONE P0 issue that names the failing checks and the run links; main green again -> the issue is closed
with the green run link. Zero model tokens: the watchdog calls tick() every pass (watchdog.main_red_tick), a gate inside keeps it to one read per MIN_GAP_S.
The count (`since`) and the issue number live in .runs/main_red.json, so a watchdog reload neither restarts the count nor files a second issue. An open issue
is found again by the label `main-red` OR the title prefix (also one filed by hand), so it is never doubled. A state that cannot be read (gh failure, a rate
limit, a run still pending) changes nothing: it neither opens nor closes an issue and neither restarts nor finishes the count. Never fixes or reverts the red commit."""
import json, os, re, subprocess, sys, time
from collections import namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hygiene_flags as HF      # #4343 part 1B: flag `main-red` ("off" = today's behaviour)
import still_true as ST
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
MIN_S = 30 * 60
MIN_GAP_S = 120
TITLE = "Main red for 30+ minutes"
STREAK_COMMENT = "Main is still red (same streak), now at commit "
GREEN_COMMENT = "Main is green again: "
LABELS = ("P0", "bug", "main-red", "ready-for-agent", "pack")     # P0 + a lane + ready-for-agent: the runner starts it (P0 needs no Acceptance list, #186)
IO = namedtuple("IO", "read find_open file close log comment reopen rerun group jobs job_log alarm", defaults=(None,) * 7)     # group() -> untested(): #6540;comment(n, text) / reopen(n): #3227, one issue per red streak; rerun(runs) -> bool: #4343 row 7, one re-run of the failed checks before filing (None = file at once, as before); jobs(run id), job_log(job id), alarm(sha, text): #6555, cut_tick
RED_CONCLUSIONS = ("failure", "timed_out")
CUT_CONCLUSIONS = ("cancelled", "timed_out")      # #6555: a `tests` run that was cut off: not red, not green, nothing starts it again by itself
RERUN_TRIES = 3      # #6555: refusals of the rerun call before the alarm
WORKFLOWS = ("tests", "kidname")     # #5694: only the checks of these workflows say whether main is red. A failed deploy files its own 'Deploy failed' task, and a post-deploy job may run for hours (#4723)

def gate_runs(d):
    """Pure. The check runs of `d` that belong to a workflow of WORKFLOWS (`workflow` = its name, added by default_io.read)."""
    return [r for r in (d or {}).get("runs") or [] if r.get("workflow") in WORKFLOWS]

def classify(d):
    """Pure. d = {"sha", "runs": [check runs, each with its `workflow`]} or None -> (kind, failing names, link): 'red' (a failure; link = the first failing run), 'green' (all done; link = the last run),
    'pending' (nothing failed but something still runs, or no runs yet) or 'unreadable' (None)."""
    if not d: return "unreadable", [], ""
    runs = gate_runs(d)
    bad = [r for r in runs if r.get("conclusion") in RED_CONCLUSIONS]
    if bad:
        names = list(dict.fromkeys(r.get("name") or "?" for r in bad))
        return "red", names, bad[0].get("html_url") or ""
    if not runs or any(r.get("status") != "completed" for r in runs): return "pending", [], ""
    ws = d.get("workflows")      # #6540: a waiting (or not yet created) `tests` run has no check run, only the quick kidname one shows and is green
    if ws is not None and (not any(w.get("name") == "tests" for w in ws) or any(w.get("status") not in (None, "completed") for w in ws)): return "pending", [], ""
    if any(w.get("name") == "tests" and w.get("conclusion") in CUT_CONCLUSIONS for w in ws or []): return "pending", [], ""      # #6555: a cut run proves nothing
    return "green", [], runs[0].get("html_url") or ""

def commit_state(d):
    """Pure (#6540). The strict state of ONE commit of main (read_head's dict): 'green' only when every run of WORKFLOWS ended in success and `tests` is one of them | 'red' | 'pending' |
    'replaced' (GitHub cancelled its waiting run for a newer push) | 'unreadable' | 'unknown' (anything else; also a run started again, its first result was not green)."""
    kind, ws = classify(d)[0], (d or {}).get("workflows") or []
    if kind in ("unreadable", "red"): return kind
    ends = {w.get("conclusion") for w in ws}
    if not any(w.get("name") == "tests" for w in ws): return "unknown"
    if all(w.get("status") == "completed" for w in ws) and ends == {"success"}: return "green" if kind == "green" else "unknown"
    if any((w.get("run_attempt") or 1) > 1 and w.get("conclusion") != "success" for w in ws): return "unknown"
    if any(w.get("status") != "completed" for w in ws): return "pending"
    return "replaced" if ends <= {"success", "cancelled"} else "unknown"

COMMIT_FILES_MAX = 300      # GitHub lists at most this many files of a commit on one page: a full page may be a cut list

def untested(gh, repo, branch, limit):
    """#6540: the commits of `branch` after its last green one, newest first -> ([{sha, state, pr, files}], True when that green commit was found within `limit` commits and every read worked).
    files = the changed paths, a rename with both names; None = the list may be cut. pr = the number at the end of the squash title, or None."""
    rows, ref = [], branch
    for _ in range(limit + 1):
        rc, out = gh("api", f"repos/{repo}/commits/{ref}")
        try:
            c = json.loads(out) if rc == 0 else None
            sha, parents, files = c["sha"], [p["sha"] for p in c["parents"]], c["files"]
            title = c["commit"]["message"].split("\n")[0]
            paths = None if len(files) >= COMMIT_FILES_MAX else {x for f in files for x in (f["filename"], f.get("previous_filename")) if x}
        except (ValueError, KeyError, TypeError, AttributeError): return rows, False
        state = commit_state(read_head(gh, repo, sha))
        if state == "green": return rows, True
        m = re.search(r"\(#(\d+)\)\s*$", title)
        rows.append({"sha": sha, "state": state, "pr": int(m[1]) if m else None, "files": paths})
        if len(parents) != 1: return rows, False
        ref = parents[0]
    return rows, False

GROUP_LOOK = 10      # commits the main-red task looks back for the last green one
def group_text(rows, whole):
    """Pure (#6540): the lines of the main-red task that name every PR merged since main was last green ('' = nothing read)."""
    if not rows: return ""
    names = ", ".join(f"#{r['pr']}" if r["pr"] else r["sha"][:7] for r in rows)
    return f"\n\nMerged since main was last green (one of them, or two together, broke it): {names}" + ("" if whole else " (the list may be incomplete: the last green commit was not found)")

def open_main_red(rows):
    """Pure. Open issues (REST rows) that are a main-red issue: label main-red or the title prefix; never a PR. -> [numbers]"""
    out = []
    for i in rows or []:
        if "pull_request" in i: continue
        labels = {(l.get("name") if isinstance(l, dict) else l) for l in i.get("labels") or []}
        if "main-red" in labels or str(i.get("title", "")).startswith(TITLE): out.append(i["number"])
    return out

def issue_number(out):
    m = re.search(r"/issues/(\d+)", out or "")
    return int(m[1]) if m else None

def file_cmd(title, body, labels, python=None, root=None):
    """The ONE way issues are filed (#956): tools/file.py. The repo comes from projects.toml."""
    root = Path(root or HERE.parent.parent)
    return [python or sys.executable, str(root / "tools" / "file.py"), "issue", "--title", title, "--body", body, "--creator", "main-red", "--wait", *[x for l in labels for x in ("--label", l)]]

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(path, st):
    try: Path(path).parent.mkdir(parents=True, exist_ok=True); Path(path).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def last_finished(log_text):
    """#6555. Pure. The last test file that ended in a job log: the `== <file> (<n>s)` lines of tools/run_tool_tests.py ('' = none)."""
    found = re.findall(r"^\S+Z == (\S+\.py) \([0-9.]+s\)\s*$", log_text or "", re.M)
    return found[-1] if found else ""

def _cut_text(io, sha, run):
    """The one alarm: each job that did not end green (the required job `tests` only when it is the only one) with the last finished test of its log."""
    try: jobs = [j for j in io.jobs(run.get("id")) or [] if j.get("conclusion") not in ("success", "skipped")]
    except Exception: jobs = []
    jobs = [j for j in jobs if j.get("name") != "tests"] or jobs
    said = []
    for j in jobs[:3]:
        try: last = last_finished(io.job_log(j["id"]))
        except Exception: last = ""
        said.append(f"job {j.get('name')} ({j.get('conclusion')}), last finished test: {last or 'none found in its log'}")
    return (f"main's tests run did not end green after one rerun (commit {sha[:7]}, {run.get('conclusion')}): {run.get('html_url')}. "
            f"{'; '.join(said) or 'its jobs could not be read'}. Merges stay held until main is green: find why, then run it again.")

def cut_tick(now, d, io, state_file):
    """#6555: main's newest commit (`d` = read_head) has a `tests` run that was cancelled or timed out -> its failed jobs run again ONCE; a second try that does not end green -> ONE alarm.
    A newer push replaces the run: its commit is another sha and is judged by itself. -> 'unreadable' | 'none' | 'ok' | 'rerun' | 'waiting' | 'alarmed' | 'held'. No model call."""
    if not d: return "unreadable"
    runs = [w for w in d.get("workflows") or [] if w.get("name") == "tests"]
    if not runs: return "none"
    run = max(runs, key=lambda w: w.get("id") or 0)
    sha, st = d.get("sha") or "", _load(state_file).get("cut") or {}      # in tick's own file (main_red.json), under `cut`
    if st.get("sha") != sha: st = {"sha": sha}
    def keep(cut): _save(state_file, {**_load(state_file), "cut": cut})
    if run.get("status") != "completed": return "waiting"
    end, attempt = run.get("conclusion"), run.get("run_attempt") or 1
    if end == "success":
        if "cut" in _load(state_file): keep({})
        return "ok"
    if st.get("alarmed"): return "held"
    if st.get("rerun"):
        if attempt <= 1: return "waiting"      # the list still shows the first try
    elif end not in CUT_CONCLUSIONS: return "none"
    elif attempt == 1:
        try: ok = bool(io.rerun([run]))
        except Exception: ok = False
        if ok:
            keep({**st, "rerun": now}); io.log(f"main_red: main's tests run of {sha[:7]} ended {end}: failed jobs run again once (#6555)")
            return "rerun"
        st["tries"] = st.get("tries", 0) + 1; keep(st)
        if st["tries"] < RERUN_TRIES: return "waiting"
    if io.alarm: io.alarm(sha[:7], _cut_text(io, sha, run))
    keep({**st, "alarmed": now})
    return "alarmed"

def tick(now, io, state_file, min_s=MIN_S):
    """One check. -> 'unreadable' | 'pending' | 'waiting' (red, under min_s) | 'filed' | 'exists' (red, an issue is open) | 'closed' | 'green'."""
    st = _load(state_file)
    d = io.read()
    kind, names, link = classify(d)
    if kind in ("unreadable", "pending"): return kind                         # nothing changes: no open, no close, the count keeps its start
    if kind == "green":
        if not (st.get("since") or st.get("issue")): return "green"          # we never saw it red: nothing to close
        found = io.find_open()
        if found is None: return "unreadable"                                # retried next tick, state kept
        ok = True
        for n in found:
            if io.close(n, f"{GREEN_COMMENT}{link}"): io.log(f"main_red: main green again, closed #{n}")
            else: ok = False; io.log(f"main_red: closing #{n} failed, retried next tick")
        if not ok: return "unreadable"                                       # state kept: the next green tick closes it
        _save(state_file, {})
        return "closed" if found else "green"
    st.setdefault("since", now)                                              # red
    _save(state_file, st)
    if now - st["since"] < min_s: return "waiting"
    found = io.find_open()
    if found is None: return "unreadable"
    sha = (d.get("sha") or "")[:7]
    def group():
        try: return group_text(*io.group()) if io.group else ""
        except Exception as e: io.log(f"main_red: the PRs since the last green main were not read: {type(e).__name__}"); return ""      # the task itself never waits for it
    second = any((w.get("run_attempt") or 1) > 1 for w in d.get("workflows") or [])      # #6555: it had its second try already
    if not found and not st.get("issue") and io.rerun and not st.get("rerun_at") and not second and HF.on("main-red"):   # #4343 row 7: most reds clear by themselves: ONE re-run of the failed checks before the first issue of a streak
        try: ok = bool(io.rerun([r for r in gate_runs(d) if r.get("conclusion") in RED_CONCLUSIONS]))
        except Exception: ok = False
        if ok:
            st["rerun_at"] = now; _save(state_file, st); HF.acted("main-red"); io.log("main_red: re-ran the failed checks once before filing (#4343)"); return "rerun"   # still red at the next read: filed at once, top priority, as before
    if not found and not ST.ready_after("main-red", {"kind": kind, "failed": sum(1 for r in gate_runs(d) if r.get("conclusion") in RED_CONCLUSIONS)}, key="main-red"): return "waiting"   # #4343: the shared still-true check
    if not found and st.get("issue") and io.reopen and io.comment:       # #3227: the streak's issue was closed (its fix merged) but main is still red: the same issue again, never a second one
        n = st["issue"]
        if io.reopen(n) and io.comment(n, f"{STREAK_COMMENT}{sha}: {link}{group()}"):
            st["sha"] = sha; _save(state_file, st); io.log(f"main_red: streak issue #{n} was closed, main still red: reopened")
            return "exists"
        io.log(f"main_red: reopening #{n} failed, retried next tick"); return "unreadable"
    if found:
        if st.get("issue") not in found: st["issue"] = found[0]; _save(state_file, st)
        if io.comment and sha and st.get("sha") != sha:                    # #3227: a new red commit of the same streak is a comment on the open issue, once per commit
            if io.comment(st["issue"], f"{STREAK_COMMENT}{sha}: {link}{group()}"): st["sha"] = sha; _save(state_file, st)
        return "exists"
    title = f"{TITLE}: {', '.join(names)} ({sha}, since {time.strftime('%Y-%m-%d %H:%M', time.localtime(st['since']))})"   # the start time: a second red episode on the same sha is a new title (file.py refuses exact duplicates)
    runs = [r for r in gate_runs(d) if r.get("conclusion") in RED_CONCLUSIONS]
    body = (f"Main has been red for more than {min_s // 60} minutes (commit {sha}). Failing checks:\n"
            + "\n".join(f"- {r.get('name')}: {r.get('html_url')}" for r in runs)
            + group() + "\n\nFix or revert the red commit so main is green again. This issue closes by itself when main is green (watchdog, #1177).")
    n = io.file(title, body, list(LABELS))
    if not n:
        if st.get("file_failed") != title: io.log(f"main_red: filing failed for {title}"); st["file_failed"] = title; _save(state_file, st)   # logged once, retried every tick
        return "unreadable"
    st.pop("file_failed", None)
    st["issue"] = n; st["sha"] = sha; _save(state_file, st)
    io.log(f"main_red: main red {min_s // 60}+ min -> filed #{n}")
    return "filed"

def read_head(gh, repo, branch):
    """The check runs of the head of `branch` (or of a full commit sha), each with its `workflow`, and the `workflows` runs of WORKFLOWS -> the dict classify() takes; None = a read failed.
    gh(*args) -> (rc, out)."""
    def pages(path, key):
        """Every row of a paged list (a main head collects one skipped check per comment, so one page can miss the tests); None = a read failed."""
        rows = []
        for page in range(1, 11):
            rc, out = gh("api", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
            if rc: return None
            try: got = json.loads(out)[key]
            except (ValueError, KeyError, TypeError): return None
            rows += got
            if len(got) < 100: break
        return rows
    runs = pages(f"repos/{repo}/commits/{branch}/check-runs", "check_runs")
    if runs is None: return None
    sha = (runs[0].get("head_sha") or "") if runs else branch if re.fullmatch(r"[0-9a-f]{40}", branch) else ""
    if not runs and not sha: return {"sha": "", "runs": []}
    wf = pages(f"repos/{repo}/actions/runs?head_sha={sha}", "workflow_runs")      # #5694: a check run names only its suite; the workflow run of that suite has the workflow name
    if wf is None: return None
    names = {w.get("check_suite_id"): w.get("name") or "" for w in wf}
    return {"sha": sha, "runs": [{**r, "workflow": names.get((r.get("check_suite") or {}).get("id"), "")} for r in runs], "workflows": [w for w in wf if w.get("name") in WORKFLOWS]}

def default_io(R, log, alarm=None):
    """The real gh calls (REST only). read/find_open give None when gh fails."""
    def gh(*a):
        rc, out = R.run(["gh", *a])
        return rc, out
    def read():
        return read_head(gh, R.REPO, R.CFG.get('branch', 'main'))
    def find_open():
        rows = []
        for page in range(1, 21):                                            # every page: issues and PRs share it, ~100 open
            rc, out = gh("api", f"repos/{R.REPO}/issues?state=open&per_page=100&page={page}")
            if rc: return None
            try: got = json.loads(out)
            except ValueError: return None
            if not isinstance(got, list): return None
            rows += got
            if len(got) < 100: break
        return open_main_red(rows)
    def file(title, body, labels):
        r = subprocess.run(file_cmd(title, body, labels, root=R.ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=R.no_window())
        return issue_number(r.stdout) if r.returncode == 0 else None
    def close(n, text):
        rc1, _ = gh("api", "-X", "POST", f"repos/{R.REPO}/issues/{n}/comments", "-f", f"body={text}")
        rc2, _ = gh("api", "-X", "PATCH", f"repos/{R.REPO}/issues/{n}", "-f", "state=closed")
        return rc1 == 0 and rc2 == 0
    def comment(n, text):
        rc, _ = gh("api", "-X", "POST", f"repos/{R.REPO}/issues/{n}/comments", "-f", f"body={text}")
        return rc == 0
    def reopen(n):
        rc, _ = gh("api", "-X", "PATCH", f"repos/{R.REPO}/issues/{n}", "-f", "state=open")
        return rc == 0
    def rerun(runs):
        ids = list(dict.fromkeys(m[1] for r in runs for m in [re.search(r"/actions/runs/(\d+)", r.get("html_url") or "")] if m))
        return bool(ids) and all(gh("api", "-X", "POST", f"repos/{R.REPO}/actions/runs/{i}/rerun-failed-jobs")[0] == 0 for i in ids)
    def jobs(run_id):
        rc, out = gh("api", f"repos/{R.REPO}/actions/runs/{run_id}/jobs?per_page=100")
        try: return json.loads(out)["jobs"] if rc == 0 else None
        except (ValueError, KeyError, TypeError): return None
    def job_log(job_id):
        rc, out = gh("api", f"repos/{R.REPO}/actions/jobs/{job_id}/logs")
        return out if rc == 0 else ""
    return IO(read=read, find_open=find_open, file=file, close=close, log=log, comment=comment, reopen=reopen, rerun=rerun,
              group=lambda: untested(gh, R.REPO, R.CFG.get("branch", "main"), GROUP_LOOK), jobs=jobs, job_log=job_log, alarm=alarm)

def run(R, log, now=None, state_file=None, io=None, alarm=None):
    """Watchdog entry: one read per MIN_GAP_S, for cut_tick (#6555) and tick. The gate time lives in the state file (`checked`), so the watchdog's reload of this module keeps it."""
    if io is None and os.environ.get("OREN_TEST") == "1": return None         # #2154: a test run never makes the real gh reads (runner.real_gh_blocked raised RuntimeError: the step crashed every pass)
    now = now or time.time()
    state_file = state_file or RUNS / "main_red.json"
    if now - float(_load(state_file).get("checked") or 0) < MIN_GAP_S: return None
    io = io or default_io(R, log, alarm)
    d = io.read()
    try: cut_tick(now, d, io, state_file)
    except Exception as e: log(f"main_red: the cut-run check failed: {type(e).__name__}: {e}")      # the red-main check still runs
    r = tick(now, io._replace(read=lambda: d), state_file, min_s=float(R.CFG.get("main_red_min", 30)) * 60)
    st = _load(state_file); st["checked"] = now; _save(state_file, st)
    return r
