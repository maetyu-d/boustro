"""Editor preferences for the private server and offline WAV renderer."""
import json
from tempfile import NamedTemporaryFile
from pathlib import Path

from . import layout
from .server import AUTO_LIVE_BLOCK, BLOCK_SIZES, DEFAULT_BLOCK_SIZE


def settings_path():
    return layout.preference_path().with_name("audio-blocks.json")


def load_blocks():
    try:
        data = json.loads(settings_path().read_text(encoding="utf8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}

    def size(key, default):
        value = data.get(key)
        return value if type(value) is int and value in BLOCK_SIZES else default

    return size("playback", AUTO_LIVE_BLOCK), size("wav", DEFAULT_BLOCK_SIZE)


def save_blocks(playback, wav):
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            json.dump({"playback": playback, "wav": wav}, out)
            out.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
