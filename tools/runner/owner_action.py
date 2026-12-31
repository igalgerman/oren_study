"""#1667: a merged PR whose issue leaves a step only the owner can do becomes a card in the owner to-do list + ONE notice.
Marker (any one): a line `OWNER-ACTION: <plain words>` in the PR body or the linked issue body/comments (optional line `OWNER-SCRIPT: <path>`),
#5668: with a line `OWNER-KEEP: <kind>` (owner_why.KEEP: money, secret, privacy, delete, account-click, settings; a registered owner-only script brings its own); no kind = no card, ONE line to the orchestrator,
or the label `owner-action` (title = the issue title). No marker = no card. The key is per issue (`oa-<issue>`), so a second merge event,
a re-scan or a duplicate PR for the same step never makes a second card or a second notice (#1664).
Only TRUSTED authors count (trust.py, #800, like view.py): the repo is public, so a marker in a stranger's comment, issue body or PR body is ignored.
Budget (#1103): tick() runs at most once per EVERY seconds; the linked issues come from ONE list read per scan (#4724); a PR is read again only when its issue's updated_at (or the PR's) changed (state file `owner_action.json`).
CLI: python tools/runner/owner_action.py scan [--days N]   (N=2 back-checks the last two days; no notice is sent from the CLI, only the cards are made)"""
import json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import owner_todo as OT, console_mirror as CM, trust, owner_auto
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = RUNS / "owner_action.json"   # {"last": ts, "seen": {"<repo>#<pr>": "<issue updated_at>|<pr updated_at>"}}
EVERY = 300                          # s between two scans (the watchdog ticks every 60 s)
KEEP_SEEN = 500

MARK = re.compile(r"^\s*OWNER-ACTION:\s*(.+?)\s*$", re.M)
SCRIPT = re.compile(r"^\s*OWNER-SCRIPT:\s*(\S+)\s*$", re.M)
KEEP = re.compile(r"^\s*OWNER-KEEP:\s*([\w-]+)\s*$", re.M)
WAITS = re.compile(r"^\s*OWNER-WAITS:\s*(.+?)\s*$", re.M)      # #6733: what waits for the step (default: the issue)
LABEL = "owner-action"
REF = re.compile(r"(?:fixes|closes|resolves)\s+(?:[\w.-]+/[\w.-]+)?#(\d+)", re.I)

def marker(texts, labels=(), fallback_title=""):
    """-> (words, script, keep) or None. texts = PR body, issue body, issue comments (data only: just the marker lines are read)."""
    words = script = None; keep = ""
    for t in texts:
        m = MARK.search(t or "")
        if m and not words: words = m.group(1)
        s = SCRIPT.search(t or "")
        if s and not script: script = s.group(1)
        k = KEEP.search(t or "")
        if k and not keep: keep = k.group(1)
    if not words and LABEL in labels: words = fallback_title or "צעד שרק הבעלים יכול לעשות"
    return (words, script, keep) if words else None

def script_check(name):
    """#4083: the done check of the card of owner script `name` (a plain file name): the script's own state check when its registry entry names one (`done_check`), else its done record (`script-done:<file>`)."""
    try: import owner_run as OR; e = next((x for x in OR.load_registry() if x.get("file") == name), None)
    except (OSError, ValueError, KeyError): e = None
    return (e or {}).get("done_check") or f"script-done:{name}"

NO_CHECK_WHY = "a step by hand that nothing can see: the owner taps done"

def seeded(script):
    """#4019: True when a seed card of owner_todo_seed.json already carries this owner script (its file name, or `--only <registry id>`, in a step): that card is the one the owner sees, no second oa- card."""
    m = re.fullmatch(r"(?:tools/owner_scripts/)?([\w-]+\.py)", script or "")
    if not m: return False
    try:
        import owner_run as OR
        e = next((x for x in OR.load_registry() if x.get("file") == m[1]), None)
        seed = json.loads(OT.SEED.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError): return False
    keys = [m[1]] + ([f"--only {e['id']}", f"ONE_COMMAND:{e['id']}"] if e else [])
    return any(re.search(re.escape(k) + r"(?![\w-])", " ".join(it.get("steps_he") or [])) for it in seed for k in keys)

def script_in(words):
    """#6733: the owner script a step's own words run (`owner_run.py --only <id>`, `owner_scripts/x.py`) -> its registry entry or None."""
    return OT.script_entry({"steps_he": [words]})

def ran_after(entry, merged_at):
    """#6733: True when the run of the script is recorded and is newer than the merge."""
    if not entry or not merged_at: return False
    try:
        import owner_run as OR
        done = OR.read_state(OR.home_dir()).get(entry["id"])
        return bool(done) and time.mktime(time.strptime(done, "%Y-%m-%dT%H:%M:%S")) > OT._iso(merged_at)
    except ValueError: return False

def card(project, repo, issue, words, script=None, keep="", waits=""):
    """The card of one merged owner step. #4083: with an owner script the key and the done check belong to the SCRIPT (two issues for one script = one card, closed by the script's own record);
    without one the check is `none:` with the reason (the owner's tap closes it). #6733: a command in the words counts as its script; what waits = `waits`, else the issue."""
    steps, slug, check, no = [words], f"oa-{issue}", "", NO_CHECK_WHY
    if not script: script = (script_in(words) or {}).get("file")
    if script:      # #3972: an owner script = ONE ready command; a command is built only from a plain script file name, never from free text
        m = re.fullmatch(r"(?:tools/owner_scripts/)?([\w-]+\.py)", script)
        if m:
            import owner_run as OR; steps.append(OR.paste_step(m[1]))
            slug, check = "oa-script-" + m[1][:-3].replace("_", "-"), script_check(m[1])
        else: steps.append(f"להריץ את הסקריפט: {script}")
    return OT.build(project, repo, issue, words, steps, check, kind="step", slug=slug, no_check_why="" if check else no, keep=keep, waits_for=waits or f"משימה #{issue} מחכה לצעד הזה")

LIST_PAGES = 3   # #4724: pages of 100 of the one issue-list read per scan (a busy day updates ~100-200 issues and PRs)

def issues_since(repo, ctx_gh, since_ts):
    """#4724 -> {number: issue} of the issues and PRs of repo updated since since_ts, in at most LIST_PAGES list reads; {} when unreadable (the scan falls back to single reads)."""
    out, since = {}, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since_ts))
    for page in range(1, LIST_PAGES + 1):
        rc, d = ctx_gh(f"repos/{repo}/issues?state=all&since={since}&sort=updated&direction=desc&per_page=100&page={page}")      # #4870: the page cap drops the least recently updated
        if rc or not isinstance(d, list): break
        out.update({x["number"]: x for x in d if isinstance(x, dict) and isinstance(x.get("number"), int)})
        if len(d) < 100: break
    return out

def notice(send, it):
    if send and not owner_auto.self_managed(): send("➕ צעד שמחכה לך אחרי מיזוג: " + it["title_he"])      # self-managed: owner_todo.tick rings for the new step

def retry(c, pending, ctx_gh, send=None):
    """#6679: cards the console did not take, tried again (mutates `pending` = {key: item}); their PR may have left the scan window."""
    for key, it in list(pending.items()):
        r = OT.add(c, it, OT.Ctx(gh=ctx_gh))
        if r == "failed": continue
        pending.pop(key)
        if r == "added": notice(send, it)

def scan(c, repo, project, ctx_gh, since_days=1, send=None, now=None, seen=None, pending=None):
    """Merged PRs of the last since_days -> cards. -> {'added': n, 'exists': n, 'none': n}. One notice per NEW card.
    seen = {key: stamp} (mutated): a PR whose issue and PR updated_at did not change since the last scan is skipped without comment calls."""
    now = time.time() if now is None else now
    day = time.strftime("%Y-%m-%d", time.gmtime(now - since_days * 86400))
    query = f"search/issues?q=repo:{repo}+is:pr+is:merged+merged:>={day}&per_page=100"
    prs, page = [], 1
    while True:
        rc, data = ctx_gh(f"{query}&page={page}")
        items = data.get("items") if isinstance(data, dict) else None
        if rc or not isinstance(items, list):
            CM.log(f"owner_action: merged PR search for {repo} failed on page {page} (rc={rc})")
            break
        prs.extend(items)
        if len(items) < 100:
            break
        page += 1
    n = {"added": 0, "exists": 0, "none": 0}
    listed = issues_since(repo, ctx_gh, now - (since_days + 1) * 86400) if prs else {}   # #4724: ONE list read for all linked issues (a merge updates its issue), not one read per merged PR
    for pr in prs:
        issues = {int(x) for x in REF.findall(pr.get("body") or "")}
        texts = [pr.get("body") or ""] if trust.ok(pr) else []   # only a trusted author's PR body counts
        labels, title, issue, stamp = [l.get("name") for l in pr.get("labels") or []], pr.get("title") or "", None, str(pr.get("updated_at") or "")
        i, skip = next(iter(sorted(issues)), None), False
        if i is not None:
            rc2, iss = (0, listed[i]) if i in listed else ctx_gh(f"repos/{repo}/issues/{i}")   # not in the list (not updated in the window): read on its own
            if not rc2 and isinstance(iss, dict):
                issue = i; stamp = f"{iss.get('updated_at') or ''}|{stamp}"
                if trust.ok(iss): texts.append(iss.get("body") or "")
                labels += [l.get("name") for l in iss.get("labels") or []]; title = iss.get("title") or title
                skip = seen is not None and bool(iss.get("updated_at")) and seen.get(f"{repo}#{pr.get('number')}") == stamp
                if not skip:
                    rc3, cm = ctx_gh(f"repos/{repo}/issues/{i}/comments?per_page=100")
                    if not rc3 and isinstance(cm, list): texts += [x.get("body") or "" for x in trust.only(cm)]
        if skip: n["exists"] += 1; continue   # issue and PR unchanged since the last scan: nothing to read again
        if issue is None and seen is not None and stamp and seen.get(f"{repo}#{pr.get('number')}") == stamp: n["exists"] += 1; continue   # no linked issue: the PR's own updated_at decides
        mk = marker(texts, labels, title)
        if not mk:
            n["none"] += 1
            if seen is not None and stamp: seen[f"{repo}#{pr.get('number')}"] = stamp
            continue
        if mk[1] and seeded(mk[1]):      # #4019: a seed card already carries this script: no second card
            n["exists"] += 1
            if seen is not None and stamp: seen[f"{repo}#{pr.get('number')}"] = stamp
            continue
        entry = script_in(mk[0]) if not mk[1] else script_in(f"owner_scripts/{Path(mk[1]).name}")
        if ran_after(entry, (pr.get("pull_request") or {}).get("merged_at") or pr.get("closed_at")):      # #6733: he already ran it: no card
            n["done"] = n.get("done", 0) + 1
            if seen is not None and stamp: seen[f"{repo}#{pr.get('number')}"] = stamp
            continue
        waits = next((m[1] for m in (WAITS.search(t or "") for t in texts) if m), "")
        try: it = card(project, repo, issue or pr.get("number"), *mk, waits=waits)
        except OT.NotOwners as e:      # #5668: remembered like a card; an edited issue or PR (a kind was added) is read again
            n["refused"] = n.get("refused", 0) + 1
            if seen is not None and stamp: seen[f"{repo}#{pr.get('number')}"] = stamp
            OT.tell_orchestrator(f"{repo}#{pr.get('number')}", f"OWNER-ACTION of PR #{pr.get('number')} makes no owner card ({e}): {mk[0]}. Do it yourself, or add the line OWNER-KEEP: <kind>.")
            continue
        r = OT.add(c, it, OT.Ctx(gh=ctx_gh))
        if r == "failed":      # not remembered as read; kept, so it is saved even after the PR leaves the window (#6679)
            if pending is not None: pending[it["key"]] = it
            continue
        if pending is not None: pending.pop(it["key"], None)
        if seen is not None and stamp: seen[f"{repo}#{pr.get('number')}"] = stamp
        if r == "added":
            n["added"] += 1
            notice(send, it)
        else: n["exists"] += 1
    return n

def _state():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(c=None, send=None, now=None):
    """Watchdog hook. -> True when something failed. Never raises."""
    try:
        c = c or CM.conf()
        if not c: return False
        now = time.time() if now is None else now
        st = _state()
        if now - float(st.get("last") or 0) < EVERY: return False   # #1103: at most one scan per EVERY s
        seen = st.get("seen") if isinstance(st.get("seen"), dict) else {}
        st["last"] = now
        if send is None:
            import owner_push; send = owner_push.send
        pending = st.get("pending") if isinstance(st.get("pending"), dict) else {}
        retry(c, pending, OT._gh, send=send)
        for project, repos in OT.projects().items():
            for repo in repos[:1]: scan(c, repo, project, OT._gh, send=send, now=now, seen=seen, pending=pending)
        st["seen"] = dict(list(seen.items())[-KEEP_SEEN:])
        st["pending"] = pending
        try: RUNS.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass
        return False
    except Exception as e:
        CM.log(f"owner_action failed: {type(e).__name__}: {e}"); return True

if __name__ == "__main__":
    c = CM.conf()
    if not c: sys.exit("no ~/.oren/console.json")
    days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 1
    for project, repos in OT.projects().items():
        for repo in repos[:1]: print(project, repo, scan(c, repo, project, OT._gh, since_days=days))
