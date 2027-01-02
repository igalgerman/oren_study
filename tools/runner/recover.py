"""Recover (#140): `pythonw recover.py` runs at Windows logon (Task Scheduler task, installed once by `tools/recover.cmd --install`; #1861: no console window);
on Linux the user timer factory-recover runs it 1 minute after the machine starts (#5317, linux_units.py; `tools/recover.sh --install`).
The WHOLE recovery after a restart (planned freeze #139, or a crash), in order:
  1. clears stale .runs/*.lock files (dead pid, or taken before this boot), starts Herdr if it is not running
  2. removes finished terminals left by the restart (by address, never by name)
  3. layout (#5510): a session that show_sessions lists (default: the inspector) is a tab, in control_space (workers: herdr_space); the rest run in the background
  4. starts orchestrator, inbox, inspector, executor when missing (same commands as the watchdog's restart check, CONTROL below)
  5. every open in-progress issue (local or cloud) whose runner is dead: a half-done merge in its worktree is reset to the pushed branch,
     in-progress is removed (ready-for-agent kept/added) so the runner restarts it; .runs/frozen is removed first
  6. starts the watchdog when missing (it starts the runner passes), then reports in ONE issue comment (recover_issue) and to the orchestrator
Also (#27, also with --open): herdr's sound setting from sounds.py (blocked and done sound different).
Usage: python recover.py [--install [--write-only] | --remove | --open]   (--open = tools/orchestrator.cmd / .sh, #25: steps 1-4 + watchdog only;
  Linux only: --write-only writes the timer without switching it on, --remove takes it away)"""
import no_lane as NL
import fnmatch, json, os, re, shutil, sys, time, uuid
import repos, localcfg, linux_units as LU   # #1837, #5317
import model_pins
import lean_start   # #5717
from pathlib import Path

TASK = "Oren recover"
UNIT = "factory-recover"       # #5317: its Linux name
LAUNCHER = "tools\\recover.cmd" if os.name == "nt" else "tools/recover.sh"
CONTROL = ("orchestrator", "inbox", "inspector", "executor")    # the 4 Claude sessions of the factory, started in this order
FREE_RULE = (" FREE TO TALK (#3205, standing rule): answer any message within 2 minutes; scans, fixes and checks run in background sub-agents "
             "(docs/agents/free-to-talk.md).")
INBOX_PROMPT = ("You are the INBOX of the Oren game multi-agent system (repo " + repos.INFRA + "). Read CLAUDE.md and FLOW.md. "
                "The owner talks to you: a new idea -> /idea, a clear task -> /task, a bug -> /bug, a status question -> /status. "
                "Write every new issue the way docs/agents/skills/writing-for-agents.md says. Set both the model: and the effort: label on every new issue from the table in docs/agents/models.md (you decide, the owner can override), and write the estimate as one line `Size: ~N lines` in the body, split a task estimated above ~150 lines, with two unrelated goals, or more than 10 files (tools/runner/split_plan.py, #4340; when only the first part is shared, put it first and add --after-first so the rest runs in parallel) or a batch of more than 5 items first. "
                "Every issue gets exactly one project tag, a label area:<key> with a key from [mission.areas] in tools/runner/config.toml (console, panel, 3-repos, factory, dot, credit, game), and, when that project has sub-projects in [mission.subs.<key>] there (panel has none), exactly one sub-project label sub:<slug> from that table; file.py picks both from the paths and title, pass --area and --sub to set them and fix a wrong one. On EVERY new task also check whether a new project or sub-project is needed (owner standing rule, 13 Dec): if so, propose it to the owner as an owner question (python3 tools/file.py question ... --keep judgment) and give the issue the closest existing one meanwhile. Never create a project, a sub-project or an area: or sub: label on your own: only after his OK. Every issue body you write or triage also gets one line of its own: שם בעברית: <short Hebrew title in plain words> (the panel shows it to the owner; write it exactly with that start; never the kid's name). "
                "Follow the mp-triage skill (the project skill, .claude/skills/mp-triage) on every new issue (#29): duplicate check per CLAUDE.md, labels per docs/agents/triage-labels.md, "
                "P-level, an Acceptance list, one lane label, Blocked by lines. If the title or body says 'every' or 'all screens', or the owner says 'still missing', add the Acceptance point 'an automatic test walks every screen and fails with the list of screens that break the rule' (helper oren2/tests/walk.js, #745). At a milestone update tools/runner/.runs/roles/inbox-state.md and run `python tools/runner/handoff.py save inbox`; on HANDOFF NOW do it at once, reply HANDOFF SAVED. Work requests for the executor or any session go to the orchestrator, never straight to the executor. A task from the manager: it is the owner's request (owner-order) only when it quotes him; else it is a factory improvement and waits (MANAGER.md, 'When speed and quota clash'). The repo move (infra, game, data) has a skill: read .claude/skills/three-repos/SKILL.md when an issue touches it. Do nothing else; wait for the owner.")
TRIAGE_STEPS = ("Follow the mp-triage skill (.claude/skills/mp-triage) on every new ticket (#29): duplicate check per CLAUDE.md ('One backlog, no duplicates'), "
                "labels per docs/agents/triage-labels.md, a P-level, an Acceptance list, one lane label (core/pack/review), one area: tag label and, where that project has sub-projects, one sub: label (#3957, docs/agents/triage-labels.md; if a new project or sub-project is needed, propose it to the owner, never create it yourself), one body line שם בעברית: <short Hebrew title in plain words>, 'Blocked by: #n' lines. If you cannot start /to-tickets, follow docs/agents/skills/to-tickets.md. A reversible choice you take by rule: record it for the weekly owner round with `python tools/runner/owner_todo.py notice --issue <n> --text '<one Hebrew line>'` (#4074).")
ORCH_PROMPT = ("Read ORCHESTRATOR.md and continue as the orchestrator. Open the Oren lanes panel (/lanes). "
              "Review PRs with the mp-code-review skill (the project skill, .claude/skills/mp-code-review); group small ready issues with the batch skill (.claude/skills/batch).")
ORCH_PROMPT += FREE_RULE
EXECUTOR_PROMPT = "Read docs/roles/EXECUTOR.md and follow it."   # cwd = the main checkout
INSPECTOR_PROMPT = ("You are the INSPECTOR of the Oren game multi-agent system. Run `python tools/runner/handoff.py show inspector` first, "
                    "then read INSPECTOR_HANDOFF.md (the path is `inspector_handoff` in tools/runner/config.toml) and follow it. Your skills live in the repo (.claude/skills/batch, owner-round; diagnosing-bugs in docs/agents/skills): read the SKILL.md or doc directly when you need one. INSPECTOR RULE: you do only the talking, 1-2 command look-ups, filing issues, chat-answer and your handoff; code, PRs and runner work go to the orchestrator; non-code tasks (checks, reports, investigations) go straight to the executor as TASK <id> [mode]: ... with no copy to the orchestrator (FLOW.md, Task and report rule). OWNER ORDERS (#1860): label `owner-order`; triage each into lane A (read-only investigation: + label review), B (owner script: + label manual, to the executor) or C (repo code) with ONE command (#3359): `python3 tools/file.py issue --owner-order A|B|C --quote '<owner words>' --title ... --body ...` adds the owner-order and lane labels, runs eta.py and posts the one triage message with the ETA and its basis; do not do the three steps by hand (docs/agents/flow-runner.md 'Owner orders').")
INBOX_PROMPT += FREE_RULE
INSPECTOR_PROMPT += FREE_RULE
# #5286: only the inspector talks to the owner. Agent lines never enter its chat: it reads them from a queue (inspector_queue.py).
INSPECTOR_PROMPT += (" Messages from other roles and the watchdog are NOT typed into this chat (#5286): start `python tools/runner/inspector_queue.py wait` in the background (run_in_background) "
                     "at once, and again each time it returns (with `--ack N` as its output says, or the same lines come again; not after it says it stopped). Tell the owner only results and things that need him, short, in your own words; for anything else write him nothing.")
ONLY_INSPECTOR_ASKS = (" Only the inspector asks the owner (#5286): never ask him in your own chat or by popup; send it: python tools/runner/msg.py send inspector ASK with a text that starts NEEDS OWNER. "
                       "When he writes to you, answer him.")
ORCH_PROMPT += ONLY_INSPECTOR_ASKS
INBOX_PROMPT += ONLY_INSPECTOR_ASKS
EXECUTOR_PROMPT += ONLY_INSPECTOR_ASKS
PACKET_LINE = "First run `python tools/runner/state_packet.py` (the shared state packet: lanes, ready issues, merge rate) and look up only what it lacks (#4451)."
HANDOFF_LINE = "Read your handoff (python {handoff} show {role}), say in one line that you restarted from it, and continue as the {role}."   # #923: first words of every fresh-start prompt
# #4810: the start pack. Before a control role starts, recover writes its handoff, a fresh state packet and the live state into ONE file, so the
# first turn reads that file once instead of running handoff.py show, state_packet.py and startup.py state (and their follow-ups). A file, not the
# prompt text itself: the session starts through claude.CMD (cmd.exe: 8191-character line, no newlines, quotes and % are parsed).
START_PACK_LINE = ("It is already done for you: your handoff, a fresh state packet and the live state are in ONE file, {pack} (start pack, #4810). "
                   "Read that file once; do not run handoff.py show, state_packet.py or startup.py state at the start.")
INSPECTOR_SHOW = "Run `python tools/runner/handoff.py show inspector` first, then read"

# ---------- pure logic (test_recover.py) ----------
def ensure_handoff(path, template):
    """Create the live inspector handoff from the repo template only when it is missing (never overwrites). -> True when created."""
    p = Path(path)
    if p.exists(): return False
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(Path(template).read_bytes())
    return True

def sync_handoff(path, template, heading="## UPDATE"):
    """#3360 Rewrite every stable part of the live inspector handoff from the repo template and keep the live `## UPDATE` section (up to the next '## ' heading).
    A missing live file is created from the template. -> True when the file changed. Never raises on a read error of the live file (then it is left alone)."""
    p, t = Path(path), Path(template).read_text(encoding="utf-8")
    try: live = p.read_text(encoding="utf-8") if p.exists() else None
    except OSError: return False
    def section(text):
        lines = text.splitlines(keepends=True)
        i = next((k for k, l in enumerate(lines) if l.rstrip() == heading), None)
        if i is None: return None
        j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
        return lines[:i], lines[i:j], lines[j:]
    new = t
    keep, mine = section(live or ""), section(t)
    if keep and mine: new = "".join(mine[0]) + "".join(keep[1]) + "".join(mine[2])
    if live == new: return False
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(new, encoding="utf-8", newline="\n")
    return True

def role_model(role, models=None):
    """#1128: (model, effort) of a control role from [control_models] (config.toml). No entry = sonnet; effort "" = no --effort flag."""
    m = (models or {}).get(role) or {}
    return m.get("model") or "sonnet", m.get("effort") or ""

def inbox_pick(R):
    """#5108: (model, effort) of a session that does the inbox's work outside its window (intake window, cloud desks): [control_models] inbox, through the floors."""
    return R.floors("inbox", *role_model("inbox", control_models(R)))

def control_models(R):
    """#1128: [control_models] as config.toml says NOW (a long-running watchdog loaded R.CFG at its start); unreadable -> R.CFG."""
    try: return localcfg.load(R.HERE)["control_models"]
    except (OSError, ValueError, KeyError): return R.CFG.get("control_models", {})

# #1514: cause = the Claude CLI opens an Artifact it publishes in the owner's browser (a control session republishing a page after its
# restart: the executor's pages/reports); remote-control sessions skip only the first open. The env switch turns every auto-open off.
# `--remote-control` itself (phone access) opens nothing and stays.
NO_TAB_ENV = {"CLAUDE_CODE_ARTIFACT_AUTO_OPEN": "1"}

RC_PREFIX = "o" "ren-"   # the remote-control title prefix; kept split because the public repo never spells it in new lines (#3554, name_guard)
STAMP_RE = re.compile(r"-\d{4}-\d{4}$")   # #3554: the start stamp DDMM-HHMM at the end of a session title

def rc_name(role, now=None):
    """#3554: the --remote-control title of a new control session: <prefix><role>-<DDMM-HHMM> in Israel time, so two starts never share a title.
    A running session keeps its old title until its next restart."""
    import israel_time
    return f"{RC_PREFIX}{role}-{israel_time.now_il(now).strftime('%d%m-%H%M')}"

def start_pack_text(role, handoff_text, packet_line, live_state, stamp=""):
    """#4810 pure: the start pack file of a control role: its handoff (handoff.py show), the state packet line and the live state (startup.py state)."""
    return (f"# Start pack of the {role}" + (f" (written {stamp})" if stamp else "") + "\n"
            "Written by recover.py just before this session started (#4810). It replaces handoff.py show, state_packet.py and startup.py state at the start.\n\n"
            f"## HANDOFF (handoff.py show {role})\n{(handoff_text or '').strip()}\n\n"
            f"## STATE PACKET (state_packet.py)\n{(packet_line or '').strip()}\n\n"
            f"## LIVE STATE (startup.py state)\n{(live_state or '').strip()}\n")

def start_prompt(role, hpy, role_prompt, mc, pack=None):
    """#4810 pure: the start prompt of a control role. The handoff line stays first (usage_entities.classify and prompt_role name the role by it).
    pack = the start pack path: one file to read; None = the old prompt (run handoff.py show, state_packet.py, startup.py state)."""
    tail = f" The repo is {mc}: run its repo-relative paths from there." if role == "inspector" else ""
    if pack:
        p = role_prompt
        if role == "inspector":
            p = p.replace(INSPECTOR_SHOW, "Read")
        elif role == "orchestrator":
            p = p.replace("Read ORCHESTRATOR.md and continue as the orchestrator.", "Follow the role instructions in the pack.")
        return HANDOFF_LINE.format(role=role, handoff=hpy) + " " + START_PACK_LINE.format(pack=pack) + " " + p + tail
    return HANDOFF_LINE.format(role=role, handoff=hpy) + " " + PACKET_LINE + " " + role_prompt + " Live state (open PRs, freeze, governor) comes from a script, not notes: `python tools/runner/startup.py state` (#1322)." + tail

# #4841: lean launch. MCP servers a control role (its own turns and its sub-agents) never called in the 30 days to 20 Dec 2026 (measured from
# its transcripts) are denied at launch (--disallowedTools, server level): their tools leave the session's tool list. A server it used even once stays.
UNUSED_MCP = {"orchestrator": ("claude-artifacts", "claude_ai_Sw-factory_MCP", "plugin_playwright_playwright"),
              "inbox": ("claude-artifacts", "claude_ai_Cloudflare_Developer_Platform", "claude_ai_Slack", "claude_ai_Sw-factory_MCP", "plugin_playwright_playwright"),
              "inspector": ("claude_ai_Cloudflare_Developer_Platform", "claude_ai_Sw-factory_MCP", "plugin_playwright_playwright"),
              "executor": ("claude-artifacts", "claude_ai_Sw-factory_MCP")}

def control_argv(name, main_checkout, plugin_dir, claude="claude", python="python", watchdog="", model_dir=None, session_id=None, models=None, subagent_model="", no_tab=False, role_env=False, pack=None, lean=None):
    """-> (cwd, argv) of the program for orchestrator / inbox / inspector / executor / watchdog. models = [control_models]. #1215: subagent_model (config control_subagent_model, "" = off) sets CLAUDE_CODE_SUBAGENT_MODEL for the
    orchestrator/inbox/inspector (not the executor: its Opus tasks name Opus, see docs/roles/EXECUTOR.md). pack = the start pack path (#4810), None = the old prompt.
    lean = lean_start.lean(role) (#5717: the connectors and skill lists not loaded), None = the measured list of #4841."""
    mc = str(main_checkout)
    hpy = str(Path(mc) / "tools" / "runner" / "handoff.py")     # #1087: absolute: the inspector's cwd is the parent folder, not the repo
    hl = lambda r, p: start_prompt(r, hpy, p, mc, pack)
    pd = ["--plugin-dir", str(model_dir)] if model_dir else []   # #850: the model + usage status line (not the orchestrator: it has oren-lanes)
    sid = ["--session-id", session_id] if session_id else []   # #924: we know the transcript file of this session
    def cl(role, *rest):
        model, effort = role_model(role, models)
        env = dict(NO_TAB_ENV) if no_tab else {}        # #1514: no claude.ai tab / focus steal on the owner PC when a control session (re)starts
        if subagent_model and role != "executor": env["CLAUDE_CODE_SUBAGENT_MODEL"] = model_pins.model_id(subagent_model)
        if role_env: env["OREN_ROLE"] = role        # #3344: msg.py names the sender from it (the hc name of this session); start_control turns it on
        st = {"env": env} if env else {}
        # #1482: the executor's sub-agents run on Sonnet unless the task carries `owner-opus` (the hook denies the rest; docs/roles/EXECUTOR.md).
        # #4841: the other control roles get only its Fable check (--fable-only): Fable only on the owner's Fable order (#4803).
        guard = f'"{python}" "{Path(mc) / "tools" / "runner" / "executor_guard.py"}"' + ("" if role == "executor" else " --fable-only")
        st["hooks"] = {"PreToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": guard}]}]}
        if role == "inspector":      # #5702: it starts in the parent folder, where .claude/settings.json does not load: the repo's hooks with absolute paths (matchers and timeouts as there)
            run = lambda script, **k: {"type": "command", "command": f'"{python}" "{Path(mc) / ".claude" / "hooks" / script}"', **k}
            st["hooks"]["PreToolUse"].append({"matcher": "Bash|PowerShell|Edit|Write|MultiEdit|NotebookEdit|Agent|Task", "hooks": [run("guard.py")]})
            st["hooks"]["UserPromptSubmit"] = [{"hooks": [run("guard.py", timeout=10)]}]
            st["hooks"]["Stop"] = [{"hooks": [run("ask_gate.py", timeout=10)]}]
        x = lean or {"unused": UNUSED_MCP.get(role, ()), "settings": lean_start.static_settings(role)}
        sa = ["--settings", json.dumps({**st, **x["settings"]})]
        dis = ["--disallowedTools", ",".join("mcp__" + m for m in x["unused"])] if x["unused"] else []   # #4841: before a -- flag (variadic)
        return model_pins.pin([claude, *sid, *sa, "--model", model, *(["--effort", effort] if effort else []), *dis, "--remote-control", rc_name(role), *rest])
    return {"orchestrator": (mc, cl("orchestrator", "--plugin-dir", str(plugin_dir), hl("orchestrator", ORCH_PROMPT))),
            "inbox": (mc, cl("inbox", *pd, hl("inbox", INBOX_PROMPT))),
            "inspector": (str(Path(mc).parent), cl("inspector", *pd, hl("inspector", INSPECTOR_PROMPT))),
            "executor": (mc, cl("executor", *pd, hl("executor", EXECUTOR_PROMPT))),
            "watchdog": (mc, [python, str(watchdog)])}[name]

def act_prompt(name, main_checkout):
    """#1382: the real start prompt of a control role (what a normal start sends)."""
    return control_argv(name, main_checkout, "")[1][-1]

def space_label(space_id):
    """The `hc run` arguments that open a terminal as a tab in that herdr space ('' = none, in the background)."""
    return ["--label", f"herdr.space={space_id}"] if space_id else []

def hc_run_args(name, cwd, argv, space_id=""):
    return ["run", "--bg", "--no-parent", "--outlive-parent", "--name", name, "--cwd", cwd,
            *space_label(space_id), *argv]

_CF = localcfg.load(Path(__file__).resolve().parent)
# #1211: the configured names first, the old ones (config control_space_old / herdr_space_old) as fallback; #331 the old names' own fallbacks
SPACE_FALLBACK = {_CF["control_space"]: tuple(_CF["control_space_old"]), _CF["herdr_space"]: tuple(_CF["herdr_space_old"]),
                  "oren": ("Oren control",), "oren-workers": ("Oren workers",)}

def pick_space(sp, want):
    """Id of space `want` in {name: id}, else of its old name (SPACE_FALLBACK); never creates one. -> id or ''."""
    for n in (want, *SPACE_FALLBACK.get(want, ())):
        if sp.get(n): return sp[n]
    return ""

FINISHED = ("finished", "exited", "dead", "failed")   # #2244: every end state herdr reports; #332: the only states that mean the program ended; status 'done' (idle between turns) is NOT one

def _labels(t):
    """#332: herdr labels as {key: value}: a dict, or a list of 'k=v' strings."""
    L = t.get("labels") or {}
    if isinstance(L, dict): return {str(k): str(v) for k, v in L.items()}
    return dict(str(x).split("=", 1) for x in L if "=" in str(x))

def _argv(t):
    fg = t.get("foreground") if isinstance(t.get("foreground"), dict) else {}
    a = fg.get("argv") or t.get("foreground_argv") or t.get("argv") or t.get("command") or t.get("cmd") or []
    a = a.split() if isinstance(a, str) else [str(x) for x in a]
    return [w for x in a for w in x.split()]   # #820: one argv string 'claude --remote-control oren-x' too

def _role(x, roles):
    """#820: 'inspector' or 'oren-inspector' -> 'inspector' when it is a role, else None."""
    x = str(x or "").strip()
    x = x[5:] if x.startswith("oren-") else x
    x = STAMP_RE.sub("", x)      # #3554: <prefix><role>-DDMM-HHMM is the same role as <prefix><role>
    return x if x in roles else None

def control_role(t, roles=CONTROL):
    """#331: the control role (orchestrator/inbox/inspector) a terminal is, matched by name, by '--remote-control oren-<role>' in its
    foreground argv, by its tab ('where' ending in '/ <role>') or by label name=<role> (#332). A hand-started session has no name. -> role or None"""
    if str(t.get("name") or "").endswith("-old"): return None      # #1382: an old copy is never a second live role
    if _role(t.get("name"), roles): return _role(t["name"], roles)
    if _role(_labels(t).get("name"), roles): return _role(_labels(t)["name"], roles)
    for v in _rc_names(_argv(t)):
        if v.startswith("oren-") and _role(v, roles): return _role(v, roles)
    return _tab_path_role(t, roles)

def _rc_names(a):
    """The values of every `--remote-control <name>` / `--remote-control=<name>` in an argv list."""
    return [v for i, x in enumerate(a)
            if (v := x.split("=", 1)[1] if x.startswith("--remote-control=") else a[i + 1] if x == "--remote-control" and i + 1 < len(a) else None)]

def _tab_path_role(t, roles):
    """The '/ <role>' at the end of a terminal's tab path ('where'), or None."""
    tab = str(t.get("where") or "").rsplit("/", 1)
    return tab[1].strip() if len(tab) == 2 and tab[1].strip() in roles else None

# ---------- #1208: a control session in the wrong tab ----------
PROMPT_MARKS = (("You are the INBOX", "inbox"), ("You are the INSPECTOR", "inspector"), ("Read ORCHESTRATOR.md", "orchestrator"), ("docs/roles/EXECUTOR.md", "executor"))
HANDOFF_ROLE_RE = re.compile(r"show (\w+)\), say in one line that you restarted from it")

def prompt_role(text):
    """#1208, pure: the control role a start text (first prompt) is for: the handoff line names it, else the earliest known marker. None = not a control start text."""
    t = " ".join(str(text or "").split())
    m = HANDOFF_ROLE_RE.search(t)
    if m and m[1] in CONTROL: return m[1]
    hits = sorted((t.find(k), r) for k, r in PROMPT_MARKS if k in t)
    return hits[0][1] if hits else None

def tab_role(t):
    """#1208: the role the TAB is named for: its name, label name=<role>, or the '/ <role>' of its tab path. Never the argv (that is what the session claims)."""
    r = _role(t.get("name"), CONTROL) or _role(_labels(t).get("name"), CONTROL)
    return r or _tab_path_role(t, CONTROL)

def claimed_role(t):
    """#1208: the role the session IN a tab says it is: its `--remote-control oren-<role>` name, else the role of its first prompt (a `first_prompt` field or the start text in the argv). None = unknown."""
    a = _argv(t)
    for v in _rc_names(a):
        if _role(v, CONTROL): return _role(v, CONTROL)
    return prompt_role(t.get("first_prompt")) or prompt_role(" ".join(a))

def tab_mismatches(ts):
    """#1208, pure: live control tabs whose session claims another role than the tab's name (inspector work inside the tab named inbox: the inbox counts as present, a second inspector starts).
    -> [(tab role, claimed role, address)]. Unnamed tabs, tabs that claim nothing and finished rows are never flagged."""
    out = []
    for t in ts:
        if t.get("state") != "live": continue
        tr, cr = tab_role(t), claimed_role(t)
        if tr and cr and tr != cr: out.append((tr, cr, t.get("address") or ""))
    return out

def mismatch_line(tr, cr, addr):
    """#1208: the ONE alarm line for a wrong tab (to the orchestrator, never an owner question)."""
    return f"WATCHDOG: control tab {tr} ({addr}) runs a session that says it is the {cr}: no real {tr} is working and a second {cr} may start; close that tab by hand or restart it ({LAUNCHER} --open)"

SHELLS = ("pwsh", "powershell", "cmd", "bash", "sh", "zsh", "fish", "nu")

def shell_only(t):
    """#935: a live terminal whose foreground program is a shell and not claude (claude exited inside its tab and left a prompt)."""
    if t.get("state") != "live": return False
    fg = t.get("foreground") if isinstance(t.get("foreground"), dict) else {}
    name = str(t.get("agent") or fg.get("name") or fg.get("program") or (_argv(t) or [""])[0]).replace("\\", "/").rsplit("/", 1)[-1].lower()
    name = name[:-4] if name.endswith(".exe") else name
    return name in SHELLS and not any("claude" in w.lower() for w in _argv(t))

def live_roles(ts):
    """Control roles that have at least one live terminal running a program (a bare shell prompt is not running)."""
    return {r for t in ts if t.get("state") == "live" and not shell_only(t) and (r := control_role(t))}

def shell_control(ts):
    """#935: -> [(role, address)] of control tabs that sit at a shell prompt with no live twin."""
    live = live_roles(ts)
    return [(r, t["address"]) for t in ts if shell_only(t) and t.get("address") and (r := control_role(t)) and r not in live]

def dead_tabs(ts):
    """#4042: control and watchdog tabs that are only a shell prompt (a PC restart reopens kept tabs as shells) -> [(role, address)]."""
    roles = CONTROL + ("watchdog",)
    return [(r, t["address"]) for t in ts if shell_only(t) and t.get("address") and (r := control_role(t, roles))]

def finished(ts):
    """Addresses of terminals whose program ended (a restart leaves them as 'finished')."""
    return [t["address"] for t in ts if t.get("state") in FINISHED and t.get("address")]

def finished_control(ts):
    """Watchdog check: control windows (CONTROL + watchdog is not here: it is the one checking) that are finished and have no live twin.
    Matched by control_role, so an unnamed row counts too; only state finished/exited is finished (#332). -> [(role, address)]"""
    live = live_roles(ts)
    return [(r, t["address"]) for t in ts
            if t.get("state") in FINISHED and t.get("address") and (r := control_role(t)) and r not in live]

def present_roles(ts):
    """#935: control roles that have any terminal row at all (live or finished). A tab the owner closed has no row."""
    return {r for t in ts if (r := control_role(t))}

def missing_control(ts, off=()):
    """#935: control roles with no terminal in `hc ls --all` (closed by hand). Found like finished_control: by name, label, argv or tab. -> [role]"""
    have = present_roles(ts)
    have -= {r for r, _ in shell_control(ts)}   # a dead shell tab is as good as none
    return [r for r in CONTROL if r not in have and r not in off]      # off (#6835): silent on purpose

def control_plan(state, ts, now, grace=2, window=600, off=()):
    """#935, pure: what the watchdog starts this tick. state = {role: {"miss": n, "started": t}} (kept in .runs/control_state.json).
    A role missing in `grace` consecutive checks, or finished (no live twin), is started ONCE per tick, and not again for `window` s
    after a start (it counts as present/starting). -> ([(role, address or None, why)], new state)"""
    st = {r: dict(v) for r, v in (state or {}).items() if r in CONTROL}
    miss, fin, out, seen = set(missing_control(ts, off)), {}, [], set()
    sh = {}
    for r, a in shell_control(ts): sh.setdefault(r, []).append(a)   # #935: claude gone, shell left: removed + restarted after the grace
    for r, a in finished_control(ts): fin.setdefault(r, []).append(a)   # two finished rows of one role = one start
    for r in CONTROL:
        e = st.setdefault(r, {})
        e["miss"] = e.get("miss", 0) + 1 if r in miss else 0
        starting = now - e.get("started", 0) < window
        if starting or r in seen or r in off: continue
        if r in fin: out.append((r, fin[r], "finished")); seen.add(r); e["started"] = now
        elif e["miss"] >= grace: out.append((r, sh.get(r, []), "closed")); seen.add(r); e["started"] = now; e["miss"] = 0
    return out, st

def stale_locks(runs, alive, boot):
    """Remove lock files whose pid is dead or that were taken before this boot (a reused pid is not ours). -> removed names."""
    gone = []
    for p in sorted(Path(runs).glob("*.lock")):
        pid, since = None, 0
        try:
            parts = p.read_text(encoding="utf-8").split("\n")
            pid = int(parts[0].strip())
            since = float(parts[2]) if len(parts) > 2 else p.stat().st_mtime
        except (OSError, ValueError):
            pass
        if pid is None or since < boot or not alive(pid):
            p.unlink(missing_ok=True); gone.append(p.name)
    return gone

def dead_runs(issues, live_names, lock_held):
    """Open in-progress issues (not manual hand work) whose runner is gone: no live run-<n> window and no live issue-<n>.lock."""
    return sorted(i["number"] for i in issues if "in-progress" in i["labels"] and not NL.no_lane(i["labels"])
                  and f"run-{i['number']}" not in live_names and not lock_held(i["number"]))

def shown(name, cfg):
    """#5510: does this session get a tab (show in the owner's herdr)? Else it runs in the background: `hc attach <name>` opens it. cfg show_sessions = names or patterns."""
    return any(fnmatch.fnmatchcase(name, p) for p in cfg.get("show_sessions", ["inspector"]))

SERVER_SPACE = "factory"   # #5660: any space id works, also one the machine does not know: the PC herdr then lists the session under that machine

def tab_space(name, cfg, space):
    """#5660: the herdr.space id `name` starts with ('' = no label, in the background). space: the real space found by name, or ''.
    A shown session on a machine where the herdr app is not installed (a server) gets SERVER_SPACE; with the app, never, also when its list is empty."""
    if not shown(name, cfg): return ""
    app = cfg.get("herdr_app")
    return space or ("" if not app or Path(app).exists() else SERVER_SPACE)

def herdr_ready(ls_rc, spaces, desktop):
    """#5510: the terminal tool answers; where there is a desktop, the herdr app's spaces too (a server has no app)."""
    return ls_rc() == 0 and (not desktop or bool(spaces()))

def start_tabs(d, lines):
    """The 3 tabs of the main space (control_space, 'oren'), in order, when missing. -> names of live terminals."""
    sp = d["spaces"]()
    ctl = pick_space(sp, d["control_space"])
    for s in (d["control_space"], d["worker_space"]):
        if not pick_space(sp, s) and not d.get("no_spaces"): lines.append(f"space '{s}' not found in Herdr: its windows open in the default space")
    ts = d["terminals"]()
    for name, addr in dead_tabs(ts):      # #4042: a shell tab keeps the role's name but runs nothing: remove it, so it is started below
        gone = d["clear"](addr)
        if gone is None: continue      # it is a live claude after all: left alone, counts as running
        ts = [t for t in ts if t.get("address") != addr]      # not removed: the start is still tried, and its line says FAILED
        lines.append(f"removed the empty shell tab of {name}" if gone else f"could not remove the empty shell tab of {name} ({addr})")
    live = {t.get("name") for t in ts if t.get("state") == "live"} | live_roles(ts)
    off = d["off"]() if d.get("off") else ()      # #6835
    for name in CONTROL:
        if name in live or name in off: continue
        old = _try(lambda: d["outgoing"](name, None), lines.append, f"archive: {name}") if d.get("outgoing") else None   # #3572: the dead previous session, read BEFORE start_control records the new one
        rc = d["start"](name, ctl)
        lines.append(f"started {name}" + (f" (FAILED, rc {rc})" if rc else ""))
        if old and not rc and d.get("archive_old"): _try(lambda: d["archive_old"](name, old), lines.append, f"archive: {name}")
    return live

def start_watchdog(d, live, lines):
    """The watchdog runs with no tab (no space label); it starts the runner passes, which have no tab either."""
    if "watchdog" in live: return
    rc = d["start"]("watchdog", "")
    lines.append("started watchdog" + (f" (FAILED, rc {rc})" if rc else ""))

def open_oren(d):
    """#25, tools/orchestrator.cmd (double-click): Herdr up, the control roles started (tabs: show_sessions, #5510); the watchdog with no tab.
    Only starts what is missing; touches no issue and no other terminal. d: herdr_up, start_herdr, terminals, spaces, control_space,
    worker_space, start(name, space_id), clear(address) (clear_tab). -> lines (what it did)"""
    lines = []
    if not d["herdr_up"]():
        d["start_herdr"](); lines.append("started Herdr")
    start_watchdog(d, start_tabs(d, lines), lines)
    return lines

def recover(d):
    """One recovery. d = dict of callables (fakes in tests):
    runs, alive(pid), boot, herdr_up() -> bool, start_herdr(), terminals() -> hc ls --all, rm(address), clear(address) (clear_tab), spaces() -> {name: id},
    control_space, worker_space, start(name, space_id) -> rc, issues() -> open issues or None, where(n), lock_held(n),
    reset_merge(n) -> note or "", relabel(n), unfreeze(), comment(text), tell(text).  -> {"lines": [...], "restarted": [...]}"""
    runs, lines = Path(d["runs"]), []
    locks = d.get("cleared", []) + stale_locks(runs, d["alive"], d["boot"])
    if locks: lines.append(f"cleared {len(locks)} stale lock(s): {', '.join(locks)}")
    if not d["herdr_up"]():
        d["start_herdr"](); lines.append("started Herdr")
    gone = finished(d["terminals"]())
    for a in gone: d["rm"](a)
    if gone: lines.append(f"removed {len(gone)} finished terminal(s)")
    live = start_tabs(d, lines)
    issues = d["issues"]()
    restarted = []
    if issues is None:
        lines.append(f"GitHub not reachable: no issue was reset (run {LAUNCHER} again)")
    else:
        d["unfreeze"]()                               # a runner started while frozen exits at once
        cloud = {i["number"] for i in issues if "cloud" in i["labels"]}
        for n in dead_runs(issues, live, d["lock_held"]):
            if n in cloud or d["where"](n) == "remote":     # the cloud session may still be running: a reset would start a duplicate worker
                lines.append(f"#{n} (remote): left alone, its cloud session runs on without this PC (check: python tools/runner/remote.py status {n})")
                continue
            note = d["reset_merge"](n)
            d["relabel"](n)
            restarted.append(n)
            lines.append(f"#{n} ({d['where'](n)}): runner was dead; in-progress removed so the runner restarts it" + (f"; {note}" if note else ""))
        fz = runs / "freeze.json"
        if fz.exists(): fz.replace(runs / "freeze.recovered.json"); lines.append("freeze.json used up (now freeze.recovered.json)")
    start_watchdog(d, live, lines)
    text = "RECOVER after a restart:\n" + "\n".join(f"- {l}" for l in lines or ["nothing to do: everything was running"])
    if issues is not None: d["comment"](text)
    d["tell"](text.replace("\n", " "))
    return {"lines": lines, "restarted": restarted}

def install_cmd(python, script, user):
    """schtasks line for the 'at logon' task (1 min delay so the network is up). #1861: windowless python (pythonw, as beatcheck) runs recover.py directly, so no console window opens."""
    return ["schtasks", "/Create", "/F", "/TN", TASK, "/SC", "ONLOGON", "/DELAY", "0001:00", "/RL", "LIMITED",
            "/RU", user, "/IT", "/TR", f'"{python}" "{script}"']

def battery_cmd():
    """#4042: schtasks cannot say it: without this the logon task does not start after a restart on battery power."""
    return ["powershell", "-NoProfile", "-Command", "$ErrorActionPreference = 'Stop'; "
            f"$s = (Get-ScheduledTask -TaskName '{TASK}').Settings; $s.DisallowStartIfOnBatteries = $false; $s.StopIfGoingOnBatteries = $false; "
            f"Set-ScheduledTask -TaskName '{TASK}' -Settings $s | Out-Null"]

def install(R, os_name=None, unit_dir=None, env=None, write_only=False, remove=False):
    """Idempotent. Windows: the 'at logon' task. Linux (#5317): a user service + timer, from the next start of the machine on (never at once, as the
    Windows task). Prints what happened. -> rc (2 = a Linux-only switch on Windows: nothing done)"""
    script = str(Path(__file__).resolve())
    if (os_name or os.name) != "nt":
        d = Path(unit_dir or LU.unit_dir(env))
        if remove:
            rc = LU.remove(R.run, d, UNIT); print(f"removed: {UNIT}" if rc == 0 else f"remove: the files are gone, but systemctl could not switch {UNIT}.timer off")
            return rc
        LU.write(d, UNIT, "Factory: recover after a restart", sys.executable, script, "OnStartupSec=1min", env)
        if write_only: print(f"written, not switched on: {d / UNIT}.timer"); return 0
        rc = LU.enable(R.run, UNIT, now=False)
        if rc: print(f"install failed: systemctl could not switch {UNIT}.timer on"); return rc
        if R.run(["loginctl", "enable-linger"], timeout=60)[0]: print("installed, but it will wait for a login after a restart: run `sudo loginctl enable-linger <user>` once")
        print(f"installed: {UNIT}.timer runs tools/runner/recover.py 1 minute after the machine starts"); return 0
    if write_only or remove: print("--write-only and --remove are for Linux only"); return 2
    user = (os.environ.get("USERDOMAIN", "") + "\\" if os.environ.get("USERDOMAIN") else "") + os.environ.get("USERNAME", "")
    rc, out = R.run(install_cmd(__import__("beatcheck").pythonw(), script, user), timeout=60)
    print(out.strip())
    if rc == 0:
        brc, bout = R.run(battery_cmd(), timeout=60)
        if brc: print("installed, but it will not start on battery power: run tools\\recover.cmd --install once as administrator", bout.strip()[:200])
    print(f"installed: '{TASK}' runs tools\\runner\\recover.py (pythonw, no window) at logon" if rc == 0 else "install failed: run tools\\recover.cmd --install once as administrator")
    return rc

# ---------- real wiring ----------
def boot_time():
    """The epoch this machine started, 0 when unknown: Linux reads `btime` of /proc/stat (#5515), Windows its tick counter."""
    try:
        if os.name != "nt":
            return float(next(l.split()[1] for l in Path("/proc/stat").read_text().splitlines() if l.startswith("btime ")))
        import ctypes
        ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
        return time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000
    except Exception:
        return 0

def _R():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runner as R
    return R

def control_space(R): return R.CFG["control_space"]

def spaces(R):
    try: return {s.get("name"): s.get("id") for s in json.loads(R.run([R.HERDR_APP, "ls"], timeout=30)[1]).get("spaces", [])}      # herdr-only UI mod: space ls
    except Exception: return {}

def write_start_pack(R, role, mc, show=None, packet=None, live=None, stamp=None):
    """#4810: write .runs/roles/<role>-start.md just before the role starts: the handoff (handoff.show), a freshly written state packet (the watchdog
    saves it here, not the role) and startup.py state. -> its path (posix text), or None when the handoff cannot be read or the file not written
    (then the start prompt is the old one). show/packet/live/stamp: test seams. A packet or live-state failure only leaves that part 'unknown'."""
    import handoff
    try: hand = (show or (lambda r: handoff.show(r, dict(runs=R.RUNS, template=handoff.template_path(mc)))))(role)
    except Exception: return None
    def _packet():
        import state_packet as SP
        SP.write(SP.collect(R.RUNS), path=Path(R.RUNS) / "state_packet.json"); return SP.stamp_line(SP.read(path=Path(R.RUNS) / "state_packet.json"))
    def _live():
        import startup, ghcache
        with ghcache.cli_mode(): return startup.live_state(runs=R.RUNS)
    try: pk = (packet or _packet)()
    except Exception as e: pk = "state packet: unknown (run python tools/runner/state_packet.py if you need it)"; handoff._log(R.RUNS, f"start pack {role}: state packet unknown ({e!r})")
    try: ls = (live or _live)()
    except Exception as e: ls = "unknown (run python tools/runner/startup.py state if you need it)"; handoff._log(R.RUNS, f"start pack {role}: live state unknown ({e!r})")
    try:
        if stamp is None:
            import israel_time; stamp = israel_time.now_il().strftime("%Y-%m-%d %H:%M") + " Israel time"
    except Exception: stamp = ""
    body = start_pack_text(role, hand, pk, ls, stamp)
    if role == "orchestrator":
        import journal_events
        try:
            instructions = (Path(mc) / "ORCHESTRATOR.md").read_text(encoding="utf-8").strip()
        except OSError:
            instructions = "Read ORCHESTRATOR.md for your standing instructions."
        body += (f"\n## ROLE INSTRUCTIONS\n{instructions}\n"
                 "\n## FIRST TURN\nUse the snapshots below for the initial PR and status scan. "
                 "Look up missing or stale facts as needed, then act through the usual guarded commands.\n")
        for heading, read in (("Approved PRs (journal_events.py prs)", journal_events.prs_lines),
                              ("Factory status (journal_events.py status)", journal_events.status_lines)):
            try: snapshot = "\n".join(read(R.RUNS))
            except Exception as e:
                snapshot = "unknown"
                handoff._log(R.RUNS, f"start pack {role}: {heading} unknown ({e!r})")
            body += f"\n### {heading}\n{snapshot}\n"
    p = handoff.live_path(role, R.RUNS).with_name(f"{role}-start.md")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8", newline="\n")
    except OSError: return None
    return p.resolve().as_posix()

def not_here(R):
    """#5323: '' = this machine holds the control block, else why not."""
    import placement; return placement.why_not("control", R.RUNS)

def codex_start(R, role):
    """#6177: {program, id, model, effort} when the owner's row puts this role on Codex and it can run there now, else None = Claude. Claude standing in = one journal line."""
    import codex_role, providers, role_switch
    try:
        c = {**R.CFG, **{k: v for k, v in providers.cfg().items() if k in ("role_routing", "providers", "grades")}}      # as the files say now: the watchdog loaded R.CFG at its start
        tool, why = codex_role.choose(role, c, R.RUNS)
        if tool == "codex":
            mid, effort, model = codex_role.model_of(role, c)
            return {"program": codex_role.program(), "id": mid, "model": model, "effort": effort}
    except Exception as e: why = f"the check failed ({type(e).__name__}: {e})"
    if why:
        print(f"{role}: starts on Claude: {why}"); providers.journal(R.RUNS, "role_on_claude", "warn", None, {"role": role, "why": why})
    return None

def own_model(R, role, models):
    """#6177: [control_models] with the model of the owner's row "claude:<model>[:<effort>]" for this role."""
    try:
        import providers, role_switch
        tool, model, effort = role_switch.row(providers.cfg(), role)
        if tool == "claude" and model: return {**(models or {}), role: {"model": model, "effort": effort or role_model(role, models)[1]}}
    except Exception as e: print(f"{role}: the owner's row was not read: {e!r}")
    return models

def start_control(R, name, space_id=None):
    """Start orchestrator / inbox / inspector or the watchdog. Used by recover and by the watchdog's restart check."""
    import freeze
    if freeze.moved(R.RUNS): start_control.last_out = freeze.why_off(R.RUNS); print(name, start_control.last_out); return 1      # #5326: a recover that was already under way
    if name in CONTROL and (why := not_here(R)): start_control.last_out = why; print(name, why); return 1      # #5323 (the watchdog runs on every machine: without the control block it only carries messages)
    if space_id is None: space_id = pick_space(spaces(R), control_space(R)) if name in CONTROL else ""
    if name in CONTROL: space_id = tab_space(name, R.CFG, space_id)      # #5510: in the background unless shown; #5660: a server has no spaces
    mc = R.CFG.get("main_checkout", str(R.ROOT))
    import gitid
    gitid.set_email(mc, R.run)                        # #889: control sessions commit with the noreply address (repo-local, shared by worktrees)
    if name == "inspector":
        try: ensure_handoff(R.CFG["inspector_handoff"], Path(mc) / "docs" / "roles" / "INSPECTOR_HANDOFF.template.md")
        except OSError as e: print("handoff not created:", e)
    sid = str(uuid.uuid4()) if name in CONTROL else None
    models = control_models(R)
    pack = write_start_pack(R, name, mc) if name in CONTROL else None      # #4810: one file with the handoff, packet and live state; None = the old prompt
    cx = codex_start(R, name) if name in CONTROL else None      # #6177: the owner's row for this role
    if name in CONTROL and not cx: models = own_model(R, name, models)
    cwd, argv = control_argv(name, mc, Path(mc) / "tools" / "mods" / "oren-lanes", shutil.which("claude") or "claude",
                             R.pythonw(), R.HERE / "watchdog.py", Path(mc) / "tools" / "mods" / "oren-model", session_id=sid, models=models,
                             subagent_model=str(R.CFG.get("control_subagent_model", "") or ""), no_tab=True, role_env=True, pack=pack,
                             lean=lean_start.lean(name) if name in CONTROL else None)      # #5717
    if cx:
        import codex_role
        argv, sid = codex_role.argv(name, cwd, argv[-1], cx["program"], cx["id"], cx["effort"], R.RUNS, R.pythonw()), ""      # its own hook records the session file (codex_guard.py)
    if sid is not None:
        changed = record_session(R.RUNS, name, sid, cwd, model=(cx["model"], cx["effort"]) if cx else role_model(name, models), title=next(iter(_rc_names(argv)), ""), **({"harness": "codex"} if cx else {}))
        if changed:                                   # #1128: a role's model never changes silently
            import handoff
            handoff._log(R.RUNS, changed); print(changed)
    rc, out = R.hc(*hc_run_args(name, cwd, argv, space_id), timeout=60)
    print(name, out.strip()[:200])
    start_control.last_out = (out or "").strip()[:200]     # #1206: the watchdog's alarm names the reason
    return rc
start_control.last_out = ""

def _last_json(out):
    """The last line of hc output that parses as JSON (hc may print other lines around it), else None."""
    for line in reversed((out or "").strip().splitlines()):
        try: return json.loads(line)
        except ValueError: continue
    return None

def clear_tab(hc, addr):
    """#1206: really remove a control tab BY ADDRESS. A live shell tab survives `hc rm` and keeps the role name (name_taken), so it is
    unkeep'd and killed first, then removed; the result is checked by looking at `hc ls --all` again. hc(*args)->(rc, out).
    Right before the kill the tab is read again (`hc get`): only a row that is still a bare shell (shell_only) is killed. A live claude
    row (a role wrongly seen as closed, t36s on 29 Nov) is left alone. -> True gone, False could not be removed (also: row unreadable, never killed), None left alone (live claude)"""
    rc, out = hc("get", addr, "--json")
    row = _last_json(out) if rc == 0 else None
    row = row.get("terminal") if isinstance(row, dict) and isinstance(row.get("terminal"), dict) else row
    if isinstance(row, dict) and row.get("state") == "live":
        if not shell_only(row): return None         # a live claude: no kill, no rm
        hc("keep", addr, "--off"); hc("kill", addr)
    # tab gone (rc != 0) or row unreadable: no kill; `rm` is harmless on a live tab and the check below tells
    hc("rm", addr)
    d = _last_json(hc("ls", "--all", "--json")[1])
    if not isinstance(d, dict): return True      # cannot look: do not block the start, its rc tells
    return not any(t.get("address") == addr and t.get("state") == "live" for t in d.get("terminals", []))

def record_session(runs, role, session, cwd, now=None, model=None, title=None, harness="", transcript=""):
    """#924: .runs/control_sessions.json {role: {session, cwd, started}} so the watchdog knows each role's transcript.
    #1128: model = (model, effort) is stored too; -> the line to log when it differs from the last start, else "".
    #3572: title = the session's Remote Control title (unique since #3554), so a later handover can name the session it archives.
    #6177: harness "codex" = a Codex session; its file (transcript) and id are known only once it runs: its own hook records them."""
    p = Path(runs) / "control_sessions.json"
    try: d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    prev = d.get(role) or {}
    d[role] = {"session": session, "cwd": str(cwd), "started": now or time.time(),
               "history": (list(dict.fromkeys(x for x in [*(prev.get("history") or []), prev.get("session")] if x and x != session)) + ([session] if session else []))[-50:]}   # #955: the usage table knows old sessions too
    if title: d[role]["title"] = title
    if harness: d[role].update(harness=harness, transcript=str(transcript))
    changed = ""
    if not model and prev.get("model"):      # #1812: an adopted (hand-started/resumed) session has no model of its own: keep the last start's, so the next start logs no false change
        d[role]["model"], d[role]["effort"] = prev["model"], prev.get("effort", "")
    if model:
        d[role]["model"], d[role]["effort"] = model
        say = lambda m, e: f"{m} {e or '(default effort)'}"
        old = (prev.get("model"), prev.get("effort", ""))
        if old != tuple(model):
            changed = f"control {role}: model {say(*old) if old[0] else 'not recorded'} -> {say(*model)} (config.toml [control_models])"
    try: p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass
    return changed

BUSY_STATES = ("working", "blocked")
DEFAULT_BUSY_PATTERNS = [r"running in the background", r"\d+ (?:background )?(?:tasks?|agents?) running"]

SUBAGENT_PATTERNS = [r"\d+ (?:background |local |running )?agents? running", r"\d+ (?:background |local )?agents?\b.{0,20}running"]   # #3961: screen text = a sub-agent is running

def subagent_reason(role, screen="", check=None):
    """#3961: why a control session must NOT be restarted now (a running sub-agent would die with it and its output is lost), else ''. Holds even a forced refresh. Pure.
    check = optional callable (the transcript signal: a subagents/*.jsonl changed lately)."""
    if any(re.search(p, screen or "", re.I) for p in SUBAGENT_PATTERNS) or (callable(check) and check()):
        return f"{role} has a sub-agent running, restart waits until it ends"
    return ""

def transcript_subagent_check(role, sessions, root, cwd, now, known, classify):
    """#3999: -> callable for subagent_reason: True when the role's transcript has a sub-agent file changed in the last 5 min (the signal the auto tick has). Reads at call time."""
    def check():
        import handoff
        tp = handoff.find_transcript(role, sessions, root, cwd, now, known, classify)
        return bool(tp) and handoff.recent_subagent(tp, now)
    return check

def busy_reason(role, status, queue_text="", screen="", patterns=None):
    """#923: why a control session must not be refreshed now, else ''. Pure."""
    if status in BUSY_STATES: return f"{role} is {status}"
    if role == "executor" and any(len(c) > 3 and c[3].strip().lower() == "running" for c in (l.split("|") for l in (queue_text or "").splitlines())):
        return "executor has a running task in its queue"
    for pat in (DEFAULT_BUSY_PATTERNS if patterns is None else patterns):
        if re.search(pat, screen or "", re.I): return f"{role} still has a background task or agent running"
    return ""

def handoff_now_text(role, hpy, sd=None):
    """The HANDOFF NOW message (#923); also sent once by handoff.tick to a busy role over the hard size (#1383)."""
    where = f"`{Path(sd) / (role + '-state.md')}`" if sd else "your state file"
    return f"HANDOFF NOW: update {where}, run `python {hpy} save {role}`, reply HANDOFF SAVED. Finish the owner's current request first, start no side work and no new sub-agents (a running sub-agent finishes first, then you are restarted); note any running one in your state file."

SAVED_RECENT_S = 600   # #1311: a handoff file written in the last 10 min plus a standalone "HANDOFF SAVED" reply = saved, though this ask did not rewrite it

def saved_reply(screen):
    """#1311: True when the screen shows a line that starts with "HANDOFF SAVED" (the reply; the instruction line says 'reply HANDOFF SAVED' and does not count)."""
    return saved_count(screen) > 0

def saved_count(screen):
    """#1787: how many "HANDOFF SAVED" reply lines (may continue with more text, #1787) the screen shows."""
    n = 0
    for m in re.finditer(r"(?m)^\W*HANDOFF SAVED\b(.*)$", screen or ""):
        rest = m.group(1)
        head = re.sub(r"^\W+", "", rest)
        if re.match(r"(not|fail\w*|error|cannot|can't|couldn't|unable)\b|\w*n't\b", head, re.I): continue   # negated reply: the words right after HANDOFF SAVED
        if re.search(r"\bnot saved\b", rest, re.I): continue   # whole-line check
        if head.startswith("Finish"): continue   # our own instruction line, wrapped so that it starts with these words
        n += 1
    return n

def _after_ask(screen, asks=1):
    """#3251: the part of the screen after the last `asks`-th line that starts with HANDOFF NOW (our ask); '' when no ask is on screen."""
    ms = list(re.finditer(r"(?m)^\W*HANDOFF NOW\b.*$", screen or ""))
    return (screen or "")[ms[-min(asks, len(ms))].end():] if ms else ""

def saved_after_ask(screen):
    """#3251: a HANDOFF SAVED reply line AFTER the last HANDOFF NOW line = the answer to our ask (position, not a count: old identical replies scroll off)."""
    return saved_count(_after_ask(screen)) > 0

def fail_cause(screen):
    """#3251: why no handoff was accepted, from the screen after our ask: save refused / replied but not recognised / never replied."""
    tail = _after_ask(screen, 2)      # the retry ask comes after the first answer: look back over both asks
    m = re.search(r"(?mi)^.*handoff save refused.*$", tail)
    if m: return "save refused (" + m.group(0).strip()[:160] + ")"
    if re.search(r"(?m)^\W*HANDOFF SAVED\b", tail): return "replied but the reply was not recognised"
    return "role never replied"

def _try(fn, log, what):
    """#3572: the archive step never breaks a handover: an error is one log line."""
    try: return fn()
    except Exception as e: log(f"{what} failed ({e!r})"); return None

DEFER_MAX, DEFER_BACKOFF_S = 3, 3600      # #4199: 3 deferrals in a row -> ONE alarm, no HANDOFF NOW for an hour

def _defer_path(d):
    sf = d.get("state_file"); return Path(sf).with_name("refresh_defer.json") if sf else None

def _defer_all(d):
    p = _defer_path(d)
    try: return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else {}
    except (OSError, ValueError): return {}

def _defer_get(d, role): return _defer_all(d).get(role) or {}

def _defer_put(d, role, v):
    p = _defer_path(d)
    if not p: return
    a = _defer_all(d)
    if v: a[role] = v
    else: a.pop(role, None)
    try: p.write_text(json.dumps(a), encoding="utf-8")
    except OSError: pass

def _defer_clear(d, role):
    if _defer_get(d, role): _defer_put(d, role, None)

PEND_GRACE_S = 600      # #4204: a pending record this long past its deadline is stale (the watchdog was down): dropped, the next refresh asks afresh

def _pend_path(d):
    sf = d.get("state_file"); return Path(sf).with_name("refresh_pending.json") if sf else None

def _pend_all(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8")) if path and Path(path).exists() else {}
    except (OSError, ValueError): return {}

def _pend_put(d, role, v):
    p = _pend_path(d)
    if not p: return
    a = _pend_all(p)
    if v: a[role] = v
    else: a.pop(role, None)
    try: p.write_text(json.dumps(a), encoding="utf-8")
    except OSError: pass

def pending_roles(state_file, now):
    """#4204: the roles whose refresh asked for a handoff and still waits for it (a later tick resumes them). Stale records are left out."""
    p = Path(state_file).with_name("refresh_pending.json") if state_file else None
    return sorted(r for r, v in _pend_all(p).items() if isinstance(v, dict) and now <= v.get("deadline", 0) + PEND_GRACE_S)

def _defer_note(d, role):
    """The owner-wrote-after-handoff deferral: count it; at DEFER_MAX raise ONE alarm naming the reason and back off."""
    v = _defer_get(d, role); n = int(v.get("n", 0)) + 1; v["n"] = n
    if n >= DEFER_MAX:
        v["until"] = d["now"]() + DEFER_BACKOFF_S; v["n"] = 0
        try: d["tell"]("orchestrator", f"REFRESH DEFERRED {DEFER_MAX} times: {role}'s restart was held back because its handoff is older than the last owner message; no HANDOFF NOW for {DEFER_BACKOFF_S // 60} min")
        except Exception: pass
    _defer_put(d, role, v)

def _ask(d, role, addr, text):
    """HANDOFF NOW + Enter. #5286: the inspector is asked by name (its queue); when queued nothing is typed, so no Enter (it would send the owner's half-written line)."""
    import handoff
    r = d["hc"]("send", handoff.typed_to(role, addr), text)
    if not (isinstance(r, tuple) and str(r[1]).startswith("queued")): d["hc"]("keys", addr, "enter")

def refresh(role, d):
    """#923: hand a control session off and start it fresh. d: hc(*args)->(rc,out), find(role)->terminal dict|None, start(role)->rc,
    live_file, queue, patterns, wait_min, now, sleep, tell(to,text), log(msg), state_file. -> (rc, line): 4 busy, 3 no handoff written."""
    prog = d.get("progress"); every = float(d.get("progress_s", 30)); last = [None]
    def say(state, force=True):      # #2429: one progress line per state change, and every `progress_s` (30 s) while a state lasts
        if not prog: return
        n = d["now"]()
        if force or last[0] is None or n - last[0] >= every:
            last[0] = n; prog(f"refresh {role}: {state}")
    t = d["find"](role)
    if not t: return 4, f"refresh {role}: no live session found"
    addr = t.get("address", "")
    nowait = bool(d.get("nowait"))      # #4204: the watchdog's tick never waits inside the call: it asks, saves a pending record and returns 5; a later tick resumes
    pend = (_pend_all(_pend_path(d)).get(role) or {}) if nowait else {}
    if pend and (pend.get("addr") != addr or d["now"]() > pend.get("deadline", 0) + PEND_GRACE_S): pend = {}      # another session, or a stale record: start afresh
    if _defer_get(d, role).get("until", 0) > d["now"](): return 4, f"refresh {role}: backed off after {DEFER_MAX} deferrals, no HANDOFF NOW until it ends"      # #4199
    try: queue = Path(d["queue"]).read_text(encoding="utf-8") if role == "executor" else ""
    except OSError: queue = ""
    screen = d["hc"]("read", addr)[1] if addr else ""
    mid = bool(d.get("mid_turn"))      # #1654: a never-idle role (handoff_never_idle_roles): its HANDOFF NOW was sent at d["sent_at"]; 'working' does not hold it, 'blocked' still does
    live = Path(d["live_file"])
    before = live.stat().st_mtime if live.exists() else None
    ol = d.get("owner_last"); ot = ol() if callable(ol) else None      # #1353: read once
    import handoff as _H      # #4810: the watchdog's restart of an IDLE skip-save role whose handoff is fresh: no HANDOFF NOW, no save turn, no wait (the busy rules below still hold)
    skip = bool(d.get("skip_save")) and not pend and not mid and _H.save_skippable(before, d["now"](), ot, float(d.get("skip_save_min", _H.SKIP_SAVE_MIN)))
    if pend:      # #4204: resumed: the role is writing its handoff (working is expected); only 'blocked' still holds it
        why = f"{role} is blocked" if t.get("status", "") == "blocked" else ""
    elif mid:
        why = f"{role} is blocked" if t.get("status", "") == "blocked" else ""
    elif d.get("force"):      # #1262: forced (overdue / hard size): only the mid-turn states hold it back, not the screen/queue guess
        why = f"{role} is {t.get('status')}" if t.get("status", "") in BUSY_STATES else ""
    else:
        why = busy_reason(role, t.get("status", ""), queue, screen, d.get("patterns"))
    why = subagent_reason(role, screen, d.get("subagent")) or why      # #3961: forced, mid-turn or not: a running sub-agent always holds the restart (retried next tick, so it happens by itself after the sub-agent ends)
    if why: return 4, f"refresh {role}: busy ({why})"
    sent_at = d.get("sent_at") if mid else None
    if pend: before, sent_at = pend.get("before"), pend.get("sent_at")      # #4204: what the first call saw, so the wait goes on where it was
    fresh = skip or (not pend and not mid and before is not None and d["now"]() - before <= float(d.get("fresh_min", 10)) * 60
             and (ot is None or before >= ot) and saved_reply(screen))      # #1760: an idle role confirmed HANDOFF SAVED on a fresh file (newer than the owner's last message): use it, no second HANDOFF NOW
    saved_before = pend["saved_before"] if pend else saved_count(screen)      # #1787: a HANDOFF SAVED line NEW after our ask counts even when the file is unchanged and old
    import inspector_queue as _IQ      # #5286: an inspector that does not read its queue never sees HANDOFF NOW (nor the owner-wrote one): restart from the last saved handoff
    deaf = role == "inspector" and before is not None and _IQ.stale(d.get("runs"), d["now"]())
    if deaf: fresh, ot, ol = True, None, None
    if fresh: sent_at = None
    elif pend: pass      # #4204: asked by the first call: no second HANDOFF NOW
    elif sent_at is None:      # #1654: mid_turn = the HANDOFF NOW went out already (handoff.tick): never a second one
        hpy = d.get("handoff_py") or "tools/runner/handoff.py"; sd = d.get("state_dir")      # #1087: absolute paths (the inspector does not run in the repo)
        _ask(d, role, addr, handoff_now_text(role, hpy, sd))
    deadline = pend["deadline"] if pend else d["now"]() + d["wait_min"] * 60
    retried = bool(pend["retried"]) if pend else (sent_at is not None or fresh)      # #3251: ONE more HANDOFF NOW when the first window ends with nothing (never in mid_turn: its ask went out already)
    if not fresh: say("waiting for handoff")
    while not fresh:
        say("waiting for handoff", force=False)
        cur = live.stat().st_mtime if live.exists() else None
        if sent_at is not None and cur is not None and cur > sent_at: break      # #1654: kill only once the handoff file is newer than the HANDOFF NOW
        if sent_at is None and cur != before: break
        if sent_at is None:
            now_screen = d["hc"]("read", addr)[1] if addr else ""      # read once per pass
            if cur is not None and cur >= d["now"]() - SAVED_RECENT_S and saved_reply(now_screen): break   # #1311: saved just before, file not rewritten
            if saved_count(now_screen) > saved_before or saved_after_ask(now_screen): break      # #1787: idle role, nothing new to write; #3251: by position
        if d["now"]() >= deadline:
            if not retried:
                retried = True; say("no handoff yet, asking once more")
                hpy = d.get("handoff_py") or "tools/runner/handoff.py"
                _ask(d, role, addr, handoff_now_text(role, hpy, d.get("state_dir")))
                deadline = d["now"]() + d["wait_min"] * 60
                continue
            cause = fail_cause(d["hc"]("read", addr)[1] if addr else "")
            line = f"refresh {role}: no handoff written in {d['wait_min']} min (asked twice): {cause}, nothing killed"
            d["log"](line); d["tell"]("inspector" if role != "inspector" else "orchestrator", f"REFRESH FAILED: {role} wrote no handoff ({cause}), left running")
            _pend_put(d, role, None)
            return 3, line
        if nowait:      # #4204: do not wait here (the tick step has a 120 s limit): keep the state, a later tick checks again
            _pend_put(d, role, dict(addr=addr, before=before, sent_at=sent_at, saved_before=saved_before, deadline=deadline, retried=retried))
            return 5, f"refresh {role}: waiting for its handoff (checked again next tick)"
        d["sleep"](5)
    if not fresh: ot = ol() if callable(ol) else None      # #1353: the owner wrote after the handoff was saved: it is stale, nothing is killed (retry next tick)
    if ot is not None and live.exists() and live.stat().st_mtime < ot and not pend.get("restale"):
        # #2429: ONE new HANDOFF NOW (the old file predates the owner's last message), then the wait continues; still stale at the end = nothing killed
        say("owner wrote after handoff, asking for a new HANDOFF NOW")
        hpy = d.get("handoff_py") or "tools/runner/handoff.py"
        _ask(d, role, addr, handoff_now_text(role, hpy, d.get("state_dir")))
        deadline = d["now"]() + d["wait_min"] * 60
        if nowait:      # #4204: the wait for the new handoff goes on in the next ticks (the loop above, with the stale file as the 'before')
            _pend_put(d, role, dict(addr=addr, before=live.stat().st_mtime, sent_at=None, saved_before=saved_count(d["hc"]("read", addr)[1]), deadline=deadline, retried=True, restale=True))
            return 5, f"refresh {role}: owner wrote after the handoff, waiting for a new one (checked again next tick)"
        for _ in range(int(d["wait_min"] * 60 / 5) + 1):      # bounded by count too: a stuck clock must not loop forever
            if not (live.exists() and live.stat().st_mtime < ot and d["now"]() < deadline): break
            say("waiting for the new handoff", force=False)
            d["sleep"](5)
    if ot is not None and live.exists() and live.stat().st_mtime < ot:
        line = f"refresh {role}: the owner wrote after the handoff, nothing killed"
        _defer_note(d, role); _pend_put(d, role, None)
        d["log"](line); return 4, line
    old = _try(lambda: d["outgoing"](role, t), d["log"], f"archive: {role}") if d.get("outgoing") else None      # #3572: the session to archive, read BEFORE the kill and the new start
    if nowait: _pend_put(d, role, None)
    say("killing the old session")
    d["hc"]("keep", addr, "--off"); d["hc"]("kill", addr); d["hc"]("rm", addr)    # by ADDRESS, never by name
    rc = d["start"](role)
    t2 = d["find"](role) or {}; a2 = t2.get("address", "")      # #2429: the caller can see the session is new (address changed)
    say(f"started (rc {rc})")
    line = f"refresh {role}: restarted fresh from its handoff (rc {rc}); " + (f"new session {a2} (was {addr})" if a2 and a2 != addr else f"address {a2 or 'not found yet'}, was {addr}") + (f"; no save turn (#4810, handoff saved {int((d['now']() - before) / 60)} min before)" if skip and not deaf else "")
    if deaf: line += f"; its queue was unread, no save turn (#5286, handoff saved {int((d['now']() - before) / 60)} min before)"
    d["log"](line); _defer_clear(d, role)
    if old and rc == 0 and d.get("archive_old"): _try(lambda: d["archive_old"](role, old), d["log"], f"archive: {role}")      # #3572: archive_old checks the successor is live
    try:
        sf = Path(d["state_file"]); st = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
        st[role] = d["now"](); sf.write_text(json.dumps(st), encoding="utf-8")
    except (OSError, ValueError): pass
    # #2356: "restarted" goes to the watchdog log only (the line above); REFRESH FAILED still goes to the inspector
    return (0 if rc == 0 else 1), line

def refresh_role(R, role, force=False, mid_turn=False, sent_at=None, owner_last=None, hard=False, progress=None, wait_scale=1, nowait=False, skip_save=False):
    """The ONE real refresh (#923), used by `recover.py refresh <role>` and by the watchdog's handoff_tick (#924). -> (rc, line)
    #1654 mid_turn: a never-idle role (config handoff_never_idle_roles) whose HANDOFF NOW was sent at sent_at is refreshed while 'working'.
    #4810 skip_save: the watchdog's restart of a role in handoff_skip_save_roles whose handoff is fresh: no HANDOFF NOW (the manual refresh never passes it)."""
    import handoff
    if why := not_here(R): return 4, f"refresh {role}: {why}; nothing killed"      # #5323: its session and log are on the machine that holds it
    mid_turn = bool(mid_turn) and sent_at is not None and (bool(hard) or role in tuple(R.CFG.get("handoff_never_idle_roles", ("orchestrator",))))      # #2098 hard: over the hard cap any role
    def find(r):
        for t in R.hc_json("ls", "--all", "--json").get("terminals", []):
            if t.get("state") == "live" and control_role(t) == r: return t
        return None
    def log(m):
        handoff._log(R.RUNS, m)
    return refresh(role, dict(hc=lambda *a: R.hc(*a, timeout=60), find=find, start=lambda r: start_control(R, r),
        live_file=handoff.live_path(role, R.RUNS), queue=R.CFG.get("executor_queue", ""),
        patterns=R.CFG.get("handoff_busy_patterns", DEFAULT_BUSY_PATTERNS), wait_min=float(R.CFG.get("handoff_wait_min", 5)) * max(1, wait_scale),      # #3350: a retry after a failed (rc 124) refresh waits longer
        
        now=time.time, sleep=time.sleep, tell=lambda to, text: R.hc("send", to, text, timeout=30), log=log,
        state_file=R.RUNS / "handoff.json", handoff_py=str(R.HERE / "handoff.py"), state_dir=str(R.RUNS / "roles"), force=force, runs=R.RUNS,
        mid_turn=mid_turn, sent_at=sent_at if mid_turn else None, owner_last=owner_last, progress=progress, nowait=nowait,      # #4204
        skip_save=bool(skip_save) and role in handoff.skip_save_roles(R.CFG), skip_save_min=handoff.skip_save_min(R.CFG),      # #4810
        subagent=_role_subagent(R, role),      # #3999: a manual refresh sees the transcript signal too
        outgoing=lambda r, t: _outgoing(R, r, t), archive_old=lambda r, old: _archive_old(R, r, old)))      # #3572

def _role_subagent(R, role):
    """#3999: the transcript sub-agent check of a control role for refresh_role (same lookup as the watchdog's handoff tick)."""
    import usage_entities as UE
    try: sessions = json.loads((Path(R.RUNS) / "control_sessions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): sessions = {}
    def check():
        mc = R.CFG.get("main_checkout", str(R.ROOT))
        return transcript_subagent_check(role, sessions, UE.projects_root(), control_argv(role, mc, "", model_dir=None)[0], time.time(), UE.known_prompts(), UE.classify)()
    return check

def _outgoing(R, role, t):
    """#3572: the session a handover replaces: id and Remote Control title from control_sessions.json (recorded at its start); the title in a
    still-known old terminal's own argv wins. t = that terminal row, or None (a dead role). Read BEFORE the new start records its own session."""
    import archive_old
    try: rec = json.loads((Path(R.RUNS) / "control_sessions.json").read_text(encoding="utf-8")).get(role) or {}
    except (OSError, ValueError, AttributeError): rec = {}
    if rec.get("harness") == "codex": return {}      # #6177: a Codex session has nothing to archive at claude.ai
    return {"session": rec.get("session") or "", "title": archive_old.rc_title(t) or rec.get("title") or "", "addr": (t or {}).get("address", "")}

def _archive_old(R, role, old):
    """#3572: archive the outgoing session by the archive_old rules, with the terminals as they are now (the successor started).
    The line goes to the factory journal (+ the handoff log); a failed archive also raises ONE alarm (alerts.py)."""
    if not (old or {}).get("session") and not (old or {}).get("title"): return "skipped"      # never recorded: nothing to name, nothing to read
    if not R.CFG.get("cloud_archive"): return "skipped"      # #3617: the real archive path is OFF by default (costs money, owner OK); off = nothing read, run, logged
    import archive_old, handoff
    log = lambda m: handoff._log(R.RUNS, m)
    def journal(event, severity, detail):
        try:
            import factory_journal
            factory_journal.append(source="handoff", event=event, severity=severity, detail=detail)
        except Exception as e: log(f"archive: journal line not written ({e!r})")
    def alarm(subject, text):
        import alerts
        alerts.raise_alarm("ARCHIVE-FAILED", subject, text)
    terms = (R.hc_json("ls", "--all", "--json") or {}).get("terminals", [])
    return archive_old.archive_outgoing(role, old, terms, dict(enabled=True, archive=archive_old.archive_fn(R.CFG.get("archive_cmd") or []),
                                                                has_question=lambda r: _open_question(R, r), journal=journal, alarm=alarm, log=log))

def _open_question(R, role):
    """#3572: True when the role has an unanswered owner question: queued (not posted yet) or posted and not answered (asked from that window or
    by that role); also when the question store cannot be read (fail closed: nothing is archived)."""
    try:
        import owner_q
        st, ok = owner_q._read_state()
        if not ok or any(p.get("window") == role for p in st.get("pending", [])): return True
        cs = owner_q.question_comments()
        if cs is None: return True
        return any(role in (q.get("window"), q.get("source")) for q in owner_q.open_questions(cs))
    except Exception: return True

def refresh_cmd(role):
    R = _R()
    if role not in CONTROL: print(f"usage: recover.py refresh <{'|'.join(CONTROL)}>"); return 2
    rc, line = refresh_role(R, role, progress=lambda m: print(m, flush=True))      # #2429: progress lines, then ONE confirm line
    print(("REFRESH OK: " if rc == 0 else f"REFRESH FAILED (rc {rc}): ") + line, flush=True); return rc

def main():
    R = _R()
    if "--install" in sys.argv or "--remove" in sys.argv: return install(R, **LU.flags(sys.argv))
    import freeze, subprocess, sounds
    if freeze.moved(R.RUNS): print(freeze.why_off(R.RUNS)); return 0      # #5326: also at the start of the machine
    if sys.argv[1:2] == ["refresh"]: return refresh_cmd(sys.argv[2] if len(sys.argv) > 2 else "")
    try:                                              # #27: blocked = double beep, done = soft chime (herdr [ui.sound])
        if sounds.apply(): print("herdr sounds set:", sounds.config_path()); R.hc("server", "reload-config", timeout=30)
    except Exception as e: print("herdr sounds not set:", e)
    def terminals(): return R.with_lanes(R.hc_json("ls", "--all", "--json").get("terminals", []))   # #289: + the poller's cloud lanes
    desktop = __import__("quiet").has_desktop()
    def herdr_up(): return herdr_ready(lambda: R.hc("ls", "--json", timeout=30)[0], lambda: spaces(R), desktop)
    def start_herdr():
        if __import__("quiet").no_desktop("the Herdr window app", print): return      # #5318
        try: subprocess.Popen([R.HERDR_APP], creationflags=R.no_window())      # herdr-only UI mod: app start
        except OSError as e: print("cannot start Herdr:", e); return
        for _ in range(18):                           # up to 90 s for the app and its server
            time.sleep(5)
            if herdr_up(): return
    away = not_here(R)
    for _ in range(0 if "--open" in sys.argv else 9):      # at logon the network may come up late (as in issues() below)
        if not away or __import__("placement").status("control")[0] != "unknown": break
        time.sleep(30); away = not_here(R)
    if away:      # #5323: no role, no task, no merge here; the watchdog carries the messages and takes over by itself when this machine holds the control block
        import beatcheck
        if not herdr_up(): start_herdr()
        stale_locks(R.RUNS, R.pid_alive, boot_time()); beatcheck.install(R); lines = []
        start_watchdog(dict(start=lambda name, sid: start_control(R, name, sid)), {t.get("name") for t in terminals() if t.get("state") == "live"}, lines)
        print("\n".join([away, *lines])); return 0
    clear = lambda a: clear_tab(lambda *x: R.hc(*x, timeout=30), a)
    import inspector_off      # #6835
    ARCHIVE = dict(outgoing=lambda r, t: _outgoing(R, r, t), archive_old=lambda r, old: _archive_old(R, r, old))      # #3572: a dead role started again: its old session is archived
    if "--open" in sys.argv:                          # #25: tools/orchestrator.cmd
        for l in open_oren(dict(herdr_up=herdr_up, start_herdr=start_herdr, terminals=terminals, spaces=lambda: spaces(R),
                                control_space=control_space(R), worker_space=R.CFG["herdr_space"],
                                start=lambda name, sid: start_control(R, name, sid), clear=clear, no_spaces=not desktop, off=inspector_off.away, **ARCHIVE)) or ["everything was running"]:
            print(l)
        return 0
    def issues():
        for k in range(10):                           # at logon the network may come up late
            rc, out = R.gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels")
            if rc == 0:
                try: return [{**i, "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)]
                except (ValueError, KeyError): pass
            if k < 9: time.sleep(30)
        return None
    def reset_merge(n):
        wt = Path(R.CFG["worktree_prefix"] + str(n))
        if not wt.exists() or R.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=wt)[0]: return ""
        R.run(["git", "merge", "--abort"], cwd=wt)
        R.run(["git", "fetch", "-q", R.REMOTE, f"lane/{n}"], cwd=wt)
        if R.run(["git", "rev-parse", "-q", "--verify", f"{R.REMOTE}/lane/{n}"], cwd=wt)[0] == 0:
            R.run(["git", "reset", "-q", "--hard", f"{R.REMOTE}/lane/{n}"], cwd=wt)
            return f"half-done merge in {wt.name} reset to the pushed lane/{n}"
        return f"half-done merge in {wt.name} aborted (lane/{n} was never pushed)"
    def comment(text): R.gh("issue", "comment", str(R.CFG.get("recover_issue", 138)), "--body", text)
    def tell(text):
        print(text)
        R.hc("send", "orchestrator", text, timeout=30)
    R.RUNS.mkdir(parents=True, exist_ok=True)
    import beatcheck
    if beatcheck.install(R): print("could not install the beatcheck task (#365): run python tools/runner/beatcheck.py --install")
    cleared = stale_locks(R.RUNS, R.pid_alive, boot_time())     # first, so a recover.lock left by a crash does not block us
    try:
        with R.FileLock("recover"):
            recover(dict(no_spaces=not desktop, runs=R.RUNS, alive=R.pid_alive, boot=boot_time(), cleared=cleared, herdr_up=herdr_up, start_herdr=start_herdr,
                         terminals=terminals, rm=lambda a: R.hc("rm", a, timeout=30), clear=clear, spaces=lambda: spaces(R),
                         control_space=control_space(R), worker_space=R.CFG["herdr_space"],
                         start=lambda name, sid: start_control(R, name, sid), issues=issues, where=R.where_of, off=inspector_off.away, **ARCHIVE,
                         lock_held=lambda n: R.FileLock(f"issue-{n}").held_by_other(), reset_merge=reset_merge,
                         relabel=lambda n: R.set_labels(n, add=["ready-for-agent"], remove=["in-progress"]),
                         unfreeze=lambda: freeze.unfreeze(R.RUNS), comment=comment, tell=tell))
    except R.Blocked:
        print("recover is already running")
    return 0

if __name__ == "__main__":
    __import__("israel_time").use_il_clock()      # #5688
    sys.exit(main())
