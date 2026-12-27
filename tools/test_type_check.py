#!/usr/bin/env python3
"""#5725: the shapes that many tool files share (task, pull request, governor state, GitHub cache: tools/runner/shapes.py) are used with the right keys and types.

mypy checks shapes.py and the files under tools/runner that import it, nothing else. In those files only a function with type hints is checked,
so a file joins by importing a shape and a function joins by naming one; the rest of the code base stays as it is.
Limit: x["wrong key"] always fails, x.get("wrong key") only when its value is then used as a number, text, list or dict.
mypy is pinned in .github/workflows/tests.yml; there TYPE_CHECK_REQUIRED=1, so a missing mypy fails. Elsewhere (the owner's PC, the nightly run)
a missing mypy skips.
"""
import glob, os, re, shutil, tempfile, unittest

try:
    from mypy import api
    HAVE_MYPY = True
except ImportError:
    HAVE_MYPY = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "tools", "runner")
REQUIRED = os.environ.get("TYPE_CHECK_REQUIRED") == "1"
MARK = re.compile(r"^\s*from shapes import ", re.M)
SEAMS = {"shapes.py", "ghcache.py", "pr_list.py", "conflicts.py", "lanes.py", "governor.py", "gov_rules.py", "budget_zero.py", "starts.py"}


def marked(folder):
    """shapes.py and the files that import a shape; tests are left out."""
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "*.py"))):
        name = os.path.basename(path)
        if name.startswith("test_"): continue
        with open(path, encoding="utf-8") as f:
            if name == "shapes.py" or MARK.search(f.read()): out.append(path)
    return out


def type_errors(folder):
    """mypy's output for the marked files of folder, '' when they are clean."""
    with tempfile.TemporaryDirectory() as cache:
        out, err, code = api.run(["--config-file=", "--cache-dir", cache, "--python-version", "3.12", "--follow-imports=silent",
                                  "--ignore-missing-imports", "--no-error-summary", *marked(folder)])
    return (out + err).strip() or f"mypy ended with code {code}" if code else ""


@unittest.skipUnless(HAVE_MYPY or REQUIRED, "mypy is not installed (CI installs the pinned one)")
class TypeCheck(unittest.TestCase):
    def check(self, text, name="seam.py"):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(os.path.join(RUNNER, "shapes.py"), d)
            with open(os.path.join(d, name), "w", encoding="utf-8") as f: f.write(text)
            return type_errors(d)

    def test_the_shared_seams(self):
        self.assertEqual(type_errors(RUNNER), "")

    def test_the_seam_files_stay_marked(self):
        self.assertEqual(SEAMS - {os.path.basename(p) for p in marked(RUNNER)}, set())

    def test_a_wrong_key_of_each_shape_fails(self):
        for shape, key in (("Task", "titel"), ("PullRequest", "headRef"), ("GovernorState", "lane"), ("GhCache", "pulls")):
            out = self.check(f"from shapes import {shape}\ndef f(x: {shape}):\n    return x['{key}']\n")
            self.assertIn(f'"{key}"', out, shape)
            self.assertIn("seam.py:3", out, shape)

    def test_a_wrong_type_fails(self):
        self.assertIn("seam.py:3", self.check("from shapes import GovernorState\ndef f(gv: GovernorState) -> str:\n    return gv['lanes']\n"))

    def test_right_use_passes(self):
        self.assertEqual(self.check("from shapes import PullRequest\ndef f(p: PullRequest) -> int:\n    return p['number'] + 1\n"), "")

    def test_the_governor_shape_tells_the_truth(self):
        """The rates have a shape of their own; plan_need may be None (auto_lanes.plan_need)."""
        head = "from shapes import GovernorState\n"
        self.assertIn('"base_hh"', self.check(head + "def f(gv: GovernorState):\n    return gv['rates']['base_hh']\n"))
        self.assertIn("seam.py:3", self.check(head + "def f(gv: GovernorState) -> float:\n    return gv['plan_need']\n"))
        self.assertEqual(self.check(head + "def f() -> GovernorState:\n    return {'plan_need': None}\n"), "")

    def test_a_file_without_a_shape_is_not_checked(self):
        self.assertEqual(self.check("def f(x: int) -> str:\n    return x\n"), "")


if __name__ == "__main__":
    unittest.main()
