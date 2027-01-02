"""Acting observer of the automatic flow (deterministic rules only, no LLM). Called by the watchdog (observer.run_if_due()); also: python observer.py [--dry].
1. snapshot()  2. rules() (+ label_check, #1474)  3. select_actions() applies the limits (max actions per run, same action+issue once per 60 min,
   never on ready-for-human (except adding a missing P label, #5711), never on an issue with an open lane/<n> PR)  4. execute() acts; integrate.lock is re-checked before every make_ready/rerun.
Never edits code, merges or closes issues. Stop it: config.toml observer_minutes = 0.
"""
import json, re, sys, threading, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import blocker_hygiene as BH
import no_lane as NL
import task_hygiene as TH
import runner as R, findwork

STATE, LOG, LAST = R.RUNS / "observer.state.json", R.RUNS / "observer.log", R.RUNS / "observer.last"
LOCK = R.RUNS / "integrate.lock"
ACTIONS = ("make_ready", "rerun", "fix_blocked_by", "fix_labels")
MAX_ACTIONS, REPEAT_MIN = 5, 60
TELL_MIN = 7 * 24 * 60                # #1474/#4827: an unclear label problem is told once (a board line, no wake), not again for a week
ORCH_MIN, NORUN_MIN = 30, 10          # needs-orchestrator / P0 untouched this long; in-progress without run terminal this long
_running = globals().get("_running") or {"v": False}   # #345: kept across a reload (a thread may be running)

def ts(s):
    from datetime import datetime
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else 0.0

def load_state():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception: return {}

def save_state(st):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st), encoding="utf-8", newline="\n")

def olog(msg):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8", newline="\n") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")

def integrating():
    """True while integrate.lock exists and its pid is alive (manual integration in progress)."""
    try: pid = int(re.search(r"\d+", LOCK.read_text(encoding="utf-8")).group(0))
    except Exception: return False
    return R.pid_alive(pid)

# ---------- snapshot ----------
def label_times(n):
    """#2489: {label: time of its latest 'labeled' event} of one issue ({} when the events cannot be read)."""
    page_size = 100
    path = f"repos/{R.REPO}/issues/{n}/events?per_page={page_size}"
    page, times = 1, {}
    try:
        while True:
            rc, out = R.gh("api", path if page == 1 else f"{path}&page={page}")
            if rc: return {}
            events = json.loads(out)
            if not isinstance(events, list): return {}
            for event in events:
                if event.get("event") == "labeled":
                    name = event["label"]["name"]
                    times[name] = max(times.get(name, 0), ts(event.get("created_at")))
            if len(events) < page_size: return times
            page += 1
    except Exception: return {}


def snapshot(now=None, st=None):
    now = now or time.time(); st = st if st is not None else load_state()
    rc, out = R.gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,title,labels,body,createdAt,updatedAt,comments")
    issues = []
    for i in (json.loads(out) if rc == 0 else []):
        last = max([ts(c.get("createdAt")) for c in (i.get("comments") or [])] + [ts(i["updatedAt"])])
        issues.append({"number": i["number"], "title": i["title"], "labels": [l["name"] for l in i["labels"]], "body": i.get("body") or "",
                       "createdAt": i["createdAt"], "updatedAt": i["updatedAt"], "touched_min_ago": int((now - last) / 60),
                       "last_result": last_result(i.get("comments"))})
    for i in issues: i["label_times"] = label_times(i["number"]) if contradiction(i["labels"], {})[1] else {}   # #2489: events only for the suspects
    rc, out = R.hc("ls", "--json", timeout=30)
    terms = []
    try: terms = json.loads(out.strip().splitlines()[-1]).get("terminals", [])
    except Exception: pass
    terms = R.with_lanes(terms)          # #289: cloud lanes run in the ONE poller: virtual run-<n> rows, never 'rerun' them
    terms = [{"name": t.get("name") or "", "address": t.get("address"), "status": t.get("status", ""), "state": t.get("state")} for t in terms]
    orch = next((t["status"] for t in terms if t["name"] == "orchestrator" and t["state"] == "live"), "missing")
    st["orch_idle_since"] = (st.get("orch_idle_since") or now) if orch in ("idle", "done") else None
    idle_min = int((now - st["orch_idle_since"]) / 60) if st.get("orch_idle_since") else 0
    runs_live = {int(m.group(1)) for t in terms if t["state"] == "live" and (m := re.match(r"^run-(\d+)", t["name"]))}
    nr = st.setdefault("no_run_since", {})
    open_nums = {str(i["number"]) for i in issues}
    for i in issues:                     # in-progress without a live run-<n>: remember since when
        n = str(i["number"])
        if "in-progress" in i["labels"] and i["number"] not in runs_live: nr.setdefault(n, now)
        else: nr.pop(n, None)
    for n in [k for k in nr if k not in open_nums]: nr.pop(n)
    for i in issues: i["no_run_min"] = int((now - nr[str(i["number"])]) / 60) if str(i["number"]) in nr else 0
    rc, out = R.gh("pr", "list", "--state", "open", "--json", "number,title,headRefName,updatedAt")
    prs = json.loads(out) if rc == 0 else []
    lab = lambda x: [i["number"] for i in issues if x in i["labels"]]
    return {"issues": issues, "in_progress": lab("in-progress"), "blocked": lab("blocked"), "needs_orchestrator": lab("needs-orchestrator"),
            "ready_for_human": lab("ready-for-human"), "terminals": terms, "orchestrator": orch, "orchestrator_idle_min": idle_min,
            "open_prs": prs, "integrating": integrating()}

# ---------- deterministic rules ----------
BLOCK_LINE = re.compile(r"^\s*(?:[-*]\s*)?blocked\s+by\b(.*)$", re.I)
GOOD_LINE = re.compile(r"^Blocked by: #\d+(, #\d+)*$")

def normalize_body(body):
    """Pure: body with every dependency line rewritten to 'Blocked by: #a, #b'. Returns (new_body, changed)."""
    out, changed = [], False
    for line in body.split("\n"):
        l = line.rstrip("\r"); m = BLOCK_LINE.match(l)
        if m and not GOOD_LINE.match(l):
            nums = re.findall(r"\d+", m.group(1))
            if nums:
                out.append("Blocked by: " + ", ".join("#" + n for n in dict.fromkeys(nums))); changed = True; continue
        out.append(line)
    return "\n".join(out), changed

P_LABELS = ("P0", "P1", "P2", "P3")

def label_check(labels, title=""):
    """#1474 pure: label problems of one open issue -> (add, remove, fixes, unclear). No model.
    CLEAR (fixed by the observer with the safest rule):
      - (ready-for-agent + blocked / ready-for-human: see contradiction(), #2489)
      - two P labels, none of them P0: keep the more urgent one (lowest number), remove the others.
      - no P label: add the one filing would give (task_hygiene.priority_for, #5711).
      - needs-triage together with ready-for-agent: remove needs-triage.
    UNCLEAR (one line to the orchestrator, no edit): two P labels with P0 among them (never escalate to P0 by guessing),
      two `model:` labels, two `effort:` labels."""
    L, add, remove, fixes, unclear = set(labels), [], [], [], []
    ps = sorted(x for x in L if x in P_LABELS)
    if not ps:
        add += TH.priority_for(title, labels); fixes.append(f"no P label: added {add[0]} (default)")
    elif len(ps) > 1:
        if "P0" in ps: unclear.append(("two-p", f"has two P labels ({', '.join(ps)}) including P0"))
        else:
            remove += ps[1:]; fixes.append(f"two P labels ({', '.join(ps)}): kept {ps[0]}, removed {', '.join(ps[1:])}")
    if "needs-triage" in L and "ready-for-agent" in L:   # #1474: ready wins (triage sets it last; the groom no longer adds both)
        remove.append("needs-triage"); fixes.append("needs-triage together with ready-for-agent: removed needs-triage")
    for pre in ("model", "effort"):
        v = sorted(x for x in L if x.startswith(pre + ":"))
        if len(v) > 1: unclear.append((f"two-{pre}", f"has two {pre}: labels ({', '.join(v)})"))
    return add, remove, fixes, unclear

def contradiction(labels, times):
    """#2489 pure: ready-for-agent together with ready-for-human or blocked -> (label_to_remove, unclear_text).
    Keeps the most recent intent (label event time in `times`); removes only the older label of the pair.
    Intent not told (a time missing or equal) -> (None, text): flag, no edit."""
    L = set(labels)
    if "ready-for-agent" not in L: return None, None
    other = [x for x in ("ready-for-human", "blocked") if x in L]
    if not other: return None, None
    o = other[0]; ta, to = times.get("ready-for-agent"), times.get(o)
    if ta is None or to is None or ta == to:
        return None, f"has ready-for-agent together with {o}, cannot tell which is newer"
    return (o if ta > to else "ready-for-agent"), None

def label_unclear(snap, st, now):
    """#1474 pure: [(key, issue, text)] unclear label problems not yet told within TELL_MIN (st['label_told'][key] = time)."""
    told, out = st.get("label_told", {}), []
    for i in snap["issues"]:
        L = i["labels"]
        if NL.no_lane(L) or ("ready-for-human" in L and "ready-for-agent" not in L): continue
        unclear = list(label_check(L)[3])
        c = contradiction(L, i.get("label_times") or {})[1]
        if c: unclear.append(("contradict", c))
        for kind, why in unclear:
            key = f"{kind}:{i['number']}"
            if now - told.get(key, 0) >= TELL_MIN * 60: out.append((key, i["number"], f"OBSERVER: #{i['number']} {why} -> orchestrator: pick the right one"))
    return out

def last_result(comments):
    """#4900 pure: the last `RESULT:` line in the issue comments (newest comment last), or ""."""
    for c in reversed(comments or []):
        line = next((l.strip() for l in reversed(str(c.get("body") or "").splitlines()) if l.strip().startswith("RESULT:")), "")
        if line: return line
    return ""

def _answered_health(i):
    """#4900: a 'Health regression:' issue whose last worker RESULT is DONE with a finding and no PR (#2738) waits for the orchestrator to close it:
    make_ready would only start another paid worker run for the same answer."""
    return findwork.is_health_regression_with_finding(i.get("title"), i.get("last_result"))

def _due_waits(body):
    """#4506: True when the body has a 'Due:' time still in the future (the issue only waits for it: no worker run)."""
    import due
    d = due.due_of(body)
    return bool(d and d[1] > time.time())

def p_only(labels):
    """#5711 pure: `hand`, `manual` and owner-held issues: the observer may add a missing P label there, nothing else."""
    return NL.no_lane(labels) or ("ready-for-human" in labels and "ready-for-agent" not in labels)

def label_fix(i):
    """#5711 pure: (add, remove, fixes) of label_check for one snapshot issue, cut to the missing P label where p_only()."""
    add, rem, fixes, _ = label_check(i["labels"], i.get("title"))
    if not p_only(i["labels"]): return add, rem, fixes
    add = TH.priority_for(i.get("title"), i["labels"])
    return add, [], [f"no P label: added {add[0]} (default)"] if add else []

def _body_held(issue, issues):
    body = issue.get("body") or ""
    return bool(BH.BODY_HOLD.search(body) or R.open_blockers(body, issues))


def _old_label(issue, issues):
    labels = issue["labels"]
    if p_only(labels): return None
    old, _ = contradiction(labels, issue.get("label_times") or {})
    return None if old == "blocked" and _body_held(issue, issues) else old


def rules(snap):
    """Pure: [(action, issue, reason)] from the deterministic rules. Nothing that restarts work while integrating."""
    acts, idle = [], snap["orchestrator_idle_min"]
    orch_idle = snap["orchestrator"] in ("idle", "done")
    for i in snap["issues"]:
        L, n, m = i["labels"], i["number"], i["touched_min_ago"]
        if "ready-for-human" in L: continue
        if not snap.get("integrating") and not NL.no_lane(L):   # #5711: a relabel would change the labels of a `hand` / `manual` issue
            # #2225: an issue with an open 'Blocked by' issue never gets make_ready (it would restart in a loop)
            if ("needs-orchestrator" in L or (("blocked" in L or "stuck" in L) and "P0" in L and "auto-wait" not in L)) and orch_idle and idle >= ORCH_MIN and m >= ORCH_MIN \
                    and not _body_held(i, snap["issues"]) and not _due_waits(i.get("body")) and not _answered_health(i):
                acts.append(("make_ready", n, f"{'P0 ' if 'P0' in L else ''}needs-orchestrator untouched {m} min, orchestrator idle {idle} min"))
            elif "in-progress" in L and "cloud" not in L and i["no_run_min"] >= NORUN_MIN \
                    and not ("blocked" in L and _body_held(i, snap["issues"])):   # #203: a cloud lane has no local window by design
                acts.append(("rerun", n, f"in-progress with no live run-{n} terminal for {i['no_run_min']} min"))
        if normalize_body(i["body"])[1]: acts.append(("fix_blocked_by", n, "malformed dependency line"))
    return acts

def label_rules(snap, acts=()):
    """#1474 pure: [("fix_labels", issue, reason)] for the CLEAR label problems (see label_check); `acts` = the other candidates of this run."""
    out = []
    for i in snap["issues"]:
        L, n = i["labels"], i["number"]
        add, rem, fixes = label_fix(i)
        old = _old_label(i, snap["issues"])
        if old and not any(a[1] == n and a[0] in ("make_ready", "rerun") for a in acts):   # make_ready/rerun resolve ready+blocked themselves
            rem = rem + [old]; fixes = fixes + [f"ready-for-agent together with {'blocked' if 'blocked' in L else 'ready-for-human'}: removed the older label {old}"]
        if add or rem: out.append(("fix_labels", n, "; ".join(fixes)))
    return out

# ---------- executor ----------
def select_actions(cands, snap, st, now):
    """Pure: dedupe, drop forbidden, apply the 60-min repeat limit and the max per run."""
    labels = {i["number"]: i["labels"] for i in snap["issues"]}
    merging = {int(m.group(1)) for p in snap.get("open_prs", []) if (m := re.fullmatch(r"lane/(\d+)", p.get("headRefName") or ""))}
    done = st.setdefault("acted", {}); picked, seen = [], set()
    for a, n, why in cands:
        key = f"{a}:{n}"
        if key in seen or a not in ACTIONS: continue
        if a in ("make_ready", "rerun", "fix_blocked_by", "fix_labels"):
            if n not in labels or n in merging: continue
            if "ready-for-human" in labels[n] and not (a == "fix_labels" and ("ready-for-agent" in labels[n] or not set(labels[n]) & set(P_LABELS))): continue
        if a in ("make_ready", "rerun") and snap.get("integrating"): continue
        if now - done.get(key, 0) < REPEAT_MIN * 60: continue
        seen.add(key); picked.append((a, n, why))
        if len(picked) >= MAX_ACTIONS: break
    return picked

def comment(n, a, why): R.gh("issue", "comment", str(n), "--body", f"Observer: {a} — {why}")

def close_issue_windows(n, terms):
    pat = re.compile(rf"^(issue|review|run)-{n}(-\w+)?$")
    for t in terms:
        if pat.match(t["name"]) and t.get("address"):
            if t["state"] == "live": R.hc("kill", t["address"], timeout=30)
            R.hc("rm", t["address"], timeout=30)

def execute(a, n, why, snap):
    if a in ("make_ready", "rerun") and integrating(): return False       # lock re-read right before acting
    if a in ("make_ready", "rerun", "fix_labels"):
        iss = next((i for i in snap.get("issues", []) if i["number"] == n), {"labels": []})
    if (a == "make_ready" or (a == "rerun" and "blocked" in iss["labels"])) and _body_held(iss, snap.get("issues", [])):
        return False
    if a == "make_ready":
        R.set_labels(n, add=["ready-for-agent"], remove=["blocked", "needs-orchestrator", "in-progress"]); comment(n, a, why)
    elif a == "rerun":
        close_issue_windows(n, snap["terminals"])
        R.set_labels(n, add=["ready-for-agent"], remove=["in-progress", "blocked"]); comment(n, a, why)
    elif a == "fix_blocked_by":
        rc, out = R.gh("issue", "view", str(n), "--json", "body")
        body, ch = normalize_body(json.loads(out)["body"] or "") if rc == 0 else ("", False)
        if not ch: return False
        R.gh("issue", "edit", str(n), "--body", body); comment(n, a, why)
    elif a == "fix_labels":
        add, rem, _ = label_fix(iss)
        old = _old_label(iss, snap.get("issues", []))
        if old and old not in rem: rem = rem + [old]
        if not (add or rem): return False
        R.set_labels(n, add=add, remove=rem); comment(n, a, why)
    return True

def run_once(dry=False, now=None):
    now = now or time.time(); st = load_state(); snap = snapshot(now, st)
    base = rules(snap)
    chosen = select_actions(base + label_rules(snap, base), snap, st, now)
    n_done = 0
    told = st.setdefault("label_told", {})                        # #1474: one line per unclear label problem, not again for 6 h
    for key, n, text in label_unclear(snap, st, now)[:MAX_ACTIONS]:
        olog(f"{'WOULD ' if dry else ''}tell_orchestrator {text}")
        if not dry: import notes; notes.board(text); told[key] = now   # #4827: a board line, never a wake
    for a, n, why in chosen:
        olog(f"{'WOULD ' if dry else ''}{a} #{n} {why}")
        if dry: continue
        try:
            if execute(a, n, why, snap): st.setdefault("acted", {})[f"{a}:{n}"] = now; n_done += 1
            else: olog(f"skipped {a} #{n}")
        except Exception as e: olog(f"error {a} #{n}: {e!r}")
    res = f"{time.strftime('%H:%M')} · {len(chosen) if dry else n_done} actions"
    if not dry:
        st["acted"] = {k: v for k, v in st.get("acted", {}).items() if now - v < 86400}
        st["label_told"] = {k: v for k, v in told.items() if now - v < TELL_MIN * 60}
        save_state(st); LAST.write_text(res + chr(10), encoding="utf-8", newline=chr(10))
    return snap, chosen, res

def run_if_due(minutes=None):
    """Called by the watchdog every tick: starts a background run when due. observer_minutes = 0 switches it off."""
    minutes = int(R.CFG.get("observer_minutes", 10)) if minutes is None else minutes
    st = load_state()
    if minutes <= 0 or _running["v"] or time.time() - st.get("last_run", 0) < minutes * 60: return
    _running["v"] = True; st["last_run"] = time.time(); save_state(st)
    def work():
        try:
            s = load_state(); s["last_run"] = time.time(); save_state(s); run_once()
        except Exception as e: olog(f"observer error: {e!r}")
        finally: _running["v"] = False
    threading.Thread(target=work, daemon=True).start()

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    dry = "--dry" in sys.argv
    snap, chosen, res = run_once(dry=dry)
    print(f"issues {len(snap['issues'])} | in-progress {snap['in_progress']} blocked {snap['blocked']} needs-orch {snap['needs_orchestrator']} human {snap['ready_for_human']}")
    print(f"orchestrator {snap['orchestrator']} idle {snap['orchestrator_idle_min']} min | terminals {len(snap['terminals'])} | PRs {len(snap['open_prs'])} | integrating {snap['integrating']}")
    print(chr(10).join(f"{'WOULD ' if dry else ''}{a} #{n} {w}" for a, n, w in chosen) or "no actions"); print(res)
