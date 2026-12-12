"""Build the separate arm64 Grid prototype from boustro.app and the Qt 6.8.3 wheels."""
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile
from qt_runtime import install

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
TITLE = "boustro Grid"
VERSION = "6.8.3"


def run(*args):
    subprocess.run(args, check=True)


def build():
    wheels = ROOT / "build/quick-wheels"
    with tempfile.TemporaryDirectory(dir=DIST) as temp:
        app = Path(temp) / (TITLE + ".app")
        shutil.copytree(DIST / "boustro.app", app, symlinks=True)
        contents = app / "Contents"
        resources = contents / "Resources"
        shutil.copytree(ROOT / "prototype/quick_grid", resources / "quick_grid", ignore=shutil.ignore_patterns("__pycache__"))
        # Keep the parent-death audio supervisor and bundled command name.
        main = resources / "boustro/__main__.py"
        main.write_text("import sys\nif sys.argv[1:2] == ['--audio-host']:\n"
                        "    from .audio_host import supervise\n    sys.exit(supervise(sys.argv[2:]))\n"
                        "from quick_grid.app import main\nsys.exit(main())\n")
        info = contents / "Info.plist"
        data = plistlib.loads(info.read_bytes())
        data.update(CFBundleName=TITLE, CFBundleDisplayName=TITLE, CFBundleIdentifier="music.boustro.quickgrid",
                    LSMinimumSystemVersion="12.0")
        info.write_bytes(plistlib.dumps(data))
        if not (resources / "PySide6").exists():
            install(resources, wheels)
        run("codesign", "--force", "--sign", "-", app)
        run("codesign", "--verify", "--deep", "--strict", app)
        target = DIST / app.name
        archive = Path(temp)/"boustro-Grid-macOS-arm64.zip"
        run("ditto", "-c", "-k", "--keepParent", app, archive)
        run("unzip", "-tq", archive)
        previous = Path(temp)/"previous.app"
        if target.exists():
            target.rename(previous)
        try:
            app.rename(target)
            archive.replace(DIST/archive.name)
        except OSError:
            if target.exists():
                target.rename(app)
            if previous.exists():
                previous.rename(target)
            raise
    print(target)


if __name__ == "__main__":
    build()
