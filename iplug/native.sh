#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
bash iplug/compile.sh
bundle="${BOUSTRO_NATIVE_BUNDLE:-dist/boustro Native.app}"
mkdir -p "$bundle/Contents/"{Resources,MacOS}
mkdir -p "$bundle/Contents/Helpers"
ditto "dist/boustro Metal.app/Contents/Helpers/boustroAudio.app" "$bundle/Contents/Helpers/boustroAudio.app"
ditto "dist/boustro Metal.app/Contents/Resources/Notices" "$bundle/Contents/Resources/Notices"
sc_include="${SC_INCLUDE:-build/sc314-headers/include}"
python3 -B iplug/frame_server.py
server="$bundle/Contents/Helpers/boustroAudio.app/Contents/MacOS/scsynth"
cp build/frame-server/scsynth "$server"
install_name_tool -change @rpath/libsndfile.dylib @loader_path/../Frameworks/libsndfile.dylib "$server"
codesign --force --sign - "$server"
compile_state_plugin(){
  clang++ -arch arm64 -mmacosx-version-min=12 -std=c++17 -O2 -bundle -include stddef.h \
    -DBOUSTRO_STATE -Iiplug -I"$sc_include/common" -I"$sc_include/plugin_interface" "$@"
}
compile_state_plugin examples/synthdefs/collections/galdr/native/Galdr.cpp -o "$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/Galdr.scx"
codesign --force --sign - "$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/Galdr.scx"
compile_state_plugin examples/synthdefs/collections/gutter/native/GutterSynth.cpp -o "$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/GutterSynth.scx"
codesign --force --sign - "$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/GutterSynth.scx"
python3 -B iplug/mix_probe.py
binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/BoustroCompare.scx"
compile_state_plugin iplug/MixProbe.cpp -o "$binary"
codesign --force --sign - "$binary"
python3 -B iplug/large_sources.py
for module in ReverbUGens DelayUGens NHHall; do
  binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/$module.scx"
  compile_state_plugin "build/Large$module.cpp" -o "$binary"
  codesign --force --sign - "$binary"
done
binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/FFT_UGens.scx"
compile_state_plugin -framework Accelerate build/Large{FFTInterfaceTable,FFT_UGens,PV_UGens,PartitionedConvolution}.cpp -o "$binary"
codesign --force --sign - "$binary"
binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/JPverbRaw.scx"
compile_state_plugin -D'SC_FAUST_PREFIX=""' -I"${JP_SRC:-build/JP-source}/include" build/LargeJPverbRaw.cpp -o "$binary"
codesign --force --sign - "$binary"
python3 -B iplug/filter_sources.py
binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/FilterUGens.scx"
compile_state_plugin build/NativeFilters.cpp -o "$binary"
codesign --force --sign - "$binary"
python3 -B iplug/resonator_sources.py
binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/Resonator.scx"
compile_state_plugin -I"${PORTED_SRC:-build/ported-upstream}/DaisySP/Source" build/modal-state/ModalUnit.cpp -o "$binary"
codesign --force --sign - "$binary"
python3 -B iplug/tape_sources.py
for unit in AnalogChew AnalogLoss AnalogDegrade; do
  binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/$unit.scx"
  compile_state_plugin -I"${PORTED_SRC:-build/ported-upstream}/plugins/ChowDSP" "build/tape-state/$unit.cpp" -o "$binary"
  codesign --force --sign - "$binary"
done
daisy_units=$(python3 -B iplug/daisy_sources.py)
for unit in $daisy_units; do
  binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/$unit.scx"
  compile_state_plugin -Ibuild/daisy-state/Source -Ibuild/daisy-state/Source/Utility "build/daisy-state/$unit.cpp" -o "$binary"
  codesign --force --sign - "$binary"
done
python3 -B iplug/sc3_sources.py
for unit in DistortionUGens MdaUGens; do
  binary="$bundle/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/$unit.scx"
  compile_state_plugin -Ibuild/daisy-state/Source -I"${SC3_SRC:-build/sc3-upstream}/source/MdaUGens" "build/sc3-state/$unit.cpp" -o "$binary"
  codesign --force --sign - "$binary"
done
bash iplug/install_extra.sh "$bundle"
codesign --force --sign - "$bundle/Contents/Helpers/boustroAudio.app"
resources="$bundle/Contents/Resources"
cp iplug/reference/contract.json iplug/catalog.json packaging/macos/boustro.icns "$resources/"
cp examples/synthdefs/{acid,effects,collections/galdr,collections/gutter}/*.scsyndef "$resources/"
cp iplug/boustroBus*.scsyndef iplug/boustroPhase*.scsyndef iplug/boustroReplayMonitor.scsyndef iplug/boustroSampleResume.scsyndef build/boustroCompare.scsyndef iplug/boustroTail*.scsyndef iplug/boustroTestMonitor{,Single}.scsyndef examples/synthdefs/boustroCountIn.scsyndef "$resources/"
cp boustro/dsp/boustro{Spectral*,Classic*,FFT,Align}.scsyndef "$resources/"
cp boustro/dsp/boustroTimingInfo.scsyndef boustro/dsp/boustroSample*.scsyndef boustro/dsp/{boustroControlLine,boustroAudioLine,boustroPartInput,boustroPartOutput,boustroSend}.scsyndef "$resources/"
python3 - "$resources" <<'PYTHON'
import json
from pathlib import Path
import shutil
import sys
resources = Path(sys.argv[1])
from boustro.instruments import standard_banks
from boustro.effects import STOCK_RETURNS, stock_return
banks = standard_banks(Path("examples"))
returns = [{"title": title, "binding": stock_return(key)}
           for key, (title, _, _) in STOCK_RETURNS.items()]
# Read literal menu entries without importing the original UI.
import ast, textwrap
editor = Path("boustro/editor.py").read_text()
start = editor.index('        group = submenu(templates, "Notes and rhythm")')
end = editor.index('        group.add_separator()', start)
templates = {}
for node in ast.parse(textwrap.dedent(editor[start:end])).body:
    if isinstance(node, ast.Assign):
        group = ast.literal_eval(node.value.args[1])
        templates[group] = []
    elif isinstance(node, ast.For):
        templates[group].extend(ast.literal_eval(node.iter))
    elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        templates[group].append([ast.literal_eval(v) for v in node.value.args[1:]])
templates["Composition"].extend([
    ("Chord attraction",r"m=attract(62,\I,amount:1/2)"),
    ("Seeded modulation",r"mod(\drift,smoothRandom(4,seed:42))"),
    ("Cancel modulation",r"unmod(\amp)"),
    ("Shuffle alternate passes",r"p=pattern([0,2,4,7]).every(2,\shuffle)")])
(resources / "Stock.json").write_text(json.dumps(dict(banks=banks, returns=returns, templates=list(templates.items()), reserved=json.loads((resources / "contract.json").read_text())["read_only"])))
for _, group in json.loads((resources / "catalog.json").read_text()):
    for _, path, _ in group:
        shutil.copyfile(Path("examples") / path, resources / Path(path).name)
# The Python reference engine has no region clock support.
native = json.loads(Path("iplug/demos/catalog.json").read_text())
catalog = json.loads((resources / "catalog.json").read_text())
for _, group in native:
    for _, name, _ in group:
        shutil.copyfile(Path("iplug/demos") / name, resources / name)
(resources / "catalog.json").write_text(json.dumps(catalog + native))
PYTHON
cat > "$bundle/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleShortVersionString</key><string>0.3.1</string>
<key>CFBundleVersion</key><string>301</string>
<key>LSMinimumSystemVersion</key><string>12.0</string>
<key>CFBundleIdentifier</key><string>music.boustro.native</string>
<key>CFBundleExecutable</key><string>boustro</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleName</key><string>boustro Native</string>
<key>CFBundleIconFile</key><string>boustro.icns</string>
</dict></plist>
PLIST
clang++ -std=c++17 -fobjc-arc -arch arm64 -mmacosx-version-min=12 -O2 iplug/Native.mm build/boustro-ip/*.o -framework Cocoa -framework UniformTypeIdentifiers -framework AVFoundation -framework CoreText -framework QuartzCore -framework Metal -framework CoreVideo -framework CoreGraphics -framework Carbon -o "$bundle/Contents/MacOS/boustro"
codesign --force --sign - "$bundle"
codesign --verify --deep --strict "$bundle"
"$bundle/Contents/MacOS/boustro" --check "$@"
