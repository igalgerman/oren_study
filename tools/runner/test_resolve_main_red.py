"""#4842: no CI resolver when every failed check of the PR is also red on main. Run: python3 tools/runner/test_resolve_main_red.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4842-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import runner as r

f = r.red_from_main
assert f(6, ["tools"], ["tools", "tests"]) and f(6, ["tools", "tests"], ["tests", "tools"])
assert not f(6, ["tools", "kidname"], ["tools"]), "one check red only on the PR: the resolver runs"
assert not f(6, [], ["tools"]) and not f(6, ["tools"], []) and not f(2, ["tools"], ["tools"]), "no names / main green / a conflict: unchanged"

def run_(steps, main):
    it, calls = iter(steps), []
    res = lambda files: calls.append(files) or True
    return r.integrate_with_resolve(lambda: next(it), res, 2, main_red=(lambda: main) if main is not None else None), calls

out, calls = run_([(6, "CI RED\ntools\n")], ["tools", "tests"])
assert out == ("main_red", ["tools"], "CI RED\ntools\n") and calls == [], out
out, calls = run_([(6, "CI RED\ntools\nkidname\n"), (0, "ok")], ["tools"])
assert out[0] == "merged" and calls == [["tools", "kidname"]], "a PR-only failure still gets its resolver"
out, calls = run_([(6, "CI RED\ntools\n"), (0, "ok")], None)
assert out[0] == "merged" and calls == [["tools"]], "no main_red reader = the old rule"
out, calls = run_([(2, "CONFLICTS\na.js\n"), (0, "ok")], ["tools"])
assert out[0] == "merged" and calls == [["a.js"]], "a merge conflict is never skipped"
print("test_resolve_main_red ok")
