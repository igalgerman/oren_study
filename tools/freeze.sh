#!/bin/sh
# Linux twin of freeze.cmd (#5317): stop new work, park running issues at a safe point, say "safe to restart". Add --unfreeze to continue.
exec python3 "$(dirname "$0")/runner/runner.py" --freeze "$@"
