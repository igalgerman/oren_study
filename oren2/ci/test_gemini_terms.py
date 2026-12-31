# #6806 no Gemini call comes back from the game site while the pause holds (oren2/docs/gemini-terms.md): the worker refuses the four
# routes before any code that reaches Google, voicecheck.js asks for none of them, and the page records the pause and its cost.
# Behaviour: oren2/tests/worker.test.js and voicecheck.test.js. Run: python3 oren2/ci/test_gemini_terms.py
import pathlib, re

G = pathlib.Path(__file__).resolve().parents[1]
page = (G / "docs" / "gemini-terms.md").read_text(encoding="utf-8")

def line(start):
    found = [l for l in page.splitlines() if l.startswith(start)]
    assert len(found) == 1, ("gemini-terms.md needs exactly one line starting " + start, found)
    return found[0]

assert "replace Gemini with the local checker, then delete the old routes" in line("**Final ("), line("**Final (")

worker = (G / "cf" / "tools" / "make_worker.py").read_text(encoding="utf-8")
# one unconditional refusal line (no extra condition: GEMINI_KEY set or not) ahead of every Gemini call
refusal = re.search(r"""(?m)^ if\(\[([^\]]*)\]\.includes\(u\.pathname\)\)return new Response\('\{"ok":false,"why":"gemini paused"\}'""", worker)
assert refusal, "the worker no longer refuses the Gemini routes"
assert set(re.findall(r"'([^']+)'", refusal[1])) >= {"/api/tts/" + r for r in ("gm", "verify", "nikud", "respell")}, refusal[1]
for f in (G / "cf" / "tools").glob("*.py"):
    src = f.read_text(encoding="utf-8")
    for call in re.finditer("generativelanguage|aiplatform", src):
        assert f.name == "make_worker.py" and call.start() > refusal.start(), "a Gemini call ahead of the refusal: " + f.name
for f in (G / "cf" / "tools").glob("*_part.js"):
    assert not re.search("generativelanguage|aiplatform", f.read_text(encoding="utf-8")), "a Gemini call in " + f.name

code = (G / "cf" / "tools" / "voicecheck.js").read_text(encoding="utf-8")
assert re.search(r"async function gemini\([^)]*\) \{[^\n]*\n  throw new Stop\(PAUSED\);", code), "voicecheck.js asks Gemini again"
for l in code.splitlines():   # every request to these routes goes through gemini(), which throws
    l = l.split("//")[0]
    for hit in re.finditer(r"['\"`]/api/tts/(verify|nikud|respell|gm)\b", l):
        assert l[:hit.start()].endswith(("gemini(", "p === ")), "voicecheck.js sends to a Gemini route directly: " + l.strip()

paused = line("**Paused (")
assert "#6806" in paused, paused
assert "no automatic check listens" in line("- **Accepted cost:**"), "the page must say what the pause costs"
assert "#5769) was closed as not planned" in page and "are deleted in #5769" not in page, "#5769 is closed: no task deletes the routes"
print("ok: no Gemini call from the game site; gemini-terms.md records the pause")
