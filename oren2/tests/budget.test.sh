#!/usr/bin/env bash
# #187: run.sh times every suite (tests/.tmp/times.tsv), FAILS a suite over its tests/budget.txt line, and fails the run over RUN_BUDGET.
# Uses two fixture suites (tests/fixtures/budget-*.test.js) through SUITES_LIST + BUDGET_FILE. Usage (in oren2/): bash tests/budget.test.sh
set -u
cd "$(dirname "$0")/.."
fail(){ echo "FAIL: $1"; exit 1; }
suite_over_budget='over budget: fixtures-budget-slow ([3-9]|[1-9][0-9]+)s > budget 1s'
slow_timing_row=$'^fixtures-budget-slow\t([3-9]|[1-9][0-9]+)\t1\tSLOW$'
run_over_budget='run over budget: ([3-9]|[1-9][0-9]+)s > 1s'

# Check the same patterns used below with fixed durations.
check_duration_pattern() {
  local pattern="$1" sample_format="$2" seconds
  if printf "$sample_format\n" 2 | grep -qE "$pattern"; then
    fail "pattern accepted 2 seconds: $pattern"
  fi
  for seconds in 3 10 27 100; do
    printf "$sample_format\n" "$seconds" | grep -qE "$pattern" ||
      fail "pattern refused $seconds seconds: $pattern"
  done
}
check_duration_pattern "$suite_over_budget" '    over budget: fixtures-budget-slow %ss > budget 1s (tests/budget.txt)'
check_duration_pattern "$slow_timing_row" 'fixtures-budget-slow\t%s\t1\tSLOW'
check_duration_pattern "$run_over_budget" 'run over budget: %ss > 1s (RUN_BUDGET)'

export CI=true SUITES_SHARD= RETRY_ALONE= GITHUB_STEP_SUMMARY=
run(){ SUITES_LIST="$1" BUDGET_FILE=tests/fixtures/budget.txt RUN_BUDGET="${2:-}" bash tests/run.sh 2>&1; }
# budget.txt: 'default 60', every line names a real suite, a budget over 60 s says why ('# ...')
while read -r name secs _; do case "$name" in ''|'#'*|default) continue;; esac
  NIGHTLY=1 LIST_ONLY=1 FULL=1 bash tests/run.sh | tr ' ' '-' | grep -qxF "$name" || fail "budget.txt names an unknown suite: $name"
  [ "$secs" -gt 60 ] && ! grep -E "^$name[[:space:]]" tests/budget.txt | grep -q '#' && fail "$name has budget $secs > 60 without a '# why' comment"
done < tests/budget.txt
grep -qE '^default 60$' tests/budget.txt || fail "budget.txt needs 'default 60'"
# 1) the fast suite alone passes and is timed
out=$(run "fixtures/budget-fast"); rc=$?
[ "$rc" = 0 ] || fail "fast suite failed: $out"
grep -qP '^fixtures-budget-fast\t\d+\t60\tok$' tests/.tmp/times.tsv || fail "times.tsv row for the fast suite: $(cat tests/.tmp/times.tsv)"
head -1 tests/.tmp/times.tsv | grep -qP '^suite\tseconds\tbudget\tstatus$' || fail "times.tsv header"
# 2) the slow suite passes its own checks but takes 3 s > budget 1 s: the run fails and says suite, seconds, budget
out=$(run "fixtures/budget-fast
fixtures/budget-slow"); rc=$?
[ "$rc" != 0 ] || fail "a suite over its budget did not fail the run: $out"
grep -qE "$suite_over_budget" <<<"$out" || fail "no over-budget message: $out"
grep -qE "$slow_timing_row" tests/.tmp/times.tsv || fail "times.tsv row for the slow suite: $(cat tests/.tmp/times.tsv)"
grep -qP '^fixtures-budget-fast\t\d+\t60\tok$' tests/.tmp/times.tsv || fail "the fast suite must stay ok"
# 3) whole-run budget (CI: RUN_BUDGET=480 per shard): a 3 s run over RUN_BUDGET=1 fails
out=$(run "fixtures/budget-fast" 60); [ $? = 0 ] || fail "a run under RUN_BUDGET should pass: $out"
out=$(SUITES_LIST="fixtures/budget-slow" BUDGET_FILE=/dev/null RUN_BUDGET=1 bash tests/run.sh 2>&1); rc=$?
[ "$rc" != 0 ] || fail "a run over RUN_BUDGET did not fail: $out"
grep -qE "$run_over_budget" <<<"$out" || fail "no run-over-budget message: $out"
# 3b) #2293: the rerun-alone time is not counted in RUN_BUDGET: a suite that failed under load and passed alone keeps the run green.
#     #2160: on a virtual clock (run.sh reads `date +%s`; the shim adds what the fixture puts into clock/offset), so a slow machine cannot break it:
#     the first pass takes 100 s more on purpose, the rerun alone 1000 s. Budget 500 s: green only while the rerun is not counted.
clk=$(mktemp -d) || fail "could not create the virtual clock directory"
trap 'rm -rf -- "$clk"' EXIT
echo 0 >"$clk/offset"; real_date=$(command -v date)
printf '#!/bin/sh\n[ "$*" = +%%s ] && { echo $(( $(%s +%%s) + $(cat %s/offset) )); exit; }\nexec %s "$@"\n' "$real_date" "$clk" "$real_date" >"$clk/date"; chmod +x "$clk/date"
printf 'default 60\nfixtures-budget-flaky 2000   # virtual seconds\n' >"$clk/budget.txt"
rm -f tests/fixtures/.flaky-once
out=$(PATH="$clk:$PATH" BUDGET_CLOCK="$clk/offset" SUITES_LIST="fixtures/budget-flaky" BUDGET_FILE="$clk/budget.txt" RUN_BUDGET=500 RETRY_ALONE=1 bash tests/run.sh 2>&1); rc=$?
rm -f tests/fixtures/.flaky-once
grep -q 'FLAKY (failed under load, passed alone): fixtures-budget-flaky' <<<"$out" || fail "the flaky fixture was not rerun alone: $out"
[ "$rc" = 0 ] || fail "the rerun-alone time broke RUN_BUDGET: $out"
read -r total rerun <<<"$(sed -nE 's/^time: ([0-9]+)s \(rerun alone: ([0-9]+)s\).*/\1 \2/p' <<<"$out")"
[ "$rerun" -ge 1000 ] && [ "$total" -gt 1000 ] && [ $(( total - rerun )) -ge 100 ] || fail "the virtual clock did not run (total ${total}s, rerun ${rerun}s): $out"
out=$(SUITES_LIST="fixtures/budget-slow" BUDGET_FILE=/dev/null RUN_BUDGET=1 RETRY_ALONE=1 bash tests/run.sh 2>&1) && fail "a first pass over RUN_BUDGET must still fail with RETRY_ALONE: $out"
# 4) the CI step summary gets a table
sum=$(mktemp); out=$(SUITES_LIST="fixtures/budget-fast" BUDGET_FILE=tests/fixtures/budget.txt GITHUB_STEP_SUMMARY="$sum" bash tests/run.sh 2>&1)
grep -qF '| suite | seconds | budget | status |' "$sum" || fail "no step summary table: $(cat "$sum")"
grep -qE '^\| fixtures-budget-fast \| [0-9]+ \| 60 \| ok \|$' "$sum" || fail "no summary row: $(cat "$sum")"
rm -f "$sum"
# 5) #1914: HARD_BUDGET kills a hung shard and says which suite hung (not a bare cancelled job); progress lines go to the step summary as suites start and end
sum=$(mktemp); t0=$(date +%s)
node -e "setTimeout(()=>{},60000)" & bystander=$!   # an unrelated node process: the watchdog must kill only this run's own tree, never every node of the user
out=$(SUITES_LIST="fixtures/budget-fast
fixtures/budget-hang" BUDGET_FILE=tests/fixtures/budget.txt SUITES_SHARD= HARD_BUDGET=4 RETRY_ALONE=1 GITHUB_STEP_SUMMARY="$sum" bash tests/run.sh 2>&1); rc=$?
[ "$rc" != 0 ] || fail "a hung shard did not fail the run: $out"
[ $(( $(date +%s) - t0 )) -lt 40 ] || fail "HARD_BUDGET did not stop the hung suite in time"
grep -qE 'timed out: shard (all|[0-9]+/[0-9]+), test fixtures-budget-hang' <<<"$out" || fail "no 'timed out: shard N, test X' line: $out"
grep -qE 'timed out: shard .*fixtures-budget-hang' "$sum" || fail "timeout not in the step summary: $(cat "$sum")"
grep -qE 'start fixtures-budget-fast' "$sum" && grep -qE 'end fixtures-budget-fast [0-9]+s' "$sum" || fail "no start/end progress lines in the summary: $(cat "$sum")"
sleep 1
kill -0 "$bystander" 2>/dev/null || fail "the HARD_BUDGET watchdog killed an unrelated node process (pkill of every node)"
kill "$bystander" 2>/dev/null
pgrep -f "tests/fixtures/budget-hang.test.js" >/dev/null && fail "the hung fixture suite is still running after the watchdog"
rm -f "$sum"
# 6) #6780: the rerun alone has its own budget (RERUN_BUDGET), so a shard ends with a result, never with the job limit's cancel:
#    a rerun over it is stopped and named, a later failed suite is not rerun (it stays FAILED); a rerun inside it still passes.
rm -f tests/fixtures/.rehang-once tests/fixtures/.flaky-once; sum=$(mktemp); t0=$(date +%s)
out=$(SUITES_LIST="fixtures/budget-rehang
fixtures/budget-flaky" BUDGET_FILE=tests/fixtures/budget.txt HARD_BUDGET=30 RERUN_BUDGET=3 RETRY_ALONE=1 GITHUB_STEP_SUMMARY="$sum" bash tests/run.sh 2>&1); rc=$?
rm -f tests/fixtures/.rehang-once tests/fixtures/.flaky-once
[ "$rc" = 1 ] || fail "a rerun over RERUN_BUDGET did not fail the run (rc $rc): $out"
[ $(( $(date +%s) - t0 )) -lt 25 ] || fail "RERUN_BUDGET did not stop the rerun in time: $out"
grep -qE 'timed out: shard all, test fixtures-budget-rehang \(rerun alone' "$sum" || fail "the stopped rerun is not named: $(cat "$sum")"
grep -qF 'not rerun (RERUN_BUDGET spent): fixtures-budget-flaky' <<<"$out" || fail "the next failed suite was not reported: $out"
grep -qE '^time: [0-9]+s' <<<"$out" && grep -qP '^fixtures-budget-flaky\t\d+\t60\tFAILED$' tests/.tmp/times.tsv || fail "no result after the stopped rerun: $out"
out=$(SUITES_LIST="fixtures/budget-flaky" BUDGET_FILE=tests/fixtures/budget.txt RERUN_BUDGET=60 RETRY_ALONE=1 bash tests/run.sh 2>&1); rc=$?
rm -f tests/fixtures/.flaky-once
[ "$rc" = 0 ] || fail "a rerun inside RERUN_BUDGET must still pass: $out"
rm -f "$sum"
echo "RESULT budget 7 0"
