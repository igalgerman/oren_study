#!/usr/bin/env bash
# #4395 where did a console suite stop? Prints the crash line plus the first stack frame in a *.test.js file ("console.test.js:68"), so CI shows the test line, not only
# "locator.innerText: Timeout 30000ms". Usage: crash_where.sh <suite log>. Prints nothing when the log has no crash line.
log="$1"
err=$(grep -m1 -E '^FAIL crashed|Error|crashed' "$log" | cut -c1-200)
[ -n "$err" ] || exit 0
frame=$(grep -m1 -oE '[A-Za-z0-9_.-]+\.test\.js:[0-9]+(:[0-9]+)?' "$log")
echo "$err${frame:+  @ $frame}"
