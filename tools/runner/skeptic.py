"""#4344 part 2A (design sections 5 and 6.1): the skeptic. ONE short model call (Sonnet, medium effort, NO tools, a no-tools call pattern) asks three
questions of every new issue: 1 needed? 2 conflict, repeat or undo? 3 improves something measurable? plus the READY tick: can "done" be checked as written?
It answers ONE line per issue, PASS or FLAG, into `.runs/skeptic_log.jsonl` (with the fingerprint), and changes nothing else. There is no ASK and NO owner card,
question or message: this module never imports an owner channel. A flag on the owner's own task carries OWNER, the task is never held, and its worker gets one hint line.
- facts(issue, world, now): the script's own candidates (twins, conflicts, recent merges: at most 5) and signals (size, clarity, evidence, tags) = free, zero tokens.
- tick(now, runs, ...): the watchdog step. All new issues of one tick share ONE call; an owner order gets its own call at once. Call limit 60 s. Bad output = no line.
  Never raises. A dead model or a dead watchdog delays nothing: start_gate.py ends every hold by the clock.
- Guards by script: over 20 percent of a day's new issues with no line = ONE alarm (inspector); a flag rate over 30 percent for 3 days cuts the skeptic to owner orders and
  script-flagged issues (`narrow`, 7 days); over 20 percent of 20 owner orders doubtful = owner orders flagged only on script-found conflicts (task_class.owner_flags_narrowed).
- Switch: flag `skeptic` (off | on), lands `off`. Hands-off tasks get no call and no flag."""
import difflib, hashlib, json, os, re, shutil, subprocess, sys, time
import model_pins
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hygiene_flags as HF
import task_class as TC

MODEL, EFFORT, TIMEOUT_S = "sonnet", "medium", 60
LOG, STATE = "skeptic_log.jsonl", "skeptic_state.json"
MAX_CAND, MAX_PER_CALL, NEW_WINDOW_S = 5, 12, 2 * 3600
CODES = ("Q1", "Q2", "Q3", "READY", "SIZE", "TAGS")
DOUBT_CODES = ("Q1", "Q2", "Q3")                    # a doubt (not needed / repeats or undoes / no gain), as against unclear or too big (READY, SIZE) = his class (b)
NO_LINE_SHARE, NO_LINE_MIN = 0.20, 5
FLAG_SHARE, FLAG_DAYS, FLAG_MIN, NARROW_DAYS = 0.30, 3, 5, 7
TWIN = 0.82
MAX_POINTS = 7
DAY = 86400
RUN = subprocess.run                                 # tests swap in a fake claude
VAGUE = re.compile(r"works? well|looks? (?:good|nice|right)|feels? (?:good|right|fast)|\bnice\b|\bproperly\b|\bbetter\b(?! than)", re.I)
PHONE = re.compile(r"\b(?:on|from) (?:the|a|his|her|my) (?:real )?(?:phone|tablet|device)\b|\breal device\b|\blive proof\b|\bphone proof\b", re.I)
EVIDENCE = re.compile(r"#\d+|\b\d+(?:\.\d+)?\s*(?:%|x|times|min|minutes|hours|h|s|ms|issues|runs|failures|days)\b|incident|alarm|alert", re.I)
LINE = re.compile(r"^\s*(PASS|FLAG)\s+task\s+#?(\d+)\s*(?:(Q[123]|READY|SIZE|TAGS)\b)?\s*(OWNER\b)?\s*:?\s*(.*)$", re.I)
SKIP_LABELS = {"rolling-list", "standing", "retro-standing", "canary", "ai-observer", "health"}   # their own scripts own them (design 4.5, left alone)

def _runs(runs=None):
    if runs: return Path(runs)
    import runner as R
    return R.RUNS

def _names(labels): return sorted({(l.get("name") if isinstance(l, dict) else l) for l in labels or [] if l})
def _read(p, default):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default
def _write(p, d):
    try: Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass
def _scrub(t, n=240):
    try:
        import scrub; t = scrub.scrub(str(t or ""))
    except Exception: t = str(t or "")
    return " ".join(t.split())[:n]
def _day(now): return __import__("israel_time").day(now)

# ---------- the world: what the script knows (no gh; the shared GitHub cache) ----------
def world_from_cache(cache, now, days=14):
    """-> {"open": [...], "closed": [...14 d], "merged": [...14 d], "prs_open": [...], "fingerprint": fn(issue)} from the ghcache dict (as world_map does)."""
    import world_map as WM
    c = cache or {}; ep = WM._ep
    opn = [i for i in c.get("open") or [] if isinstance(i, dict)]
    clo = [i for i in c.get("closed") or [] if isinstance(i, dict) and ep(i.get("closedAt")) >= now - days * DAY]
    state = {i["number"]: "open" for i in opn}; state.update({i["number"]: "closed" for i in clo})
    prs = WM.all_prs(c); merged = WM.merged_prs(c); by_issue = {}
    for r, p in prs:
        n = WM._pr_issue(p)
        if n: by_issue.setdefault(n, []).append((r, p))
    files = lambda p: [f.get("path") for f in p.get("files") or [] if isinstance(f, dict)]
    row = lambda i: {"number": i["number"], "title": i.get("title") or "", "files": WM.files_named(i.get("body")), "labels": _names(i.get("labels"))}
    return {"open": [row(i) for i in opn], "closed": [row(i) for i in clo],
            "merged": [{"number": p.get("number"), "title": p.get("title") or "", "files": files(p)} for _, p in merged if ep(p.get("mergedAt")) >= now - days * DAY],
            "prs_open": [{"number": p.get("number"), "title": p.get("title") or "", "files": files(p)} for _, p in prs if p.get("state") == "OPEN"],
            "fingerprint": lambda i: WM.fingerprint(i, lambda n: state.get(n, "?"), by_issue.get(i["number"], []), merged)}

# ---------- script facts (free) ----------
def _norm(t): return re.sub(r"[^a-z0-9 ]+", " ", str(t or "").lower()).split()
def _sim(a, b):
    a, b = _norm(a), _norm(b)
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0

def points(body):
    """Acceptance points: list lines under `## Acceptance` (to the next heading or `Out of scope`)."""
    out, on = [], False
    for l in (body or "").splitlines():
        if l.strip().lower().startswith("## acceptance"): on = True; continue
        if on and (l.startswith("#") or l.strip().lower().startswith("out of scope")): break
        if on and re.match(r"\s*(?:-|\*|\d+[.)])\s+\S", l): out.append(l.strip())
    return out

def facts(issue, world, now=None):
    """-> {candidates (at most 5: twins first, then conflicts, then recent merges), signals {...}, script_flags [(code, text)]}. Pure."""
    n, title, body = issue["number"], issue.get("title") or "", issue.get("body") or ""
    import world_map as WM
    mine = set(WM.files_named(body)); cand = []
    twins = [(round(_sim(title, o["title"]), 2), o) for o in (world.get("open") or []) + (world.get("closed") or []) if o["number"] != n]
    for s, o in sorted(twins, key=lambda x: -x[0]):
        if s >= TWIN: cand.append({"kind": "twin", "ref": f"#{o['number']}", "title": o["title"][:100], "why": f"title {int(s * 100)} percent alike"})
    for o in (world.get("open") or []) + (world.get("prs_open") or []):
        if o["number"] != n and mine & set(o.get("files") or []) and not any(c["ref"] == f"#{o['number']}" for c in cand):
            cand.append({"kind": "conflict", "ref": f"#{o['number']}", "title": o["title"][:100], "why": "names the same files: " + ", ".join(sorted(mine & set(o["files"]))[:2])})
    for o in world.get("merged") or []:
        if mine and mine & set(o.get("files") or []): cand.append({"kind": "merge", "ref": f"PR #{o['number']}", "title": o["title"][:100], "why": "merged in the last 14 days on the same files"})
    cand = cand[:MAX_CAND]
    pts = points(body); names = _names(issue.get("labels")); group = TC.classify(issue)
    sig = {"points": len(pts), "has_acceptance": bool(pts) or "## acceptance" in body.lower(), "vague": bool(VAGUE.search("\n".join(pts))), "phone": bool(PHONE.search("\n".join(pts))),
           "projects": len({f.split("/")[0] for f in mine if "/" in f}), "evidence": bool(EVIDENCE.search(title + "\n" + body)),
           "creator": next((x[8:] for x in names if x.startswith("creator:")), ""), "group": group,
           "tags_missing": [w for w, ok in (("lane", bool({"core", "pack", "review"} & set(names))),) if not ok]}
    sf = []
    if any(c["kind"] == "twin" for c in cand): sf.append(("Q2", "repeats " + next(c["ref"] for c in cand if c["kind"] == "twin") + " (near-same title)"))
    if (world.get("still_true") or {}).get(n) is False: sf.append(("Q1", "the condition it reports is gone (the alarm is no longer raised)"))
    if not sig["has_acceptance"] or sig["vague"] or sig["phone"]: sf.append(("READY", "no checkable Acceptance (" + ("none written" if not sig["has_acceptance"] else "a vague or phone-proof point") + ")"))
    if sig["points"] > MAX_POINTS or sig["projects"] > 1: sf.append(("SIZE", f"{sig['points']} points, {sig['projects']} projects"))
    if sig["tags_missing"]: sf.append(("TAGS", "missing " + ", ".join(sig["tags_missing"])))
    return {"candidates": cand, "signals": sig, "script_flags": sf}

def _still_true(cache, now, runs):
    """{issue: False} for a new alarm-text issue whose alarm is no longer raised (still_true.py "alarm-text" over alarm_text.alarm_active). Anything unreadable = no entry."""
    out = {}
    try:
        import alarm_text as AT, still_true as ST
        for i in cache.get("open") or []:
            if isinstance(i, dict) and AT.rule_in(i.get("title")):      # only an issue that names its alarm rule: "Seen on day X" alone cannot be checked
                act = AT.alarm_active(i.get("title"), now)
                if act is not None and ST.check("alarm-text", {"active": act}) is False: out[i["number"]] = False
    except Exception: pass
    return out

# ---------- the call ----------
def prompt(items):
    """items: [(issue, facts)] -> the one prompt text. Titles and the first 1200 chars of each body; no tools, so no search: the script's candidates are all it gets."""
    head = ("You are the skeptic of this repository's task factory: ONE short look, no tools, no long analysis. For EACH task below answer ONE line.\n"
            "Questions: 1 Is it needed (what happens if we do not do it)? 2 Does it conflict with, repeat or undo another open or merged task? 3 Does it improve something measurable (name it)? "
            "READY: can \"done\" be checked as written? A clear small task passes with one line of evidence: that is the normal case.\n"
            "Answer format, one line per task, nothing else:\n"
            "PASS task 1234: needed (alarm X fired 3 times); no twin; better: fewer false alarms; done is checkable.\n"
            "FLAG task 1235 Q2: repeats open task #77 (same file, same goal).      (codes: Q1 Q2 Q3 READY SIZE TAGS; add OWNER after the code on an owner's order)\n"
            "A doubt on an owner's order that has a safe, reversible reading is NOT a flag: PASS it and add `ASSUMED: <the reading you took>`.\n"
            "Never ask the owner anything; there is no ASK answer.\n\n")
    out = []
    for i, f in items:
        s = f["signals"]
        out.append(f"--- task {i['number']} ({s['group']}, creator {s['creator'] or '?'}) ---\nTitle: {_scrub(i.get('title'), 160)}\n{_scrub((i.get('body') or '')[:1200], 1200)}\n"
                   f"Script facts: points {s['points']}, evidence named {s['evidence']}, candidates: " + (json.dumps(f["candidates"], ensure_ascii=False) if f["candidates"] else "none"))
    return head + "\n".join(out)

def command():
    return model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", MODEL, "--effort", EFFORT, "--output-format", "json", "--no-session-persistence", "--tools", ""])

def ask(text):
    """-> (ok, reply text or the error). One headless call, 60 s; logged per caller (headless_starts.jsonl) and its usage in usage_headless.jsonl."""
    import usage_entities as UE, runner as R
    UE.log_start("skeptic", MODEL)
    try: p = RUN(command(), input=text, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S, creationflags=R.no_window())
    except subprocess.TimeoutExpired: return False, f"timeout after {TIMEOUT_S} s"
    except OSError as e: return False, f"could not start claude: {e!r}"
    if p.returncode: return False, f"claude exit {p.returncode}"
    return True, UE.unwrap(p.stdout or "", "skeptic", MODEL)

def parse(out, numbers):
    """Pure: the reply -> {issue: {"result": PASS|FLAG, "code", "owner", "text"}}. A line for a task not asked, a FLAG with no known code, a second line for one task: no line.
    A bad or empty reply gives {}: bad output means no line (the issue just starts as today)."""
    res = {}
    for l in (out or "").splitlines():
        m = LINE.match(l)
        if not m: continue
        verb, n, code, owner, text = m.group(1).upper(), int(m.group(2)), (m.group(3) or "").upper(), bool(m.group(4)), m.group(5).strip()
        if n not in numbers or n in res: continue
        if verb == "FLAG" and code not in CODES: continue
        res[n] = {"result": verb, "code": code if verb == "FLAG" else "", "owner": owner, "text": _scrub(text)}
    return res

# ---------- decide one line: the model's answer + the script's own flags ----------
def decide(issue, f, model, narrowed=False):
    """-> the log entry fields for one issue. Script-found flags win over a PASS of the model (a near twin is a near twin). A hands-off task never gets here.
    narrowed (too many doubts on his orders): an owner order is flagged only on a script-found conflict; the model's own doubt becomes a PASS."""
    g, sf = f["signals"]["group"], f["script_flags"]
    hard = [x for x in sf if x[0] in ("Q1", "Q2")]                                  # script-found conflicts
    if narrowed and g == "owner": sf = hard
    if sf: code, text = sf[0]; src = "script" if not model or model["result"] == "PASS" else "both"
    elif model and model["result"] == "FLAG" and not (narrowed and g == "owner"): code, text, src = model["code"], model["text"], "model"
    elif model: return {"result": "PASS", "code": "", "text": model["text"], "source": "model", "owner": g == "owner", "doubtful": False,
                        "assumed": model["text"].split("ASSUMED:", 1)[1].strip() if "ASSUMED:" in model["text"] and g == "owner" else ""}
    else: return None
    return {"result": "FLAG", "code": code, "text": _scrub(text), "source": src, "owner": g == "owner", "doubtful": g == "owner" and code in DOUBT_CODES, "assumed": ""}

def log_path(runs=None): return _runs(runs) / LOG
def read_log(runs=None, since=0):
    out = []
    try:
        for l in log_path(runs).read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and d.get("ts", 0) >= since: out.append(d)
    except OSError: pass
    return out

def _append(runs, d):
    try:
        p = log_path(runs); p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh: fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        return True
    except OSError: return False

def line_for(n, runs=None, lines=None):
    """The newest skeptic line of issue n, or None. The start gate asks this to end its 5 minute hold."""
    best = None
    for d in (read_log(runs) if lines is None else lines):
        if d.get("issue") == n and (best is None or d.get("ts", 0) >= best.get("ts", 0)): best = d
    return best

def hint_for(n, runs=None, lines=None):
    """The ONE hint line a worker gets (prompt hook): a FLAG on an owner's or a careful task. '' for anything else."""
    d = line_for(n, runs, lines)
    if not d or d.get("result") != "FLAG": return ""
    return TC.flag_line(d.get("group", ""), d.get("code", ""), d.get("text", ""))

# ---------- the watchdog step ----------
def eligible(issue, now, force=False):
    """New (inside the window; force = the start gate asked for a second look, design 6.2 layer B), open, not a list or standing issue, not hands-off. -> group or ''."""
    if _names(issue.get("labels")) and set(_names(issue.get("labels"))) & SKIP_LABELS: return ""
    try:
        import world_map; made = world_map._ep(issue.get("createdAt"))
    except Exception: return ""
    if not made or (now - made > NEW_WINDOW_S and not force): return ""
    g = TC.classify(issue)
    return "" if g == "hands-off" else g

def tick(now, runs=None, *, ask_fn=None, cache=None, mode=None, comment=None, send=None, log=None):
    """The watchdog step. -> {"calls", "lines", "ok"} or None. Never raises. comment(n, text) posts the line on an owner's order (a GitHub comment, no owner message);
    send(subject, text) is the HYGIENE alarm to the inspector. Skipped under OREN_TEST unless `cache` is given."""
    try:
        mode = HF.state("skeptic") if mode is None else mode
        if mode == "off" or (cache is None and os.environ.get("OREN_TEST")): return None
        runs = _runs(runs); ask_fn = ask_fn or ask
        lad_narrow = False
        try:                                                                                 # #4345 design 9.4: over the daily ceiling every model part is off; the ladder may cut the skeptic
            import groom, groom_ladder
            if groom.model_parts_off(now): return None
            lv = groom_ladder.level(groom_ladder.load(runs), "skeptic")
            if lv == "off": return None
            lad_narrow = lv == "narrow"
        except Exception: pass
        if cache is None:
            import ghcache; cache = ghcache.load()
        if not cache: return None
        world = world_from_cache(cache, now); st = _read(runs / STATE, {})
        world["still_true"] = _still_true(cache, now, runs)
        narrow = now < st.get("narrow_until", 0) or lad_narrow
        owner_lines = [d for d in read_log(runs, now - 14 * DAY) if d.get("group") == "owner"]
        narrowed = TC.owner_flags_narrowed(owner_lines)
        recheck = set(_read(runs / "skeptic_recheck.json", []))                              # the start gate: the facts changed since the last line (layer B)
        have = {d.get("issue") for d in read_log(runs, now - DAY)} - recheck
        todo = []
        for i in [x for x in cache.get("open") or [] if isinstance(x, dict) and x.get("number") not in have]:
            g = eligible(i, now, i["number"] in recheck)
            if not g: continue
            f = facts({**i, "labels": _names(i.get("labels"))}, world, now)
            if narrow and g != "owner" and not f["script_flags"]: continue            # cut back by itself: owner orders and script-flagged issues only
            todo.append((g, i, f))
        calls = [[t] for t in todo if t[0] == "owner"]                                   # an owner order gets its own call at once
        rest = [t for t in todo if t[0] != "owner"]
        calls += [rest[k:k + MAX_PER_CALL] for k in range(0, len(rest), MAX_PER_CALL)]  # every other new issue of this tick shares one call
        out = {"calls": 0, "lines": 0, "ok": 0}
        if recheck: _write(runs / "skeptic_recheck.json", [])
        for grp in calls:
            items = [({**i, "labels": _names(i.get("labels"))}, f) for _, i, f in grp]
            t0 = time.time(); ok, text = ask_fn(prompt(items)); secs = round(time.time() - t0, 1)
            got = parse(text, {i["number"] for i, _ in items}) if ok else {}
            _append(runs, {"ts": now, "call": True, "n": len(items), "ok": bool(ok and got), "secs": secs, "owner": grp[0][0] == "owner"}); out["calls"] += 1
            for g, i, f in grp:
                d = decide({**i, "labels": _names(i.get("labels"))}, f, got.get(i["number"]), narrowed)
                if d is None: continue                                                    # no line from the model and no script flag: bad output means no line
                fp = world["fingerprint"](i)
                _append(runs, {"ts": now, "issue": i["number"], "group": g, "fp": fp, "creator": f["signals"]["creator"], **d}); out["lines"] += 1
                out["ok"] += d["result"] == "PASS"
                if g == "owner" and comment:                                              # an owner order: also ONE comment on the issue (no owner message, no hold)
                    try: comment(i["number"], "(skeptic) " + f"{d['result']} task {i['number']}" + (f" {d['code']} OWNER" if d["result"] == "FLAG" else "") + ": " + d["text"] +
                                              (f"\n{TC.assumed_line(d['assumed'])}" if d.get("assumed") else ""))
                    except Exception: pass
                if d.get("assumed"):
                    try:
                        import hygiene_log; hygiene_log.log_action("label", i["number"], "skeptic", TC.assumed_line(d["assumed"]), undo={"remove": "ASSUMED line"}, now=now, owner_task=True, title=i.get("title") or "")
                    except Exception: pass
        _guards(now, runs, st, send, cache)                                                  # after the calls: a line given in this tick is no missing line
        return out
    except Exception as e:
        try: (log or (lambda s: None))(f"skeptic tick failed: {e!r}")
        except Exception: pass
        return None

def _guards(now, runs, st, send, cache):
    """The two automatic rules of part 2A. Both by script, both once; state in .runs/skeptic_state.json."""
    day = _day(now); lines = read_log(runs, now - 4 * DAY); since = st.setdefault("since", now)       # issues from before the skeptic was first run are no missing line
    # 1. over 20 percent of a day's new issues with no line: ONE alarm a day
    if st.get("no_line_day") != day and send:
        ep = __import__("world_map")._ep
        new = [i for i in cache.get("open") or [] if isinstance(i, dict) and 600 < now - (ep(i.get("createdAt")) or now) <= DAY and ep(i.get("createdAt")) >= since]     # a line is due within 10 minutes
        elig = [i for i in new if TC.classify(i) != "hands-off" and not (set(_names(i.get("labels"))) & SKIP_LABELS)]
        seen = {d.get("issue") for d in lines if d.get("issue")}
        miss = [i for i in elig if i["number"] not in seen]
        if len(elig) >= NO_LINE_MIN and len(miss) / len(elig) > NO_LINE_SHARE and now >= st.get("narrow_until", 0):
            st["no_line_day"] = day
            send("skeptic-no-line", f"HYGIENE: {len(miss)} of {len(elig)} new issues of the last day have no skeptic line (limit 20 percent). Owner: inspector. Action: read .runs/skeptic_log.jsonl and the claude calls of `skeptic` in headless_starts.jsonl.")
    # 2. a flag rate over 30 percent for 3 days: the skeptic is cut to owner orders and script-flagged issues for 7 days
    if now >= st.get("narrow_until", 0) and st.get("rate_day") != day:
        st["rate_day"] = day; rates = []
        for k in range(1, FLAG_DAYS + 1):
            ds = [d for d in lines if d.get("issue") and _day(d["ts"]) == _day(now - k * DAY)]
            rates.append(sum(d["result"] == "FLAG" for d in ds) / len(ds) if len(ds) >= FLAG_MIN else None)
        if all(r is not None and r > FLAG_SHARE for r in rates): st["narrow_until"] = now + NARROW_DAYS * DAY; st["narrow_since"] = now
    _write(runs / STATE, st)

def mode_now(now, runs=None):
    """'off' | 'full' | 'narrow' (for the HYGIENE line and the tests)."""
    if HF.state("skeptic") == "off": return "off"
    return "narrow" if now < _read(_runs(runs) / STATE, {}).get("narrow_until", 0) else "full"

def note(now=None, runs=None):
    """The skeptic part of the nightly HYGIENE line (design 9.5 + part 2A): calls, tokens, pass and flag counts, flags on the owner's tasks. '' when it never ran."""
    now = time.time() if now is None else now; runs = _runs(runs)
    ls = read_log(runs, now - DAY); calls = [d for d in ls if d.get("call")]; res = [d for d in ls if d.get("issue")]
    if not calls and not res and HF.state("skeptic") == "off": return ""
    try:
        import usage_entities as UE
        tok = sum(int(r.get("tokens") or 0) for r in UE.headless_rows(now - DAY) if r.get("entity") == "skeptic")
    except Exception: tok = None
    s = f"skeptic {mode_now(now, runs)}: {len(calls)} calls, " + ("no token data" if tok is None else f"{tok / 1000:.0f}k tokens") + \
        f", {sum(d['result'] == 'PASS' for d in res)} pass, {sum(d['result'] == 'FLAG' for d in res)} flag, {sum(d['result'] == 'FLAG' and d.get('group') == 'owner' for d in res)} flags on owner tasks"
    if TC.owner_flags_narrowed([d for d in read_log(runs, now - 14 * DAY) if d.get("group") == "owner"]): s += ", owner orders flagged only on script-found conflicts"
    return " | " + s
