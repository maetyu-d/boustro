#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
folder="$tmp/external"
mkdir "$folder"
sc_include="${SC_INCLUDE:-build/sc314-headers/include}"
clang++ -std=c++17 -O2 -mmacosx-version-min=12 -arch arm64 -bundle -include stddef.h \
 -Iiplug -I"$sc_include/common" -I"$sc_include/plugin_interface" iplug/examples/ImportedTank.cpp -o "$folder/ImportedTank.scx"
app="$tmp/Test.app"
ditto 'dist/boustro Native.app' "$app"
BOUSTRO_EXTRA_SCX="$folder" bash iplug/install_extra.sh "$app"
codesign --force --sign - "$app/Contents/Helpers/boustroAudio.app"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
echo "$tmp"
python3 -Bu - "$tmp" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0,"iplug")
import check_mix
temp=Path(sys.argv[1])
check_mix.binary=temp/"Test.app/Contents/MacOS/boustro"
if not check_mix.check(temp,"external"):
    raise SystemExit("External effect output differs")
import check_whole_mix
check_whole_mix.binary=check_mix.binary
check_whole_mix.check(temp,"external",6.25)
from check_module_change import reject_change
reject_change(temp)
PY
