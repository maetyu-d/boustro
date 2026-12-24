#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
sc_include="${SC_INCLUDE:-build/sc314-headers/include}"
python3 -B iplug/sc3_sources.py
clang++ -std=c++17 -O2 -include stddef.h -Iiplug -I"$sc_include/common" -I"$sc_include/plugin_interface" \
    -Ibuild/daisy-state/Source -Ibuild/sc3-state -I"${SC3_SRC:-build/sc3-upstream}/source/MdaUGens" \
    iplug/sc3_tests.cpp -o build/sc3-state/test
build/sc3-state/test
