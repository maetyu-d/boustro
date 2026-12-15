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
    left: Fraction = Fraction(0)
    right: Fraction = Fraction(1)
    reverse: bool = False

    @property
    def beat(self):
        return self.start

    @property
    def lane(self):
        return (self.head,)


def fragments(take, head, now, p, chop):
    from .core import boolean, integer, positive, num
    size = integer(p.get("slices", 1))
    require(1 <= size <= 4096, "expected 1–4096 slices")
    hits = integer(p.get("hits", 1))
    require(1 <= hits <= 256, "expected 1–256 hits")
    order = p["order"] if chop else (p.get("slice", 0),)*hits
    require(isinstance(order, tuple) and 1 <= len(order) <= 256, "invalid chop order")
    speed = num(p.get("speed", 1))
    require(speed != 0, "speed cannot be zero")
    reverse = boolean(p.get("reverse", False)) ^ (speed < 0)
    result = []
    for index in order:
        i = integer(index)
        require(0 <= i < size, "slice out of range")
        a, b = num(p.get("from", Fraction(i,size))), num(p.get("to", Fraction(i+1,size)))
        require(0 <= a < b <= 1, "invalid sample range")
        natural = take.beats * (b-a) / abs(speed)
        length = num(positive(p.get("step", p.get("beats", natural * positive(p.get("duration",1))))) / hits)
        result.append(AudioReplay(take,head,now,length,a,b,reverse))
        now = num(now + length)
    return result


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
