"""#2601 Owner goals: the owner says ONE goal in a plain sentence; the system splits it between the roles and works on it until done. A plain script, NO model.
  python3 tools/runner/goal.py new "<the owner's sentence>" [--done "<done test>"] [--dry-run]   -> ONE parent issue (labels goal + manual: the runner never starts it; the orchestrator owns it)
  python3 tools/runner/goal.py split <goal#> <spec.json> [--dry-run]                          -> the orchestrator's split: child issues linked to the goal (spec: [{title, role, acceptance[], lane?}])
  python3 tools/runner/goal.py lines                                                           -> progress lines (what startup.py state and the panel show)
A goal issue made by hand with just the label `goal` works too (its title or first line is the sentence; the done test is then: all children done).
Roles of a child: worker (code: ready-for-agent + a lane label, default pack), executor (non-code checks) and inspector (asks to Dot or Roy): both with label manual, the runner ignores them.
Every child body has `Goal: #n`, `Role: <role>` and a `## Acceptance` list; the goal body keeps one line `Children: #a #b ...`.
Progress = children closed of the `Children:` line, `Goal #n: N of M children done, last move X min ago`, saved by the watchdog (goal_tick, every 5 min) to .runs/goals.json.
Stalled: no child moved (closed, or updated) for 60 min -> ONE alarm to the orchestrator per last move (a new move re-arms it); a goal with no children yet is told once ('split it') and alarms the same way.
Closes only when ALL children are closed AND its done test passes. A done test that is ONE test file, `python3 tools/**/test_*.py` or `node oren2/tests/*.test.js` (no arguments, never tools/owner_scripts/: issue text is untrusted), is run; anything else is a sentence: all children done is then the test.  game-tree-ok: prose in the docstring, reads nothing
Then the issue is closed and the owner gets ONE plain message (the step is retried when a callback fails). Never writes play data or the kid's name."""
import calendar, json, os, re, shlex, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))

LABEL = "goal"
STALL_MIN = 60
ROLES = ("worker", "executor", "inspector")
NO_TEST = "(none: all children done)"
_RUNNABLE = re.compile(r"^(python3 tools/(?:[\w-]+/)*test_[\w-]+\.py|node oren2/tests/[\w-]+\.test\.js)$")  # game-tree-ok: regex text only, nothing is read

def _nw(): return 0x08000000 if os.name == "nt" else 0        # #1861: no console window from a pythonw parent (same value as runner.no_window())
def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def _iso(s):
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0
def _names(i): return [x["name"] if isinstance(x, dict) else x for x in i.get("labels") or []]

# ---------- pure: the goal issue ----------
def new_issue(text, done_test=""):
    """-> {title, body, labels} of the parent goal issue: the owner's own words, a done test, the orchestrator as its owner."""
    text = " ".join((text or "").split())
    if not text: raise ValueError("a goal needs a sentence")
    body = (f"## Goal (the owner's words)\n{text}\n\n## Done test\n{(done_test or '').strip() or NO_TEST}\n\n"
            "## Owner of the goal\norchestrator\n\n## Children\nChildren: (not split yet)\n")
    return {"title": f"Goal: {text[:90]}", "body": body, "labels": [LABEL, "manual"]}

def _section(body, name):
    m = re.search(rf"^##\s*{re.escape(name)}[^\n]*\n(.*?)(?=^##\s|\Z)", body or "", re.M | re.S)
    return m.group(1).strip() if m else ""

def parse(issue):
    """-> {number, text, done_test, owner, children}. A hand-made goal (label only) has its title or first line as the sentence and no done test."""
    body = issue.get("body") or ""
    text = _section(body, "Goal") or (body.strip().splitlines() or [""])[0] or re.sub(r"^Goal:\s*", "", issue.get("title") or "")
    done = _section(body, "Done test"); done = "" if done.startswith("(none") else done
    m = re.search(r"^Children:(.*)$", body, re.M)
    return {"number": issue.get("number"), "text": text, "done_test": done, "owner": _section(body, "Owner of the goal") or "orchestrator",
            "children": [int(n) for n in re.findall(r"#(\d+)", m.group(1))] if m else []}

def with_children(body, nums):
    """The goal body with its one `Children:` line set (replaced when it exists, else appended)."""
    line = "Children: " + " ".join(f"#{n}" for n in nums)
    if re.search(r"^Children:.*$", body or "", re.M): return re.sub(r"^Children:.*$", line, body, count=1, flags=re.M)
    return (body or "").rstrip("\n") + "\n\n## Children\n" + line + "\n"

# ---------- pure: the split ----------
def split_plan(goal_n, items):
    """items: [{title, role, acceptance[], lane?}] -> [{title, body, labels, role}] linked to the goal. Every child needs a title, a known role and an Acceptance list."""
    out = []
    for it in items:
        title, role, acc = (it.get("title") or "").strip(), it.get("role"), [a.strip() for a in it.get("acceptance") or [] if str(a).strip()]
        if not title: raise ValueError("a child needs a title")
        if role not in ROLES: raise ValueError(f"role must be one of {ROLES}, got {role!r}")
        if not acc: raise ValueError(f"child {title!r} needs an Acceptance list")
        body = (it.get("body", "").strip() + "\n\n" if it.get("body") else "") + f"Goal: #{goal_n}\nRole: {role}\n\n## Acceptance\n" + "\n".join(f"{k}. {a}" for k, a in enumerate(acc, 1)) + "\n"
        out.append({"title": title, "body": body, "role": role, "labels": ["ready-for-agent", it.get("lane") or "pack"] if role == "worker" else ["manual"]})
    return out

# ---------- the done test ----------
def runnable(cmd):
    """Only a CHECK (game-tree-ok: prose, reads nothing): one test file, `python3 tools/**/test_*.py` or `node oren2/tests/*.test.js`, no arguments, no shell, no path up, never tools/owner_scripts/.
    The done test comes from issue text (untrusted data), so it must never be an owner script (#2422 gate), paid pregen, filing or any other action. game-tree-ok: prose, reads nothing"""
    c = (cmd or "").strip()
    return bool(c) and ".." not in c and "owner_scripts" not in c and bool(_RUNNABLE.match(c))

TEST_TIMEOUT_S = 100        # under the watchdog step limit (120 s): a slow test never gets the whole step cut off
TEST_RETRY_MIN = 30        # a failing done test is run again at most every 30 min

def run_test(cmd, timeout=TEST_TIMEOUT_S):
    """Run a runnable done test without a shell, from the repo root. -> True when it exits 0; anything else (refused, failed, timeout) -> False."""
    if not runnable(cmd): return False
    parts = shlex.split(cmd)
    if parts[0] == "python3": parts[0] = sys.executable                         # a bare python3 can be the Windows Store stub
    try: return subprocess.run(parts, cwd=str(ROOT), capture_output=True, timeout=timeout, creationflags=_nw()).returncode == 0
    except Exception: return False

# ---------- pure: status of one goal ----------
def goals(cache):
    return [i for i in (cache or {}).get("open") or [] if LABEL in _names(i)]

def status(issue, cache, now, known=None):
    """-> {number, text, done, total, open, last, stalled, minutes, closed_times, line}. known = {child: closedAt} remembered by the tick: the cache keeps only the last 300
    closed issues, so a child seen closed once stays done. A child nobody has seen counts as open with no move."""
    known = {int(k): v for k, v in (known or {}).items()}
    g = parse(issue); opn = {i["number"]: i for i in cache.get("open") or []}; cls = {i["number"]: i for i in cache.get("closed") or []}
    when = {n: _iso(cls[n].get("closedAt")) for n in g["children"] if n in cls and n not in opn}
    when.update({n: v for n, v in known.items() if n in g["children"] and n not in opn and n not in when})
    done = [n for n in g["children"] if n in when]
    still = [n for n in g["children"] if n not in when]
    moves = list(when.values()) + [_iso(opn[n].get("updatedAt")) for n in still if n in opn]
    last = max(moves or [_iso(issue.get("createdAt"))])
    minutes = max(0, round((now - last) / 60))
    total = len(g["children"])
    line = (f"Goal #{g['number']}: not split yet, open {minutes} min" if not total
            else f"Goal #{g['number']}: {len(done)} of {total} children done, last move {minutes} min ago")
    return {"number": g["number"], "text": g["text"], "done_test": g["done_test"], "done": len(done), "total": total, "open": still, "last": last, "minutes": minutes, "closed_times": when,
            "stalled": now - last >= STALL_MIN * 60 and len(done) < max(total, 1), "line": line}

def _kids(n): return "1 child" if n == 1 else f"{n} children"

# ---------- the tick ----------
def tick(cache, now, st, alarm, tell_owner, close, run=None):
    """One pass over the open goals. st = the state dict (changed in place; the caller saves it). alarm(number, text) -> the orchestrator; tell_owner(text); close(number);
    run(cmd) -> bool runs a runnable done test. A callback that raises leaves its step armed (retried next tick). -> the list of status dicts."""
    run = run or run_test; per = st.setdefault("goals", {}); out = []
    for issue in goals(cache):
        k = str(issue.get("number")); gs = per.setdefault(k, {})
        s = status(issue, cache, now, gs.get("closed_at")); out.append(s)
        gs.setdefault("closed_at", {}).update({str(n): v for n, v in s["closed_times"].items()}); before = dict(gs)      # a child seen closed stays done (the cache forgets old closed issues)
        try:
            if s["total"] and s["done"] == s["total"]:
                if not gs.get("close_done"):
                    if s["done_test"] and runnable(s["done_test"]):
                        if now - gs.get("test_at", 0) < TEST_RETRY_MIN * 60 and gs.get("test_failed"): continue          # failed lately: not run again yet
                        gs["test_at"] = now
                        if not run(s["done_test"]):                                      # stays open; ONE alarm to the orchestrator per last move (never the owner)
                            gs["test_failed"] = True
                            if gs.get("test_alarmed_for") != s["last"]:
                                gs["test_alarmed_for"] = s["last"]
                                alarm(s["number"], f"GOAL #{s['number']}: all {_kids(s['total'])} closed, but the done test fails: {s['done_test']}. Fix it or add a child.")
                            continue
                    close(s["number"]); gs["close_done"] = True
                    gs["msg"] = f"Goal #{s['number']} is done: {s['text']}. All {_kids(s['total'])} are closed" + (" and its done test passed." if runnable(s["done_test"]) else ".")
                continue
            if s["stalled"] and gs.get("alarmed_for") != s["last"]:
                gs["alarmed_for"] = s["last"]
                alarm(s["number"], f"GOAL STALLED (#{s['number']}): no child moved for {s['minutes']} min. " + (f"Open children: {' '.join('#%d' % n for n in s['open'])}. Move one or re-split." if s["total"] else "Not split yet: split it (python3 tools/runner/goal.py split)."))
            elif not s["total"] and not gs.get("seen"):
                gs["seen"] = True
                alarm(s["number"], f"NEW GOAL (#{s['number']}): {s['text']}. Split it into child issues with Acceptance and a role (python3 tools/runner/goal.py split {s['number']} <spec.json>).")
        except Exception: gs.clear(); gs.update(before)
    for k, gs in per.items():                                                  # the owner message of a goal that is already closed (retried when it failed)
        if gs.get("close_done") and not gs.get("told") and gs.get("msg"):
            try: tell_owner(gs["msg"]); gs["told"] = True
            except Exception: pass
    st["lines"] = [s["line"] for s in out]; st["at"] = now
    return out

def callbacks(gh, send, comment="Goal done: all children closed and the done test passed (goal.py)."):
    """-> (close(n), tell_owner(text)) for the watchdog. R.gh returns (rc, out) and owner_push.send returns 0 on failure and neither raises, so these raise:
    only then does tick leave the step armed (a failed close is never reported as done, a lost owner message is sent again)."""
    def close(n):
        rc = gh("issue", "close", str(n), "--comment", comment)[0]
        if rc: raise RuntimeError(f"closing goal #{n} failed (rc {rc})")
    def tell(text):
        if not send(text): raise RuntimeError("owner message not sent")
    return close, tell

# ---------- state file ----------
def load_state(path=None):
    try: d = json.loads(Path(path or _runs() / "goals.json").read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save_state(st, path=None):
    p = Path(path or _runs() / "goals.json")
    try: p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8"); os.replace(tmp, p)
    except OSError: pass

def lines(st=None):
    """The saved progress lines (what startup.py state and the panel show); [] before the first tick."""
    return list((st if st is not None else load_state()).get("lines") or [])

def console_text(st=None): return " | ".join(lines(st))

# ---------- commands (file through tools/file.py: duplicate check, registry, scrub) ----------
def _file(title, body, labels, dry):
    cmd = [sys.executable, str(ROOT / "tools" / "file.py"), "issue", "--title", title, "--body", body] + [x for l in labels for x in ("--label", l)] + (["--dry-run"] if dry else [])
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", creationflags=_nw())
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()

def main(argv):
    cmd = argv[0] if argv else ""
    dry = "--dry-run" in argv; rest = [a for a in argv[1:] if a != "--dry-run"]
    if cmd == "lines": print("\n".join(lines()) or "no goals yet (the watchdog writes it)"); return 0
    if cmd == "new" and rest:
        done = rest[rest.index("--done") + 1] if "--done" in rest and rest.index("--done") + 1 < len(rest) else ""
        try: g = new_issue(rest[0], done)
        except ValueError as e: print(e, file=sys.stderr); return 2
        rc, out, err = _file(g["title"], g["body"], g["labels"], dry); print(out); print(err, file=sys.stderr) if err else None; return rc
    if cmd == "split" and len(rest) == 2 and rest[0].isdigit():
        try: kids = split_plan(int(rest[0]), json.loads(Path(rest[1]).read_text(encoding="utf-8")))
        except (ValueError, OSError) as e: print(f"split refused: {e}", file=sys.stderr); return 2
        made, failed = [], 0
        for k in kids:
            rc, out, err = _file(k["title"], k["body"], k["labels"], dry)
            if rc: print(f"filing {k['title']!r} failed: {err or out}", file=sys.stderr); failed = rc; break      # the children already filed are still linked below
            print(out)
            m = re.search(r"/(\d+)\s*$", out)
            if m: made.append(int(m.group(1)))
        if dry or not made: return failed
        import file as F, projects as P                                        # the goal's `Children:` line (goals live in the default repo)
        repo = P.get(P.load()["default"])["repo"]; r = F.gh(["api", f"repos/{repo}/issues/{rest[0]}"], capture_output=True, text=True)
        try: g = json.loads(r.stdout)
        except ValueError: print("goal unreadable: add the Children line by hand: " + " ".join(f"#{n}" for n in made), file=sys.stderr); return 3
        have = parse(g)["children"]
        return F.gh(["api", "-X", "PATCH", f"repos/{repo}/issues/{rest[0]}", "-f", "body=" + with_children(g.get("body") or "", have + made)], capture_output=True, text=True).returncode or failed
    print(__doc__.split("\n\n")[0]); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
