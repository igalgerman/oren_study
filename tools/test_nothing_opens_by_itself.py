"""#875 "nothing opens by itself": no code path under tools/ opens a browser, a window, a toast or a sound for an owner question.
The owner answers on the console, on the panel, or in the chat with the inspector. Only the few openers the owner starts himself may stay (OWNER_STARTED).
Run: python3 tools/test_nothing_opens_by_itself.py"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"

# owner-started openers: each runs only when he types the command himself, never from the watchdog; the reason is part of the list
OWNER_STARTED = {
    "tools/runner/dashboard.py": "python tools/runner/dashboard.py: the owner's own dashboard page opens when he runs it by hand",
    "tools/set-token.ps1": "tools/set-token.cmd: opens the Cloudflare token page when the owner runs it himself",
    "tools/setup/setup.ps1": "PC setup (#865): the owner runs it by hand; it starts the herdr app once, never for a question",
}
# not for an owner question: herdr's own blocked / done sounds, for the sessions of a factory that runs on the server (#5303, owner 23 Dec: "make sure all like now")
SESSION_SOUNDS = {"tools/runner/sounds.py": "play(): called only by tools/move/window.py, for the sessions in show_sessions"}
OPENERS = re.compile(r"webbrowser|os\.startfile|Start-Process|winsound|mciSendString|MessageBeep|notify-send|osascript|BurntToast|ToastNotification|NotifyIcon|ShowBalloonTip|xdg-open"
                     r"|msedge|chrome\.exe|cmd /c start|Invoke-Item|explorer\.exe|ASK_NO_BROWSER|tools/ask|\bask\.py\b|terminal\.new")
SKIP_DIRS = {"__pycache__", "node_modules", ".runs", "console", "skill_eval"}   # tools/console is the web console (its own JS), not an opener of the PC

def scan():
    """-> {repo-relative path: [first matching opener words]} for every non-test source file under tools/."""
    out = {}
    for p in sorted(TOOLS.rglob("*")):
        if not p.is_file() or p.suffix not in (".py", ".ps1", ".cmd", ".bat", ".sh", ".js") or SKIP_DIRS & set(p.relative_to(TOOLS).parts): continue
        if p.name.startswith("test_") or p.name.endswith("_test.py"): continue
        if p == Path(__file__).resolve(): continue
        hits = sorted({m.group(0) for m in OPENERS.finditer(p.read_text(encoding="utf-8", errors="replace"))})
        if hits: out[p.relative_to(ROOT).as_posix()] = hits
    return out

found = scan()
stray = {f: h for f, h in found.items() if f not in {**OWNER_STARTED, **SESSION_SOUNDS}}
assert not stray, "#875: code under tools/ that can open something by itself (only OWNER_STARTED may): " + "; ".join(f"{f}: {h}" for f, h in stray.items())
gone = [f for f in {**OWNER_STARTED, **SESSION_SOUNDS} if f not in found]
assert not gone, "#875: OWNER_STARTED lists files that no longer open anything (remove them from the list): " + ", ".join(gone)

# the question page is gone as a thing: no folder, no config reader
assert not (TOOLS / "ask").exists(), "#875: tools/ask (the PC question page) is deleted"
readers = []
for p in sorted(TOOLS.rglob("*.py")):
    if SKIP_DIRS & set(p.relative_to(TOOLS).parts) or p.name in ("test_owner_script_3303.py", "3303_ask_page_off.py", Path(__file__).name): continue
    src = p.read_text(encoding="utf-8", errors="replace")
    if p == TOOLS / "runner" / "rule_trial.py": src = src.replace('"console_answers", "ask_page", ', "")   # #5907: its SETTINGS list only names the dead key as "not a rule"
    if "ask_page" in src: readers.append(p.relative_to(ROOT).as_posix())
assert not readers, "#875: ask_page is read nowhere (the dead config.toml line is left for #3378): " + ", ".join(readers)

# the owner-question code never starts a process of its own with a window (hc run / Popen): it only posts, reads and relays
for f in ("qwin.py", "owner_q.py", "console_mirror.py", "owner_push.py", "merge_ok.py", "stuck.py"):
    src = (TOOLS / "runner" / f).read_text(encoding="utf-8")
    bad = re.findall(r"Popen\(|\"--bg\"|terminal\.pin|terminal\.new|_spawn\(", src)
    assert not bad, f"#875: tools/runner/{f} starts a process or a window: {bad}"

players = [p.relative_to(ROOT).as_posix() for p in sorted(TOOLS.rglob("*.py")) if not p.name.startswith("test_") and "sounds.play(" in p.read_text(encoding="utf-8", errors="replace")]
assert players == ["tools/move/window.py"], f"#875: only the server's sessions may sound: {players}"

print("ok #875 nothing opens by itself")
