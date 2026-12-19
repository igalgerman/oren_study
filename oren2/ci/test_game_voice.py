# #3600: the rule "game voice is fixed: Google he-IL-Chirp3-HD-Kore at 0.9" (was prose in CLAUDE.md) is a test now.
# The three places that name the game voice (the core, the pregen tool, the worker) must all say Kore at 0.9; a changed voice or rate fails with file + line.
# The self-test below feeds a broken copy through the same check, so the check itself cannot go silent. Run: python3 oren2/ci/test_game_voice.py
import re, sys
from pathlib import Path

G = Path(__file__).resolve().parents[1]
VOICE, RATE = "he-IL-Chirp3-HD-Kore", "0.9"
# file -> patterns that capture (voice, rate) of the game voice constants in it
SITES = {
    "core.html": [r"GVOICE\s*=\s*'([^']+)'\s*,\s*GRATE\s*=\s*([\d.]+)"],
    "cf/tools/pregen.js": [r"\bGV\s*=\s*'([^']+)'\s*,\s*GR\s*=\s*([\d.]+)"],
    "cf/tools/make_worker.py": [r"GAME_VOICE\s*=\s*'([^']+)'\s*,\s*GAME_RATE\s*=\s*([\d.]+)",
                                r"v=b\.v\|\|'([^']+)',rt=\+b\.r\|\|([\d.]+)"],
}

def problems(texts):
    """texts: {relative file: its text} -> list of 'file:line what is wrong' (a missing constant counts too)."""
    out = []
    for f, pats in SITES.items():
        t = texts.get(f)
        if t is None: out.append(f"{f}: file missing"); continue
        for p in pats:
            ms = list(re.finditer(p, t))
            if not ms: out.append(f"{f}: game voice constant not found (pattern {p[:30]}...)")
            for m in ms:
                line = t.count("\n", 0, m.start()) + 1
                if m.group(1) != VOICE or m.group(2) != RATE:
                    out.append(f"{f}:{line} game voice is {m.group(1)} at {m.group(2)}, must be {VOICE} at {RATE}")
    return out

def real():
    return {f: (G / f).read_text(encoding="utf-8") for f in SITES if (G / f).exists()}

if __name__ == "__main__":
    texts = real()
    bad = problems(texts)
    assert not bad, "game voice changed (CLAUDE.md rule, #3600):\n" + "\n".join(bad)
    # self-test: each kind of break is caught, in each file
    for f, t in texts.items():
        for old, new in ((VOICE, "he-IL-Chirp3-HD-Puck"), ("0.9", "0.85")):
            broken = dict(texts); broken[f] = t.replace(old, new)
            if broken[f] == t: continue
            got = problems(broken)
            assert got and all(x.startswith(f) for x in got), f"{f}: changing {old} to {new} was not caught: {got}"
    gone = dict(texts); gone["core.html"] = texts["core.html"].replace("GVOICE", "OTHER")
    assert problems(gone), "a removed constant must fail"
    print("ok #3600 game voice is Kore at 0.9 in", len(SITES), "files")
