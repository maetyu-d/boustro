"""Build a self-contained arm64 boustro.app using an install-only CPython 3.12 + Tk 9 prefix."""

import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from boustro.files import DEMOS, SHOWCASES

MAC = ROOT / "packaging/macos"
DEFAULT_PYTHON = (
    Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/python"
)
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def copy_examples(destination):
    source = ROOT / "examples"
    destination.mkdir()
    for folder, scores in (("", DEMOS), ("showcases", SHOWCASES)):
        (destination / folder).mkdir(exist_ok=True)
        for _, filename in scores:
            shutil.copy2(source / folder / filename, destination / folder / filename)

    synths = source / "synthdefs"
    target = destination / "synthdefs"
    target.mkdir()
    for folder in ("effects", "acid", "collections/gutter", "collections/galdr"):
        shutil.copytree(synths / folder, target / folder, ignore=IGNORE)
    for name in ("boustroCountIn.scsyndef", "compile_count_in.scd", "compile_acid.scd",
                 "ramp_level.scd", "hold_gate.scd", "collections/compile.scd", "collections/classes/Galdr.sc",
                 "collections/classes/GutterSynth.sc", "collections/plugin-sources.zip",
                 "collections/sc3-plugins-LICENSE.txt", "collections/PortedPlugins-LICENSE.txt",
                 "collections/DaisySP-LICENSE.txt"):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(synths / name, target / name)


def build(work, python, supercollider, *, metal=False):
    name = "boustro Metal" if metal else "boustro"
    app = work / (name + ".app")
    contents = app / "Contents"
    resources = contents / "Resources"
    frameworks = contents / "Frameworks"
    binaries = contents / "MacOS"
    for directory in (resources, frameworks, binaries):
        directory.mkdir(parents=True)
    lib = python / "lib"
    stdlib = lib / "python3.12"
    destination = resources / "runtime/lib"
    shutil.copytree(
        stdlib,
        destination / stdlib.name,
        ignore=shutil.ignore_patterns(
            "__pycache__",
            "*.pyc",
            "site-packages",
            "config-3.12-darwin",
            "test",
            "tests",
            "idlelib",
            "ensurepip",
        ),
    )
    for directory in ("tcl9.0", "tcl9", "tk9.0"):
        shutil.copytree(lib / directory, destination / directory)
    for library in ("libpython3.12.dylib", "libtcl9.0.dylib", "libtcl9tk9.0.dylib"):
        shutil.copy2(lib / library, frameworks / library)
    if metal:
        src = ROOT / "iplug"
        kit = ROOT / "build/iplug2"
        package = resources / "boustro"
        shutil.copytree(ROOT / "boustro", package,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", "*.qml", "native.py"))
        shutil.copy2(src / "bridge.py", package / "graphics/native.py")
        shutil.copy2(src / "verify.py", package / "graphics/verify.py")
        shutil.copy2(src / "reference/contract.json", package / "graphics")
        shutil.copy2(ROOT / "build/boustro-ip/Studio.dylib", frameworks)
    else:
        shutil.copytree(ROOT / "boustro", resources / "boustro", ignore=IGNORE)
        from qt_runtime import install
        install(resources, ROOT / "build/quick-wheels")
    copy_examples(resources / "examples")
    shutil.copy2(ROOT / "README.md", resources)
    shutil.copy2(ROOT / "LANGUAGE.md", resources)
    shutil.copytree(MAC / "notices", resources / "Notices")
    shutil.copy2(stdlib / "LICENSE.txt", resources / "Notices/Python.txt")

    if metal:
        for filename in ("LICENSE.txt", "Dependencies/IGraphics/NanoVG/LICENSE.txt",
                         "Dependencies/IGraphics/NanoSVG/LICENSE.txt", "Dependencies/IGraphics/MetalNanoVG/LICENSE"):
            path = kit / filename
            shutil.copy2(path, resources / "Notices" / (path.parent.name + ".txt"))

    sc = supercollider / "Contents"
    helper = contents / "Helpers/boustroAudio.app"
    audio = helper / "Contents"
    plugins = audio / "Resources/plugins"
    for directory in (plugins, audio / "MacOS", audio / "Frameworks"):
        directory.mkdir(parents=True)
    shutil.copy2(sc / "Resources/scsynth", audio / "MacOS")
    shutil.copy2(sc / "Frameworks/libsndfile.dylib", audio / "Frameworks")
    with (audio / "Info.plist").open("wb") as stream:
        plistlib.dump(
            dict(
                CFBundleExecutable="scsynth",
                CFBundleName="boustro Audio",
                CFBundleIdentifier="music.boustro.audio",
                CFBundlePackageType="APPL",
                CFBundleVersion="2",
                LSBackgroundOnly=True,
            ),
            stream,
        )
    for plugin in sorted((sc / "Resources/plugins").glob("*.scx")):
        if not plugin.stem.endswith("_supernova"):
            shutil.copy2(plugin, plugins)

    for plugin in (MAC / "voice-plugins").glob("*.scx"):
        shutil.copy2(plugin, plugins)

    env = dict(os.environ, CLANG_MODULE_CACHE_PATH=str(work / "module-cache"))
    run(
        "xcrun",
        "clang",
        "-arch",
        "arm64",
        "-mmacosx-version-min=11.0",
        "-fobjc-arc",
        "-I",
        python / "include/python3.12",
        MAC / "main.m",
        "-L",
        frameworks,
        "-lpython3.12",
        "-framework",
        "Cocoa",
        "-Wl,-rpath,@executable_path/../Frameworks",
        "-o",
        binaries / "boustro",
        env=env,
    )
    shutil.copy2(MAC / "boustro.icns", resources)
    info = dict(
        CFBundleExecutable="boustro",
        CFBundleName=name,
        CFBundleDisplayName=name,
        CFBundleIdentifier="music.boustro.metal" if metal else "music.boustro.editor",
        CFBundlePackageType="APPL",
        CFBundleIconFile="boustro.icns",
        CFBundleShortVersionString="0.1.7",
        CFBundleVersion="8",
        LSMinimumSystemVersion="12.0",
        NSHighResolutionCapable=True,
    )
    with (contents / "Info.plist").open("wb") as stream:
        plistlib.dump(info, stream)
    nested = [
        audio / "Frameworks/libsndfile.dylib",
        *frameworks.glob("*.dylib"),
        *plugins.glob("*.scx"),
        *(destination / stdlib.name / "lib-dynload").glob("*.so"),
    ]
    for binary in nested:
        run("codesign", "--force", "--sign", "-", binary)
    run("codesign", "--force", "--sign", "-", helper)
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-prefix", type=Path, default=DEFAULT_PYTHON)
    parser.add_argument(
        "--supercollider", type=Path, default=Path("/Applications/SuperCollider.app")
    )
    parser.add_argument("--metal", action="store_true", help="Build the iPlug2 editor beside the Qt release")
    args = parser.parse_args()
    if args.metal:
        run("bash", ROOT / "iplug/compile.sh")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist) as stage:
        work = Path(stage)
        app = build(work, args.python_prefix.resolve(), args.supercollider.resolve(), metal=args.metal)
        target = dist / app.name
        # Preserve the previous build until the replacement has passed verification.
        backup = work / "previous.app"
        if target.exists():
            target.rename(backup)
        try:
            app.rename(target)
        except OSError:
            if backup.exists():
                backup.rename(target)
            raise
    print(target)


if __name__ == "__main__":
    main()
