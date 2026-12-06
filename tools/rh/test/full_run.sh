#!/bin/bash
# full_run.sh GAME (firered|emerald): every automated test, one after another, in WSL from any folder.
#   1. the in-ROM self-test on Pokemon pools 0, 1 and 2 (debug ROMs with RH_SelfTest)
#   2. every feature flow test (tools/rh/test/flow_tests.py) on a flow debug ROM
# Prints one summary line per part; logs go to build/flow/. Restores include/config/rh_test.h at the end.
GAME=${1:-emerald}
cd "$(dirname "$0")/../../.." || exit 1
T=include/config/rh_test.h
if [ "$GAME" = firered ]; then MK="make firered -j12"; R=pokefirered; else MK="make -j12"; R=pokeemerald; fi
mkdir -p build/flow
# the committed rh_test.h (self-test hooks); git may not work inside WSL for worktrees, so keep a copy
BASE=build/flow/rh_test.base
git show HEAD:$T > /tmp/rh_test.h 2>/dev/null && [ -s /tmp/rh_test.h ] && cp /tmp/rh_test.h $BASE
grep -q RH_FLOW $T || cp $T $BASE
[ -s $BASE ] || { echo "no base rh_test.h (run once with the committed include/config/rh_test.h)"; exit 1; }
[ -x build/harness ] || gcc -O2 tools/rh/test/harness.c -o build/harness -lmgba -lpng
for P in 0 1 2; do
    cp $BASE $T
    echo "#define RH_SELFTEST_POOL $P" >> $T
    rm -f $R.gba
    $MK 2>&1 | grep -E " error|Error |undefined"
    if [ ! -f $R.gba ]; then echo "SELFTEST POOL $P: BUILD FAILED"; continue; fi
    ROM=$R.gba ELF=$R.elf HARNESS=build/harness bash tools/rh/test/run_st.sh 80 > build/flow/selftest_pool$P.txt
    echo "SELFTEST POOL $P: $(grep -o 'TOTAL FAILS [0-9]*' build/flow/selftest_pool$P.txt || echo 'NO RESULT')"
done
bash tools/rh/test/mk_flow.sh "$GAME" || { echo "FLOW: BUILD FAILED"; cp $BASE $T; exit 1; }
python3 tools/rh/test/flow.py "$GAME" > build/flow/flow_results.txt 2>&1
grep -v "^   " build/flow/flow_results.txt | grep -v "^PASS"
grep "^TOTAL" build/flow/flow_results.txt | sed 's/^/FLOW: /'
cp $BASE $T
