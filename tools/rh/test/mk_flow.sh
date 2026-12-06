#!/bin/bash
# mk_flow.sh GAME (firered|emerald): builds the flow-test debug ROM into build/flow/flow.gba/.elf + build/harness.
# Leaves include/config/rh_test.h as the flow version: run `git checkout include/config/rh_test.h` before committing.
cd "$(dirname "$0")/../../.." || exit 1
mkdir -p build/flow
cp tools/rh/test/flow_rh_test.h include/config/rh_test.h
rm -f pokefirered.gba pokeemerald.gba build/flow/flow.gba
if [ "$1" = firered ]; then make firered -j12 2>&1 | grep -E " error|Error |undefined"; R=pokefirered
else make -j12 2>&1 | grep -E " error|Error |undefined"; R=pokeemerald; fi
[ -f $R.gba ] || { echo "build failed"; exit 1; }
cp $R.gba build/flow/flow.gba; cp $R.elf build/flow/flow.elf
[ -x build/harness ] || gcc -O2 tools/rh/test/harness.c -o build/harness -lmgba -lpng
echo built $(date +%T)
