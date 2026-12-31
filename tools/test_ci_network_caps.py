#!/usr/bin/env python3
"""#1914: every network command in the shared playwright action must have a time cap (`timeout N`), so a slow mirror retries
instead of eating the whole job (a timed-out job leaves no log). Also: the action says `timed out: shard N, step install`.
python3 tools/test_ci_network_caps.py"""
import os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ACTION = Path(__file__).resolve().parents[1] / ".github/actions/playwright/action.yml"
NETWORK = re.compile(r"\b(npm\s+(i|install|ci)|npx\s+playwright\s+install|pip3?\s+install|curl|wget|apt(-get)?\s+(install|update))\b")


def step_seconds(job):
    tests = (ACTION.parents[2] / "workflows/tests.yml").read_text()
    return 60 * int(re.search(r"\n  %s:\n(?:.*\n)*?      - name: Install playwright.*\n(?:        .*\n)*?        timeout-minutes:\s*(\d+)" % job, tests).group(1))


def run_blocks():
    """The bash of the action's main install step (the longest `run: |` block)."""
    lines, blocks = ACTION.read_text().splitlines(), []
    for i, l in enumerate(lines):
        if l.strip() == "run: |":
            indent, body = len(l) - len(l.lstrip()), []
            for x in lines[i + 1:]:
                if x.strip() and len(x) - len(x.lstrip()) <= indent:
                    break
                body.append(x[indent + 2:])
            blocks.append("\n".join(body))
    return max(blocks, key=len)


# Every outside program is a shell function; `timeout` and `sleep` move a fake clock, so a hung mirror costs its cap and no real time.
FAKES = r'''
note(){ echo "$*" >> "$F/calls"; }
tick(){ echo "$1" >> "$F/clock"; }
timeout(){ local cap="$1"; shift; "$@"; local rc=$?; if [ $rc = 99 ]; then tick "$cap"; return 124; fi; tick 5; return $rc; }
sleep(){ tick "$1"; }
mirror(){ [ -n "$APT_HANGS" ] && return 99; return 0; }
sudo(){
  case "$1" in
    timeout) shift; timeout "$@";;
    apt-get) note "$*"; case "$2" in clean) return 0;; *) mirror;; esac;;
    dpkg) note "$*";;
    tee) cat >/dev/null;;
    *) note "$*";;
  esac; }
npm(){ note "npm $*"; }
npx(){
  [ "$*" = "playwright --version" ] && { echo "Version 1.0.0"; return 0; }
  note "npx $*"
  case "$*" in
    *install-deps*|*--with-deps*) mirror || return $?; : > "$F/live.deb"; case "$*" in *webkit*) : > "$F/webkit-libs";; esac;;
  esac; }
dpkg(){ note "dpkg $*"; }
node(){
  case "$*" in *webkit*) [ -e "$F/webkit-libs" ] || [ -n "$CACHED" ] || return 1; note "webkit launched";; *) note "chromium launched";; esac; }
pip(){ note "ffmpeg from PyPI"; [ -z "$PYPI_DOWN" ]; }
python3(){ echo /fake/ffmpeg; }
ffmpeg(){ :; }
command(){ if [ "$1 $2" = "-v ffmpeg" ]; then return 1; fi; builtin command "$@"; }
cp(){ for a in "$@"; do case "$a" in /var/cache/apt/*) : > "$HOME/pw-webkit-debs/a.deb"; return 0;; esac; done; builtin command cp "$@"; }
'''


class Run:
    pass


def run_action(shard, apt_hangs, voice=False, cached_debs=False, pypi_down=False):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "tests").mkdir()
        (d / "tests/run.sh").write_text("echo voicelevel\n" if voice else "echo smoke\n")
        if cached_debs:
            (d / "pw-webkit-debs").mkdir()
            (d / "pw-webkit-debs/old.deb").write_text("")
        env = dict(os.environ, F=d.as_posix(), HOME=d.as_posix(), SHARD=shard, GITHUB_OUTPUT=(d / "output").as_posix(),
                   APT_HANGS="1" if apt_hangs else "", CACHED="1" if cached_debs else "", PYPI_DOWN="1" if pypi_down else "", WEBKIT="1" if voice else "")
        script = "set -eo pipefail\n" + FAKES + run_blocks()
        p = subprocess.run([shutil.which("bash"), "-c", script], cwd=d, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        r = Run()
        read = lambda n: (d / n).read_text().splitlines() if (d / n).exists() else []
        r.rc, r.out, r.calls, r.output = p.returncode, p.stdout + p.stderr, read("calls"), read("output")
        r.seconds = sum(int(x) for x in read("clock"))
        r.debs = (d / "pw-webkit-debs/a.deb").exists()
        return r


class NetworkCaps(unittest.TestCase):
    def lines(self):
        return [(n, l) for n, l in enumerate(ACTION.read_text().splitlines(), 1) if not l.strip().startswith("#")]

    def test_every_network_command_is_capped(self):
        bad = []
        for n, l in self.lines():
            if NETWORK.search(l) and not re.match(r"\s*(if !\s+|if )?(TRIES=\d\s+)?capped\s", l) and not re.search(r"\btimeout\s+(\"\$\w+\"|\d+)\s", l):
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
        helper = re.search(r"^ *capped\(\)\{.*?return 1; \}$", ACTION.read_text(), re.M | re.S)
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

    def test_hung_apt_reaches_the_chromium_fallback(self):
        """#6721: with apt hanging, three tries of --with-deps used the whole step and the fallback never ran. Both chromium jobs."""
        for shard, job in (("1", "shard"), ("", "console")):
            run = run_action(shard=shard, apt_hangs=True)
            self.assertEqual(run.rc, 0, run.out)
            self.assertIn("chromium launched", run.calls)
            self.assertEqual(sum("--with-deps chromium" in c for c in run.calls), 1, run.calls)
            self.assertLess(run.seconds, step_seconds(job) - 90, "%s: %ss\n%s" % (job, run.seconds, run.out))

    def test_healthy_apt_keeps_the_system_packages(self):
        run = run_action(shard="1", apt_hangs=False)
        self.assertEqual(run.rc, 0, run.out)
        self.assertIn("npx playwright install --with-deps chromium", run.calls)
        self.assertNotIn("npx playwright install chromium", run.calls)

    def test_ffmpeg_and_webkit_need_no_mirror_with_a_cache(self):
        """#6721: apt hanging on the shard with `voicelevel`: ffmpeg comes from PyPI, WebKit's packages from the Actions cache."""
        run = run_action(shard="4", voice=True, apt_hangs=True, cached_debs=True)
        self.assertEqual(run.rc, 0, run.out)
        self.assertIn("ffmpeg from PyPI", run.calls)
        self.assertIn("webkit launched", run.calls)
        self.assertFalse([c for c in run.calls if "apt-get install" in c or "install-deps" in c], run.calls)
        self.assertLess(run.seconds, step_seconds("shard") - 90, run.out)

    def test_no_cache_and_hung_apt_ends_early_with_the_reason(self):
        run = run_action(shard="4", voice=True, apt_hangs=True)
        self.assertNotEqual(run.rc, 0, run.out)
        self.assertEqual(sum("install-deps webkit" in c for c in run.calls), 2, "one own retry: %s" % run.calls)
        self.assertIn("::error::WebKit system packages", run.out)
        self.assertLess(run.seconds, step_seconds("shard") - 30, run.out)

    def test_live_webkit_install_is_kept_for_the_cache(self):
        run = run_action(shard="4", voice=True, apt_hangs=False)
        self.assertEqual(run.rc, 0, run.out)
        self.assertIn("live=1", run.output)
        self.assertTrue(run.debs, "the downloaded packages were not copied to the cached folder")
        text = ACTION.read_text()
        for use in ("actions/cache/restore@", "actions/cache/save@"):
            self.assertIn(use, text)
        self.assertEqual(text.count("~/pw-webkit-debs"), 2)

    def test_pypi_down_falls_back_to_apt_for_ffmpeg(self):
        run = run_action(shard="4", voice=True, apt_hangs=False, pypi_down=True)
        self.assertEqual(run.rc, 0, run.out)
        self.assertTrue([c for c in run.calls if "apt-get install -y ffmpeg" in c], run.calls)

    def test_shard_job_limit_holds_the_rerun_alone(self):
        """#6780: install cap + first pass + rerun-alone budget + setup must fit in the job limit, else a slow shard's verdict is a cancel."""
        for name in ("tests.yml", "tests-nightly.yml"):
            text = (ACTION.parents[2] / "workflows" / name).read_text()
            job = re.search(r"\n  shard:\n(.*?)(?=\n  [a-z-]+:\n|\Z)", text, re.S).group(1)
            limit = 60 * int(re.search(r"^    timeout-minutes:\s*(\d+)", job, re.M).group(1))
            install = 60 * int(re.search(r"- name: Install playwright\n(?:        .*\n)*?        timeout-minutes:\s*(\d+)", job).group(1))
            env = {k: re.search(r"^          %s: '(\d+)'" % k, job, re.M) for k in ("HARD_BUDGET", "RERUN_BUDGET")}
            self.assertTrue(all(env.values()), "%s: %s" % (name, env))
            need = install + sum(int(m.group(1)) for m in env.values()) + 120      # checkouts, node, python, checks
            self.assertGreaterEqual(limit, need, "%s: job %ss < %ss" % (name, limit, need))

    def test_timeout_names_shard_and_step(self):
        self.assertIn("timed out: shard ${SHARD:-all}, step install", ACTION.read_text())


if __name__ == "__main__":
    unittest.main()
