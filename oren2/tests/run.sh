#!/usr/bin/env bash
# Run all test suites in parallel.  Usage: tests/run.sh   (FULL=1 adds the slow play-through, SHOTS=1 saves screenshots, JOBS=n sets parallelism)
# #187 time budget: every suite is timed (tests/.tmp/times.tsv); a suite slower than its tests/budget.txt line (default 60 s) FAILS;
# RUN_BUDGET=s fails the whole run when it takes longer, rerun-alone time not counted (CI: 480 per shard); RERUN_BUDGET=s caps the reruns (#6780). SUITES_LIST (one per line) / BUDGET_FILE: for tests/budget.test.sh.
set -uo pipefail
cd "$(dirname "$0")/.."                       # oren2/
T0=$(date +%s)
SUITES=(math-logic rewardbuild edge-cases regressions activities reading "parent desktop" "parent phone" time-missions "day-path desktop" "day-path phone" "sandbox-voice desktop" "sandbox-voice phone" entry "arcade desktop" "arcade phone" "runner desktop" "runner phone" "jump desktop" "jump phone" "pinball desktop" "pinball phone" family-sync nowplay worker tts-cap voice-publish voice-stop voice-numbers voice-stats "health desktop" "health phone" "timelimit desktop" "timelimit phone" "qa-fix desktop" "qa-fix phone" "auto-read desktop" "friend desktop" "friend phone" cue "moments desktop" "moments phone" "trio desktop" "trio phone" "choices desktop" "choices phone" spell "gaps desktop" "gaps phone" read-bank2 "music2 desktop" "music2 phone" "chess desktop" "chess phone" "chess2 desktop" "chess2 phone" "chess3 desktop" "chess3 phone" "chess4 desktop" "chess4 phone" "chess5 desktop" "chess5 phone" "chess6 desktop" "chess6 phone" "chess7 desktop" "chess7 phone" "chess8 desktop" "chess8 phone" "backgammon desktop" "backgammon phone" "checkers desktop" "checkers phone" gameshub place "explore2 desktop" "explore2 phone" "loops desktop" "loops phone" "english2 desktop" "english2 phone" think "learn desktop" "learn phone" "help desktop" "help phone" "batchc desktop" "batchc phone" "norepeat desktop" "variety desktop" "simplicity desktop" "simplicity phone" "again desktop" "again phone" "instructions desktop" "lessoncard desktop" "lessoncard phone" "know desktop" "know phone" eventlog topiccard shots kidtext network pday kidcmd lockask livepanel "helpbtn desktop" "helpbtn phone" "resume desktop" "resume phone" "flow desktop" "flow phone" "listen desktop" "listen phone" "feel desktop" "feel phone" build "unlock desktop" "unlock tablet" oldsaves savesafe "voice-audit 1" "voice-audit 2" readhelp fullday kidskip walk mcp rcpt pausetimed dotact kidtokens typekeys typeinvite-back "typelog desktop" "typelog phone" trace "hebrew-only desktop" famdev famconn famquiet testsave universe drop parentpolish polish3106 met fresh-rotate)
# #2455: new suites go one per line into tests/suites-extra.txt (merge=union in .gitattributes), not into the SUITES line above: two lane PRs that each add a suite no longer conflict.
[ -f tests/suites-extra.txt ] && while IFS= read -r x; do case "$x" in ''|'#'*) ;; *) SUITES+=("$x");; esac; done < tests/suites-extra.txt
# #2453: the phone twins of these suites run in the nightly run (tests-nightly.yml, NIGHTLY=1 = the full list); a PR runs their desktop run + every other phone suite.
# #6841: ten more phone runs that measure nothing phone-specific (layout, size or position suites stay in every PR).
NIGHTLY_ONLY=("help phone" "explore2 phone" "gaps phone" "english2 phone" "health phone" "music2 phone" "chess phone"
  "sandbox-voice phone" "runner phone" "jump phone" "batchc phone" "know phone" "flow phone" "listen phone" "typelog phone" "chess9 phone" "topics phone")
if [ "${NIGHTLY:-}" != 1 ]; then
  KEEP=(); for s in "${SUITES[@]}"; do n=0; for x in "${NIGHTLY_ONLY[@]}"; do [ "$s" = "$x" ] && n=1; done; [ $n = 0 ] && KEEP+=("$s"); done
  SUITES=("${KEEP[@]}")
fi
if [ "${FULL:-}" = 1 ]; then SUITES+=("playthrough desktop" "playthrough phone"); fi
if [ -n "${SUITES_LIST:-}" ]; then mapfile -t SUITES <<<"$SUITES_LIST"; fi
BUDGET="${BUDGET_FILE:-tests/budget.txt}"
# SUITES_SHARD=i/n (1-based): run only shard i of n, so CI can split the list over n machines (#73). #846: the split comes from measured suite times in tests/shards.txt
# (tests/shards.py regen rewrites it from the times-* artifacts); a suite missing there goes to the currently shortest shard. LIST_ONLY=1 prints the chosen suites and exits.
if [ -n "${SUITES_SHARD:-}" ]; then
  si="${SUITES_SHARD%/*}"; sn="${SUITES_SHARD#*/}"
  case "$si$sn" in ''|*[!0-9]*) echo "bad SUITES_SHARD=$SUITES_SHARD (want i/n)"; exit 2;; esac
  { [ "$si" -ge 1 ] && [ "$si" -le "$sn" ]; } || { echo "bad SUITES_SHARD=$SUITES_SHARD (want 1<=i<=n)"; exit 2; }
  KEYS=(); for s in "${SUITES[@]}"; do k="${s// /-}"; KEYS+=("${k//\//-}"); done
  mapfile -t PICKK < <(python3 tests/shards.py assign "$sn" "$si" "${KEYS[@]}")
  PICK=(); for k in "${!SUITES[@]}"; do for pk in "${PICKK[@]}"; do [ "${KEYS[$k]}" = "$pk" ] && PICK+=("${SUITES[$k]}"); done; done
  SUITES=("${PICK[@]}")
fi
[ "${LIST_ONLY:-}" = 1 ] && { printf '%s\n' "${SUITES[@]}"; exit 0; }
# #284: never on the owner's PC (50 headless browsers made it crawl): only CI, a cloud session, or an explicit ALLOW_LOCAL_TESTS=1
if [ "${CI:-}" != true ] && [ "${ALLOW_LOCAL_TESTS:-}" != 1 ] && [ "${CLAUDE_CODE_REMOTE:-}" != true ]; then
  echo "game suites run in CI only (#284): see the PR's 'tests' check (ALLOW_LOCAL_TESTS=1 to override)"; exit 3; fi
python3 build_talents.py >/dev/null || { echo "build failed"; exit 1; }
python3 cf/tools/make_worker.py >/dev/null || { echo "worker bundle failed"; exit 1; }
export NODE_OPTIONS="--require ./tests/mute.js ${NODE_OPTIONS:-}"
rm -rf tests/.tmp && mkdir -p tests/.tmp/logs
node -e "const L=require('./tests/lib.js');" || exit 1          # writes tests/.tmp/t.html
key(){ local k="${1// /-}"; echo "${k//\//-}"; }      # suite name as in logs, budget.txt, quarantine.txt ("parent desktop" -> parent-desktop)
budget_of(){ awk -v s="$1" '/^[[:space:]]*#/{next} $1=="default"{d=$2} $1==s{b=$2} END{print (b!="" ? b : (d!="" ? d : 60))}' "$BUDGET" 2>/dev/null || echo 60; }
# hard timeout 120 s; a suite whose budget is 120+ s (tests/budget.txt says why) gets budget + 30 s, so its budget is the real limit
progress(){ echo "$1" >>tests/.tmp/progress.log; [ -n "${GITHUB_STEP_SUMMARY:-}" ] && echo "- $1" >>"$GITHUB_STEP_SUMMARY"; return 0; }   # #1914
run_one(){ local s="$1"; local file="${s%% *}"; local arg=""; [ "$s" != "$file" ] && arg="${s#* }"
  local to=120 b; b=$(budget_of "$(key "$s")"); [ "$b" -ge 120 ] && to=$(( b + 30 ))
  [ -n "${CAP:-}" ] && [ "$CAP" -lt "$to" ] && to=$CAP   # #6780: a rerun alone ends inside RERUN_BUDGET
  local k; k=$(key "$s"); local log="tests/.tmp/logs/$k.log" t0=$(date +%s)
  progress "start $k"; touch "$log.running"   # #1914: which suite is running now (the watchdog and the step summary read this)
  timeout -k 10 "$to" node "tests/$file.test.js" $arg >"$log" 2>&1; echo $? >"$log.code"
  echo $(( $(date +%s) - t0 )) >"$log.secs"; rm -f "$log.running"; progress "end $k $(cat "$log.secs")s code $(cat "$log.code")"; }
export -f key budget_of; export BUDGET
export -f run_one progress
# #1914 HARD_BUDGET=s (CI 540, under the job timeout of 12 min): a shard still running then is killed and reported as 'timed out: shard N, test X'
# (a job-timeout cancel leaves no log); the start/end progress lines also go to the step summary as they happen, so a cancelled job still shows its last suite.
: >tests/.tmp/progress.log
sumline(){ [ -n "${GITHUB_STEP_SUMMARY:-}" ] && echo "$1" >>"$GITHUB_STEP_SUMMARY"; echo "$1"; }
TIMED_OUT=""
printf '%s\n' "${SUITES[@]}" | xargs -P "${JOBS:-6}" -I{} bash -c 'run_one "$@"' _ {} &
XPID=$!
# kill only THIS run's own tree (never `pkill node`: in a cloud session that would kill other runs, the shared browser and the CLI itself):
# list the descendants of $1 first, stop $1 (xargs: no new suites), then TERM the listed ones (children before parents).
descendants(){ local c; for c in $(pgrep -P "$1" 2>/dev/null); do descendants "$c"; echo "$c"; done; }
kill_tree(){ local list; list=$(descendants "$1"); kill -TERM "$1" 2>/dev/null; [ -n "$list" ] && kill -TERM $list 2>/dev/null; return 0; }
if [ -n "${HARD_BUDGET:-}" ]; then ( sleep "$HARD_BUDGET"; touch tests/.tmp/hard_timeout; kill_tree "$XPID" ) >/dev/null 2>&1 & WDOG=$!; fi
wait "$XPID" 2>/dev/null
if [ -e tests/.tmp/hard_timeout ]; then
  for r in tests/.tmp/logs/*.running; do [ -e "$r" ] && { k=$(basename "$r" .log.running); sumline "timed out: shard ${SUITES_SHARD:-all}, test $k (still running after ${HARD_BUDGET}s)"; TIMED_OUT="$TIMED_OUT $k"; }; done
  [ -z "$TIMED_OUT" ] && { sumline "timed out: shard ${SUITES_SHARD:-all}, test unknown (nothing running after ${HARD_BUDGET}s)"; TIMED_OUT=unknown; }
  RETRY_ALONE=""   # no rerun after a hang: the run is already out of time
else [ -n "${WDOG:-}" ] && kill "$WDOG" 2>/dev/null; fi
# check <suite>: sets p f secs bud st (ok | FAILED | SLOW = passed but over its budget)
check(){ local k; k=$(key "$1"); local log="tests/.tmp/logs/$k.log" line code; line=$(grep '^RESULT' "$log" 2>/dev/null | tail -1); code=$(cat "$log.code" 2>/dev/null || echo 1)
  if [ -n "$line" ]; then read -r _ _ p f <<<"$line"; else p=0; f='-'; fi
  secs=$(cat "$log.secs" 2>/dev/null || echo 0); bud=$(budget_of "$k"); st=ok
  if [ -z "$line" ] || [ "$code" != 0 ] || [ "$f" != 0 ]; then st=FAILED; elif [ "$secs" -gt "$bud" ]; then st=SLOW; fi; }
why(){ local k; k=$(key "$1"); if [ "$st" = SLOW ]; then echo "    over budget: $k ${secs}s > budget ${bud}s (tests/budget.txt)"
  else grep -E '^FAIL|Error' "tests/.tmp/logs/$k.log" | head -5 | sed 's/^/    /'; fi; }
FAILED=0; RERUN=0
printf '\n%-24s %5s %5s %5s  %s\n' suite pass fail secs status
for s in "${SUITES[@]}"; do check "$s"
  [ "$st" != ok ] && FAILED=1
  printf '%-24s %5s %5s %5s  %s\n' "$(key "$s")" "$p" "$f" "$secs" "$st"
  [ "$st" != ok ] && why "$s"
done
# RETRY_ALONE=1 (CI, tools/integrate.sh): a suite that failed (or was too slow) under parallel load is rerun ALONE once; ok alone = flaky, not a failure (#60, #40)
if [ "$FAILED" = 1 ] && [ "${RETRY_ALONE:-}" = 1 ]; then
  FAILED=0; FLAKY=""; QUAR=""; R0=$(date +%s)
  for s in "${SUITES[@]}"; do check "$s"; [ "$st" = ok ] && continue
    # #6780: RERUN_BUDGET=s caps all the reruns together (CI), so the job ends with a result, never with its time limit's cancel
    CAP=""; [ -n "${RERUN_BUDGET:-}" ] && CAP=$(( RERUN_BUDGET - ($(date +%s) - R0) ))
    if [ -n "$CAP" ] && [ "$CAP" -le 0 ]; then echo "not rerun (RERUN_BUDGET spent): $(key "$s")"
    else run_one "$s"; check "$s"
      [ -n "$CAP" ] && [ "$(cat "tests/.tmp/logs/$(key "$s").log.code")" = 124 ] && sumline "timed out: shard ${SUITES_SHARD:-all}, test $(key "$s") (rerun alone, stopped after ${secs}s, RERUN_BUDGET)"
    fi
    if [ "$st" != ok ]; then
      if grep -qxF "$(key "$s")" tests/quarantine.txt 2>/dev/null; then QUAR="$QUAR $(key "$s")"; else FAILED=1; fi
      echo "FAILED again alone: $(key "$s")"; why "$s"
    else FLAKY="$FLAKY $(key "$s")"; fi
  done
  RERUN=$(( $(date +%s) - R0 ))
  [ -n "$FLAKY" ] && echo "FLAKY (failed under load, passed alone):$FLAKY"
  [ -n "$QUAR" ] && echo "QUARANTINED (fails, does not block; see tests/quarantine.txt):$QUAR"
fi
# times.tsv (the test gardener reads it, tools/test_garden.py) + the CI step summary
{ printf 'suite\tseconds\tbudget\tstatus\n'; for s in "${SUITES[@]}"; do check "$s"; printf '%s\t%s\t%s\t%s\n' "$(key "$s")" "$secs" "$bud" "$st"; done; } >tests/.tmp/times.tsv
TOTAL=$(( $(date +%s) - T0 ))
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  { echo "### Suites ${SUITES_SHARD:-all}: ${TOTAL}s${RUN_BUDGET:+ (budget ${RUN_BUDGET}s)}"; echo; echo '| suite | seconds | budget | status |'; echo '|---|---|---|---|'
    tail -n +2 tests/.tmp/times.tsv | sort -t$'\t' -k2,2nr | awk -F'\t' '{print "| "$1" | "$2" | "$3" | "$4" |"}'; } >>"$GITHUB_STEP_SUMMARY"
fi
[ -n "$TIMED_OUT" ] && FAILED=1
# #2293: the rerun-alone seconds do not count: a shard whose suite passed alone went red only because the rerun took it over 480 s
FIRST=$(( TOTAL - RERUN ))
if [ -n "${RUN_BUDGET:-}" ] && [ "$FIRST" -gt "$RUN_BUDGET" ]; then echo "run over budget: ${FIRST}s > ${RUN_BUDGET}s (RUN_BUDGET)"; FAILED=1; fi
echo "time: ${TOTAL}s (rerun alone: ${RERUN}s)   logs: tests/.tmp/logs/  times: tests/.tmp/times.tsv"
exit $FAILED
