"""#1860 Fast path for owner orders. An issue with the label `owner-order` is something the owner ordered himself (via the inspector).
Three lanes, chosen by the inspector in ONE message (triage_line, with the ETA and its basis from eta.py):
  A  read-only investigation: labels `owner-order` + `review`; a worker starts at once; its task starts with LANE_A_MARK, so the repo guard hook refuses every write (cloud and local), and locally only Read/Grep/Glob/Bash exist (LANE_A_CLI), no PR, no code change.
  B  PC-local change: labels `owner-order` + `manual` (the runner ignores `manual`); the executor writes an owner script (tools/owner_scripts/TEMPLATE.py), no PR, the owner runs it.
  C  repo code: label `owner-order` + pack/core; rung 2 of the priority ladder (#5720; only a show stopper goes first, runner.queue_key), takes the next free lane, no batch.
     The normal Opus review and tester stay; no merge without them.
NO usage brake bypass: the governor lane number, max_core, the pace hold and the stop filter apply as before; the label only changes the queue order.
Metric: owner-order to done = issue open to issue closed (metric_line: status output, nightly retro). Alarm: open over 2 h and not in a normal wait -> orchestrator, ONE batched line with each state, once per order (#3237).
Past the ETA given to the owner (#5597, late_tick): the orchestrator is told and the owner gets one short note, once per order.
Pure functions; the watchdog tick (watchdog.owner_order_tick) reads the gh cache and sends. Only the late note goes to the owner (never a question)."""
import no_lane as NL
import calendar, json, re, time

LABEL = "owner-order"
ALARM_S = 2 * 3600
RECIPIENTS = ("orchestrator",)      # #2356: the inspector is no longer told (orchestrator only)
STATE = "owner_order_alarm.json"

def is_order(labels):
    return LABEL in (labels or ())

def lane(labels):
    """'A' (read-only investigation: label review), 'B' (owner script: label hand, or manual during the change-over, #5068), 'C' (repo code)."""
    l = set(labels or ())
    return "A" if "review" in l else "B" if NL.no_lane(l) else "C"

# ---------- lane A: read-only ----------
RUN_TOKENS = "python3 tools/runner/run_tokens.py"    # #5889: the stop hook (.claude/hooks/tokens_gate.py) asks for it; only this exact text passes
LANE_A_MARK = "[OWNER-ORDER LANE-A READ-ONLY]"   # the FIRST line of a lane A task; the repo hook (.claude/hooks/guard.py) then refuses every write
LANE_A_TOOLS = ["Read", "Glob", "Grep",
                "Bash(gh issue view:*)", "Bash(gh issue list:*)", "Bash(gh issue comment:*)", "Bash(gh pr view:*)", "Bash(gh pr list:*)", "Bash(gh pr diff:*)",
                "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)", "Bash(git status:*)", "Bash(python3 tools/runner/view.py:*)",
                f"Bash({RUN_TOKENS})"]

# the local claude command line: only these tools exist, the write tools are denied (an --allowedTools list alone only pre-approves)
LANE_A_CLI = ["Edit", "Write", "NotebookEdit", "Agent", "--tools", "Read,Grep,Glob,Bash"]   # goes right after `--disallowedTools *DENY_TOOLS`

_WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit", "Agent", "Task")
# #4493: lane A refuses by default. git and gh pass only on a short read list; everything else that runs code, changes a file or a ref is refused,
# also behind quotes (r''m), a wrapper, a substitution or another interpreter.
_GIT_READ = r"(?:log|diff|show|status|blame|grep|ls-files|ls-tree|rev-parse|rev-list|describe|cat-file|shortlog|merge-base|name-rev|show-ref)"
_GH_READ = r"(?:issue\s+(?:view|list|status)|pr\s+(?:view|list|diff|checks|status))"
_WRITE_CMD = re.compile(r"(?:\bgit\s+(?!(?:(?:-C\s+\S+|--no-pager)\s+)*" + _GIT_READ + r"\b)|"
                        r"\bgh\s+(?!(?:(?:-R|--repo)\s+\S+\s+)?" + _GH_READ + r"\b)|"
                        r"--output\b|\$\(|`|<\(|\bfind\b.*\s-(?:delete|exec|execdir|ok)\b|\bsed\b(?:\s+\S+)*?\s(?:-[a-zA-Z]*i|--in-place)|"
                        r"\b(?:python[\d.]*|node|npx|npm|perl|ruby|php|awk|gawk|bash|sh|zsh|dash|ksh|pwsh|powershell|eval|exec|source|xargs|env|command|nohup|timeout|nice|time|sudo|"
                        r"rm|mv|cp|mkdir|touch|tee|chmod|chown|ln|dd|install|truncate|patch|ed|vi|vim|nano|unzip|tar|rsync|curl|wget|make|pytest|pip|pip3|cargo|go|kill|pkill)\b|>)")

# #5134: the two things lane A may do besides reading, checked word by word on ONE simple command: the report comment and a REST read of an issue.
def _words(cmd):
    """One simple bash command as its words; None = the shell would do more than run it (a second command, a redirect, a substitution,
    an expansion, a glob, an open quote). Quoted text is just text, except `$` and backticks inside double quotes, which the shell runs."""
    words, word, quote, i = [], None, "", 0
    while i < len(cmd):
        c, nxt = cmd[i], cmd[i + 1:i + 2]
        if quote == "'":
            if c == "'": quote = ""
            else: word += c
        elif c == "\\":
            if not nxt: return None
            if nxt != "\n": word = (word or "") + ("\\" if quote and nxt not in '$`"\\' else "") + nxt
            i += 1
        elif quote:
            if c == '"': quote = ""
            elif c == "`" or (c == "$" and re.match(r"[A-Za-z0-9_{(\[@*#?!$-]", nxt)): return None
            else: word += c
        elif c in "\"'": quote, word = c, word or ""
        elif c in " \t":
            if word is not None: words.append(word)
            word = None
        elif c in ";&|<>()`$\n\r*?[]{}~#": return None
        else: word = (word or "") + c
        i += 1
    if quote: return None
    return words if word is None else words + [word]

def _args(words, valued, bare=()):
    """-> (positionals, {flag: [values]}); None = a flag that is not listed, or one without its value."""
    pos, flags, it = [], {}, iter(words)
    for w in it:
        if not w.startswith("-"): pos.append(w); continue
        name, eq, value = w.partition("=") if w.startswith("--") else (w, "", "")
        if name in bare and not eq: continue
        if name not in valued: return None
        if not eq:
            value = next(it, None)
            if value is None: return None
        flags.setdefault(valued[name], []).append(value)
    return pos, flags

def _is_comment(words, own=None):
    """`gh issue comment <n>` with the text inline: no --body-file, --edit-last or --delete-last. own = (repo, issue): only that issue (#5924)."""
    a = _args(words[1:], {"--body": "body", "-b": "body", "--repo": "repo", "-R": "repo"})
    if not (words[:1] == ["gh"] and a is not None and len(a[0]) == 3 and a[0][:2] == ["issue", "comment"]): return False
    return not own or (a[0][2] == str(own[1]) and all(r == own[0] for r in a[1].get("repo", [])))

def _is_api(words, own):
    """`gh api` of this repo (own = (repo, issue) of the order): a GET of an issue or its comments, or a new comment on the order's own issue."""
    a = _args(words[2:], {"-X": "method", "--method": "method", "-f": "field", "--raw-field": "field", "-q": "jq", "--jq": "jq"}, ("--paginate", "--silent"))
    if words[:2] != ["gh", "api"] or not own or a is None or len(a[0]) != 1: return False
    repo, n = own
    path, flags = a[0][0].removeprefix("/"), a[1]
    methods, fields = {m.upper() for m in flags.get("method", [])}, flags.get("field", [])
    if fields:       # a write: -f/--raw-field takes its text as it is (never a file); a leading @ is refused all the same
        return methods <= {"POST"} and len(fields) == 1 and fields[0].startswith("body=") and not fields[0].startswith("body=@") and path == f"repos/{repo}/issues/{n}/comments"
    page = r"(?:per_page|page)=\d+"
    return methods <= {"GET"} and bool(re.fullmatch(rf"repos/{re.escape(repo)}/issues/\d+(?:/comments)?(?:\?{page}(?:&{page})*)?", path))

def refuses_write(call, own=None, shell="Bash"):
    """True when lane A must refuse this tool call: a write tool, a git/gh command that changes something, a script, a redirect.
    A call is `Tool` or `Bash(<command>)`. Reads (Read, Grep, git log/diff/show/status, gh issue view/list, gh pr view/list/diff,
    with own = (repo, issue): a `gh api` GET of an issue), the report comment and the plain token count (RUN_TOKENS) are allowed."""
    call = (call or "").strip()
    if call in _WRITE_TOOLS: return True
    m = re.match(r"Bash\((.*)\)$", call, re.S)
    if not m: return False
    cmd = m.group(1).strip()
    if cmd == RUN_TOKENS: return False
    words = _words(cmd)
    if shell != "Bash" and re.search(r"[;&|<>`$\n\r\u2018-\u201f]", cmd): words = None     # PowerShell quotes differently: no such character at all
    if words and (_is_comment(words, own) or (shell == "Bash" and _is_api(words, own))): return False
    if re.match(r"python3?\s+tools/runner/view\.py\b", cmd) and not re.search(r"[;&|<>`$\n\r]", cmd): return False
    return bool(_WRITE_CMD.search(re.sub(r"[\\'\"]", "", cmd)))      # r''m and \rm are rm

def own_order(prompt):
    """(repo, issue) of a lane A task, from the lane_a_prompt sentence behind the mark; None for another read-only task (groom)."""
    m = re.search(r"OWNER ORDER, lane A \(read-only investigation\) for issue #(\d+) in ([\w.-]+/[\w.-]+):", prompt[prompt.find(LANE_A_MARK):])
    return (m.group(2), int(m.group(1))) if m else None

def rest_comment(own=None):
    """The REST command of the report comment (`gh issue comment` needs GraphQL, which cloud sessions refuse)."""
    repo, n = own or ("<repo>", "<n>")
    return f"gh api repos/{repo}/issues/{n}/comments -f body='<text>'"

MARK_HEAD = 800    # the runner's own prefixes (gitid e-mail line, sibling line) stay well under this; a review quoting the mark comes much later

def is_lane_a_task(prompt):
    """True when a session's task carries LANE_A_MARK at its head (the runner puts it first, after its short prefixes);
    a quote of the mark deeper in a text (a review, a fix round) does not count."""
    return isinstance(prompt, str) and LANE_A_MARK in prompt[:MARK_HEAD]

def hook_refuses(tool_name, tool_input, own=None):
    """The PreToolUse check of a lane A session: True = block this call (refuses_write on `Tool` or `Bash(<command>)`)."""
    if tool_name in ("Bash", "PowerShell"): return refuses_write(f"Bash({(tool_input or {}).get('command') or ''})", own, tool_name)
    return refuses_write(tool_name)

def lane_a_prompt(n, repo, cloud=False):
    head = (f"This is an OWNER ORDER, lane A (read-only investigation) for issue #{n} in {repo}: change NO files, make no commits, push nothing, open no PR; "
            "any write is refused. You have no editor and no scripts, only reading. Run each prescribed read as its own command, one per call "
            "(a joined command can be refused). Post your findings as ONE issue comment with ")
    tail = "Be quick: the owner is waiting. Privacy: no play data and never the kid's name. "
    if not cloud:
        return (head + f"`gh issue comment {n} --repo {repo} --body \"<text>\"` (the text inline with --body, no file). " + tail
                + "The very last line of your final message must be `RESULT: DONE` or `RESULT: STUCK <why>`.")
    api = rest_comment((repo, n))
    return (head + f"`{api}` (the text inline in single quotes, with no apostrophe inside; no file). " + tail
            + f"Read the issue's comments with `gh api repos/{repo}/issues/{n}/comments`. "
            f"Then run `{RUN_TOKENS}` as its own command. In the final comment, use `{api}` with two plain lines in the inline body: "
            "`RESULT: DONE` (or `RESULT: STUCK <why>`) and the exact TOKENS line printed by the command. No branch, no PR.")

# ---------- lane B: owner script ----------
def lane_b_task(n):
    return (f"OWNER ORDER #{n}, lane B (a change on the owner's PC): write ONE owner script, NO PR: copy tools/owner_scripts/TEMPLATE.py to tools/owner_scripts/ (name it after the issue); "
            "it has `--check` (dry run, changes nothing), makes a backup first, changes nothing if something is unexpected, says how to undo, and ends with exit 2 on any unknown flag. "
            "The agents never run it; the owner does. Then add the owner to-do item with the script as its step and a done check (tools/runner/owner_todo.py), and report ONE line.")

# ---------- the inspector's triage message ----------
_LANES = {"A": "lane A (read-only investigation)", "B": "lane B (owner script)", "C": "lane C (repo code)"}

def triage_line(n, lane_, eta_text, basis):
    """The ONE message that triages an owner order: `OWNER ORDER #n -> lane C (repo code): ETA <when> (basis: <how eta.py got it>)`."""
    if lane_ not in _LANES: raise ValueError(f"lane must be A, B or C, not {lane_!r}")
    if not (eta_text or "").strip() or not (basis or "").strip(): raise ValueError("an ETA needs its basis (python3 tools/runner/eta.py <issue>)")
    return f"OWNER ORDER #{n} -> {_LANES[lane_]}: ETA {eta_text.strip()} (basis: {basis.strip()})"

# ---------- metric ----------
def _iso(s):
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

def _names(i): return [x["name"] if isinstance(x, dict) else x for x in i.get("labels") or []]

def orders(cache):
    """The owner-order issues of a gh cache (open + closed): [{number, opened, closed (0 = open), lane}]."""
    out = []
    for i in (cache.get("open") or []) + (cache.get("closed") or []):
        if is_order(_names(i)) and i.get("number") is not None and _iso(i.get("createdAt")):
            out.append({"number": i["number"], "opened": _iso(i.get("createdAt")), "closed": _iso(i.get("closedAt")), "lane": lane(_names(i))})
    return out

def done_minutes(os_):
    """{issue: minutes from issue open to done (closed)} for the finished orders."""
    return {o["number"]: round((o["closed"] - o["opened"]) / 60) for o in os_ if o["closed"] and o["closed"] >= o["opened"]}

def metric_line(os_, now):
    """One line: `OWNER-ORDER: 3 done, median 60 min, max 90 min; 1 open, oldest 100 min`."""
    if not os_: return "OWNER-ORDER: none yet"
    d = sorted(done_minutes(os_).values()); op = [o for o in os_ if not o["closed"]]
    med = (d[len(d) // 2] + d[(len(d) - 1) // 2]) / 2 if d else None
    done = f"{len(d)} done, median {round(med)} min, max {d[-1]} min" if d else "0 done"
    old = f", oldest {round((now - min(o['opened'] for o in op)) / 60)} min" if op else ""
    return f"OWNER-ORDER: {done}; {len(op)} open{old}"

# ---------- alarm: open over 2 h ----------
def overdue(os_, now, after_s=ALARM_S):
    """Numbers of the OPEN orders older than 2 h, oldest first."""
    return [o["number"] for o in sorted(os_, key=lambda o: o["opened"]) if not o["closed"] and now - o["opened"] > after_s]

def load_state(path):
    try: d = json.loads(open(path, encoding="utf-8").read()); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save_state(st, path):
    try: open(path, "w", encoding="utf-8", newline="\n").write(json.dumps(st))
    except OSError: pass

# ---------- #5597: past the ETA given to the owner ----------
def late(cache, etas, now):
    """[(issue, state)] of the open orders past their ETA. etas = eta.read_log() lines; the FIRST ETA logged for an issue is the one given
    (a later re-estimate does not move the promise). No normal wait excuses it: only a closed issue (or a tracker) is not late."""
    first = {}
    for e in sorted(etas, key=lambda e: e.get("at", 0)): first.setdefault(e.get("issue"), e.get("eta"))
    return [(i["number"], _state(cache, i, now, ALARM_S)[0]) for i in sorted(_open(cache), key=lambda i: i["number"])
            if not is_tracker(i) and first.get(i["number"]) and first[i["number"]] < now]

def late_tick(cache, etas, now, st, tell_orchestrator, tell_owner):
    """One batched line each, once per order: to the orchestrator, and a short Hebrew note to the owner (the sends raise when they fail: retried
    next tick, each on its own). Returns the numbers newly told to anyone; `st` is changed in place."""
    sent, out, items = st.setdefault("late", {}), set(), late(cache, etas, now)
    texts = {"orchestrator": (tell_orchestrator, lambda new: "OWNER ORDERS past the ETA given to the owner: " + ", ".join(f"#{n} {w}" for n, w in new)
                                                             + ". Unblock each now and put it first."),
             "owner": (tell_owner, lambda new: "באיחור לעומת הזמן שנמסר לך: " + ", ".join(f"#{n}" for n, _ in new) + ". המתזמן קיבל התראה לטפל בזה.")}
    for who, (send, text) in texts.items():
        new = [(n, w) for n, w in items if who not in sent.get(str(n), [])]
        if not new: continue
        try: send(text(new))
        except Exception: continue
        for n, _ in new: sent.setdefault(str(n), []).append(who); out.add(n)
    return sorted(out)

# ---------- #3237: the real state of an open order ----------
def _blockers(body):
    out = []
    for line in (body or "").splitlines():
        if line.lstrip(" \t-*>").lower().startswith("blocked by"): out += [int(x) for x in re.findall(r"#(\d+)", line)]
    return out

def _prs_of(cache, n):
    return [p for p in (cache.get("prs") or []) + ((cache.get("game") or {}).get("prs") or []) if p.get("headRefName") == f"lane/{n}" or re.search(rf"(?i)(fixes|closes|resolves)\s+\S*#{n}\b", p.get("body") or "")]

def _fresh(iso_s, now, after_s): return bool(_iso(iso_s)) and now - _iso(iso_s) <= after_s

def _moving(cache, i, now, after_s):
    """A live run (in-progress and touched lately) or a PR moved within 2 h."""
    n = i.get("number")
    if "in-progress" in _names(i) and _fresh(i.get("updatedAt"), now, after_s): return True
    return any(p.get("state") == "OPEN" and _fresh(p.get("updatedAt"), now, after_s) for p in _prs_of(cache, n))

OWNER_WAIT = {"ready-for-human", "owner-merge"}     # same set as mission.OWNER_WAIT
_TRACKER = re.compile(r"\b(tracker|epic)\b", re.I)

def is_tracker(i):
    """An issue that stays open by design: 'tracker' / 'epic' as a whole word anywhere in the title (e.g. #3175 'Quest mapping tracker: ...'), or a label `tracker` / `epic`."""
    return bool(_TRACKER.search(i.get("title") or "")) or bool({"tracker", "epic"} & set(_names(i)))

def _head(byn, i):
    """#4361: the first issue of a Blocked-by chain that is not itself blocked by an open issue (cycle-safe)."""
    seen = {i["number"]}
    while True:
        nxt = [b for b in _blockers(i.get("body")) if b in byn and b not in seen]
        if not nxt: return i
        seen.add(nxt[0]); i = byn[nxt[0]]

def _due(i):
    from due import due_of
    return due_of(i.get("body"))

def _state(cache, i, now, after_s, allowed=None, asked=None):
    """-> (state word, quiet): quiet = a normal wait, no alarm. #4361: allowed = the governor's lanes; 0 = nothing can start, so a waiting order is quiet."""
    n, L = i["number"], _names(i)
    if is_tracker(i): return "tracker", True
    prs = _prs_of(cache, n)
    if any(p.get("state") == "MERGED" or p.get("mergedAt") for p in prs):
        due = _due(i)
        if due is None or now < due[1]: return "merged", True
    if OWNER_WAIT & set(L): return "owner card", True     # counted in the owner-card alarm
    if asked and any(p.get("state") == "OPEN" and asked(p.get("number"), p.get("headRefOid")) for p in prs): return "owner card", True      # #5369: its merge-OK card is asked for this head
    byn = {x["number"]: x for x in cache.get("open") or []}
    ch = [b for b in _blockers(i.get("body")) if b in byn]
    if ch:
        hd = _head(byn, i)       # #4361: a planned serial chain waits behind its HEAD; only the head can alarm (its own state), the tail is a normal wait
        return f"chained behind #{ch[0]}", (allowed == 0 or any(_moving(cache, byn[b], now, after_s) for b in ch) or _moving(cache, hd, now, after_s) or is_order(_names(hd)))
    if _moving(cache, i, now, after_s): return ("running" if "in-progress" in L else "in review"), True
    if any(p.get("state") == "OPEN" for p in prs): return "in review", allowed == 0
    return "stuck", allowed == 0

def _open(cache):
    return [i for i in cache.get("open") or [] if is_order(_names(i)) and i.get("number") is not None and _iso(i.get("createdAt"))]

def states(cache, now, after_s=ALARM_S):
    """{issue: state word} of the open orders: running, in review, owner card, chained behind #n, tracker, merged, stuck."""
    return {i["number"]: _state(cache, i, now, after_s)[0] for i in _open(cache)}

def merged_live(n):
    """True when a merged PR of issue n is on GitHub (live: the cache only holds recent PRs)."""
    import ghcache, runner
    with ghcache.live_prs(): return bool(runner.find_pr_merged(n))

def reportable(cache, now, after_s=ALARM_S, allowed=None, asked=None, merged=None):
    """{issue: state word} of the open orders older than 2 h that are NOT in a normal wait. #4361: allowed 0 (governor, no lanes) = none; None = unknown, as before.
    #5369: asked(pr, head) = True when a merge-OK card was asked for that PR head (merge_ok.recorded): a normal wait."""
    out = {}
    for i in sorted(_open(cache), key=lambda i: _iso(i["createdAt"])):
        if now - _iso(i["createdAt"]) <= after_s: continue
        w, quiet = _state(cache, i, now, after_s, allowed, asked)
        if quiet: continue
        due = _due(i)
        if due and now < due[1]:
            # Confirm the merge before alarming on an open live-check wait (#6691: the watchdog passes its kept read).
            if (merged or merged_live)(i["number"]): continue
        out[i["number"]] = w
    return out

def alarm_batch(items):
    """ONE line for a sweep: items = [(issue, state)]."""
    lst = ", ".join(f"#{n} {w}" if w else f"#{n}" for n, w in items)
    return f"OWNER ORDERS open over 2 h and not in a normal wait: {lst}. Check where each is stuck and unblock it. Not for the owner."

def alarm_tick(os_, now, st, send, states=None):
    """send(who, text) -> ONE batched line per sweep to the orchestrator, once per order (st['sent'] = {issue: [who, ...]} is the proof; a failed send is retried).
    `states` = reportable() {issue: state}: only those issues are named (the others wait normally and are not marked sent); None = every overdue order.
    Returns the issue numbers for which a new message went out. `st` is changed in place (the caller saves it)."""
    sent = st.setdefault("sent", {}); out = []
    by = {o["number"]: o for o in os_}
    due = [n for n in overdue(os_, now) if states is None or n in states]
    for who in RECIPIENTS:
        new = [n for n in due if who not in sent.get(str(n), [])]
        if not new: continue
        try: send(who, alarm_batch([(n, (states or {}).get(n)) for n in new]))
        except Exception: continue
        for n in new: sent.setdefault(str(n), []).append(who)
        out += [n for n in new if n not in out]
    return sorted(out)
