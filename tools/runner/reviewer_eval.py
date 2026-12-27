#!/usr/bin/env python3
"""#5905 the reviewer is tested itself: a fixed set of merged PRs from our own past (reviewer_eval_cases.json), about two thirds with a
known defect (reverts, red main, later fixes), one third clean.
Usage: python3 tools/runner/reviewer_eval.py run | accept | check   (anything else: exit 2)
  run    the current reviewer prompt, model and effort on every case (read-only local `claude -p` in a temporary worktree at the merged
         commit, nothing posted) -> 'defects caught X/N, false alarms Y/M'. A paused or cut run continues where it stopped.
  accept the last finished run becomes the baseline (after a drop that is wanted).
  check  dry run: the case file rules and every commit is here; no model.
When: the watchdog (nightly_tick -> tick) starts `run` by itself ONLY when the fingerprint (review prompts, review skill, model, effort rule)
differs from the last finished run, and only inside the usage budget (budget_ok, asked again before every case). Never per PR.
A score below the saved baseline (.runs/reviewer_eval.json) = one REVIEWER-EVAL alarm to the orchestrator.
A case catches its defect only when the verdict is FIX and the VERDICT line names one of its `where` words; a FIX on a clean case is a false alarm."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import runner as R
import atomic_io as AW
import utf8run

CASES = HERE / "reviewer_eval_cases.json"
SKILL = ".claude/skills/mp-code-review"
TOOLS, TIMEOUT_S, MAX_TRIES = "Read,Grep,Glob,Skill,Agent", 1800, 3
PAUSED_S, RETRY_S = 3600, 6 * 3600
KEYS = {"id", "kind", "issue", "pr", "commit", "where", "acceptance"}
DIFF_SKIP = (":(exclude)oren2/index.html", ":(exclude)oren2/cf/public/index.html")   # game-tree-ok: built copies, only left out of a diff
EVAL_NOTE = ("\n\nEVAL MODE (this replaces every reading and posting step above): the PR is already merged and you have no shell, gh or network. "
             "The issue's Acceptance list is in .eval/acceptance.md and the PR diff in .eval/diff.patch (built index.html files left out); the "
             "checkout is the repository with this PR applied. Treat the owner gate as read (gate=ok). Post nothing: your final message is the comment.")

# ---------- the cases ----------
def load_cases(path=None):
    return json.loads(Path(path or CASES).read_text(encoding="utf-8"))["cases"]

def case_problems(cases):
    """Pure but for the configured names: what breaks the case rules (no play data, no names: only known fields, ASCII only) -> [str]."""
    import name_guard
    try: forms = name_guard.known_forms()
    except Exception: forms = None
    names = [n.lower() for part in forms or () for n in part]
    out, seen = [], set()
    for c in cases:
        i = c.get("id")
        def bad(why): out.append(f"{i}: {why}")
        if i in seen: bad("double id")
        seen.add(i)
        if set(c) - KEYS: bad(f"unknown field(s) {sorted(set(c) - KEYS)}")
        if c.get("kind") not in ("defect", "clean"): bad("kind is defect or clean")
        if not all(isinstance(c.get(k), int) for k in ("issue", "pr")): bad("issue and pr are numbers")
        if not re.fullmatch(r"[0-9a-f]{40}", str(c.get("commit"))): bad("commit is a full id")
        if (c.get("kind") == "defect") != bool(c.get("where")): bad("where: the words of a defect, only on a defect case")
        text = json.dumps(c, ensure_ascii=False)
        if not text.isascii(): bad("ASCII only (Hebrew text could hold a name or the kid's words)")
        if re.search(r"playlog[/\\]|game_health[/\\]|diag\.key|~[/\\]|Users[/\\]+\d|[\w.+-]+@[\w-]+\.\w", text, re.I): bad("a user folder, an address or a play data path")
        if any(re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", text.lower()) for n in names): bad("a configured private name")
    return out

# ---------- score ----------
def verdict_line(text):
    ms = re.findall(r"^\s*VERDICT:.*$", text or "", re.M)
    return ms[-1].strip() if ms else ""

def case_ok(case, text):
    """-> True (defect caught / clean passed), False, or None when the reply has no verdict."""
    line = verdict_line(text)
    kind = R.parse_verdict(line)[0]
    if kind == "none": return None
    if case["kind"] == "clean": return kind != "fix"
    return kind == "fix" and any(w.lower() in line.lower() for w in case["where"])

def score(by_id, ok):
    """-> (caught, defects, false alarms, clean) over the ids of `ok` that are in by_id."""
    d = [ok[i] for i, c in by_id.items() if i in ok and c["kind"] == "defect"]
    cl = [ok[i] for i, c in by_id.items() if i in ok and c["kind"] == "clean"]
    return sum(d), len(d), sum(not x for x in cl), len(cl)

def score_line(by_id, ok):
    c, d, f, n = score(by_id, ok)
    return f"defects caught {c}/{d}, false alarms {f}/{n}"

# ---------- the current reviewer ----------
def model_effort(files=()):
    import review_effort
    return R.floors("reviewer", None, None, ())[0], review_effort.pick([], list(files), R.CFG)[0]

def fingerprint():
    """What a change of starts a run: both review prompts (cloud and print-only), the review skill, the model id, the effort rule."""
    import credit_review, model_pins, review_effort
    model, effort = model_effort()
    skill = "".join(p.read_text(encoding="utf-8") for p in sorted((R.ROOT / SKILL).rglob("*.md")))
    parts = [R.remote_review_prompt(0, 0), R.api_review_prompt(0, 0).replace(credit_review.helper_py(), "python3"), skill,
             model_pins.model_id(model, R.CFG), effort, R.CFG.get("review_effort"), bool(review_effort.read_guard(R.RUNS).get("off"))]
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]

def git(*a, cwd=None):
    p = utf8run.run(["git", "-C", str(cwd or R.ROOT), *a], capture_output=True, timeout=300, creationflags=R.no_window())
    if p.returncode: raise RuntimeError(f"git {a[0]} failed: {(p.stderr or '').strip()[:200]}")
    return p.stdout

def ask(prompt, model, effort, cwd):
    """-> (ok, reply or why). No row of its own (step ""): it measures the reviewer that runs on Claude."""
    import groom, model_call
    a = model_call.ask(prompt, step="", entity="reviewer-eval", model=model, effort=effort, private=False, needs="repo", timeout=TIMEOUT_S, cwd=cwd,
                       flags=("--tools", TOOLS, "--disallowedTools", "Edit", "Write", "NotebookEdit", "Bash", "PowerShell", "WebFetch", "WebSearch", *groom.private_denies()))
    return a.ok, a.text if a.ok else a.why

def review(case):
    """One case on the current reviewer -> its reply text ('' = no usable run)."""
    import credit_review
    c = case["commit"]
    tmp = Path(tempfile.mkdtemp(prefix="reviewer-eval-")); wt = tmp / "wt"
    try:
        git("worktree", "add", "--detach", str(wt), c)
        shutil.copytree(R.ROOT / SKILL, wt / SKILL, dirs_exist_ok=True)     # the CURRENT review skill, not the one of that day
        (wt / ".eval").mkdir()
        (wt / ".eval" / "acceptance.md").write_text(case["acceptance"], encoding="utf-8")
        (wt / ".eval" / "diff.patch").write_text(git("diff", f"{c}^", c, "--", ".", *DIFF_SKIP), encoding="utf-8")
        model, effort = model_effort(git("diff", "--name-only", f"{c}^", c).split())
        keep, R.followup_fixed_block = R.followup_fixed_block, lambda pr: ""     # no live follow-up list: the set is fixed
        try: prompt = R.api_review_prompt(case["issue"], case["pr"]).replace(credit_review.helper_py(), "python3") + EVAL_NOTE
        finally: R.followup_fixed_block = keep
        ok, text = ask(prompt, model, effort, wt)
        if not ok: print(f"{case['id']}: {text}", file=sys.stderr)
        return text if ok else ""
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        print(f"{case['id']}: {e}", file=sys.stderr); return ""
    finally:
        try: git("worktree", "remove", "--force", str(wt))
        except (OSError, RuntimeError, subprocess.SubprocessError): pass
        shutil.rmtree(tmp, ignore_errors=True)

def _json(name):
    try: return json.loads((R.RUNS / name).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError): return {}

def budget_ok(now=None):
    """Inside the usage budget: no governor STOP, not 0 lanes, not far over the week pace, not frozen. No governor file = no limit known."""
    import freeze
    now = time.time() if now is None else now
    gv = _json("governor.json")
    try:
        if gv and (R.gov_is_stop(gv, now) or (now - gv["at"] < 15 * 60 and int(gv["lanes"]) == 0)): return False
    except (KeyError, TypeError, ValueError): return False
    return _json("pace.json").get("level") != "far" and not freeze.is_frozen(R.RUNS)

# ---------- state ----------
def load_state(): return _json("reviewer_eval.json")

def save_state(st):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    AW.write_text(R.RUNS / "reviewer_eval.json", json.dumps(st))

def run(review=review, budget=budget_ok, out=print, now=None):
    """-> 0 finished, 1 paused or cut (continues next time)."""
    clock = (lambda: now) if now is not None else time.time
    cases = load_cases(); by_id = {c["id"]: c for c in cases}; fp = fingerprint()
    with R.FileLock("reviewer_eval"):
        st = load_state(); cur = st.get("run") or {}
        if cur.get("fp") != fp or cur.get("finished"): cur = {"fp": fp, "ok": {}, "tries": {}}
        st["run"] = cur
        for c in cases:
            i = c["id"]
            if i in cur["ok"]: continue
            if not budget():
                cur["retry_after"] = clock() + PAUSED_S; save_state(st)
                out(f"paused: no usage budget ({len(cur['ok'])}/{len(cases)} cases done)"); return 1
            ok = case_ok(c, review(c))
            if ok is None: cur["tries"][i] = cur["tries"].get(i, 0) + 1
            else: cur["ok"][i] = ok
            save_state(st)
            out(f"{i} ({c['kind']}, PR {c['pr']}): {'no verdict' if ok is None else 'ok' if ok else 'MISSED' if c['kind'] == 'defect' else 'FALSE ALARM'}")
        missing = [i for i in by_id if i not in cur["ok"]]
        if missing:
            if max(cur["tries"].get(i, 0) for i in missing) >= MAX_TRIES:
                cur["finished"] = True
                st["alarm"] = f"reviewer eval could not finish: no verdict for {', '.join(missing)} after {MAX_TRIES} tries; run `python3 tools/runner/reviewer_eval.py check`, then `run`"
            else: cur["retry_after"] = clock() + RETRY_S
            save_state(st); out(f"not finished: {len(missing)} case(s) without a verdict"); return 1
        cur["finished"] = True
        out(score_line(by_id, cur["ok"]))
        base = st.get("baseline") or {}
        common = {i: c for i, c in by_id.items() if i in base.get("ok", {})}
        old, new = score(common, base.get("ok", {})), score(common, cur["ok"])
        if new[0] < old[0] or new[2] > old[2]:
            st["alarm"] = (f"the reviewer got worse after a prompt, model or effort change: {score_line(common, cur['ok'])}; baseline "
                           f"{score_line(common, base['ok'])}. Check the change; keep it anyway with `python3 tools/runner/reviewer_eval.py accept`")
            out(st["alarm"])
        else: st["baseline"] = {"fp": fp, "ok": cur["ok"]}
        save_state(st)
    return 0

def _spawn():
    R.RUNS.mkdir(parents=True, exist_ok=True)
    with open(R.RUNS / "reviewer_eval.log", "a", encoding="utf-8") as f:
        flags = R.no_window()
        subprocess.Popen([sys.executable, str(HERE / "reviewer_eval.py"), "run"], stdin=subprocess.DEVNULL, stdout=f, stderr=f, cwd=str(R.ROOT),
                         creationflags=flags, start_new_session=os.name != "nt")

def tick(alarm, log, now=None, spawn=_spawn, budget=budget_ok):
    """Watchdog hook: send the waiting alarm once; start a run when the reviewer changed (never twice at once, only inside the budget)."""
    now = time.time() if now is None else now
    if R.FileLock("reviewer_eval").held_by_other(): return
    st = load_state()
    if st.get("alarm") and alarm("REVIEWER-EVAL", "", st["alarm"]) is not None:
        del st["alarm"]; save_state(st)
    cur = st.get("run") or {}
    fp = fingerprint()
    if cur.get("fp") == fp and (cur.get("finished") or now < cur.get("retry_after", 0)): return
    if now - st.get("spawned", 0) < PAUSED_S and st.get("spawned_fp") == fp: return     # a run that died is not restarted (and paid again) every pass
    if spawn is _spawn and os.environ.get("OREN_TEST") == "1": return     # a test tick never starts a real run
    if not budget(): return
    st["spawned"], st["spawned_fp"] = now, fp; save_state(st)
    log("#5905 reviewer eval: the reviewer prompt, model or effort changed: run started (.runs/reviewer_eval.log)")
    spawn()

def check():
    cases = load_cases(); problems = case_problems(cases)
    for c in cases:
        try: git("cat-file", "-e", f"{c.get('commit')}^{{commit}}"); git("cat-file", "-e", f"{c.get('commit')}^^{{commit}}")
        except RuntimeError: problems.append(f"{c.get('id')}: commit not in this checkout")
    for p in problems: print(p)
    d = sum(c.get("kind") == "defect" for c in cases)
    print(f"reviewer eval: {len(cases)} cases ({d} with a defect, {len(cases) - d} clean), {len(problems)} problem(s)")
    return 1 if problems else 0

def main(argv):
    if argv == ["run"]:
        try: return run()
        except R.Blocked: print("another eval run is going"); return 1
    if argv == ["check"]: return check()
    if argv == ["accept"]:
        st = load_state(); cur = st.get("run") or {}
        if not cur.get("finished") or len(cur.get("ok", {})) < len(load_cases()): print("no finished run to accept"); return 1
        st["baseline"] = {"fp": cur["fp"], "ok": cur["ok"]}; st.pop("alarm", None); save_state(st)
        print("baseline: " + score_line({c["id"]: c for c in load_cases()}, cur["ok"])); return 0
    print("usage: reviewer_eval.py run | accept | check"); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
