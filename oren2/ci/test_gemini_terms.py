# #6792 oren2/docs/gemini-terms.md says what was decided and what happens until then; both are read here, the second against the code,
# so whoever pauses or removes the Gemini sweep has to update the page. Run: python3 oren2/ci/test_gemini_terms.py
import pathlib, re

G = pathlib.Path(__file__).resolve().parents[1]
page = (G / "docs" / "gemini-terms.md").read_text(encoding="utf-8")

def line(start):
    found = [l for l in page.splitlines() if l.startswith(start)]
    assert len(found) == 1, ("gemini-terms.md needs exactly one line starting " + start, found)
    return found[0]

assert "replace Gemini with the local checker, then delete the old routes" in line("**Final ("), line("**Final (")

# the sweep as main runs it: a job of deploy.yml runs voicecheck.js without --local, and that sends to the Gemini routes
job = re.split(r"(?m)^  [\w-]+:[ \t]*$", (G.parent / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8").split("\n  voicecheck:", 1)[-1])[0]
code = (G / "cf" / "tools" / "voicecheck.js").read_text(encoding="utf-8")
assert re.search(r"(?m)^ +run: node oren2/cf/tools/voicecheck\.js *$", job) and all("gemini('/api/tts/" + r in code for r in ("verify", "nikud", "respell")), \
    "the Gemini sweep changed: update 'Until the replacement is ready' in gemini-terms.md and this test"
until = line("**Until the replacement is ready:**")
assert "not paused" in until and "`voicecheck` job of `deploy.yml`" in until, until
assert "#5769) was closed as not planned" in page and "are deleted in #5769" not in page, "#5769 is closed: no task deletes the routes"
print("ok: gemini-terms.md names the decision, and the sweep that still calls Gemini")
