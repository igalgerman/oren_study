#!/bin/sh
# Linux twin of recover.cmd (#5317): after a restart (or crash) start the terminal tool, the control roles and the watchdog, clear stale locks,
# give dead runs back to the runner. By itself at every start of the machine: tools/recover.sh --install (--write-only: do not switch it on; --remove: take it away)
here=$(cd "$(dirname "$0")" && pwd) && cd "$here/.." || exit 1
exec python3 "$here/runner/recover.py" "$@"
