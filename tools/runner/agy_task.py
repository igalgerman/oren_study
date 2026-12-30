#!/usr/bin/env python3
"""#6185 One task on the Antigravity CLI (`agy`), started by the provider router only (docs/agents/antigravity.md, "A task").
Usage: python3 tools/runner/agy_task.py run <issue> --model M --effort E [--minutes 60]
The same way as a Codex task (codex_task.py): a plain copy of the files with no .git and no token, the checked copy back, the push checks, a pull request. agy itself starts only through
agy_launch.run(), so its hard stops and its sandbox are asked first. Claude's lane does the review and the fixes of the PR (provider_run.py).
Success = a result event with status SUCCESS, a whole answer that ends in RESULT: DONE, no tool that was silently denied, and a real change. agy ends with exit 0 in many other cases.
The last line said is `RESULT: DONE <PR url>`, `RESULT: LIMIT plan limit`, `QUESTION: <text>` or `RESULT: FAILED <kind>: <why>`; <kind> is read by provider_run.agy_error. Refused while
[providers.agy] is off."""
import argparse, contextlib, json, os, re, shutil, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agy_launch as A, agy_safety as S, codex_launch as L, codex_task as T, atomic_io, fast_path, run_facts, safety_box as B

TEMP_DIR, MINUTE_S, TRIAL_FILE = ".agy-tmp", 60, "agy_trial.json"
BOX = B.Box("agy", TEMP_DIR, own_dirs=(".agents", ".gemini"), settings=(A.SETTINGS, A.LOCK, A.LOGIN, S.PROOF, TRIAL_FILE), generated=T.generated)
ASK = f"Your task is in the file {TEMP_DIR}/task.md in this folder. Read the whole file first, then do what it says and end your answer as it asks."      # an issue can be longer than an argument may be

# what agy says when it did not finish: read in its error field and on stderr, never in the text of a good answer
LIMIT = re.compile(r"quota (reached|exceeded|exhausted)|RESOURCE_EXHAUSTED|usage limit|rate limit|\b429\b", re.I)
LOGIN = re.compile(r"authentication (required|failed)|UNAUTHENTICATED|not (signed|logged) in|sign in|\b40[13]\b|disabled for violation", re.I)
OUTAGE = re.compile(r"\b50[0-4]\b|UNAVAILABLE|overloaded|connection|network|no such host", re.I)
OWN_LIMIT = re.compile(r"print-?timeout|partial (output|response)", re.I)
DENIED = re.compile(r"\b(denied|not permitted|requires? (approval|permission)|needs approval)\b|PERMISSION_DENIED", re.I)
TOLD = re.compile(r"BLOCKED by the guard|factory-guard")      # our own hook tells agy why, so that one is not silent

class Stop(A.Refused):
    """No success, with its kind: one of providers.BLOCK_MIN, or `task` = only this task."""
    def __init__(self, kind, why): super().__init__(why); self.kind = kind

def tokens(usage):
    """pure: agy's usage -> {input (fresh), output (with thinking), cache_read}, {} = not readable. Its cached tokens lie inside input_tokens unless the total says they stand beside them."""
    u = usage if isinstance(usage, dict) else {}
    i, o, t, c = (run_facts._int(u.get(k)) for k in ("input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens"))
    if i is None or o is None: return {}
    t, c, total = t or 0, c or 0, run_facts._int(u.get("total_tokens"))
    if total != i + o: o += t      # total = input + output: the thinking is in the output already
    return {"input": i if total == i + o + c and c else max(0, i - c), "output": o, "cache_read": c}

def parse(out, err, rc, late):
    """pure: a run's stream -> {kind: ok | question | limit | login | outage | timeout | error | task, why (fixed words, but for a question), final, tokens}."""
    result, denied = None, [l for l in err.splitlines() if DENIED.search(l) and not TOLD.search(l)]
    for line in out.splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if not isinstance(e, dict): continue
        if e.get("type") == "result": result = e
        bad = e["tool_info"].get("error") if isinstance(e.get("tool_info"), dict) else None
        if isinstance(bad, dict) and DENIED.search(str(bad.get("type")).replace("_", " ")) and not TOLD.search(str(bad.get("message"))): denied.append("tool")
    final = str((result or {}).get("response") or "").strip()
    def end(kind, why): return {"kind": kind, "why": why, "final": final, "tokens": tokens((result or {}).get("usage"))}
    said, good = err + "\n" + str((result or {}).get("error") or ""), bool(result) and result.get("status") == "SUCCESS" and rc == 0 and not late
    if not good or not T.RESULT_RE.search(final) and LIMIT.search(final):      # some versions tell the limit as a normal answer
        if LIMIT.search(said if not good else final): return end("limit", "plan limit")
        if LOGIN.search(said): return end("login", "agy is signed out, or its account is closed")
        if late: return end("timeout", "agy did not end in time")
        if OUTAGE.search(said): return end("outage", "the service did not answer")
        return end("error", f"agy ended early (exit {rc}, {'status ' + re.sub(r'[^A-Z]', '', str(result.get('status')))[:12] if result else 'no result event'})")
    if OWN_LIMIT.search(err): return end("timeout", "agy's own time limit ended it")
    if denied: return end("task", "a tool was denied without a word to agy")
    if not final: return end("task", "an empty answer")
    if q := T.QUESTION_RE.search(final): return end("question", q.group(1).strip())
    words = T.RESULT_RE.findall(final)
    if not words: return end("task", "no RESULT line")
    return end("ok", "") if words[-1][0] == "DONE" else end("task", "agy reported FAILED")

# run as the agy user -> its login files as JSON, so the push check knows every value in them (also the values of a login that is JSON itself, or a binary store)
SECRETS = r'''import glob, json, os, re
base, out = os.environ["HOME"] + "/.gemini/", []
for p in [q for n in ("antigravity-cli/antigravity-oauth-token*", "antigravity-unified-session*") for q in glob.glob(base + n)]:
    for f in [os.path.join(d, x) for d, _, xs in os.walk(p) for x in xs] if os.path.isdir(p) else [p]:
        try: raw = open(f, "rb").read(4000000)
        except OSError: continue
        try: out.append(json.loads(raw))
        except ValueError: out += [x.decode() for x in re.findall(rb"[A-Za-z0-9_.~+/=-]{24,}", raw)]
print(json.dumps(out))'''

def known_secrets(env, cfg):
    rc, out, _, late = A._start(cfg, env.system, ["/usr/bin/python3", "-I", "-c", SECRETS])
    rc2, token = env.sh(["gh", "auth", "token"], cwd=env.main)
    return BOX.known_secrets(out if rc == 0 and not late else "", env.private, [env.main / ".env", *([env.gh_hosts] if env.gh_hosts else [])], token if rc2 == 0 else "")

def settle(cfg, system, task):
    """End what is left of the run, and let the factory read and remove agy's own files (the two users share no group; the folder above is closed to everybody else)."""
    B.kill_all(cfg, system)
    B.launch(cfg, system, ["/bin/chmod", "-R", "a+rwX", "--", str(task)], "/bin/chmod", timeout=B.CHECK_S)

class Env(T.Env):
    """The machine and the factory as a Codex task sees them, with agy's own user, folder and switch."""
    def __init__(self):
        super().__init__()
        self.system, self.runs = A.System(), HERE / ".runs" / "agy"
        row = (self.R.CFG.get("providers") or {}).get("agy") or {}
        self.row = row
        self.on = row.get("enabled") is True and row.get("local") is True and T.P.routed(self.R.CFG, "worker")
    def stat(self, n, event, **fields): self.R.stat(n, "agy", event, **fields)

@contextlib.contextmanager
def trial(env, n, labels):
    """Reserve the first task under the agy lock, through its normal PR review."""
    path = env.private / TRIAL_FILE
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        record = {}
    if not isinstance(record, dict):
        raise Stop("error", "the agy trial record is unreadable")

    def save(**fields):
        atomic_io.write_text(path, json.dumps(fields))

    if record and record.get("status") not in ("merged", "complete_failure"):
        issue, repo = record["issue"], record["repo"]
        prs = json.loads(B.guarded(env.sh, ["gh", "pr", "list", "--repo", repo,
                                          "--head", f"lane/{issue}", "--state", "all",
                                          "--json", "number,state,body"], env.main))
        if not isinstance(prs, list) or not all(isinstance(pr, dict) for pr in prs):
            raise Stop("error", "the agy trial PR status is unreadable")
        if record.get("pr"):
            own = [pr for pr in prs if pr.get("number") == record["pr"]]
        else:
            own = [pr for pr in prs if (pr.get("body") or "").startswith("agy run (")]
        if any(pr.get("state") == "OPEN" for pr in own):
            raise Stop("task", f"agy trial #{issue} is still in review")
        if any(pr.get("state") == "MERGED" for pr in own):
            save(issue=issue, repo=repo, status="merged")
        elif own and all(pr.get("state") == "CLOSED" for pr in own):
            save(issue=issue, repo=repo, status="complete_failure", reason="the trial PR closed without merging")
        elif not own and record.get("status") == "failed" and record.get("reason"):
            save(**{**record, "status": "complete_failure"})
        else:
            raise Stop("task", f"agy trial #{issue} has no confirmed merge or recorded failure")
    if record:
        yield None
        return

    labs = set(labels)
    if (not {"infra", "provider:agy"} <= labs or T.P.need_of(labels)[0] != "small"
            or labs.intersection({"core", "game", "review"}) or fast_path.is_fast(labels)
            or any(label.startswith("project:") and label != "project:infra" for label in labs)):
        raise Stop("task", "the first agy run needs a small infra issue pinned to agy for normal review")
    save(issue=n, repo=env.repo, status="pending")
    def opened(url):
        if match := re.search(r"/pull/(\d+)$", url):
            save(issue=n, repo=env.repo, status="pending", pr=int(match[1]))

    try:
        yield opened
    except Exception as e:
        if isinstance(e, Stop):
            reason = "agy asked a question" if e.kind == "question" else str(e)
        else:
            reason = str(e) if isinstance(e, A.Refused) else type(e).__name__
        save(issue=n, repo=env.repo, status="failed", reason=reason)
        raise


def run_task(env, cfg, n, model, effort, minutes):
    """-> the PR's url. Anything else raises Stop / Refused."""
    title, labels = T.issue_of(env, n)
    if why := env.busy(): raise Stop("pc", f"the machine is busy ({why if isinstance(why, str) else 'memory or CPU'})")
    if not A.signed_in(cfg, env.system): raise Stop("login", "agy is signed out")
    read = A.reading(cfg, env.system)      # #6186 no usage reading, or at a line of config.toml = no start
    if read["pct"] is None: raise Stop("error", f"the agy usage reading is unknown: {read.get('why')}")
    if any(T.P.over(env.row, read[v], line) for v, line in (("pct", "stop_pct"), ("pct", "limit_pct"), ("five", "five_hour_limit"))): raise Stop("limit", "plan limit")
    if not (env.private / TRIAL_FILE).exists():
        # A missing model must not spend the one trial before agy has run.
        try:
            A.check_model(cfg, env.system, env.row, f"{model}-{effort}")
        except A.ModelRefused as e:
            raise Stop("error", str(e))
    with trial(env, n, labels) as opened:
        url = execute(env, cfg, n, title, model, effort, minutes, first=opened is not None)
        if opened is not None:
            opened(url)
        return url


def execute(env, cfg, n, title, model, effort, minutes, first):
    stamp = time.strftime("%m%d-%H%M%S")
    task, out_dir = Path(cfg["work"]) / f"t{n}-{stamp}", env.runs / f"{n}-{stamp}"
    wt, pr = T.prepare(env.sh, env.main, n, "run", env.repo, "agy")
    text = B.guarded(env.sh, [sys.executable, env.main / "tools" / "runner" / "view.py", "issue", n])
    files = [f for f in B.guarded(env.sh, ["git", "ls-files", "-z"], wt).split("\0") if f.strip()]
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        manifest = BOX.hand_in(wt, task, files); made = BOX.made(wt, manifest)
        (task / TEMP_DIR / "task.md").write_text(T.prompt(n, text, who="agy", temp=TEMP_DIR), encoding="utf-8")
        args = S.model_args(ASK, f"{model}-{effort}", effort, minutes, "stream-json")      # its model names end in the effort (`agy models`)
        try: rc, out, err, late = A.run(cfg, env.system, args, row=env.row, folder=str(task), timeout=minutes * MINUTE_S)
        except A.Busy: raise
        except A.ModelRefused as e: raise Stop("error", str(e))
        except A.Refused as e: raise Stop("unsafe", str(e))
        finally: settle(cfg, env.system, task)
        (out_dir / "events.jsonl").write_text(out, encoding="utf-8"); (out_dir / "stderr.txt").write_text(err, encoding="utf-8")      # private: agy's own words are read here only
        res = parse(out, err, rc, late)
        env.stat(n, "worker_done", harness="agy", model=model, effort=effort, where="pc", **res["tokens"])
        if res["kind"] != "ok": raise Stop(res["kind"], res["why"])
        changed = BOX.hand_back(env.system, task, wt, manifest, made, files=files)
        if first and any(not name.startswith("tools/") for name in changed):
            raise Stop("task", "the first agy task must change tool files only")
        return T.deliver(env.sh, wt, n, env.repo, title, changed, model, effort, known_secrets(env, cfg), pr, out_dir, who="agy")
    finally: shutil.rmtree(task, ignore_errors=True)

def main(argv=None, env=None):
    ap = argparse.ArgumentParser(prog="agy_task.py", description=__doc__.splitlines()[0], allow_abbrev=False)
    r = ap.add_subparsers(dest="mode", required=True).add_parser("run", allow_abbrev=False)
    r.add_argument("issue", type=int); r.add_argument("--model", required=True); r.add_argument("--effort", required=True, choices=T.EFFORTS); r.add_argument("--minutes", type=int, default=60)
    a = ap.parse_args(argv)
    env = env or Env()
    def failed(kind, why): env.say(f"RESULT: FAILED {kind}: " + " ".join(str(why).split())); return 1
    mask = os.umask(0o007)      # the files handed in are open to the agy user's group (the work folder's), to nobody else
    try:
        if not env.on: raise Stop("error", "agy is off ([providers.agy], or the worker step is on Claude)")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", a.model): raise Stop("error", "the model name has unexpected characters")
        cfg = A.load_settings()
        with A.one_at_a_time(env.system):
            try: cfg = {**cfg, "linux": True, "work": A.work_folder(cfg, env.system)}
            except A.Refused as e: raise Stop("unsafe", str(e))
            url = run_task(env, cfg, a.issue, a.model, a.effort, a.minutes)
        env.say(f"RESULT: DONE {url}"); return 0
    except Stop as e:
        if e.kind == "limit": env.say(f"RESULT: LIMIT {e}"); return 1
        if e.kind == "question": env.say(f"QUESTION: {e}"); return 1
        return failed(e.kind, e)
    except A.Busy as e: return failed("busy", e)
    except A.Refused as e: return failed("task", e)
    except (OSError, ValueError, KeyError, TypeError) as e: return failed("error", type(e).__name__)
    finally: os.umask(mask)

if __name__ == "__main__": sys.exit(main())
