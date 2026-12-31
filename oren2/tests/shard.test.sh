#!/usr/bin/env bash
# Test: SUITES_SHARD=i/n splits the suite list; every suite lands in exactly one shard (#73).
cd "$(dirname "$0")/.."
all=$(NIGHTLY=1 LIST_ONLY=1 tests/run.sh | sort)      # #2453: the full list (the nightly run); a PR run leaves out the nightly-only phone twins
# Regenerate with PR-only timing data. Nightly phone timings must survive.
regen_dir=$(mktemp -d) || exit 1
printf 'suite\tseconds\nhelp-desktop\t75\nhealth-desktop\t91\n' >"$regen_dir/pr.tsv"
printf 'suite\tseconds\nhelp-phone\t55\n' >"$regen_dir/nightly.tsv"
SHARDS_FILE="$regen_dir/shards.txt" python3 tests/shards.py regen 6 "$regen_dir/pr.tsv" || exit 1
SHARDS_FILE="$regen_dir/measured.txt" python3 tests/shards.py regen 6 "$regen_dir/pr.tsv" "$regen_dir/nightly.tsv" || exit 1
awk '$1 == "help-phone" && $3 == 55 {found=1} END {exit !found}' "$regen_dir/measured.txt" ||
  { echo "FAIL: a measured nightly time must replace the estimate"; exit 1; }
for k in "help phone" "explore2 phone" "gaps phone" "english2 phone" "health phone" "music2 phone" "chess phone" \
  "sandbox-voice phone" "runner phone" "jump phone" "batchc phone" "know phone" "flow phone" "listen phone" "typelog phone" "chess9 phone" "topics phone"; do
  key=${k// /-}
  for list in tests/shards.txt "$regen_dir/shards.txt"; do
    awk -v key="$key" '$1 == key && $3 > 0 {found=1} END {exit !found}' "$list" ||
      { echo "FAIL: $key lacks explicit timing in $list"; exit 1; }
  done
  [ -n "$(LIST_ONLY=1 tests/run.sh | grep -xF "$k")" ] && { echo "FAIL: $k must not run in a PR (#2453)"; exit 1; }
  [ -n "$(NIGHTLY=1 LIST_ONLY=1 tests/run.sh | grep -xF "$k")" ] || { echo "FAIL: $k must run in the nightly run (#2453)"; exit 1; }
done
# #6841: these phone runs measure layout, size or position: every PR runs them
for k in "qa-fix phone" "trio phone" "choices phone" "arcwalk phone" "citywalk phone" "kingwalk phone"; do
  [ -n "$(LIST_ONLY=1 tests/run.sh | grep -xF "$k")" ] || { echo "FAIL: $k must run in every PR (#6841)"; exit 1; }
done
awk '$1 == "help-phone" {help=$2} $1 == "health-phone" {health=$2} END {exit help == health}' tests/shards.txt ||
  { echo "FAIL: help-phone and health-phone share a shard"; exit 1; }
[ -n "$all" ] || { echo "FAIL: no suites listed"; exit 1; }
for n in 1 4 6; do
  got=$(for i in $(seq 1 $n); do NIGHTLY=1 LIST_ONLY=1 SUITES_SHARD=$i/$n tests/run.sh; done | sort)
  [ "$got" = "$all" ] || { echo "FAIL: shards 1..$n do not add up to the full list"; exit 1; }
  [ "$(echo "$got" | uniq -d)" = "" ] || { echo "FAIL: a suite is in two shards ($n)"; exit 1; }
done
[ -n "$(NIGHTLY=1 LIST_ONLY=1 SUITES_SHARD=4/4 tests/run.sh)" ] || { echo "FAIL: shard 4/4 empty"; exit 1; }
if LIST_ONLY=1 SUITES_SHARD=5/4 tests/run.sh >/dev/null 2>&1; then echo "FAIL: bad shard accepted"; exit 1; fi
# #846: the split comes from tests/shards.txt: all 6 shards non-empty, and a suite missing from the list still runs, in exactly one shard
for i in 1 2 3 4 5 6; do [ -n "$(NIGHTLY=1 LIST_ONLY=1 SUITES_SHARD=$i/6 tests/run.sh)" ] || { echo "FAIL: shard $i/6 is empty"; exit 1; }; done
new=$(printf '%s\n' "$all" "brand-new-suite")
got=$(for i in 1 2 3 4 5 6; do NIGHTLY=1 SUITES_LIST="$new" LIST_ONLY=1 SUITES_SHARD=$i/6 tests/run.sh; done | sort)
[ "$got" = "$(echo "$new" | sort)" ] || { echo "FAIL: a suite missing from shards.txt is lost or doubled"; exit 1; }
[ "$(echo "$got" | grep -c '^brand-new-suite$')" = 1 ] || { echo "FAIL: new suite not in exactly one shard"; exit 1; }
# shards.txt must name only real suites (a stale line would hide a rename) and regen must produce a valid list
for k in $(awk '!/^#/{print $1}' tests/shards.txt); do echo "$all" | tr ' ' '-' | grep -qxF "$k" || { echo "FAIL: shards.txt names unknown suite $k"; exit 1; }; done
# #2455: a suite named in tests/suites-extra.txt is listed once, comments and blank lines are skipped
mkdir "$regen_dir/tests" || exit 1
cp tests/run.sh tests/suites-extra.txt "$regen_dir/tests/" || exit 1
printf '# c\n\nzz-extra-suite desktop\n' >> "$regen_dir/tests/suites-extra.txt"
n=$(NIGHTLY=1 LIST_ONLY=1 bash "$regen_dir/tests/run.sh" | grep -cxF "zz-extra-suite desktop")
[ "$n" = 1 ] || { echo "FAIL: suites-extra.txt suite listed $n times (want 1)"; exit 1; }
echo "RESULT shard 9 0"
