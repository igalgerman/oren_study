#!/usr/bin/env python3
"""#3733 the old console address is gone from the repo: the console lives on its own site (#3730), the game site only redirects (302) / answers 410 on the old routes.
Fails with the list of files and lines that still name the OLD address (the game site host) together with a console route (/console, /api/console/*, /mcp, /oauth/*,
/.well-known/oauth-*, /api/gh-webhook, /api/gh-events). Two checks: the same LINE has the host followed by a route (a link, a curl line, a to-do step), and, for code and workflow files (not tests), the same FILE
holds the host (a constant like SITE = ...) and a console route (the script that builds the URL from the pieces). The game's own /api/mcp and /api/log, /api/tts ... are not console routes.
Allowed: this test, and the explicit list below, each with its reason (the list only shrinks).
Run: python3 tools/test_old_console_address.py"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = re.compile(r"(?<![\w.-])oren-game\.pages\.dev")           # the game site itself; a preview (pr-12.oren-game...) is the game's too, and never carries a console
PATHS = r"(?:/api/console(?![\w-])|/console(?![\w-])|/mcp(?![\w-])|/oauth/|/\.well-known/oauth-|/api/gh-webhook|/api/gh-events)"
URL = re.compile(r"oren-game\.pages\.dev" + PATHS)                  # the host followed by a console route: a link or a curl line
ROUTE = re.compile(r"""["'`]""" + PATHS)                                # a console route as a string: what a script appends to a host constant
TEST = re.compile(r"(^|/)test_[^/]*$|\.test\.js$")                  # a test may name the old address as a fixture (its links are still checked line by line)
CODE = (".py", ".js", ".sh", ".yml", ".yaml", ".toml", ".json", ".ps1", ".cmd")
ALLOWED = {
    "tools/test_old_console_address.py": "this test",
    "oren2/cf/tools/make_worker.py": "the redirect itself (#3733): the game worker's old routes",
    "oren2/tests/worker.test.js": "the redirect's test",
    "tools/runner/old_console_hits.py": "reads the hits on the old routes",
    "tools/runner/test_old_console_hits.py": "its test",
    "tools/owner_scripts/3445_factory_read_key.py": "a pending owner script that makes the factory key on the GAME site; the factory key of the console site is made by 3730_console_project.py, "
                                                  "so this one and its to-do card are removed with the console paste (the 7-day follow-up of #3733)",
}

def tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    return [f for f in out if f and not f.startswith(("oren2/index.html", "oren2/cf/public/")) and "node_modules" not in f and "/.runs/" not in f]

def scan(files, read):
    bad = []
    for f in files:
        if f in ALLOWED: continue
        try: text = read(f)
        except (OSError, UnicodeDecodeError): continue
        if not HOST.search(text): continue
        for n, line in enumerate(text.split("\n"), 1):
            if URL.search(line): bad.append(f"{f}:{n}: {line.strip()[:140]}")
        if f.endswith(CODE) and not TEST.search(f) and ROUTE.search(text) and not any(b.startswith(f + ":") for b in bad):
            bad.append(f"{f}: names the old host and builds a console route (same file)")
    return bad

def main():
    bad = scan(tracked(), lambda f: (ROOT / f).read_text(encoding="utf-8"))
    assert not bad, "the old console address (the game site) is still named; use the console's own address (sw-factory, console.json url):\n  " + "\n  ".join(bad)
    # the scan itself works: it catches a link, a curl line and a script that builds the route, and lets the game's own routes through
    fake = {"a.md": "open https://oren-game.pages.dev/console now", "b.md": "curl https://oren-game.pages.dev/api/console/factory", "c.py": 'SITE = "https://oren-game.pages.dev"\nget(SITE + "/api/console/now")',
            "d.md": "https://oren-game.pages.dev/api/mcp and https://oren-game.pages.dev/api/log/summary and https://pr-9.oren-game.pages.dev/", "e.md": "https://sw-factory.pages.dev/console"}
    got = scan(list(fake), fake.__getitem__)
    assert [g.split(":")[0] for g in got] == ["a.md", "b.md", "c.py"], got
    print("PASS test_old_console_address")

if __name__ == "__main__": main()
