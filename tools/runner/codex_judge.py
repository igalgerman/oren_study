#!/usr/bin/env python3
"""#6174 A review or a tester run of one PR head by Codex (docs/agents/codex.md). Started by the runner (provider_run.judge), only while the owner's switch gives that role to the router.
Usage: python3 tools/runner/codex_judge.py review|test <pr> --issue N --head SHA --model M --effort E --ask FILE [--minutes 60]
Codex gets a plain copy of the PR's files: no .git, no token. What a reviewer reads through gh is handed in as files (`_factory/`). The run has the worker's checks, plan limits,
sandbox and hard stops; a tester run also has the browser and the network. Nothing in its folder comes back or is run by the factory: only its last message is used, and the
factory posts it on the PR after the checks in `faults`. Anything less than a complete review or test posts nothing: then Claude does it.
The last line is `RESULT: DONE <file of the comment>`, or `RESULT: LIMIT | FAILED <reason>`."""
import argparse, contextlib, json, re, shutil, sys, time
from pathlib import Path

import codex_task as T, codex_launch as L, credit_review, remote, run_facts, tester

Refused = L.Refused
GIVEN, SHOTS = "_factory", "shots"
PREVIEW = "oren2/ci/local_preview.js"      # game-tree-ok: written into the plain copy Codex gets
MAX_TEXT, MAX_SHOTS, MAX_SHOT = 60000, 20, 5_000_000
BUILT = [":(exclude)oren2/index.html", ":(exclude)oren2/cf/public/index.html"]      # game-tree-ok: paths left out of a git diff, nothing is read there
SCENARIO = re.compile(r"^[\s>*`_\-]*SCENARIO\s+\d+:.*(?:->|→)\W*(pass|fail)\b", re.M | re.I)

def faults(role, text, values=()):
    """pure: why this last message is not a review / a TEST result that may be posted ('' = it is)."""
    if any(v in text for v in values): return "a known secret value is in the text"
    if len(text) > MAX_TEXT: return f"the text has {len(text)} characters (at most {MAX_TEXT})"
    verdict, result = remote.verdict_from([text])[0], tester.result_from([text])[0]
    if role == "review":
        import runner as R
        if result: return "a review with a TEST result in it"
        if R.parse_verdict(verdict)[0] in ("", "none"): return "no VERDICT line that can be read"
        return "" if credit_review.READ_RE.search(text) else "no READ line that says diff, issue and gate were read"
    if verdict: return "a tester run with a VERDICT in it"
    kind, repro = tester.parse_result(result)
    if kind == "none" or (kind == "fail" and not repro): return "no TEST: PASS, or TEST: FAIL with its repro"
    ends = [m.lower() for m in SCENARIO.findall(text)]
    if len(ends) < 3: return f"{len(ends)} SCENARIO lines with a result, a tester run has 3 to 5"
    if tester.MARKED in text.lower() and not tester.main_faults(text): return "a fault also on main with no MAIN-FAULT line that names the main commit and the repro"
    return "TEST: PASS with a failed SCENARIO" if kind == "pass" and "fail" in ends else ""

def head_of(env, pr):
    d = json.loads(T._sh(env.sh, ["gh", "pr", "view", str(pr), "--repo", env.repo, "--json", "headRefOid,state"], env.main))
    return d.get("headRefOid") if str(d.get("state")).upper() == "OPEN" else ""

def given(env, role, wt, n, pr, sha):
    """-> {file name: text} of what Claude's reviewer and tester read through gh and git. One that cannot be read refuses the run."""
    view = [sys.executable, env.main / "tools" / "runner" / "view.py"]
    span = f"origin/main...{sha}"
    out = {"issue.md": T._sh(env.sh, [*view, "issue", n], env.main), "pr.md": T._sh(env.sh, [*view, "pr", pr], env.main),
           "diff.patch": T._sh(env.sh, ["git", "diff", "--no-color", "--no-ext-diff", "--no-textconv", span, "--", ".", *BUILT], wt),
           "commits.txt": T._sh(env.sh, ["git", "log", "--format=%h %s", f"origin/main..{sha}"], wt)}
    if role == "review":
        rc, said = env.sh([sys.executable, str(env.main / "tools" / "runner" / "owner_q.py"), "gate", f"#{n}"], cwd=env.main)
        if rc not in (0, 1): raise Refused("the owner gate of the issue could not be read")
        out["gate.txt"] = said
    else:
        out["open_prs.txt"] = T._sh(env.sh, ["gh", "pr", "list", "--repo", env.repo, "--state", "open", "--json", "number,title"], env.main)
        out["open_issues.txt"] = T._sh(env.sh, ["gh", "issue", "list", "--repo", env.repo, "--state", "open", "--limit", "1000", "--json", "number,title"], env.main)      # #6464
    return out

def hand_in(env, wt, task, files, texts):
    """The PR's files as they are, but the rules and skills Codex obeys are main's: a PR never changes the rules of its own reviewer."""
    T.hand_in(wt, task, files)
    for p in [*Path(task).rglob("AGENTS.md"), *Path(task).rglob("AGENTS.override.md")]: p.unlink()
    for d in (".agents", ".codex", GIVEN): shutil.rmtree(Path(task) / d, ignore_errors=True)
    tracked = [f for f in T._sh(env.sh, ["git", "ls-files", "-z"], env.main).split("\0") if f.strip()]
    for rel, data in T.generated(env.main, [f for f in tracked if T.BOX.plain(env.main, f)]).items(): T._put(Path(task) / T.B._inside(rel), data)
    for name, text in texts.items(): T._put(Path(task) / GIVEN / name, text.encode("utf-8"))
    (Path(task) / GIVEN / SHOTS).mkdir(parents=True)

def hand_in_main(env, main_wt, task):
    """#6464: current main as a second plain copy, with its commit: the tester has no git, and runs main beside the PR to see what is old."""
    sha = T._sh(env.sh, ["git", "rev-parse", "origin/main"], env.main).strip()
    T._sh(env.sh, [*T.NO_HOOKS, "worktree", "add", "-q", "--detach", main_wt, sha], env.main)
    T.hand_in(main_wt, Path(task) / GIVEN / "main", [f for f in T._sh(env.sh, ["git", "ls-files", "-z"], main_wt).split("\0") if f.strip()])
    T._put(Path(task) / GIVEN / "main_commit.txt", sha.encode("utf-8"))

def keep_shots(env, task, out_dir):
    """The tester's screenshots stay on this machine, in the run record: they are never posted (they may show play)."""
    src = Path(task) / GIVEN / SHOTS
    if not src.is_dir() or env.system.is_link(src) or env.system.is_link(src.parent): return
    try: found = T.BOX._walk(env.system, src, [])
    except (Refused, OSError): return
    pics = [(r, p) for r, p in sorted(found.items()) if r.lower().endswith((".png", ".jpg", ".jpeg", ".webp")) and p.stat().st_size <= MAX_SHOT]
    for rel, p in pics[:MAX_SHOTS]: T._put(Path(out_dir) / SHOTS / rel, p.read_bytes())

def run(env, cfg, role, pr, n, sha, model, effort, ask, minutes=60):
    """-> 0 = the comment is on the PR, 1 = nothing was posted. The last line said is the RESULT line."""
    if {"review": "reviewer", "test": "tester"}[role] not in getattr(env, "roles", ()): raise Refused(f"the owner's switch does not give a {role} to the router")
    if head_of(env, pr) != sha: raise Refused(f"PR #{pr} is closed or its head moved")
    before, lim = T.may_start(env, cfg, n, "run", model)
    if role == "test" and (bad := [name for name, ok, _ in L.tools(cfg, env.system) if not ok]):
        raise Refused(f"a tester run needs on this machine: {', '.join(bad)} (codex_launch.py tools)")
    stamp = time.strftime("%m%d-%H%M%S")
    wt, task, out_dir = Path(env.main).parent / f"wt-codex-{role}-{pr}", Path(cfg["work"]) / "ws" / f"{role}-{pr}-{stamp}", Path(env.runs) / f"{role}-{pr}-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    main_wt = Path(env.main).parent / f"wt-codex-main-{pr}"
    def drop():
        for w in (wt, main_wt):
            if w.exists(): env.sh([*T.NO_HOOKS, "worktree", "remove", "--force", str(w)], cwd=env.main)
    try:
        T._sh(env.sh, ["git", "fetch", "-q", "origin", "main", f"refs/pull/{pr}/head"], env.main)
        drop(); T._sh(env.sh, [*T.NO_HOOKS, "worktree", "add", "-q", "--detach", wt, sha], env.main)
        texts = given(env, role, wt, n, pr, sha)
        hand_in(env, wt, task, [f for f in T._sh(env.sh, ["git", "ls-files", "-z"], wt).split("\0") if f.strip()], texts)
        if role == "test" and (own := Path(env.main) / PREVIEW).is_file(): T._put(Path(task) / PREVIEW, own.read_bytes())      # main's, as for a cloud tester (#6163); a head from before it has none
        if role == "test": hand_in_main(env, main_wt, task)
        (out_dir / "prompt.txt").write_text(ask, encoding="utf-8")
        env.say(f"Codex {role} of PR #{pr}: starting. Plan week used before: {T.pct_text(before)}")
        argv = T.exec_argv(cfg, task, model, effort, browser=role == "test")
        try: (rc, out, err, late), stopped = T.watch(env, cfg, n, lambda: L.launch(cfg, env.system, *L.codex_cmd(cfg, argv), cwd=task, stdin=ask, timeout=minutes * 60), lim)
        finally: L.settle(cfg, env.system, task)
        (out_dir / "events.jsonl").write_text(out, encoding="utf-8"); (out_dir / "stderr.txt").write_text(err, encoding="utf-8")
        L.kill_all(cfg, env.system)
        if role == "test": keep_shots(env, task, out_dir)
    finally:
        shutil.rmtree(task, ignore_errors=True); drop()
    res = T.parse(out, err, rc, late, judge=True)
    use = run_facts.codex_lines(T.worker_lines(cfg, env.system, f"*{res['thread']}.jsonl") if res["thread"] else [])
    tokens = {k: use[k] for k in run_facts.TOK if use[k] is not None}
    env.stat(n, f"codex_{role}", harness="codex", model=model, effort=effort, pr=pr, plan_week_before=before, plan_week_after=use["week_pct"], **tokens)      # its own event: the runner writes the review / test line
    if stopped: res = {**res, "status": stopped[0], "why": stopped[1]}
    T.note_limit(env, res)      # #6755
    if res["status"] != "ok":
        env.say(("RESULT: LIMIT" if res["status"] == "limit" else "RESULT: FAILED") + f" {res['why']}"); return 1
    text = res["final"].strip()
    if why := faults(role, text, T.known_secrets(env, cfg)): raise Refused(f"not posted: {why}")
    import name_guard
    if name_guard.known_forms() is None: raise Refused("not posted: the name guard has no names to check")
    if head_of(env, pr) != sha: raise Refused(f"not posted: PR #{pr} is closed or its head moved while Codex worked")
    counts = " ".join(f"{k}={v}" for k, v in run_facts.usage_fields(tokens).items())
    body = f"{'Review' if role == 'review' else 'Test'} of PR #{pr} (issue #{n}) at head {sha}\nCodex run: model {model}, effort {effort}.\n\n{text}\n\nTOKENS: {counts}\n"
    f = out_dir / "comment.md"; f.write_text(body, encoding="utf-8")
    T._sh(env.sh, ["gh", "pr", "comment", str(pr), "--repo", env.repo, "--body-file", f], env.main)      # runner.run takes the kid's name out of every gh write
    env.say(f"RESULT: DONE {f}")
    return 0

def main(argv=None, env=None, settings=None):
    ap = argparse.ArgumentParser(prog="codex_judge.py", description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("role", choices=("review", "test")); ap.add_argument("pr", type=int); ap.add_argument("--issue", type=int, required=True); ap.add_argument("--head", required=True)
    ap.add_argument("--model", required=True); ap.add_argument("--effort", required=True, choices=T.EFFORTS); ap.add_argument("--ask", required=True); ap.add_argument("--minutes", type=int, default=60)
    a = ap.parse_args(argv)
    env = env or T.Env()
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", a.head) or not re.fullmatch(r"[A-Za-z0-9._-]+", a.model): raise Refused("the head or the model name has unexpected characters")
        cfg = L.load_settings(settings, env.system.linux)
        with L.one_at_a_time(env.system):
            if why := __import__("placement").why_not("codex", T.HERE / ".runs"): raise Refused(why)
            return run(env, cfg, a.role, a.pr, a.issue, a.head, a.model, a.effort, Path(a.ask).read_text(encoding="utf-8"), a.minutes)
    except (Refused, OSError, ValueError) as e:
        env.say(f"RESULT: FAILED {e}"); return 1

if __name__ == "__main__": sys.exit(main())
