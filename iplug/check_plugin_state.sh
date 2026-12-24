#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
sc_include="${SC_INCLUDE:-build/sc314-headers/include}"
mkdir -p build
for test in imported_scalar galdr_state gutter_state timeline; do
  clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" \
    -I"$sc_include/plugin_interface" "iplug/${test}_tests.cpp" -o "build/${test}_tests"
  "build/${test}_tests"
done
bash iplug/check_daisy.sh
bash iplug/check_sc3.sh
python3 -B iplug/tape_sources.py
python3 -B iplug/resonator_sources.py
for test in MODAL CHEW LOSS DEGRADE; do
  clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" \
    -I"$sc_include/plugin_interface" -Ibuild/tape-state -Ibuild/modal-state -I"${PORTED_SRC:-build/ported-upstream}/DaisySP/Source" -I"${PORTED_SRC:-build/ported-upstream}/plugins/ChowDSP" \
    -DTEST_$test iplug/tape_state_tests.cpp -o "build/tape_$test"
  "build/tape_$test"
done
python3 -B iplug/filter_sources.py
clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" \
  -I"$sc_include/plugin_interface" iplug/filter_state_tests.cpp -o build/filter_state_tests
build/filter_state_tests
python3 -B iplug/large_sources.py
for test in REVERB DELAY;do
  clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" \
    -I"$sc_include/plugin_interface" -DTEST_$test iplug/large_state_tests.cpp -o "build/large_$test"
  "build/large_$test"
done
clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" -I"$sc_include/plugin_interface" \
  -I"${JP_SRC:-build/JP-source}/include" iplug/jp_state_tests.cpp -o build/jp_state_tests
build/jp_state_tests
clang++ -std=c++17 -O2 -Iiplug iplug/nh_state_tests.cpp -o build/nh_state_tests
build/nh_state_tests
clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" -I"$sc_include/plugin_interface" \
  -framework Accelerate iplug/fft_state_tests.cpp -o build/fft_state_tests
build/fft_state_tests
clang++ -std=c++17 -O2 -Iiplug iplug/bank_tests.cpp -o build/bank_tests
build/bank_tests
