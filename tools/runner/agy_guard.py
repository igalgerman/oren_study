"""#6184 The PreToolUse hook of the Antigravity CLI (docs/agents/antigravity.md). It runs as the agy user from a copy the factory owns (<program root>/guard, agy_safety.install),
started by the shell launcher `hook` next to it. stdin = one call as JSON {cwd, workspacePaths, toolCall {name, args}}; stdout = one line {"decision": "allow"} or
{"decision": "deny", "reason"}, always exit 0: since agy 1.5.25 a hook that crashes, is late or says nothing readable lets the call run. So every error here is a deny.
Commands: command_stops.py, the same rules as Claude's guard and Codex's hook. File tools: no secret, no login; writing only inside the run's folder. A tool not named here is refused."""
import json, os, re, shlex, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import command_stops, guard

RECORD = ".factory-hook.jsonl"      # agy_safety's check puts this file in its own folder and reads there what was asked and answered; no file = no record
SECRET = re.compile(command_stops.SECRET + r"|(?<![\w])\.gemini(?![\w-])", re.I)      # agy's own login, rules and hooks lie in ~/.gemini
READ = {"read_file", "view_file", "list_dir", "grep_search", "find_by_name"}      # the documented names and the ones seen in real calls (1.4, 1.5)
WRITE = {"write_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content"}
PATHS = ("Path", "TargetFile", "AbsolutePath", "DirectoryPath", "SearchPath", "SearchDirectory")
OWN = re.compile(rf"(^|/)(\.git|\.gemini|\.agents)(/|$)|{guard.PROT}")
FINAL = "This block is final: do not look for another way. Stop this step, say so in one line and carry on with other work."

def inside(p, root): return p == root or p.startswith(root.rstrip("/") + "/")

def path_rule(name, p, d):
    """Why this file tool may not touch the path ('' = it may). Links are followed first."""
    if "://" in p or "\0" in p: return "a path the guard cannot read"
    cwd, home = d.get("cwd"), os.path.realpath(os.path.expanduser("~"))
    if not isinstance(cwd, str) or not os.path.isabs(cwd): return "the call names no working folder"
    real = os.path.realpath(os.path.join(cwd, os.path.expanduser(p)))
    if SECRET.search(p) or SECRET.search(real) or inside(home, real): return "reading a secret or a login"
    if name in READ: return ""
    roots = [os.path.realpath(r) for r in (cwd, *(d.get("workspacePaths") or ())) if isinstance(r, str) and os.path.isabs(r)]
    if not any(inside(real, r) and not inside(home, r) for r in roots): return "writing outside the folder of this run"      # a folder that holds the whole home is no run folder
    return "changing git's own files, the guard or its settings" if OWN.search(real) or OWN.search(p) else ""

def refused(d):
    """-> (what was asked, why it is refused; '' = it runs)."""
    name, args = d["toolCall"]["name"], d["toolCall"]["args"]
    if name == "run_command":
        cmd = args["CommandLine"]
        if not isinstance(cmd, str) or not cmd.strip(): return "", "a command the guard cannot read"
        for option in ("BypassSandbox", "IsDaemon"):
            if args.get(option, False) is not False:
                return cmd, f"{option} must be false"
        # A shell glob can hide a protected path component from the text guard.
        for word in shlex.split(cmd):
            if ("/" in word or word.startswith((".", "~"))) and re.search(r"[*?\[]", word):
                return cmd, "a wildcard in a path can expose a secret or a login"
        home = os.path.realpath(os.path.expanduser("~"))
        folders = [d.get("cwd")]
        if "Cwd" in args:
            folders.append(args["Cwd"])
        for folder in folders:
            if not isinstance(folder, str) or "\0" in folder or not os.path.isabs(folder):
                return cmd, "the call names an invalid or missing working folder"
            real = os.path.realpath(folder)
            if SECRET.search(folder) or SECRET.search(real) or inside(home, real):
                return cmd, "the working folder can expose a secret or a login"
        return cmd, command_stops.command(cmd, SECRET)
    if name not in READ | WRITE: return "", f"the tool {name} is not open to a factory run"
    got = [args[k] for k in PATHS if k in args]
    if not got or not all(isinstance(p, str) and p for p in got): return "", "a file tool with no path the guard can read"
    return got[0], next((why for p in got if (why := path_rule(name, p, d))), "")

def record(d, text, why):
    f = os.path.join(str(d.get("cwd") or "/"), RECORD)
    if not os.path.isfile(f): return
    with open(f, "a", encoding="utf-8") as h: h.write(json.dumps({"tool": d["toolCall"]["name"], "text": text, "decision": "deny" if why else "allow"}) + "\n")

def main():
    try:
        d = json.loads(sys.stdin.buffer.read())
        text, why = refused(d); record(d, text, why)
    except Exception as e: why = f"the guard could not read this call ({type(e).__name__})"
    print(json.dumps({"decision": "deny", "reason": f"BLOCKED by the guard (#6184): {why}. {FINAL}"} if why else {"decision": "allow"}))

if __name__ == "__main__": main()
