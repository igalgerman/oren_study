"""#5717 lean start of every local session kind: unused connectors and skill lists are not loaded.
Run: python3 tools/runner/test_lean_start.py"""
import json, os, sys, tempfile, time
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
os.environ["CLAUDE_PROJECTS"] = tempfile.mkdtemp(prefix="proj-test-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import lean_start as L, recover as RC, owner_task as O

NOW = time.time()
def stamp(ts): return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts))
def session(root, sid, prompt, tools=(), ts=NOW - 3600, tokens=1000, errors=(), sub=()):
    """One transcript: the first prompt, one assistant call with the tool_use blocks, the tool results that are errors."""
    d = Path(root) / "-w"; d.mkdir(parents=True, exist_ok=True)
    def call(mid, blocks, n): return {"type": "assistant", "timestamp": stamp(ts), "message": {"id": mid, "content": blocks,
                                      "usage": {"input_tokens": 1, "cache_creation_input_tokens": n - 1, "cache_read_input_tokens": 0, "output_tokens": 5}}}
    uses = [{"type": "tool_use", "name": n, "input": i} for n, i in tools]
    rows = [{"type": "user", "timestamp": stamp(ts), "message": {"content": prompt}}, call(sid + "a", uses, tokens), call(sid + "b", [], tokens * 9)]
    rows += [{"type": "user", "timestamp": stamp(ts), "message": {"content": [{"type": "tool_result", "is_error": bad, "content": text}]}} for bad, text in errors]
    (d / f"{sid}.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    if sub:
        s = d / sid / "subagents"; s.mkdir(parents=True, exist_ok=True)
        (s / "agent-1.jsonl").write_text(json.dumps(call(sid + "s", [{"type": "tool_use", "name": n, "input": {}} for n in sub], 50)), encoding="utf-8")

# the server's real connectors, as `claude mcp list` prints them (names normalised like the tool names)
LIST = ("Checking MCP server health...\n\n"
        "claude.ai Slack: https://mcp.slack.com/mcp - ✓ Connected\n"
        "claude.ai Google Drive: https://drivemcp.example/mcp (HTTP) - ! Needs authentication\n"
        "claude.ai Cloudflare Developer Platform: https://bindings.example/sse - ✓ Connected\n"
        "plugin:playwright:playwright: npx @playwright/mcp@latest - ✓ Connected\n")
assert L.parse_mcp_list(LIST) == ["claude_ai_Slack", "claude_ai_Google_Drive", "claude_ai_Cloudflare_Developer_Platform", "plugin_playwright_playwright"]
assert L.parse_mcp_list("No MCP servers configured. Use `claude mcp add` to add a server.") == []

hand = lambda r: RC.control_argv(r, "/m", "P")[1][-1]
root, runs = tempfile.mkdtemp(), tempfile.mkdtemp()
session(root, "o1", hand("orchestrator"), [("mcp__claude_ai_Cloudflare_Developer_Platform__d1_query", {})], sub=["mcp__claude_ai_Google_Drive__search"])
session(root, "i1", hand("inbox"), [("Skill", {"skill": "mattpocock-skills:triage"})])
session(root, "e1", hand("executor"), [("Skill", {"skill": "mattpocock-skills:handoff"})])      # a plugin skill with no project copy
session(root, "p1", hand("inspector"))
session(root, "t1", O.spawn_cmd("hc", 7, "t", "local", ".", lean=[])[-1], [("mcp__claude_ai_Slack__send", {})])
session(root, "old", hand("inbox"), [("mcp__claude_ai_Slack__send", {})], ts=NOW - 40 * 86400)
os.utime(Path(root) / "-w" / "old.jsonl", (NOW - 40 * 86400,) * 2)
listed = []
def mcp_list(): listed.append(1); return LIST
kw = dict(runs=runs, root=root, mcp_list=mcp_list, now=NOW)

# connectors: only what that kind used in 30 days, rebuilt from the real list; a sub-agent's use counts
orch = L.unused("orchestrator", **kw)
assert "claude_ai_Slack" in orch and "claude_ai_Cloudflare_Developer_Platform" not in orch and "claude_ai_Google_Drive" not in orch, orch
assert "claude-artifacts" in orch, "a server known before (#4841) and unused stays off"
inbox = L.unused("inbox", **kw)
assert {"claude_ai_Slack", "claude_ai_Google_Drive", "claude_ai_Cloudflare_Developer_Platform", "plugin_playwright_playwright"} <= set(inbox), ("older than 30 days does not count", inbox)
assert "claude_ai_Slack" not in L.unused("inspector", **kw), "the inspector keeps Slack"
assert "claude_ai_Slack" not in L.unused("owner-task", **kw) and "claude_ai_Google_Drive" in L.unused("owner-task", **kw)
assert len(listed) == 1, "the list is read once and kept (cache)"
assert L.unused("intake", **kw) == [], "a kind with no session in 30 days is not guessed: nothing is cut"
assert L.unused("executor", runs=tempfile.mkdtemp(), root=tempfile.mkdtemp(), mcp_list=lambda: "", now=NOW) == list(RC.UNUSED_MCP["executor"]), "no transcripts: the measured list"
print("ok connectors per kind")

# skill lists: built-ins off by name (workflow-authoring stays: off, it makes the first call bigger), never a project skill
project = {p.name for p in (HERE.parent.parent / ".claude" / "skills").iterdir()}
for kind in L.KINDS:
    off = L.settings(kind, **kw)["skillOverrides"]
    assert set(off.values()) == {"off"} and {"code-review", "claude-api", "loop"} <= set(off), off
    assert not set(off) & (project | {"workflow-authoring"}), set(off) & project
# the plugin that repeats the mp- skills: off, but stays where a session needs a skill of it that has no project copy
for kind in ("orchestrator", "inbox", "inspector", "owner-task"):
    assert L.settings(kind, **kw)["enabledPlugins"] == {L.PLUGIN: False}, kind
assert "enabledPlugins" not in L.settings("executor", **kw), "it used mattpocock-skills:handoff"
assert "enabledPlugins" not in L.settings("intake", **kw), "intake windows start with /grill-me, a plugin skill"
assert L.PLUGIN in json.loads((HERE.parent.parent / ".claude" / "settings.json").read_text(encoding="utf-8"))["enabledPlugins"]
print("ok skill lists")

# every local start path passes them
for role in RC.CONTROL:
    a = RC.control_argv(role, "/m", "P", lean=L.lean(role, **kw))[1]
    st = json.loads(a[a.index("--settings") + 1])
    assert st["skillOverrides"] and st["hooks"]["PreToolUse"], role
    assert a[a.index("--disallowedTools") + 1].split(",") == ["mcp__" + s for s in L.unused(role, **kw)]
    assert a[a.index("--disallowedTools") + 2].startswith("--"), "the variadic flag never swallows the prompt"
    assert json.loads(RC.control_argv(role, "/m", "P")[1][a.index("--settings") + 1])["skillOverrides"], "the default is lean too"
flags = L.flags("owner-task", **kw)
c = O.spawn_cmd("hc", 7, "t", "local", ".", lean=flags)
at = c.index("claude")
assert c[at + 1] == "--model" and c[-1 - len(flags):-1] == flags and c[-3] == "--settings" and c[-1].startswith("Owner task:"), c
assert "--settings" in O.spawn_cmd("hc", 7, "t", "local", ".")     # the real default, without a given list
# an intake window: the watchdog's own start, and the inbox's /idea command (through a settings file: $(...) does not keep JSON quotes)
import watchdog as W
started = []
class Terms:
    def run(self, *a, **k): started.append(a); return 0, ""
W.R.TERMS = Terms(); W.R.space_args = lambda name: []; W.mark_waiting = lambda ts: ts; W.log = lambda *a: None
W._gh_read = lambda *a: (0, json.dumps([{"number": 9, "labels": [{"name": "needs-triage"}], "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z", "title": "t"}]))
W.pick_intake = lambda issues, ts, tried, now: issues[0]; W.stale_triage = lambda *a: []
W.INTAKE_TRIED = Path(tempfile.mkdtemp()) / "tried.json"
W.check_intake([])
a = list(started[0]); at = a.index("--model")
assert "--settings" in a and a.index("--settings") > a.index("role=intake") and "skillOverrides" in json.loads(a[a.index("--settings") + 1]) and a[-1].startswith(("/grill-me", '"/grill-me', "Read")), a
line = L.cli_flags("intake", **kw)
assert line.split()[-2] == "--settings" and "skillOverrides" in json.loads(Path(line.split()[-1]).read_text(encoding="utf-8")), line
idea = (HERE.parent.parent / ".claude" / "commands" / "idea.md").read_text(encoding="utf-8")
assert "$(python3 tools/runner/lean_start.py flags intake) \\\"/grill-me" in idea or "lean_start.py flags intake) \"/grill-me" in idea
# no start prompt or command names a plugin skill the session no longer loads
for text in (RC.INBOX_PROMPT, RC.TRIAGE_STEPS, idea, *((HERE.parent.parent / ".claude" / "commands" / f"{n}.md").read_text(encoding="utf-8") for n in ("task", "bug")),
             (HERE.parent.parent / "FLOW.md").read_text(encoding="utf-8")):
    assert "mattpocock-skills:" not in text
print("ok every local start path")

# 48 h after: ONE comment with first-call tokens before/after per kind and the missing-tool / missing-skill errors
runs, root, posts = tempfile.mkdtemp(), tempfile.mkdtemp(), []
def gh(*a): posts.append(a); return 0, ""
L.report_tick(gh, now=NOW - 49 * 3600, runs=runs, root=root)      # the first tick only notes the start
assert posts == []
session(root, "b1", hand("inbox"), ts=NOW - 60 * 3600, tokens=40000)
session(root, "a1", hand("inbox"), ts=NOW - 3600, tokens=30000, errors=[(True, "<tool_use_error>Error: No such tool available: mcp__claude_ai_Slack__x</tool_use_error>"),
                                                                       (True, "<tool_use_error>Unknown skill: mattpocock-skills:tdd</tool_use_error>"),
                                                                       (False, "a file that says Unknown skill: x"), (True, "Exit code 1: tool not found in PATH")])
L.report_tick(gh, now=NOW - 3600 * 2, runs=runs, root=root)
assert posts == [], "not yet 48 h"
assert L.report_tick(lambda *a: (1, "rate limit"), now=NOW, runs=runs, root=root) is False
L.report_tick(gh, now=NOW, runs=runs, root=root); L.report_tick(gh, now=NOW + 60, runs=runs, root=root)
assert len(posts) == 1 and posts[0][:3] == ("issue", "comment", "5717"), posts
body = posts[0][-1]
assert "inbox: before 40000 (1 sessions), after 30000 (1 sessions)" in body and "errors: 2" in body and "syncClaudeAiSkills" in body, body
src = (HERE / "watchdog.py").read_text(encoding="utf-8")
assert 'step("lean_start_report"' in src, "the watchdog tick calls the report"
print("ok 48 h report")
