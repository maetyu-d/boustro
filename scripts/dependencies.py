"""Fetch the pinned, checksummed build inputs into build/."""
import hashlib
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WHEELS = ROOT / "build/quick-wheels"
PYPI = "https://files.pythonhosted.org/packages/"
QT_WHEELS = (
    (PYPI + "e5/89/162c763f2799786e16f9045aa599dcf126e0f5f6a517f1e0251ba0be17e6/"
     "shiboken6-6.8.3-cp39-abi3-macosx_12_0_universal2.whl",
     "483efc7dd53c69147b8a8ade71f7619c79ffc683efcb1dc4f4cb6c40bb23d29b"),
    (PYPI + "ad/74/082381f996baea3d6716d542c2184cb031e63f1cb6d4edca871fe82dd787/"
     "PySide6_Essentials-6.8.3-cp39-abi3-macosx_12_0_universal2.whl",
     "aa56c135db924ecfaf50088baf32f737d28027419ca5fee67c0c7141b29184e3"),
)
PYTHON_TAG = "20261215"
PYTHON_VERSION = "3.12.16"
PYTHON_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/"
              f"{PYTHON_TAG}/cpython-{PYTHON_VERSION}%2B{PYTHON_TAG}-aarch64-apple-darwin-install_only.tar.gz")
PYTHON_SHA256 = "8f49cf65aeaf5f9e412ba809c8fd298bdd062e51995dcbe68fc566d70495ead4"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url, digest, folder):
    """Return a verified copy of url, downloading it only when needed."""
    target = folder / url.rsplit("/", 1)[1].replace("%2B", "+")
    if target.is_file() and sha256(target) == digest:
        return target
    folder.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {target.name}", flush=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        partial = Path(temp) / target.name
        subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                        "--retry", "3", "--output", partial, url], check=True)
        actual = sha256(partial)
        if actual != digest:
            raise SystemExit(f"Checksum mismatch for {url}: expected {digest}, got {actual}")
        partial.replace(target)
    return target


def qt_wheels(folder=WHEELS):
    return [fetch(url, digest, folder) for url, digest in QT_WHEELS]


def python_prefix(folder=ROOT / "build/python"):
    """Return the unpacked relocatable CPython prefix."""
    prefix = folder / f"cpython-{PYTHON_VERSION}+{PYTHON_TAG}"
    if not prefix.is_dir():
        archive = fetch(PYTHON_URL, PYTHON_SHA256, folder)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            subprocess.run(["tar", "-xzf", archive, "-C", temp], check=True)
            (Path(temp) / "python").rename(prefix)
    return prefix
