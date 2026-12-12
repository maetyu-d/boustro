"""Bundle the arm64 Qt Quick runtime and its transitive frameworks."""
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

VERSION = "6.8.3"

def run(*args):
    subprocess.run(args, check=True)

def install(resources, wheels):
    qt = "PySide6/Qt/"
    framework_names = set()
    binaries = []
    for pattern in ("shiboken6", "PySide6_Essentials"):
        matches = list(wheels.glob(f"{pattern}-{VERSION}-*macosx*universal2.whl"))
        if len(matches) != 1:
            raise SystemExit(f"Missing {pattern} {VERSION} macOS wheel in {wheels}. See README build instructions.")
        wheel, = matches
        with ZipFile(wheel) as archive:
            def extract(member):
                path = resources / member
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(member))
                binary = path.suffix in (".so", ".dylib") or ".framework/Versions/A/Qt" in member
                if not binary:
                    return
                run("lipo", path, "-thin", "arm64", "-output", path)
                path.chmod(0o755)
                deps = subprocess.check_output(["otool", "-L", path], text=True)
                framework_names.update(re.findall(r"/(Qt\w+)\.framework/", deps))
                binaries.append(path)

            for member in archive.namelist():
                path = Path(member)
                if len(path.parts) == 2 and (path.suffix in (".py", ".dylib")
                        or path.name in ("Shiboken.abi3.so", *(f"Qt{k}.abi3.so" for k in ("Core","Gui","Quick","Qml","Network","OpenGL")))):
                    extract(member)
                elif member.startswith(qt+"plugins/platforms/") and path.name == "libqcocoa.dylib":
                    extract(member)
                elif member.startswith(qt+"qml/") and str(path.parent.relative_to(qt+"qml")) in (
                        "QtQuick", "QtQml", "QtQml/Models", "QtQml/WorkerScript", "QtQuick/Window"):
                    if path.suffix == ".dylib" or path.name == "qmldir":
                        extract(member)
                elif ".dist-info/" in member and ("license" in member.lower() or path.name == "METADATA"):
                    extract(member)
            if pattern == "PySide6_Essentials":
                done = set()
                while framework_names - done:
                    name = sorted(framework_names - done)[0]
                    prefix = qt + "lib/" + name + ".framework/Versions/A/"
                    extract(prefix + name)
                    for member in archive.namelist():
                        if member.startswith(prefix+"Resources/") and not member.endswith("/"):
                            extract(member)
                    done.add(name)
    for path in binaries:
        run("codesign", "--force", "--sign", "-", path)
