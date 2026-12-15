"""Score-wide named stereo takes. PCM lives on scsynth, outside score snapshots."""
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
from .syntax import require

# Millisecond extents allow the same score to run at different device rates.
# One extra millisecond per take covers independent rounding of the two ends.
CAPACITY_MS = 64000


@dataclass(frozen=True, eq=False)
class AudioTake:
    name: str
    start: Fraction
    beats: Fraction
    offset_ms: int
    extent_ms: int


@dataclass(frozen=True)
class AudioReplay:
    take: AudioTake
    head: int
    start: Fraction
    beats: Fraction


class SampleBank:
    def __init__(self):
        self.named = {}
        self.busy_until = {}

    def record(self, name, now, beats, tempo):
        extent = ceil(beats * 60000 / tempo) + 1
        busy = {take: end for take, end in self.busy_until.items() if end > now}
        retained = set(busy) | {take for key, take in self.named.items() if key != name}
        offset = 0
        for take in sorted(retained, key=lambda t: t.offset_ms):
            if offset + extent <= take.offset_ms:
                break
            offset = take.offset_ms + take.extent_ms
        require(len(retained) < 256 and offset + extent <= CAPACITY_MS,
                "sample memory full (64 seconds stereo shared across takes)")
        take = AudioTake(name, now, beats, offset, extent)
        self.named[name] = take
        self.busy_until = busy
        self.busy_until[take] = now + beats
        return take

    def completed(self, name, now):
        require(name in self.named, f"no recording named {name}; play from its recording cell")
        take = self.named[name]
        require(now >= take.start + take.beats, f"{name} is still recording")
        return take
