"""Rebuild boustro's arm64 scsynth extensions from the checkouts listed in the bank notes."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PORTED = ("AnalogBassDrum", "AnalogSnareDrum", "StringVoice", "NeoFormant", "NeoVarSawOsc",
          "VarShapeOsc", "VosimOsc", "ZOsc", "Resonator", "OscBank", "BLOsc", "HarmonicOsc")


TAPE = ("AnalogChew", "AnalogDegrade", "AnalogLoss")


def build(sc, ported, sc3, work):
    daisy = ported / "DaisySP"
    lib = work / "daisy"
    subprocess.run(["cmake", "-S", daisy, "-B", lib, "-DCMAKE_BUILD_TYPE=Release",
                    "-DCMAKE_OSX_ARCHITECTURES=arm64", "-DCMAKE_OSX_DEPLOYMENT_TARGET=11.0",
                    "-DCMAKE_CXX_FLAGS=-include stddef.h"], check=True)
    subprocess.run(["cmake", "--build", lib, "-j", "4"], check=True)
    flags = ["xcrun", "clang++", "-arch", "arm64", "-mmacosx-version-min=11.0", "-std=c++17",
             "-O2", "-bundle", "-include", "stddef.h", "-I", sc / "include/common",
             "-I", sc / "include/plugin_interface", "-I", daisy / "Source"]
    built = []
    for name in (*PORTED, *TAPE, "MdaUGens", "DistortionUGens"):
        folder = ported / "plugins" / name if name in PORTED else sc3 / "source" / name
        sources = sorted(folder.glob("*.cpp"))
        if name in TAPE:
            sources = [ported / "plugins/ChowDSP" / (name + ".cpp")]
        output = work / (name + ".scx")
        subprocess.run([*flags, *sources, lib / "libDaisySP.a", "-o", output],
                       check=True)
        built.append(output)
    gutter = ROOT / "examples/synthdefs/collections/gutter/native/GutterSynth.cpp"
    output = work / "GutterSynth.scx"
    subprocess.run([*flags, gutter, "-o", output], check=True)
    built.append(output)
    galdr = ROOT / "examples/synthdefs/collections/galdr/native/Galdr.cpp"
    output = work / "Galdr.scx"
    subprocess.run([*flags, galdr, "-o", output], check=True)
    built.append(output)
    target = ROOT / "packaging/macos/voice-plugins"
    target.mkdir(exist_ok=True)
    for binary in built:
        shutil.copy2(binary, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("supercollider", "portedplugins", "sc3plugins"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        build(args.supercollider.resolve(), args.portedplugins.resolve(), args.sc3plugins.resolve(), Path(work))
