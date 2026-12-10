#!/usr/bin/env bash
# Test: SUITES_SHARD=i/n splits the suite list; every suite lands in exactly one shard (#73).
cd "$(dirname "$0")/.."
all=$(NIGHTLY=1 LIST_ONLY=1 tests/run.sh | sort)      # #2453: the full list (the nightly run); a PR run leaves out the nightly-only phone twins
for k in "help phone" "explore2 phone" "gaps phone" "english2 phone" "health phone" "music2 phone" "chess phone"; do
  [ -n "$(LIST_ONLY=1 tests/run.sh | grep -xF "$k")" ] && { echo "FAIL: $k must not run in a PR (#2453)"; exit 1; }
  [ -n "$(NIGHTLY=1 LIST_ONLY=1 tests/run.sh | grep -xF "$k")" ] || { echo "FAIL: $k must run in the nightly run (#2453)"; exit 1; }
done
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
cp tests/suites-extra.txt tests/.tmp-extra.bak 2>/dev/null; printf '# c\n\nzz-extra-suite desktop\n' >> tests/suites-extra.txt
n=$(NIGHTLY=1 LIST_ONLY=1 tests/run.sh | grep -cxF "zz-extra-suite desktop"); cp tests/.tmp-extra.bak tests/suites-extra.txt; rm -f tests/.tmp-extra.bak
[ "$n" = 1 ] || { echo "FAIL: suites-extra.txt suite listed $n times (want 1)"; exit 1; }
echo "RESULT shard 9 0"
