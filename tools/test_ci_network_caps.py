#!/usr/bin/env python3
"""#1914: every network command in the shared playwright action must have a time cap (`timeout N`), so a slow mirror retries
instead of eating the whole job (a timed-out job leaves no log). Also: the action says `timed out: shard N, step install`.
python3 tools/test_ci_network_caps.py"""
import re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ACTION = Path(__file__).resolve().parents[1] / ".github/actions/playwright/action.yml"
NETWORK = re.compile(r"\b(npm\s+(i|install|ci)|npx\s+playwright\s+install|pip3?\s+install|curl|wget|apt(-get)?\s+(install|update))\b")


class NetworkCaps(unittest.TestCase):
    def lines(self):
        return [(n, l) for n, l in enumerate(ACTION.read_text().splitlines(), 1) if not l.strip().startswith("#")]

    def test_every_network_command_is_capped(self):
        bad = []
        for n, l in self.lines():
            if NETWORK.search(l) and not re.match(r"\s*capped\s", l) and not re.search(r"\btimeout\s+(\"\$\w+\"|\d+)\s", l):
                bad.append("%s:%d %s" % (ACTION.name, n, l.strip()))
        self.assertEqual(bad, [], "network commands without a `timeout` cap:\n" + "\n".join(bad))

    def test_capped_helper_wraps_the_commands(self):
        text = ACTION.read_text()
        self.assertRegex(text, r'timeout\s+"\$cap"\s+"\$@"')
        for cmd in ("npm i --no-save", "npx playwright install"):
            self.assertRegex(text, r"capped\s+\"[^\"]+\"\s+\d+\s+" + re.escape(cmd))

    def test_retry_frees_the_apt_lock(self):
        """#6671 CI: `timeout` kills npx only; the root apt-get of `--with-deps` lives on with the dpkg lock and every retry fails.
        Runs the real `capped` helper with a fake sudo that releases the lock when apt-get is killed."""
        helper = re.search(r"^ *capped\(\)\{.*?done; \}$", ACTION.read_text(), re.M | re.S)
        self.assertIsNotNone(helper, "no capped() helper in the action")
        with tempfile.TemporaryDirectory() as d:
            lock, calls = Path(d, "lock"), Path(d, "calls")
            script = (f'sudo(){{ echo "$*" >> {calls}; case "$*" in "pkill -x apt-get") rm -f {lock};; esac; }}\n'
                      'sleep(){ :; }\n' + helper.group(0) + "\n"
                      f'install(){{ [ -e {lock} ] && return 100; [ -e {calls} ] && return 0; : > {lock}; return 1; }}\n'
                      'export -f install; timeout(){ shift; "$@"; }\ncapped x 5 install\n')
            r = subprocess.run([shutil.which("bash"), "-c", script], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("dpkg --configure -a", calls.read_text())

    def test_ffmpeg_cap_fits_a_slow_mirror(self):
        """#6675 CI: ~69 MB of ffmpeg packages from a slow apt mirror did not arrive in 3 x 100 s. apt resumes partial files,
        so two tries must give >= 360 s and still end inside the shard's install step."""
        cap = int(re.search(r'capped\s+"ffmpeg install"\s+(\d+)\s', ACTION.read_text()).group(1))
        tests = (ACTION.parents[2] / "workflows/tests.yml").read_text()
        step = int(re.search(r"\n  shard:\n(?:.*\n)*?      - name: Install playwright\n(?:        .*\n)*?        timeout-minutes:\s*(\d+)", tests).group(1))
        self.assertGreaterEqual(2 * cap, 360)
        self.assertLess(2 * cap, step * 60 - 30)

    def test_timeout_names_shard_and_step(self):
        self.assertIn("timed out: shard ${SHARD:-all}, step install", ACTION.read_text())


if __name__ == "__main__":
    unittest.main()
