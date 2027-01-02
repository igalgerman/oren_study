"""#6813 Ready PRs of one repo are tested together ONCE and merge together. merge._ci_integrate asks for every PR that passed its gates.
  candidate   main + 2 to 4 PRs, oldest first, merged by GitHub itself (the `merges` call) on a temporary branch; its tip becomes `merge-group/<id>`, where tests.yml runs everything once.
  green       the PRs squash-merge in that order, only while main is still the candidate's base, every head is the tested one and every gate says yes again; after each merge main's tree is compared
              with the tree the candidate had at that point. Anything else stops the group: what is left is built and tested again.
  red         the group is split in half and tested again until the bad PR is alone; it leaves with the reason (a PR comment, its fix round). A PR that conflicts leaves too and goes the normal way.
The built game files are merged as text like every file and built once, in the candidate's own run (the `Build check` of tests.yml is red when a fresh build differs); no PR is rebuilt for it.
One state file, lock and merge lock per repo, so the repos never wait for each other. `merge_group_size` (config.toml): 0 = off, one at a time. 2 at first, more only after a day with no red main
that a group made. A PR alone is never held back to fill a group: join() -> None = go on as without groups. It stays in the line, so the next ready PR can take it into a group while it waits (for a
green main, for the CI queue); claim() takes it out right before its own push or merge, free() puts it back when that has to wait. merge._ci_integrate uses alone() = join() + claim()."""
import base64, json, re, time
import atomic_io

CLOCK = time                # tests swap in a fake (time, sleep)
TOP = 4                     # never more PRs in one candidate
DAY = 86400
SEEN_S = 600                # a PR in the line whose thread gave no sign for this long is not picked
POLL_S, CHECK_S = 60, 50    # a waiting thread looks every POLL_S; GitHub is asked at most every CHECK_S
LOST_S = 20 * 60            # no test run of the candidate after this long: it was never started
RUN_MAX_S = 90 * 60         # a candidate still not judged after this long is given up
WAIT_MAX_S = 3 * 3600       # a thread gives its turn back to the next pass
MARK = "Merge-group: "      # the line in the squash commit that names the candidate (tests.yml reads it: `reuse` and `concurrency`)
BRANCH, BUILD = "merge-group/", "merge-build/"
# with merge.RE_GROUP_WAITS (minus the game itself), merge.tier_r_files and approver's lists: what never joins a group
RE_NEVER = re.compile(r"^(\.github/|tools/split/|oren2/ci/|oren2/cf/tools/|\.mirror-state$)|(^|/)migrations/|\.sql$|deploy|wrangler|merge|approv|guard|main_red|runner_ci|_gate\.py$"      # game-tree-ok: only path names compared, nothing is read
                      r"|secret|credential|password|login|api_?key|private_?key|privacy|playlog|kid_?name|credit_|billing|money|paid", re.I)

def _R():
    import merge
    return merge._R()

def _MG(): return __import__("merge")

# ---------- state ----------
def _slug(repo): return repo.replace("/", ".")
def path(repo): return _R().RUNS / f"merge_group_{_slug(repo)}.json"

def load(repo):
    try: st = json.loads(path(repo).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    return st if isinstance(st, dict) else {}

def save(repo, st): atomic_io.write_text(path(repo), json.dumps(st))

def _say(text): _R().log_line(f"{_R().now()} merge group: {text}")

def top():
    """The switch: the most PRs in one candidate, 0 = off."""
    try: n = min(TOP, int(_R().CFG.get("merge_group_size") or 0))
    except (TypeError, ValueError): n = 0
    return n if n >= 2 else 0

def limit(st):
    """2 until a day has passed since the first merged group (or since main was last red from a group), then the setting."""
    since = st.get("proven")
    return top() if since and CLOCK.time() - since >= DAY else min(2, top())

# ---------- GitHub ----------
def _api(*a):
    """-> (parsed answer or None, the text)."""
    rc, out = _R().gh("api", *a)
    if rc: return None, out or "failed"
    try: return json.loads(out or "{}"), ""
    except ValueError: return None, "unreadable answer"

def _commit(repo, ref):
    """-> {sha, tree, parent} or None."""
    d, _ = _api(f"repos/{repo}/commits/{ref}")
    try: return {"sha": d["sha"], "tree": d["commit"]["tree"]["sha"], "parent": d["parents"][0]["sha"] if d["parents"] else ""}
    except (TypeError, KeyError, IndexError): return None

def _state(repo, ref):
    """-> (main_red.classify kind, main_red.commit_state, sha) of a branch or commit."""
    import main_red
    d = main_red.read_head(_R().gh, repo, ref)
    return main_red.classify(d)[0], main_red.commit_state(d), (d or {}).get("sha") or ""

def _run_url(repo, sha):
    d, _ = _api(f"repos/{repo}/commits/{sha}/check-runs?per_page=100")
    bad = [r.get("html_url") or "" for r in (d or {}).get("check_runs") or [] if r.get("conclusion") in ("failure", "timed_out")]
    return bad[0] if bad else f"commit {sha}"

def _can_test(repo):
    """Does this repo's own tests.yml on main test a candidate? The game repo gets the same change in its own PR; until then it merges one at a time."""
    d, _ = _api(f"repos/{repo}/contents/.github/workflows/tests.yml?ref={_R().BRANCH}")
    try: text = base64.b64decode(d["content"]).decode("utf-8")
    except (TypeError, KeyError, ValueError): return False
    return f"'{BRANCH}**'" in text and MARK.strip() in text

def _drop_ref(repo, name): _api("-X", "DELETE", f"repos/{repo}/git/refs/heads/{name}")

# ---------- who may join ----------
def never(files, patches):
    """Pure: the paths (a rename by both names) that keep a PR out of every group: CI, merge, approver, guard, deploy, migration, money, privacy and key changes. Game files may join."""
    import approver
    names = {x.replace("\\", "/") for f in files for x in (f.get("path"), f.get("previous")) if x}
    return sorted({p for p in names if RE_NEVER.search(p) or _MG().tier_r_path(p) and p != approver.CONFIG_FILE} | {approver.CONFIG_FILE for f in files if approver.config_change(f, patches)})

def _look(pr, sha):
    """-> (the PR read live, '' or why it is not open and green at `sha`)."""
    R, MG = _R(), _MG()
    with R.ghcache.live_prs(), R.ghcache.merge_reads():      # why_alone calls it outside the lock of join
        rc, out = R.gh("pr", "view", str(pr), "--json", "state,isDraft,headRefOid,headRefName,labels,body,isCrossRepository,statusCheckRollup")
    try: p = json.loads(out) if rc == 0 else None
    except ValueError: p = None
    if not isinstance(p, dict): return {}, "cannot read the PR"
    if (p.get("state") or "").upper() != "OPEN" or p.get("isDraft") or p.get("isCrossRepository"): return p, "the PR is not open for a merge"
    if p.get("headRefOid") != sha: return p, "the head is not the reviewed one"
    if not MG.MR.green({"statusCheckRollup": MG.gate_checks(p.get("statusCheckRollup"), R.cur_repo())}): return p, "its own checks are not green"
    return p, ""

def why_alone(n, pr, sha):
    """'' = PR `pr` may be tested and merged in a group, else why it goes the way of today."""
    from doublework import red_p0
    import review_log
    R, MG = _R(), _MG()
    p, why = _look(pr, sha)
    if why: return why
    if not review_log.head_covered(pr, sha, R.RUNS): return "no review PASS is recorded on this head"      # the runner just merged main into it: _gates would refuse it after the test
    labels = {l.get("name") for l in p.get("labels") or []}
    if "mirror" in labels or (p.get("headRefName") or "").startswith("mirror/"): return "a mirror PR"
    files, patches, state = R._approver_files_read(pr)
    if not files: return f"its files could not be read ({state})"
    if bad := never(files, patches): return f"it changes {', '.join(bad[:3])}"
    if red_p0(R.ISSUE_LABELS(n)): return "the repair of a red main"
    eff, bad = MG.effective_labels({**p, "files": files, "patches": patches}, R.ISSUE_LABELS)
    return bad or ("its merge needs the approver or the owner" if MG.merge_ok_labels(eff) else "")

def _gates(m):
    """Every gate once more for the tested head, right before the merge. -> '' | the refusal."""
    R = _R(); import review_log
    _, why = _look(m["pr"], m["sha"])
    if why: return why
    if why := R.merge_block(m["pr"], sha=m["sha"]): return why
    return "" if review_log.head_covered(m["pr"], m["sha"], R.RUNS) else "no review PASS on this head"

# ---------- one group ----------
def _leave(repo, st, m, why, kind):
    """PR `m` leaves. kind: 'red' (its fix round), 'alone' (the normal way for this head), 'retry' (its next pass asks the gates first)."""
    st.setdefault("left", {})[str(m["pr"])] = {"sha": m["sha"], "why": why, "kind": kind}
    st.get("ready", {}).pop(str(m["pr"]), None)
    _say(f"PR #{m['pr']} leaves: {why}")
    if kind != "retry": _api("-X", "POST", f"repos/{repo}/issues/{m['pr']}/comments", "-f", f"body=Merge group: this PR left it. {why}")

def _names(prs): return ", ".join(f"#{m['pr']}" for m in prs)

def _build(repo, st, prs, main):
    """-> {prs, base, cand, trees, ref} | None (nothing usable). A PR that conflicts leaves."""
    ref = f"{int(CLOCK.time())}-{prs[0]['pr']}"
    if _api("-X", "POST", f"repos/{repo}/git/refs", "-f", f"ref=refs/heads/{BUILD}{ref}", "-f", f"sha={main['sha']}")[0] is None: return None
    inside, trees, tip = [], [], main
    try:
        for m in prs:
            d, err = _api("-X", "POST", f"repos/{repo}/merges", "-f", f"base={BUILD}{ref}", "-f", f"head={m['sha']}", "-f", f"commit_message=Candidate: PR {m['pr']}")
            if d is None and "409" in err:
                with_ = f"main or {_names(inside)}" if inside else "main"
                _leave(repo, st, m, f"It has a merge conflict with {with_}; it goes on alone.", "alone"); continue
            try: tip = {"sha": d["sha"], "tree": d["commit"]["tree"]["sha"]}
            except (TypeError, KeyError): return None      # a failed call, or nothing to merge: no candidate
            inside.append(m); trees.append(tip["tree"])
        if not inside or _api("-X", "POST", f"repos/{repo}/git/refs", "-f", f"ref=refs/heads/{BRANCH}{ref}", "-f", f"sha={tip['sha']}")[0] is None: return None      # this push starts the one test run
    finally: _drop_ref(repo, BUILD + ref)
    return {"prs": inside, "base": main["sha"], "tree": main["tree"], "cand": tip["sha"], "trees": trees, "ref": BRANCH + ref, "at": CLOCK.time(), "checked": CLOCK.time()}

def _start(repo, st):
    """Build the next candidate, if there is one: the next half of a red group, else the oldest ready PRs. -> True when one is under test."""
    now, R = CLOCK.time(), _R()
    todo = st.setdefault("todo", [])
    line = sorted((m for m in st.get("ready", {}).values() if not m.get("alone") and now - m["seen"] < SEEN_S), key=lambda m: m["since"])
    if not todo and len(line) < 2: return False
    main = _commit(repo, R.BRANCH)
    kind, _, _ = _state(repo, R.BRANCH) if main else ("unreadable", "", "")
    if kind == "red" and main["sha"] in st.get("landed", []):
        st["proven"] = now; _say("main is red on a commit of a group: two at a time for a day")
    if kind not in ("green", "pending") or not _can_test(repo): todo.clear(); return False
    half = bool(todo)
    picked = []
    for m in (todo.pop(0) if half else line[:limit(st)]):
        _, why = _look(m["pr"], m["sha"])
        if why: _leave(repo, st, m, why, "retry")
        else: picked.append({k: m[k] for k in ("n", "pr", "sha")})
    if len(picked) < (1 if half else 2): return bool(todo) and _start(repo, st)
    for old in st.pop("old", []): _drop_ref(repo, old)
    g = _build(repo, st, picked, main)
    if g is None or len(g["prs"]) == 1 and not half:      # a failed build, or the conflict left one PR: it needs no candidate
        if g: st.setdefault("old", []).append(g["ref"])
        todo.clear(); return False
    st["group"] = {**g, "half": half}
    _say(f"testing {_names(g['prs'])} together on main {main['sha'][:7]} (candidate {g['cand'][:7]})")
    return True

def _end(st, again=()):
    """The group under test is over; `again` = its PRs that are tested again as they are (the halves of a red group; the others are picked from the line)."""
    g = st.pop("group"); st.setdefault("old", []).append(g["ref"])
    if g["half"] and again: st.setdefault("todo", []).insert(0, list(again))

def _check(repo, st):
    """Look at the candidate under test. -> True when the group is over (merged, split or given up), False = wait."""
    g, now = st["group"], CLOCK.time()
    if now - g["checked"] < CHECK_S: return False
    g["checked"] = now
    main = _commit(repo, _R().BRANCH)
    if not main: return False
    if main["sha"] != g["base"]: _say(f"main moved: {_names(g['prs'])} are built again"); _end(st, g["prs"]); return True
    _, state, _ = _state(repo, g["cand"])
    if state == "green": return _land(repo, st)
    if state == "red":
        prs = g["prs"]
        if len(prs) == 1:
            _leave(repo, st, prs[0], f"Together with main {g['base'][:7]} its tests are red: {_run_url(repo, g['cand'])}", "red"); _end(st)
        else:
            _say(f"{_names(prs)} are red together: split"); _end(st); half = (len(prs) + 1) // 2; st.setdefault("todo", [])[:0] = [prs[:half], prs[half:]]
        return True
    if state == "replaced" or now - g["at"] > (LOST_S if state == "unknown" else RUN_MAX_S):
        for m in g["prs"]: _leave(repo, st, m, "The candidate got no test result; it goes on alone.", "alone")
        _end(st); return True
    return False

def _next_main(repo, before):
    """Main right after a merge; GitHub may show the old commit for a moment."""
    for _ in range(10):
        c = _commit(repo, _R().BRANCH)
        if c and c["sha"] != before: return c
        CLOCK.sleep(2)
    return None

def _land(repo, st):
    """The candidate is green: merge its PRs in order. -> True when the group is over, False = look again later (an unreadable gate, a main that is not fine)."""
    R, MG, g = _R(), _MG(), st["group"]
    with MG.main_lock(g["prs"][0]["pr"]):
        kind, _, _ = _state(repo, R.BRANCH)
        if kind not in ("green", "pending"): return False
        refused = [(m, why) for m in g["prs"] if (why := _gates(m))]
        if any(MG.unreadable_gate(why) for _, why in refused): return False
        for m, why in refused: _leave(repo, st, m, why, "retry")
        if refused: _end(st, [m for m in g["prs"] if str(m["pr"]) in st["ready"]]); return True
        tip = _commit(repo, R.BRANCH)
        if not tip or tip["sha"] != g["base"]: return False      # _check sees the move and builds again
        done = 0
        for m, tree in zip(g["prs"], g["trees"]):
            try: rc, out = MG.group_merge(m["pr"], R.gh, sha=m["sha"], repo=repo, cand=g["cand"], before=tip["tree"] if done else g["tree"])
            except MG.StaleCI as e: _say(f"stopped before PR #{m['pr']}: {e}"); break
            if rc: _leave(repo, st, m, f"GitHub did not merge it: {' '.join((out or '').split())[:160]}", "alone"); break
            done += 1
            st.setdefault("merged", {})[str(m["pr"])] = m["sha"]; st["ready"].pop(str(m["pr"]), None); save(repo, st)
            new = _next_main(repo, tip["sha"])
            if new: st["landed"] = [*st.get("landed", []), new["sha"]][-50:]
            if not new or new["parent"] != tip["sha"] or new["tree"] != tree: _say(f"after PR #{m['pr']} main is not the tested tree: the rest is tested again"); break
            tip = new
    _say(f"merged {_names(g['prs'][:done]) or 'none'} of {_names(g['prs'])} after one test run")
    if done >= 2: st.setdefault("proven", CLOCK.time())
    for m in g["prs"][:done]:
        try:
            MG.APPROVER_NOTICE(m["pr"], m["sha"], None)
            R.OWNER_GATE_NOTE(m["pr"], m["sha"], [m["n"]], None)
        except Exception as e: _say(f"PR #{m['pr']}: the notice failed: {type(e).__name__}")
    _end(st, [m for m in g["prs"][done:] if str(m["pr"]) in st["ready"]])
    return True

# ---------- the call of a ready PR ----------
def _lock(repo, pr): return _R().FileLock(f"merge-group-{_slug(repo)}", wait=True, note=f"PR #{pr} merge group", every=2)

def _tested(st, pr):
    """The heads of PR `pr` in the candidate under test and in the halves that wait for theirs."""
    return [m["sha"] for prs in [(st.get("group") or {}).get("prs", []), *st.get("todo", [])] for m in prs if m["pr"] == int(pr)]

def claim(pr, sha):
    """Right before PR `pr` does something by itself (a push of main into its branch, its own merge): no group picks it from here on, until free() or its next join().
    -> False: a group has it (or merged it) at this head, so it must ask join() again."""
    repo, k = _R().cur_repo(), str(pr)
    if not top() or repo not in (_R().REPO, _R().repos.GAME): return True
    with _lock(repo, pr):
        st = load(repo)
        heads = _tested(st, pr)
        if sha in heads or st.get("merged", {}).get(k) == sha: return False
        if heads:      # a candidate with an older head of it can never merge: over now
            rest = lambda prs: [m for m in prs if m["pr"] != int(pr)]
            st["todo"] = [r for prs in st.get("todo", []) if (r := rest(prs))]
            if any(m["pr"] == int(pr) for m in (st.get("group") or {}).get("prs", [])): _end(st, rest(st["group"]["prs"]))
        if k in st.get("ready", {}): st["ready"][k]["alone"] = True
        save(repo, st)
    return True

def free(pr, sha):
    """The own way of PR `pr` has to wait and its head is still `sha`: a group may pick it again. (After a push the head is a new one: its next join() brings it back.) Never raises: a failure only leaves it alone."""
    repo = _R().cur_repo()
    if not top() or repo not in (_R().REPO, _R().repos.GAME): return
    try:
        with _lock(repo, pr):
            st = load(repo); m = st.get("ready", {}).get(str(pr))
            if m and m["sha"] == sha and m.pop("alone", None): m["seen"] = CLOCK.time(); save(repo, st)
    except Exception as e: _say(f"PR #{pr} stays out of the line: {type(e).__name__}")

def alone(n, pr, sha, log, over=None):
    """Ask for a group, else claim the PR for its own way, as one answer. -> None: claimed, go on alone | (rc, out) of its group. A PR is never in a candidate and on its own way at the same time."""
    R, MG = _R(), _MG()
    while True:
        failed = ""
        try: got = join(n, pr, sha, log, over)
        except (MG.GateUnreadable, R.Ended): raise
        except Exception as e: got, failed = None, f"{type(e).__name__}: {e}"; R.log_to(log, f"[runner] #6813: PR #{pr}: the merge group failed: {failed}")
        if got is not None: return got
        try: mine = claim(pr, sha)
        except Exception as e: raise MG.GateUnreadable(f"PR #{pr}: its merge group could not be read: {type(e).__name__}: {e}") from e
        if mine: return None
        if failed: raise MG.GateUnreadable(f"PR #{pr}: it is in a merge group that failed: {failed}")

def _turn(repo, n, pr, sha):
    """One look of PR `pr`. -> 'wait' | None (it goes on alone) | (rc, out). Raises GateUnreadable when its gates must be asked again."""
    k, now = str(pr), CLOCK.time()
    st = load(repo)
    try:
        line = st.setdefault("ready", {})
        for x in [x for x, m in line.items() if now - m["seen"] > DAY]: line.pop(x)
        for name in ("left", "merged"): st[name] = dict(list(st.get(name, {}).items())[-200:])
        line[k] = {"n": n, "pr": int(pr), "sha": sha, "since": line.get(k, {}).get("since", now), "seen": now}
        for _ in range(12):      # a group that ends makes room for the next one at once
            if st.get("merged", {}).get(k) == sha: line.pop(k, None); return 0, f"merged PR #{pr}"
            left = st.get("left", {}).get(k)
            if left and left["sha"] == sha:
                line.pop(k, None)
                if left["kind"] == "retry": st["left"].pop(k); raise _MG().GateUnreadable(f"PR #{pr}: {left['why']}")
                if left["kind"] == "red": left["kind"] = "alone"; return 6, "CI RED\n" + left["why"]      # once; the same head then goes the normal way
                return None
            if st.get("group"):
                if not _check(repo, st): return "wait"
            elif not _start(repo, st): return None      # it stays in the line: a group may pick it until claim() says that its own way starts
            save(repo, st)
        return "wait"
    finally: save(repo, st)

def join(n, pr, sha, log, over=None):
    """PR `pr` of task `n` is reviewed at `sha` and its guard says yes. -> None: merge it alone, as without groups | (rc, out) like merge._ci_integrate. Waits while a group is under test."""
    R = _R(); repo = R.cur_repo()
    if not top() or repo not in (R.REPO, R.repos.GAME): return None
    started, st = CLOCK.time(), load(repo)
    if st.get("merged", {}).get(str(pr)) != sha and sha not in _tested(st, pr) and (why := why_alone(n, pr, sha)):      # in a candidate already: _gates judges it before the merge
        if str(pr) in st.get("ready", {}):      # it was in the line before: no group picks it now
            with _lock(repo, pr): st = load(repo); st.get("ready", {}).pop(str(pr), None); save(repo, st)
        R.log_to(log, f"[runner] #6813: PR #{pr} merges alone: {why}"); return None
    while True:
        with _lock(repo, pr), R.ghcache.live_prs(), R.ghcache.merge_reads(): got = _turn(repo, n, pr, sha)      # live: main as it is now, never a cached one
        if got != "wait": return got
        if over and over(): raise R.Ended("merge group")
        if CLOCK.time() - started > WAIT_MAX_S: raise _MG().GateUnreadable(f"PR #{pr}: still waiting for its merge group")
        CLOCK.sleep(POLL_S)
