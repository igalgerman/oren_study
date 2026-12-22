#!/bin/sh
# Linux twin of run.cmd (#5317): run.sh 42 = run issue 42 now; run.sh = one pass over the ready queue; add --dry-run to only print the plan.
exec python3 "$(dirname "$0")/runner.py" "$@"
