#!/usr/bin/env python3
"""#1913: main went red because `npx playwright install --with-deps chromium` sat in a stalled apt download for ~8 min
and the job timeout cancelled the whole job ("cancelled", no assertion failed). The shared action already caps `npm i` (#1760);
the browser install must be capped the same way so a stall is retried instead of eating the job.
python3 tools/test_playwright_install_cap.py
FAILS WITH the list of un-capped playwright install lines, and with a job whose timeout cannot fit the capped retries."""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github/actions/playwright/action.yml"
TESTS = ROOT / ".github/workflows/tests.yml"
MAX_TRY = 240   # seconds per try: a normal install is ~20 s


def main():
    bad = []
    caps = []
    text = ACTION.read_text()
    # #1915 wraps each try in `capped "<what>" N cmd...` (a helper that runs `timeout "$cap" cmd` up to 3 times)
    helper = bool(re.search(r"capped\(\)\s*\{[^}]*timeout\s+\"\$cap\"", text))
    for n, line in enumerate(text.splitlines(), 1):
        if "npx playwright install" in line and not line.lstrip().startswith("#"):
            m = re.search(r"timeout\s+(\d+)\s+npx\s+playwright install", line)
            if not m and helper:
                m = re.search(r"capped\s+\"[^\"]*\"\s+(\d+)\s+npx\s+playwright install", line)
            if not m:
                bad.append(f"{ACTION.name}:{n} not capped with `timeout N`: {line.strip()}")
            else:
                caps.append(int(m.group(1)))
                if int(m.group(1)) > MAX_TRY:
                    bad.append(f"{ACTION.name}:{n} cap {m.group(1)}s is over {MAX_TRY}s")
    if not caps:
        bad.append("no `playwright install` line found in the action (test out of date?)")
    # the console job installs playwright and runs suites: its timeout must hold the deps try + 3 fallback tries plus the suites
    txt = TESTS.read_text()
    m = re.search(r"\n  console:\n(?:.*\n)*?    timeout-minutes:\s*(\d+)", txt)
    if not m:
        bad.append("tests.yml: console job has no timeout-minutes")
    elif caps and int(m.group(1)) * 60 < (3 if helper else 1) * caps[0] + 3 * caps[-1] + 120:
        bad.append(f"tests.yml: console timeout-minutes {m.group(1)} cannot hold the deps tries ({caps[0]}s) + 3 fallback tries ({caps[-1]}s) plus the suites")
    if bad:
        print("FAIL:\n  " + "\n  ".join(bad))
        return 1
    print("ok: playwright install is capped per try and the console job timeout fits the retries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
