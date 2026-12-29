#!/usr/bin/env python3
"""#5674 What the four control sessions use, and why: per role over 24 h, from their transcripts: %/h of the week, model steps, wake-ups with the steps each source took,
mean context per step, restarts, and the commands called most with the size of their output. Counts and names only: no message text, no play data; the rows stay in .runs/.
usage_report.tick saves one row a day (.runs/control_usage.jsonl).
  python3 tools/runner/control_usage.py                              the last 24 h
  python3 tools/runner/control_usage.py --at "2026-12-24 14:25" [--save]   the 24 h before that local time (the transcripts are still there), e.g. the 'before' row
  python3 tools/runner/control_usage.py compare                      the first saved row against the newest"""
import json, os, re, sys, time
from statistics import median
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eta, handoff as H, stats, usage_entities as UE

RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NAME, DAY, TOP = "control_usage.jsonl", 86400, 5

def _text(o):
    """The text of a user line that starts a turn; None for a tool result, a meta line or a sub-agent line."""
    if o.get("type") != "user" or o.get("isMeta") or o.get("isSidechain"): return None
    c = (o.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c): return None
        c = next((b["text"] for b in c if isinstance(b, dict) and isinstance(b.get("text"), str)), None)
    return c if isinstance(c, str) else None

def source(text, o):
    """The name of what woke the session: an alarm rule, a message kind, its own background command, a watchdog line by its issue number, 'owner' or 'other'."""
    text = H.PASTE_RE.sub("", text.lstrip(), count=1).lstrip()
    if H.START_RE.match(text): return "restart"
    if text.startswith("<task-notification"): return "own-background"
    if "ALARM DIGEST (" in text.split("\n", 1)[0]: return "ALARM DIGEST"
    legacy = re.match(r"<hc(?:\s+from=([^ >]+))?[^>]*>\s*", text)
    if legacy: text = text[legacy.end():]
    head = re.match(r"\[([\w-]+)\s*>\s*[\w:-]+(?:\s+([A-Z][A-Z-]*)\b[^\]]*)?\]\s*", text)
    if not legacy and (not head or head[1] == "owner") and H._owner_line(o): return "owner"
    body = text[head.end():] if head else text
    if m := re.search(r"(?m)^Do: .*alarm_do\.py ([A-Z0-9-]+)", body): return m[1]
    if head and head[2] and head[2] != "ALARM": return head[2]
    for prefix, name in (("STUCK ISSUES", "STUCK-LIST"), ("STUCK", "STUCK"),
                         ("WEEK FILL", "WEEK-FILL"), ("DUE REACHED", "DUE-REACHED"),
                         ("DUE IGNORED", "DUE-IGNORED"), ("HANDOFF NOW", "HANDOFF"),
                         ("NOTES", "notes"), ("SOS", "SOS"),
                         ("Context notice", "context notice")):
        if re.match(re.escape(prefix) + r"\b", body, re.I): return name
    if m := re.search(r"WATCHDOG \((#\d+)\)", body): return m[1]
    if re.match(r"(?:(?:NEEDS YOU|FYI):\s*)?#\d+\b", body): return "numbered task"
    if re.match(r"run-\d+:", body): return "runner exit"
    if head: return head[2] or head[1]
    if legacy: return legacy[1] or "terminal"
    return "other"

def command(cmd):
    """The short name of a command: the script (lookup.py), or git / gh with its first word."""
    if m := re.search(r"([\w-]+\.py)\b", cmd): return m[1]
    m = re.search(r"(?:^|&&|;|\|)\s*(git|gh)\s+([a-z-]+)", cmd)
    if m: return f"{m[1]} {m[2]}"
    m = re.match(r"\s*(?:cd\s+\S+\s*&&\s*)?([\w.-]+)", cmd)
    return m[1] if m else "?"

def measure(sessions, since, until):
    """pure: [the transcript objects of one session, oldest first] -> the numbers of the window."""
    steps = ctx = wakes = wake_steps = restarts = 0; src, cmds = {}, {}
    restart_steps, restart_cmds = [], {}
    for objs in sessions:
        cur, seen, ids, first = None, set(), {}, None
        startup = None
        first_prompt = True
        startup_finished = False
        for o in objs:
            ts = UE._ts(o.get("timestamp")); inside = since <= ts <= until
            if (t := _text(o)) is not None:
                if startup and (inside or startup_finished):
                    restart_steps.append(startup)
                startup = None
                cur = source(t, o)
                if first_prompt and cur == "restart" and inside:
                    startup = 0
                first_prompt = False
                if inside:
                    src.setdefault(cur, {"n": 0, "steps": 0})["n"] += 1; wakes += cur != "owner"
                continue
            c = (o.get("message") or {}).get("content"); blocks = [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []
            if o.get("type") == "user" and inside:
                for b in blocks:
                    if b.get("type") == "tool_result" and b.get("tool_use_id") in ids:
                        k, at_start = ids[b["tool_use_id"]]
                        x = b.get("content")
                        size = len(x) if isinstance(x, str) else sum(len(y.get("text") or "") for y in x or [] if isinstance(y, dict))
                        cmds[k]["chars"] += size
                        if at_start: restart_cmds[k]["chars"] += size
            if o.get("type") != "assistant" or o.get("isSidechain"): continue
            if first is None: first = ts; restarts += inside
            if not inside: continue
            if startup is not None and (o.get("message") or {}).get("stop_reason") == "end_turn":
                startup_finished = True
            for b in blocks:
                if b.get("type") != "tool_use" or b.get("id") in ids: continue
                args = b.get("input") or {}
                if isinstance(args.get("command"), str):
                    k = command(args["command"])
                elif startup is not None and b.get("name") == "Read" and isinstance(args.get("file_path"), str):
                    filename = re.split(r"[/\\]", args["file_path"])[-1]
                    k = "Read " + filename
                else:
                    continue
                ids[b["id"]] = (k, startup is not None)
                cmds.setdefault(k, {"n": 0, "chars": 0})["n"] += 1
                if startup is not None:
                    restart_cmds.setdefault(k, {"n": 0, "chars": 0})["n"] += 1
            mid = (o.get("message") or {}).get("id")
            if mid is not None and mid in seen: continue      # one model step is written as several lines
            seen.add(mid); steps += 1; ctx += UE.cache_parts((o.get("message") or {}).get("usage"))[1]
            if startup is not None:
                startup += 1
            if cur is not None:
                src.setdefault(cur, {"n": 0, "steps": 0})["steps"] += 1; wake_steps += cur != "owner"
        # Completed turns with no later prompt can still have an explicit end_turn.
        if startup and startup_finished:
            restart_steps.append(startup)
    return {"restart_turn": {"n": len(restart_steps), "median_steps": median(restart_steps) if restart_steps else None,
                             "commands": restart_cmds},
            "steps": steps, "wakes": wakes, "steps_per_wake": round(wake_steps / wakes, 1) if wakes else None, "avg_ctx": round(ctx / steps) if steps else 0,
            "restarts": restarts, "sources": src, "commands": cmds}

def rates(rows, hist, since, until):
    """pure: usage rows + week meter samples -> {role: %/h of the week} (a role's sub-agents count as its own); None without a meter reading."""
    units = lambda r: r["tokens"] * (1.0 if r.get("proxy") else UE.weight(r["model"]))
    rows = [r for r in rows if since <= r.get("ts", 0) <= until]; tot = sum(map(units, rows))
    hours = (until - since) / 3600
    wk = UE.week_burn([h for h in hist if h.get("at", 0) <= until], until, hours)
    return {role: None if wk is None or not tot else sum(units(r) for r in rows if str(r["entity"]).split("/")[0] == role) / tot * wk / hours for role in UE.CONTROL}

def merges_h(events, since, until):
    """pure: tasks merged per hour in the window; None with no events at all."""
    return round(sum(since < t <= until for t in eta.merged_events(e for e in events if e.get("ts", 0) <= until).values()) / ((until - since) / 3600), 2) if events else None

def _sessions(since):
    """-> {role: [[objects] per session]} of the control transcripts changed since then."""
    known, sess, out = UE.known_prompts(), UE.control_session_map(), {r: [] for r in UE.CONTROL}
    for f in UE.projects_root().rglob("*.jsonl"):
        try:
            if f.parent.name == "subagents" or f.stat().st_mtime < since: continue
        except OSError: continue
        role = sess.get(f.stem)
        if not role:
            first, _, meta = UE.parse_meta(f); role = UE.classify_session(first, known, meta["title"], meta["cwd"], None, f.stem, sess)
        if role not in out: continue
        objs = []
        with open(f, encoding="utf-8", errors="replace") as fh:
            for l in fh:
                try: o = json.loads(l)
                except ValueError: continue
                if isinstance(o, dict): objs.append(o)
        out[role].append(objs)
    return out

def collect(now=None):
    now = time.time() if now is None else now; since = now - DAY
    r = rates(UE.raw_rows(since), UE._jsonl("usage_hist.jsonl"), since, now)
    return {"at": round(now), "merges_h": merges_h(stats.read_events(RUNS / "stats.jsonl"), since, now), "roles": {role: {**measure(s, since, now), "pct_h": r[role]} for role, s in _sessions(since).items()}}

def save(rec, runs=None):
    """One line per saved window: only the biggest causes are kept."""
    top = lambda d, k: dict(sorted(d.items(), key=lambda kv: -kv[1][k])[:2 * TOP])
    rec = {**rec, "roles": {r: {**m, "sources": top(m["sources"], "steps"), "commands": top(m["commands"], "n")} for r, m in rec["roles"].items()}}
    p = Path(runs or RUNS); p.mkdir(parents=True, exist_ok=True)
    with open(p / NAME, "a", encoding="utf-8", newline="\n") as f: f.write(json.dumps(rec) + "\n")

def _f(v): return "unknown" if v is None else f"{v:.2f}" if isinstance(v, float) and v < 1 else f"{v}"

def text(rec):
    L = [f"control sessions, 24 h to {time.strftime('%Y-%m-%d %H:%M', time.localtime(rec['at']))} | merges per hour {_f(rec.get('merges_h'))}"]
    for role, m in rec["roles"].items():
        L.append(f"{role}: {_f(m['pct_h'])} %/h | {m['steps']} steps, {m['wakes']} wake-ups ({_f(m['steps_per_wake'])} steps each), context {m['avg_ctx'] // 1000}k per step, {m['restarts']} starts")
        if r := m.get("restart_turn"):
            L.append(f"  restart first turn: {_f(r['median_steps'])} median steps ({r['n']} complete)")
            if r["commands"]:
                L.append("  restart commands: " + ", ".join(f"{k} {v['n']} ({v['chars']} output chars)" for k, v in sorted(r["commands"].items(), key=lambda kv: -kv[1]["n"])[:TOP]))
        if role == "orchestrator" and m["pct_h"] is not None:
            L.append(f"  orchestrator share: {m['pct_h'] * 24:.3f}% of the week per 24 h")
        if m["sources"]: L.append("  woken by: " + ", ".join(f"{k} {v['n']} ({v['steps']} steps)" for k, v in sorted(m["sources"].items(), key=lambda kv: -kv[1]["steps"])[:TOP]))
        if m["commands"]: L.append("  commands: " + ", ".join(f"{k} {v['n']} ({v['chars'] / v['n'] / 1000:.1f}k chars each)" for k, v in sorted(m["commands"].items(), key=lambda kv: -kv[1]["n"])[:TOP]))
    return "\n".join(L)

def compare(runs=None):
    """The oldest saved window against the newest, per role."""
    rows = []
    try: lines = (Path(runs or RUNS) / NAME).read_text(encoding="utf-8").splitlines()
    except OSError: lines = []
    for l in lines:      # a half-written line is skipped
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and isinstance(r.get("at"), (int, float)) and isinstance(r.get("roles"), dict): rows.append(r)
    rows.sort(key=lambda r: r["at"])
    if len(rows) < 2: return "fewer than two saved windows: nothing to compare yet"
    a, b = rows[0], rows[-1]; day = lambda r: time.strftime("%Y-%m-%d %H:%M", time.localtime(r["at"]))
    L = [f"control sessions, 24 h to {day(a)} -> 24 h to {day(b)}", f"merges per hour {_f(a.get('merges_h'))} -> {_f(b.get('merges_h'))}"]
    for role in b["roles"]:
        x, y = a["roles"].get(role) or {}, b["roles"][role]
        L.append(f"{role}: " + ", ".join(f"{name} {_f(x.get(k))} -> {_f(y.get(k))}" for k, name in (("pct_h", "%/h"), ("steps", "steps"), ("wakes", "wake-ups"), ("steps_per_wake", "steps per wake-up"), ("avg_ctx", "context"), ("restarts", "starts"))))
    return "\n".join(L)

def main(argv):
    if argv == ["compare"]: print(compare()); return 0
    keep = "--save" in argv; argv = [a for a in argv if a != "--save"]; now = None
    if len(argv) == 2 and argv[0] == "--at":
        try: now = time.mktime(time.strptime(argv[1], "%Y-%m-%d %H:%M")); argv = []
        except ValueError: pass
    if argv: print(__doc__, file=sys.stderr); return 2
    rec = collect(now)
    if keep: save(rec)
    print(text(rec)); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
