#!/bin/sh
# Linux twin of orchestrator.cmd (#5317): opens the ONE control space (what is missing is started), then shows the orchestrator here.
here=$(cd "$(dirname "$0")" && pwd) && cd "$here/.." || exit 1
python3 "$here/runner/recover.py" --open
hc=$(cd "$here/runner" && python3 -c 'import localcfg; print(localcfg.load()["hc"])') || exit 1
exec "$hc" attach orchestrator
