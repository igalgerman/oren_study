#!/usr/bin/env bash
# #1577: run the API credit reviewer again on the two PRs of 1 Dec 2026 and print its verdict colour next to the recorded one.
# Owner runs this on the PC that holds the key (Git Bash). Read-only: it posts NOTHING to GitHub, changes no file except one line in the
# local ledger (tools/runner/.runs). It prints colours only: no amounts, no key. Undo: nothing to undo.
# Backup first: the ledger and state files are copied to .runs/backup-compare before the run.
set -u
cd "$(dirname "$0")/../.." || exit 1
KEY="${OREN_API_KEY_FILE:-${USERPROFILE:-$HOME}/.oren/anthropic_key}"
[ -s "$KEY" ] || { echo "No key file at the usual place; nothing was run."; exit 1; }
RUNS=tools/runner/.runs; mkdir -p "$RUNS/backup-compare"
cp -f "$RUNS"/credit_review* "$RUNS/backup-compare/" 2>/dev/null
PY=python3; command -v python3 >/dev/null 2>&1 || PY=python
"$PY" tools/runner/credit_review.py compare 1491:1515 1451:1498
echo "Done. A line with 'unread' means the reviewer still could not read the diff or the issue comments."
