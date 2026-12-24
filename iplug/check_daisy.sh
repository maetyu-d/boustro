#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
sc_include="${SC_INCLUDE:-build/sc314-headers/include}"
units=$(python3 -B iplug/daisy_sources.py)
result=0
for unit in ${*:-$units}; do
  clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" -I"$sc_include/plugin_interface" \
    -Ibuild/daisy-state -Ibuild/daisy-state/Source -Ibuild/daisy-state/Source/Utility -DVOICE_NAME="$unit" -DVOICE_FILE="\"$unit.cpp\"" \
    iplug/daisy_tests.cpp -o "build/daisy-state/test-$unit" && "build/daisy-state/test-$unit" || result=1
done
exit "$result"
