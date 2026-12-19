# #3600: the rule "original characters and art only (no copyrighted characters/brands)" gets a first deterministic guard: a denylist of well-known
# character/brand names that must not appear in the game source (oren2/*.js, *.css, core.html; index.html is the build of those). A line may carry
# `brand-ok:` plus a reason (e.g. a word that is also plain Hebrew/English). The list is a floor, not the whole rule: reviewers still judge new art and names.
# The self-test feeds a text with a brand through the same check. Run: python3 oren2/ci/test_no_brands.py
import re, sys
from pathlib import Path

G = Path(__file__).resolve().parents[1]
BRANDS = ["pokemon", "pok\u00e9mon", "pikachu", "mario", "luigi", "zelda", "minecraft", "roblox", "fortnite", "disney", "pixar", "peppa", "bluey",
          "spiderman", "spider-man", "batman", "superman", "mickey mouse", "hello kitty", "paw patrol", "sonic the hedgehog", "angry birds",
          "harry potter", "star wars", "youtube", "tiktok", "nintendo", "playstation", "lego",
          "\u05e4\u05d5\u05e7\u05d9\u05de\u05d5\u05df", "\u05de\u05e8\u05d9\u05d5", "\u05de\u05d9\u05d9\u05e0\u05e7\u05e8\u05d0\u05e4\u05d8", "\u05d3\u05d9\u05e1\u05e0\u05d9"]
RX = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(b) for b in BRANDS) + r")(?!\w)", re.I)

def offenders(texts):
    """texts: {name: text} -> ['name:line word'] for every line naming a brand without a `brand-ok:` marker."""
    out = []
    for name, t in texts.items():
        for n, line in enumerate(t.splitlines(), 1):
            if "brand-ok:" in line: continue
            m = RX.search(line)
            if m: out.append(f"{name}:{n} {m.group(0)}")
    return out

def sources():
    files = sorted(p for p in G.glob("*") if p.suffix in (".js", ".css") or p.name == "core.html")
    return {p.name: p.read_text(encoding="utf-8", errors="replace") for p in files}

if __name__ == "__main__":
    src = sources()
    assert len(src) > 20 and "core.html" in src, "game source not found"
    bad = offenders(src)
    assert not bad, "a copyrighted character or brand name is in the game source (CLAUDE.md 'Content', #3600):\n" + "\n".join(bad[:40])
    # self-test: the check finds brands (any case, Hebrew too), skips marked lines and words that merely contain one
    assert offenders({"a.js": "const x='Pikachu'"}) == ["a.js:1 Pikachu"]
    assert offenders({"a.js": "ok\nlet y='\u05de\u05e8\u05d9\u05d5 \u05d4\u05d5\u05dc\u05da'"}) == ["a.js:2 \u05de\u05e8\u05d9\u05d5"]
    assert offenders({"a.js": "// MINECRAFT-style blocks"}) == ["a.js:1 MINECRAFT"]
    assert offenders({"a.js": "x='mario' // brand-ok: a test word"}) == []
    assert offenders({"a.js": "const marionette=1, legolas=2, unlego=3"}) == []
    print("ok #3600 no brand names in", len(src), "game source files")
