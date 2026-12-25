#!/usr/bin/env bash
# #1379 the owner console suites, next to the console in INFRA (tools/console/); the game's tests/run.sh no longer runs them.
# Builds the console's own worker (tools/console/make_console_worker.py, #3730) into tests/.tmp/_worker.js, then runs every suite at once;
# a suite passes on its line 'RESULT <name> <pass> 0'. CI: the `console` job of .github/workflows/tests.yml.
# Usage: bash tools/console/tests/run.sh   (SHOTS=1 keeps screenshots in tools/console/tests/.tmp/shots)
set -uo pipefail
cd "$(dirname "$0")"                                  # tools/console/tests/
SUITES=(api login "diary desktop" "diary phone" "console desktop" "console phone")
# #284: never on the owner's PC: only CI, a cloud session, or an explicit ALLOW_LOCAL_TESTS=1
if [ "${CI:-}" != true ] && [ "${ALLOW_LOCAL_TESTS:-}" != 1 ] && [ "${CLAUDE_CODE_REMOTE:-}" != true ]; then
  echo "console suites run in CI only (#284): see the PR's 'tests' check (ALLOW_LOCAL_TESTS=1 to override)"; exit 3; fi
# the suites need the game tree (worker builder, playwright, test helpers): without it (INFRA-only checkout) there is nothing to run
[ -f ../../../oren2/cf/tools/make_worker.py ] || { echo "no game tree: console suites skipped"; exit 0; }  # game-tree-ok: this is the guard
rm -rf .tmp && mkdir -p .tmp/logs
CONSOLE_WORKER_OUT="$PWD/.tmp/_worker.js" python3 ../make_console_worker.py >/dev/null || { echo "worker bundle failed"; exit 1; }  # game-tree-ok: guarded above
for s in "${SUITES[@]}"; do f="${s%% *}"; a=""; [ "$s" != "$f" ] && a="${s#* }"; k="${s// /-}"
  ( timeout 120 node "$f.test.js" $a >".tmp/logs/$k.log" 2>&1; echo $? >".tmp/logs/$k.code" ) &
done
wait
# a suite that CRASHED (no RESULT line, or the suites' own 'FAIL crashed' line, which comes with a RESULT line, #2293: the browser or the page did not come up in time, seen on a loaded runner with three browsers at once) is run once more, alone;
# a suite that ran and has a failing check is never retried (a real failure stays red)
for s in "${SUITES[@]}"; do f="${s%% *}"; a=""; [ "$s" != "$f" ] && a="${s#* }"; k="${s// /-}"
  if ! grep -q '^RESULT' ".tmp/logs/$k.log" || grep -q '^FAIL crashed' ".tmp/logs/$k.log"; then
    echo "retrying crashed suite $k (once): $(bash crash_where.sh ".tmp/logs/$k.log")"; cp ".tmp/logs/$k.log" ".tmp/logs/$k.crash1.log"
    timeout 120 node "$f.test.js" $a >".tmp/logs/$k.log" 2>&1; echo $? >".tmp/logs/$k.code"
  fi
done
FAILED=0
printf '%-18s %5s %5s  %s\n' suite pass fail status
for s in "${SUITES[@]}"; do k="${s// /-}"; line=$(grep '^RESULT' ".tmp/logs/$k.log" | tail -1); p=0; f=-
  [ -n "$line" ] && read -r _ _ p f <<<"$line"
  if [ -z "$line" ] || [ "$(cat ".tmp/logs/$k.code")" != 0 ] || [ "$f" != 0 ]; then FAILED=1
    printf '%-18s %5s %5s  FAILED\n' "$k" "$p" "$f"; bash crash_where.sh ".tmp/logs/$k.log" | sed 's/^/    /'   # #4395: the test file and line of a crash
    grep -E '^FAIL|Error' ".tmp/logs/$k.log" | head -5 | sed 's/^/    /'
  else printf '%-18s %5s %5s  ok\n' "$k" "$p" "$f"; fi
done
echo "logs: tools/console/tests/.tmp/logs/"
exit $FAILED
