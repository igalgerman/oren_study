"""#5717 lean start: every local session loads only the connectors and skill lists it uses.
Kinds: the control roles, owner-task windows, intake windows (their sub-agents inherit the launch flags).
- Connectors: the server's real list (`claude mcp list`) minus what that kind used in its transcripts of the last 30 days: denied at launch.
- Skill lists: program built-ins off by name, and the plugin that repeats the project's mp- skills off, unless the kind needs a skill of it with no copy.
- The watchdog posts first-call tokens (before / after) and missing tool / skill errors on #5717 once, 48 h after (report_tick).
Usage: python3 tools/runner/lean_start.py flags <kind>   -> the launch flags as one shell line (.claude/commands/idea.md)"""
import json, os, re, shutil, statistics, subprocess, sys, time
from pathlib import Path
import usage_entities as U

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
ROOT = HERE.parent.parent
KINDS = ("orchestrator", "inbox", "inspector", "executor", "owner-task", "intake")
KEEP = {"inspector": ("claude_ai_Slack",)}       # the inspector keeps what it needs, used lately or not
WINDOW_S = 30 * 86400
CACHE_S = 12 * 3600
PLUGIN = "mattpocock-skills@claude-plugins-official"
PREFIX = "mattpocock-skills:"
PLUGIN_KINDS = ("intake",)                       # an intake window starts with /grill-me, which only the plugin has
# Not `workflow-authoring`: with it off the first call grew by ~6k tokens (its text moves into the Workflow tool).
BUILTIN_SKILLS = ("claude-api", "code-review", "dataviz", "debug", "deep-research", "design-sync", "doctor", "fewer-permission-prompts", "init",
                  "keybindings-help", "loop", "run", "run-skill-generator", "security-review", "simplify", "update-config", "verify")
REPORT_AFTER_S = 48 * 3600
ISSUE = "5717"
MISSING = ("No such tool available", "Unknown skill:")
SYNC_OFF = ("python3 -c \"import json,pathlib;p=pathlib.Path.home()/'.claude/settings.json';d=json.loads(p.read_text()) if p.exists() else {};"
            "d['syncClaudeAiSkills']=False;p.write_text(json.dumps(d,indent=2))\"")

def parse_mcp_list(text):
    """`claude mcp list` output -> the server names as they appear in tool names (mcp__<name>__...)."""
    names = (re.match(r"^(\S.*?): .+ - \S", l) for l in str(text or "").splitlines())
    return [re.sub(r"[^A-Za-z0-9_-]", "_", m.group(1)) for m in names if m]

def _mcp_list():
    import runner as R
    p = subprocess.run([shutil.which("claude") or "claude", "mcp", "list"], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60, creationflags=R.no_window())
    return p.stdout if p.returncode == 0 else ""

def kind_of(first, known, meta, sid, sessions):
    ent = U.classify_session(first, known, meta.get("title", ""), meta.get("cwd", ""), None, sid, sessions)
    ent = re.sub(r"^(owner-task|intake)-\d+$", r"\1", ent)
    return ent if ent in KINDS else None

def _lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for l in f:
                try: d = json.loads(l)
                except ValueError: continue
                if isinstance(d, dict): yield d
    except OSError: return

def _blocks(d):
    c = (d.get("message") or {}).get("content")
    return [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []

def sessions_of(root, since):
    """-> [(kind, [transcript files: the session and its sub-agents])] of the local sessions touched since `since`."""
    known, ids, out = U.known_prompts(), U.control_session_map(RUNS), []
    for f in Path(root).rglob("*.jsonl"):
        try:
            if f.parent.name == "subagents" or f.stat().st_mtime < since: continue
        except OSError: continue
        first, meta = None, {}
        for d in _lines(f):
            if d.get("type") in ("custom-title", "agent-name"): meta["title"] = d.get("customTitle") or d.get("agentName") or ""
            if isinstance(d.get("cwd"), str): meta.setdefault("cwd", d["cwd"])
            if d.get("type") == "user" and not d.get("isMeta"): first = U._first_text(d.get("message")); break
        kind = kind_of(first or "", known, meta, f.stem, ids)
        if kind: out.append((kind, [f, *(f.parent / f.stem / "subagents").glob("agent-*.jsonl")]))
    return out

def scan(root, since):
    """-> {kind: {"sessions": n, "servers": [used connectors], "plugin": it used a plugin skill that has no project copy}}."""
    out = {}
    for kind, files in sessions_of(root, since):
        k = out.setdefault(kind, {"sessions": 0, "servers": set(), "plugin": False})
        k["sessions"] += 1
        for f in files:
            for d in _lines(f):
                for b in _blocks(d):
                    if b.get("type") != "tool_use": continue
                    name = str(b.get("name") or "")
                    if name.startswith("mcp__"): k["servers"].add(name.split("__")[1])
                    skill = str((b.get("input") or {}).get("skill") or "") if name == "Skill" else ""
                    if skill.startswith(PREFIX) and not (ROOT / ".claude" / "skills" / ("mp-" + skill[len(PREFIX):])).is_dir(): k["plugin"] = True
    return {kind: {**k, "servers": sorted(k["servers"])} for kind, k in out.items()}

def _state(runs):
    try: return json.loads((Path(runs) / "lean_start.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(runs, **kw):
    try:
        Path(runs).mkdir(parents=True, exist_ok=True)
        (Path(runs) / "lean_start.json").write_text(json.dumps({**_state(runs), **kw}), encoding="utf-8")
    except OSError: pass

def _data(runs=None, root=None, mcp_list=None, now=None):
    """The usage per kind and the real connectors, read at most every 12 h (.runs/lean_start.json)."""
    runs, now = runs or RUNS, now or time.time()
    st = _state(runs)
    if st.get("at") and now - st["at"] < CACHE_S: return st
    usage = scan(root or U.projects_root(), now - WINDOW_S)
    try: listed = parse_mcp_list((mcp_list or _mcp_list)())
    except Exception: listed = []
    _save(runs, at=now, usage=usage, connectors=listed)
    return {**st, "at": now, "usage": usage, "connectors": listed}

def unused(kind, **kw):
    """The connectors this kind does not load. No session of it in 30 days = no data: the measured list of #4841, else nothing."""
    import recover
    d = _data(**kw)
    used = d["usage"].get(kind)
    if not used: return list(recover.UNUSED_MCP.get(kind, ()))
    known = [*d["connectors"], *(s for v in recover.UNUSED_MCP.values() for s in v), *(s for v in d["usage"].values() for s in v["servers"])]
    return [s for s in dict.fromkeys(known) if s not in used["servers"] and s not in KEEP.get(kind, ())]

def static_settings(kind, plugin_needed=False):
    """Pure: the --settings keys that keep the unused skill lists out."""
    out = {"skillOverrides": {s: "off" for s in BUILTIN_SKILLS}}
    if kind not in PLUGIN_KINDS and not plugin_needed: out["enabledPlugins"] = {PLUGIN: False}
    return out

def settings(kind, **kw):
    return static_settings(kind, (_data(**kw)["usage"].get(kind) or {}).get("plugin", False))

def lean(kind, **kw):
    """-> {"unused": [...], "settings": {...}} for recover.control_argv. A read error never stops a start: the measured list."""
    try: return {"unused": unused(kind, **kw), "settings": settings(kind, **kw)}
    except Exception as e:
        import recover
        print(f"lean_start: {e!r}: the measured list is used", file=sys.stderr)
        return {"unused": list(recover.UNUSED_MCP.get(kind, ())), "settings": static_settings(kind)}

def _deny(servers):
    return ["--disallowedTools", ",".join("mcp__" + s for s in servers)] if servers else []

def flags(kind, **kw):
    """The argv words for `claude`. --disallowedTools is variadic, so --settings (one value) comes last: the prompt may follow."""
    x = lean(kind, **kw)
    return [*_deny(x["unused"]), "--settings", json.dumps(x["settings"])]

def cli_flags(kind, **kw):
    """One shell line for a command file: the settings go through a file, $(...) does not keep the quotes of JSON."""
    x, runs = lean(kind, **kw), Path(kw.get("runs") or RUNS)
    runs.mkdir(parents=True, exist_ok=True)
    f = runs / f"lean-{kind}.settings.json"
    f.write_text(json.dumps(x["settings"]), encoding="utf-8")
    return " ".join([*_deny(x["unused"]), "--settings", f.resolve().as_posix()])

def report(root, since, now):
    """The comment: median first-call input tokens per kind before / after `since`, and the missing tool / skill errors after it."""
    first, errors = {}, 0
    for kind, files in sessions_of(root, now - WINDOW_S):
        for i, f in enumerate(files):
            seen_first = i > 0                    # first-call tokens: the session's own transcript, not a sub-agent
            for d in _lines(f):
                after = U._ts(d.get("timestamp")) >= since
                if not seen_first and d.get("type") == "assistant":
                    u = (d.get("message") or {}).get("usage") or {}
                    n = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                    if n: first.setdefault((kind, after), []).append(n); seen_first = True
                for b in _blocks(d):
                    if after and b.get("type") == "tool_result" and b.get("is_error"):
                        text = json.dumps(b.get("content"))
                        errors += "<tool_use_error>" in text and any(m in text for m in MISSING)
    def side(kind, after):
        v = first.get((kind, after))
        return f"{int(statistics.median(v))} ({len(v)} sessions)" if v else "no session"
    return "\n".join(["Lean start, 48 h after (from the server's transcripts). First-call input tokens, median:",
                      *(f"- {k}: before {side(k, False)}, after {side(k, True)}" for k in KINDS),
                      f"'No such tool' / 'Unknown skill' errors: {errors}",
                      "Still loaded, only a settings change removes it: the skills synced from the claude.ai account (anthropic-skills and the account's plugins; "
                      f"setting syncClaudeAiSkills). The one command on the server: `{SYNC_OFF}`"])

def report_tick(gh, now=None, runs=None, root=None):
    """Watchdog step: the first tick notes the start; 48 h later ONE comment on #5717. -> True posted, False the post failed, None not due."""
    now, runs = now or time.time(), runs or RUNS
    st = _state(runs)
    if not st.get("since"): _save(runs, since=now); return None
    if st.get("reported") or now - st["since"] < REPORT_AFTER_S: return None
    rc, _ = gh("issue", "comment", ISSUE, "--body", report(root or U.projects_root(), st["since"], now))
    if rc: return False
    _save(runs, reported=now)
    return True

if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "flags" or sys.argv[2] not in KINDS:
        print("usage: python3 tools/runner/lean_start.py flags <" + "|".join(KINDS) + ">", file=sys.stderr); sys.exit(2)
    print(cli_flags(sys.argv[2]))
