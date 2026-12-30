#!/usr/bin/env python3
"""#5724: no tool file uses a name that nothing defines.

Two changes that are each green can together leave a name undefined (#3671 stopped every merge). CI runs this on the
merged tree of every PR. Only undefined names fail; every other pyflakes finding is ignored. Names that arrive through
`import *` are not seen until #5675 names them.
pyflakes is pinned in .github/workflows/tests.yml; there NAMES_CHECK_REQUIRED=1, so a missing pyflakes fails. Elsewhere
(the owner's PC, the nightly run) a missing pyflakes skips.
"""
import glob, os, subprocess, sys, tempfile, unittest

try:
    from pyflakes import api, messages
    HAVE_PYFLAKES = True
except ImportError:
    HAVE_PYFLAKES = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED = os.environ.get("NAMES_CHECK_REQUIRED") == "1"


def undefined_names(folder):
    """One line per undefined name (or file that cannot be parsed, so cannot be checked) in the .py files under folder."""
    fails = (messages.UndefinedName, messages.UndefinedLocal, messages.UndefinedExport)
    found = []

    class Reporter:
        def flake(self, m):
            if isinstance(m, fails): found.append(str(m))

        def syntaxError(self, path, msg, *rest):
            found.append("%s: cannot be parsed: %s" % (path, msg))

        def unexpectedError(self, path, msg):
            found.append("%s: cannot be read: %s" % (path, msg))

    for path in sorted(glob.glob(os.path.join(folder, "**", "*.py"), recursive=True)):
        api.checkPath(path, Reporter())
    return found


def check(files_to_write):
    with tempfile.TemporaryDirectory() as d:
        for name, text in files_to_write.items():
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
        return undefined_names(d)


@unittest.skipUnless(HAVE_PYFLAKES or REQUIRED, "pyflakes is not installed")
class NamesCheck(unittest.TestCase):
    def setUp(self): self.assertTrue(HAVE_PYFLAKES, "pyflakes is not installed, and NAMES_CHECK_REQUIRED=1 needs it")

    def test_removed_but_used_name_fails(self):
        found = check({"a.py": "def run():\n    return removed_helper()\n"})
        self.assertEqual(len(found), 1, found)
        self.assertIn("removed_helper", found[0])

    def test_other_findings_pass(self):
        self.assertEqual(check({"a.py": "import os\nfrom b import *\n\ndef run():\n    x = 1\n    return maybe_from_b\n"}), [])

    def test_local_used_before_set_and_missing_export_fail(self):
        found = check({"a.py": "n = 0\n\ndef run():\n    print(n)\n    n = 1\n", "b.py": "__all__ = ['gone']\n"})
        self.assertEqual(len(found), 2, found)

    def test_a_file_that_cannot_be_parsed_fails(self):
        self.assertEqual(len(check({"a.py": "def (:\n"})), 1)

    def test_required_but_missing_pyflakes_says_so(self):      # (#5260)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "pyflakes.py"), "w", encoding="utf-8") as f: f.write("raise ImportError\n")
            p = subprocess.run([sys.executable, os.path.abspath(__file__), "NamesCheck.test_other_findings_pass"], capture_output=True, text=True, encoding="utf-8",
                               env={**os.environ, "PYTHONPATH": d, "NAMES_CHECK_REQUIRED": "1"})
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("pyflakes is not installed", p.stderr)
        self.assertNotIn("NameError", p.stderr)

    def test_the_tool_files(self):
        found = undefined_names(os.path.join(ROOT, "tools"))
        self.assertEqual(found, [], "undefined names:\n" + "\n".join(found))


if __name__ == "__main__":
    unittest.main()
