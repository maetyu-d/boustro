"""Vocoder patches and the fixed latency budget for a playback pass."""
from dataclasses import dataclass
from fractions import Fraction as F
from random import Random

from .syntax import Node, bind, require
from .material import integer

BANDS = (8, 16, 32, 64)
SIZES = (256, 512, 1024, 2048, 4096)
COMMON = dict(amount=1, drive=16, shift=0)
CLASSIC = dict(bands=16, low=80, high=10000, attack=F(4,1000), release=F(65,1000),
               width=1, tilt=0, mapping="normal", rotate=0, seed=0)
FFT = dict(drive=64, size=1024, smear=3, bins=0)


@dataclass
class Vocoder:
    beat: F
    head: int
    mode: str
    source: int
    controls: dict

    def fields(self, rate):
        c = self.controls
        values = {"amount": c["amount"], "drive": c["drive"]}
        shift = 2 ** (float(c["shift"]) / 12)
        if self.mode == "fft":
            values.update(size=c["size"], smear=c["smear"], bins=c["bins"], stretch=shift)
        else:
            values.update({k:c[k] for k in ("attack","release","low","high","width","tilt")})
            n = c["bands"]
            indices = list(range(n))
            if c["mapping"] == "reverse":
                indices.reverse()
            if c["mapping"] == "random":
                Random(c["seed"]).shuffle(indices)
            for i, index in enumerate(indices):
                pos = ((index + c["rotate"]) % n) / (n-1)
                freq = float(c["low"]) * float(c["high"]/c["low"]) ** pos * shift
                values[f"f{i}"] = max(20, min(rate * 0.45, freq))
        return [item for k,v in values.items() for item in (k,float(v))]


def patch(engine, head, mode, source=None, **params):
    require(mode in ("classic","fft","off"), "expected classic, fft or off")
    if mode == "off":
        require(not params and source is None, "vocode off takes no options")
        return Vocoder(engine.now, head, mode, head, {})
    defaults = dict(COMMON, **(CLASSIC if mode == "classic" else FFT))
    allowed = set(defaults) | {"freeze"}
    if mode == "classic":
        allowed.add("alternate")
    require(params.keys() <= allowed, "unsupported vocoder option for this mode")
    c = dict(defaults, **params)
    for key, value in c.items():
        if key not in ("mapping","alternate"):
            require(type(value) in (int,F), f"vocode {key} must be numeric")
    for key, lo, hi in (("amount",0,1),("shift",-36,36),("drive",0,256),("freeze",0,1024),
                        ("width",F(1,10),3),("attack",F(1,10000),4),("release",F(1,10000),16),
                        ("tilt",-24,24),("rotate",-64,64),("seed",0,2**31-1)):
        if key in c:
            require(lo <= c[key] <= hi, f"vocode {key} outside {lo} to {hi}")
    for key in ("size","smear","bins","bands","rotate","seed"):
        if key in c:
            c[key] = integer(c[key])
    if mode == "classic":
        require(c["bands"] in BANDS, "classic bands must be 8, 16, 32 or 64")
        require(20 <= c["low"] < c["high"] <= 18000, "invalid vocoder frequency range")
        require(c["mapping"] in ("normal","reverse","random"), "invalid vocoder mapping")
        if "alternate" in c:
            c["alternate"] = engine.audio_source(head, c["alternate"])
    else:
        require(c["size"] in SIZES, "FFT size must be 256, 512, 1024, 2048 or 4096")
        require(0 <= c["smear"] <= 64 and abs(c["bins"]) < c["size"]//2, "invalid FFT smear or bins")
    return Vocoder(engine.now, head, mode, engine.audio_source(head,source), c)


def window(engine):
    # Include nested instructions, entry lists and occurrence overrides. Dynamic
    # expressions reserve the largest graph so a later change cannot move the clock.
    def scan(node):
        if isinstance(node, Node) and node.op == "call" and node.args[0] == "vocode":
            args = bind(*node.args)
            mode = args["mode"]
            if mode.op == "symbol" and mode.args[0] in ("classic","off"):
                return 0
            size = args.get("size")
            if size is None:
                return 1024
            if size.op == "number" and size.args[0] in SIZES:
                return int(size.args[0])
            return max(SIZES)
        if isinstance(node, tuple):
            return max((scan(x) for x in node), default=0)
        return 0
    nodes = list(engine.grid.values())
    if engine.song:
        nodes.extend(engine.song.entries.values())
        nodes.extend(item for row in engine.song.overrides for item in row.values())
    sizes = [v.controls.get("size",0) for v in engine.vocoders.values()]
    return max([0, *sizes, *(scan(node) for node in nodes)])
