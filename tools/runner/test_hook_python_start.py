"""#5285: run the generated hook with the real guard and count Python starts."""
from importlib import import_module
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

os.environ["OREN_TEST"] = "1"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/owner_scripts"))

SETTINGS = Path(".claude/settings.json")
BASH = shutil.which("bash")


@unittest.skipUnless(BASH and os.name != "nt", "requires POSIX executable fixtures")
class HookPythonStart(unittest.TestCase):
    def test_pretooluse_runs_guard_once_and_fails_closed(self):
        installer = import_module("5285_hook_python_start")
        original = (ROOT / SETTINGS).read_text(encoding="utf-8")
        updated = installer.plan(original) or original
        self.assertIsNone(installer.plan(updated))
        hook = json.loads(updated)["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        folder = Path(tempfile.mkdtemp(prefix="hook-python-"))
        direct = folder / "miniforge3/python.exe"
        direct.parent.mkdir()
        log = folder / "starts"
        env = dict(os.environ, HOME=str(folder), PATH=str(folder),
                   CLAUDE_PROJECT_DIR=str(ROOT))
        wrapper = f"#!{BASH}\nprintf 'start\\n' >> {shlex.quote(str(log))}\nexec {shlex.quote(sys.executable)} \"$@\"\n"

        def run(command):
            payload = {"tool_name": "Bash", "tool_input": {"command": command}}
            return subprocess.run([BASH, "--noprofile", "--norc", "-c", hook],
                                  input=json.dumps(payload), text=True, env=env,
                                  capture_output=True)

        for executable in (direct, folder / "python3", folder / "python"):
            executable.write_text(wrapper, encoding="utf-8")
            executable.chmod(0o755)
            for command, expected in (("echo hello", 0), ("git push origin main", 2)):
                with self.subTest(python=executable.name, expected=expected):
                    log.write_text("", encoding="utf-8")
                    result = run(command)
                    self.assertEqual(result.returncode, expected, result.stderr)
                    if expected == 2:
                        self.assertIn("BLOCKED by the guard", result.stderr)
                    self.assertEqual(log.read_text().splitlines(),
                                     ["start"] if executable == direct else ["start", "start"])
            executable.rename(executable.with_suffix(".disabled"))

        self.assertEqual(run("echo hello").returncode, 2)
        fallback = folder / "python3"
        fallback.write_text(wrapper, encoding="utf-8")
        fallback.chmod(0o755)
        direct.write_text(f"#!{BASH}\nexit 1\n", encoding="utf-8")
        direct.chmod(0o755)
        self.assertEqual(run("echo hello").returncode, 2)


if __name__ == "__main__":
    unittest.main()

