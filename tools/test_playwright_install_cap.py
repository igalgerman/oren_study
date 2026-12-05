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
    for n, line in enumerate(ACTION.read_text().splitlines(), 1):
        if "npx playwright install" in line and not line.lstrip().startswith("#"):
            # #1913 `timeout N npx ...` or the shared helper of #1914 `capped "<what>" N npx ...` (each try runs `timeout N`)
            m = (re.search(r"timeout\s+(\d+)\s+npx\s+playwright install", line)
                 or re.search(r'capped\s+"[^"]*"\s+(\d+)\s+npx\s+playwright install', line))
            if not m:
                bad.append(f"{ACTION.name}:{n} not capped with `timeout N` or `capped \"...\" N`: {line.strip()}")
            else:
                caps.append(int(m.group(1)))
                if int(m.group(1)) > MAX_TRY:
                    bad.append(f"{ACTION.name}:{n} cap {m.group(1)}s is over {MAX_TRY}s")
    if caps and "capped(" in ACTION.read_text() and not re.search(r'timeout\s+"\$cap"', ACTION.read_text()):
        bad.append(f"{ACTION.name}: the capped() helper no longer runs each try under `timeout \"$cap\"`")
    if not caps:
        bad.append("no `playwright install` line found in the action (test out of date?)")
    # the console job installs playwright and runs suites: its timeout must hold the deps try + 3 fallback tries plus the suites
    txt = TESTS.read_text()
    m = re.search(r"\n  console:\n(?:.*\n)*?    timeout-minutes:\s*(\d+)", txt)
    if not m:
        bad.append("tests.yml: console job has no timeout-minutes")
    elif caps and int(m.group(1)) * 60 < caps[0] + 3 * caps[-1] + 120:
        bad.append(f"tests.yml: console timeout-minutes {m.group(1)} cannot hold the deps try ({caps[0]}s) + 3 fallback tries ({caps[-1]}s) plus the suites")
    # #2177: the tools job runs the python tool tests TWICE (~5 min each); a 10 min cap cancelled main at 9m58s ("cancelled", no assertion failed)
    m = re.search(r"\n  tools:\n(?:.*\n)*?    timeout-minutes:\s*(\d+)", txt)
    if not m:
        bad.append("tests.yml: tools job has no timeout-minutes")
    elif int(m.group(1)) < 15:
        bad.append(f"tests.yml: tools timeout-minutes {m.group(1)} leaves no headroom over two ~5 min passes (need >= 15)")
    if bad:
        print("FAIL:\n  " + "\n  ".join(bad))
        return 1
    print("ok: playwright install is capped per try and the console job timeout fits the retries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
