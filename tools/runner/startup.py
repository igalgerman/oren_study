"""#1322 compact start-up: one place for the size caps of every file a control role reads at start, a check, the live-state
script (no model call) and the automatic archive of notes whose issue closed.
  python tools/runner/startup.py check     -> exit 1 + the list when a start-up file is over its cap
  python tools/runner/startup.py report    -> start-up size per role (characters)
  python tools/runner/startup.py state     -> live state in a few lines (open PRs, freeze, governor, issue counts); never written into notes
  python tools/runner/startup.py archive   -> move closed-issue entries of every role state file to <role>-archive.md (no role reads that at start)
Notes entry = a line starting with '- ' that names its issue as #n. An entry whose issues are all closed is archived; entries without an issue stay."""
import json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

# THE one place of the caps (characters). role -> [(file relative to the repo, cap)]. A role's start-up = the sum of its files.
# Detail that a role needs only for one job lives in docs/agents/* and is read when needed (a pointer stays in the short file).
SHARED = [("CLAUDE.md", 10500), ("FLOW.md", 22000)]
CAPS = {
    "orchestrator": SHARED + [("ORCHESTRATOR.md", 8400)],
    "inbox":        SHARED,
    "inspector":    [("docs/roles/INSPECTOR_HANDOFF.template.md", 5000)],   # + the LIVE file, see LIVE below
    "executor":     [("docs/roles/EXECUTOR.md", 6000)],
}
# The files a role really reads that live outside the repo (path from config.toml; skipped when missing, as in CI). The inspector reads
# INSPECTOR_HANDOFF.md (config `inspector_handoff`), not the template: recover.INSPECTOR_PROMPT says 'read it and follow it'.
LIVE = {"inspector": [("inspector_handoff", "INSPECTOR_HANDOFF.md", 12000)]}   # role -> [(config key, label, cap)]
STATE_CAP = 4000          # the rolling handoff (.runs/roles/<role>-state.md) of every control role
ROLES = tuple(CAPS)

def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def state_path(role, runs=None): return Path(runs or _runs()) / "roles" / f"{role}-state.md"
def archive_path(role, runs=None): return Path(runs or _runs()) / "roles" / f"{role}-archive.md"

def _size(p):
    try: return len(Path(p).read_text(encoding="utf-8"))
    except OSError: return None

def live_path(key, cfg=None):
    """Path of an outside-the-repo start-up file from config.toml (R.CFG), or None when the config has none."""
    try:
        if cfg is None:
            import runner as R; cfg = R.CFG
        v = cfg.get(key); return Path(v) if v else None
    except Exception: return None

def measure(root=None, runs=None, cfg=None):
    """-> {role: [(name, size or None, cap)]}; the live state file and the role's live outside-the-repo files are part of its start-up."""
    root = Path(root or ROOT); out = {}
    for role, files in CAPS.items():
        live = []
        for k, lbl, cap in LIVE.get(role, []):
            p = live_path(k, cfg); live.append((lbl, _size(p) if p else None, cap))
        out[role] = [(f, _size(root / f), cap) for f, cap in files] + live + [(f"{role}-state.md", _size(state_path(role, runs)), STATE_CAP)]
    return out

def over(root=None, runs=None, cfg=None):
    """-> list of 'role: file is N chars, cap M' for every start-up file over its cap (a missing file is not over)."""
    return [f"{r}: {n} is {s} chars, cap {c}" for r, rows in measure(root, runs, cfg).items() for n, s, c in rows if s is not None and s > c]

# #3205: the standing rule "every role stays free to talk" must be in each role's start-up instructions.
RULE_MARK = "FREE TO TALK"
RULE_FILES = {"orchestrator": "ORCHESTRATOR.md", "executor": "docs/roles/EXECUTOR.md", "inspector": "docs/roles/INSPECTOR_HANDOFF.template.md",
              "docs": "docs/agents/free-to-talk.md"}

def rule_prompts():
    """-> {role: prompt text} of the start-up prompts the code really sends (inbox, orchestrator, inspector, governor talk + decide)."""
    import recover, gov_agent
    return {"inbox prompt": recover.INBOX_PROMPT, "orchestrator prompt": recover.ORCH_PROMPT, "inspector prompt": recover.INSPECTOR_PROMPT,
            "governor TALK": gov_agent.TALK, "governor PROMPT": gov_agent.PROMPT}

def free_missing(root=None, prompts=None):
    """-> list of 'role: where lacks the rule' for every role file and every real start-up prompt without the words FREE TO TALK."""
    root = Path(root or ROOT); out = []
    for role, f in RULE_FILES.items():
        try: ok = RULE_MARK in (root / f).read_text(encoding="utf-8")
        except OSError: ok = False
        if not ok: out.append(f"{role}: {f} lacks '{RULE_MARK}'")
    for role, text in (rule_prompts() if prompts is None else prompts).items():
        if RULE_MARK not in text: out.append(f"{role}: prompt lacks '{RULE_MARK}'")
    return out

def report(root=None, runs=None, cfg=None):
    lines = []
    for r, rows in measure(root, runs, cfg).items():
        tot = sum(s or 0 for _, s, _ in rows)
        lines.append(f"{r}: {tot} chars (~{tot // 4} tokens) = " + ", ".join(f"{n} {s if s is not None else '-'}/{c}" for n, s, c in rows))
    return "\n".join(lines)

# ---------- 3: an entry moves to the archive when its issue closes (no model) ----------
ISSUE = re.compile(r"#(\d+)")

def split_entries(text):
    """-> list of entries; an entry is a '- ' line plus its indented continuation lines; anything else is one-line entries of its own kind."""
    out = []
    for l in text.splitlines():
        if out and out[-1][0].startswith("- ") and l[:1] in (" ", "\t") and l.strip(): out[-1].append(l)
        else: out.append([l])
    return out

def archive_text(text, is_closed):
    """Pure: -> (kept_text, archived_lines). An entry is archived when it names issues and every one is closed."""
    kept, gone = [], []
    for e in split_entries(text):
        nums = [int(n) for n in ISSUE.findall(e[0])] if e[0].startswith("- ") else []
        (gone if nums and all(is_closed(n) for n in nums) else kept).extend(e)
    return "\n".join(kept) + ("\n" if text.endswith("\n") else ""), gone

def archive_role(role, is_closed, runs=None):
    """Archive the closed entries of one role's state file. -> number of lines moved. A file that cannot be read or written stays as it is."""
    p = state_path(role, runs)
    try: text = p.read_text(encoding="utf-8")
    except OSError: return 0
    kept, gone = archive_text(text, is_closed)
    if not gone: return 0
    try:
        with open(archive_path(role, runs), "a", encoding="utf-8", newline="\n") as f: f.write("\n".join(gone) + "\n")
        p.write_text(kept, encoding="utf-8", newline="\n")
    except OSError: return 0
    return len(gone)

# ---------- 1: live state by script (reads the one GitHub reader, #329: the shared cache; a gap is read through R.gh, never a raw gh call) ----------
CACHE_MAX_AGE = 3600     # #2270: the live state reads the shared cache up to this old (s): a status line, not a gate; never 8 live gh calls

def _cache():
    try:
        import ghcache
        return ghcache.load() if ghcache.freshness(max_age=CACHE_MAX_AGE)[0] == "ok" else None
    except Exception: return None

def _gh(*a):
    """A read the cache cannot answer. #2271: a pr/issue list or issue view goes by REST (restread, works while GraphQL is refused);
    anything else R.gh (privacy scrub #783, the cache, the two identities). -> (rc, out)."""
    try:
        import restread; r = restread.try_gh(a)
        if r is not None and r[0] == 0: return r
    except Exception: pass
    try:
        import runner as R; return R.gh(*a)
    except Exception: return 1, ""

def lane_numbers(li, runs, now, prs=None):
    """#3422: the working lanes, by the one count (lane_count.counted)."""
    import lane_count; return lane_count.counted(li, runs, now, prs)

def _lane_rule():
    """#2597: the runner's own lane rule (off_lane, canary slot) for the state line; plain count when the runner cannot be loaded."""
    try:
        import runner as R; return R.off_lane, R.CANARY_SLOT > 0
    except Exception: return None, False

def startable_text(runs, now):
    """#5284: the startable count the watchdog wrote with its lane line (working.json, #3643: the same number), with its age. Never worked out here: that fetched git."""
    import lane_count
    r = lane_count.read_working(runs, now)
    if r and "ready" in r: return f"{r['ready']} startable (watchdog count, {now - r['at']:.0f} s old)"
    try: age = now - json.loads((Path(runs) / "working.json").read_text(encoding="utf-8"))["at"]
    except (OSError, ValueError, KeyError, TypeError): return "startable unknown (no watchdog count)"
    return f"startable unknown (watchdog count {age / 60:.0f} min old)"

def live_state(cache=None, gh=_gh, runs=None):
    """-> a few plain lines: freeze, governor, open PRs, open issues by label. No model, nothing written. A source that fails says 'unknown'."""
    runs = Path(runs or _runs()); L = []; c = cache if cache is not None else _cache(); g = None
    L.append("freeze: " + ("FROZEN" if (runs / "frozen").exists() else "off"))
    try:   # #2395: pct None in week-only mode is "no 5h limit on this plan" (no five_hour bucket on the owner's plan; no alarm unless one appears)
        g = json.loads((runs / "governor.json").read_text(encoding="utf-8"))
        L.append("governor: lanes=%s stop=%s pct=%s" % (g.get("lanes"), g.get("stop"), "no 5h limit on this plan" if g.get("pct") is None and g.get("mode") == "week-only" else g.get("pct")) + " rule=%s" % (g.get("rule") or "?"))
        a = g.get("auto")
        if isinstance(a, dict) and g.get("rule") == "auto lanes":      # #2437: the rule in one plain line
            L[-1] = (f"governor: auto lanes {a.get('lanes')}: burn {a.get('cost', 0):.2f}%/h per agent, week reserve {a.get('reserve', 0):g}% (aim {a.get('target', 0) - a.get('reserve', 0):g}%), "
                     f"today {a.get('used', 0):.1f} of {a.get('limit', 0):.1f}% -> " + ("lanes at the floor, day limit used" if a.get("room", 1) <= 0 else "room left today") + f" (stop={g.get('stop')})")   # #2412: `lanes` is the governor's PLANNED count (not running agents) and `pct` the 5h meter; the rule says where a high number comes from (e.g. use it or lose it = up to the ceiling)
    except Exception: L.append("governor: unknown")
    try:      # #4607: a timed 0-lane window and its end
        import gov_rules, governor; pl = gov_rules.pause_line(gov_rules.load(runs), time.time(), governor._il)
        if pl: L.append(pl)
    except Exception: pass
    try:      # #2597: one true working count (local and cloud) against the governor's allowed number
        import lane_count
        li = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels", [])]} for i in (c.get("open") or [])] if c else None
        if li is None:
            rc, out = gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels"); li = json.loads(out) if rc == 0 else None
            if li is not None: li = [{**i, "labels": [l["name"] for l in i["labels"]]} for i in li]
        L.append(lane_count.state_line(lane_numbers(li, runs, time.time(), (c or {}).get("prs")), lane_count.plan(g, ())['allowed']) + ", " + startable_text(runs, time.time()) if li is not None and g else "lanes: unknown")
    except Exception: L.append("lanes: unknown")
    if c:
        prs = [p for p in c.get("prs", []) if p.get("state") == "OPEN"]; iss = list(c.get("open", []))
    else:
        rc, out = gh("pr", "list", "--state", "open", "--limit", "100", "--json", "number,title,isDraft")
        try: prs = json.loads(out) if rc == 0 else None
        except ValueError: prs = None
        rc, out = gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,title,labels")
        try: iss = json.loads(out) if rc == 0 else None
        except ValueError: iss = None
    if prs is None: L.append("open PRs: unknown")
    else:
        L.append(f"open PRs: {len(prs)}" + "".join(f"\n  #{p['number']} {'draft ' if p.get('isDraft') else ''}{p['title'][:70]}" for p in prs[:15]))
    try:      # #5216: the PRs the review reminder skips stay visible (written by the watchdog's orch_idle_tick)
        h = json.loads((runs / "held_prs.json").read_text(encoding="utf-8")); age = time.time() - h["at"]
        if h["prs"] and age < CACHE_MAX_AGE: L.append(f"held PRs ({age:.0f} s old): " + ", ".join(f"#{n} {why}" for n, why in sorted(h["prs"].items(), key=lambda x: int(x[0]))))
    except (OSError, ValueError, KeyError, TypeError, AttributeError): pass
    if iss is None: L.append("open issues: unknown")
    else:
        import no_lane as NL; iss = [i for i in iss if NL.is_task(i)]      # #5344: tasks only, the board's number
        by = {}
        for i in iss:
            for lb in i.get("labels") or [{"name": "(none)"}]: by[lb["name"]] = by.get(lb["name"], 0) + 1
        L.append(f"open issues: {len(iss)} (" + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])[:8]) + ")")
    try:      # #2654: the owner workers (#2649): one line, from the state the watchdog keeps (owner_task.json)
        import owner_task; L.append(owner_task.state_line(owner_task._load(runs).get("workers") or []))
    except Exception: L.append("owner workers: unknown")
    try:
        import three_repos; L.append(three_repos.one_line(three_repos.live_rows(c, gh)))   # #2011: the repo move, status read live from its issues
    except Exception: L.append("three repos: unknown (skill three-repos)")
    try:
        import mission
        L += ["mission: " + x for x in mission.lines(mission.load_state(runs / "mission.json"))]       # #2019 one live line per owner topic
    except Exception: pass
    try:
        import goal
        L += ["goal: " + x for x in goal.lines(goal.load_state(runs / "goals.json"))]               # #2601 progress N of M per owner goal
    except Exception: pass
    return "\n".join(L)

def closed_checker(cache=None, gh=_gh):
    """-> is_closed(n): from the shared cache when it knows the issue; else ONE R.gh issue view (answered from the cache or GitHub). Unknown = not closed."""
    c = cache if cache is not None else _cache(); known = {}
    if c:
        for i in c.get("closed", []): known[i["number"]] = True
        for i in c.get("open", []): known[i["number"]] = False
    def is_closed(n):
        if n not in known:
            rc, out = gh("issue", "view", str(n), "--json", "state")
            try: known[n] = rc == 0 and json.loads(out).get("state", "").upper() == "CLOSED"
            except (ValueError, AttributeError): known[n] = False
        return known[n]
    return is_closed

def tick(alarm, log=print, is_closed=None, root=None, runs=None, cfg=None):
    """Watchdog (every 30 min): alarm for each start-up file over its cap, and archive closed-issue notes. Never raises. -> (over list, lines archived)."""
    try:
        o = over(root, runs, cfg)
        for line in o: alarm("startup-over-cap", line.split(" is ")[0], "START-UP FILE OVER ITS CAP (#1322): " + line + (". Trim it: the live inspector file is outside the repo, cut old entries." if "INSPECTOR_HANDOFF.md" in line else ". Move detail to docs/agents/ and leave a pointer."))
        n = sum(archive_role(r, is_closed or closed_checker(), runs) for r in ROLES)
        if n: log(f"startup: archived {n} note lines of closed issues")
        return o, n
    except Exception as e:
        log(f"startup tick failed: {e}"); return [], 0

def main(argv):
    cmd = argv[0] if argv else "report"
    if cmd == "free":
        o = free_missing(); print("\n".join(o) if o else "every role carries the FREE TO TALK rule"); return 1 if o else 0
    if cmd == "check":
        o = over() + free_missing(); print("\n".join(o) if o else "start-up files within caps"); return 1 if o else 0
    if cmd == "report": print(report()); return 0
    if cmd == "state":
        import ghcache
        with ghcache.cli_mode(): print(live_state())      # #2270: no rate-limit sleeps, GitHub waits end within ghcache.CLI_S: it finishes in seconds even while the limit marker is set
        return 0
    if cmd == "archive":
        import ghcache
        with ghcache.cli_mode(): c = closed_checker()
        print("archived lines:", {r: archive_role(r, c) for r in ROLES}); return 0
    print(__doc__); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
