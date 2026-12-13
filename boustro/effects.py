"""Named stereo return bindings. Score units are independent of SynthDef port names."""
import hashlib
from pathlib import Path
from fractions import Fraction as F
from .syntax import ident, require
from .core import num


def checked_values(binding, values):
    require(values, "fx requires at least one control")
    result = {}
    for key, raw in values.items():
        spec = binding["controls"].get(key)
        require(spec is not None, f"{binding['id']}: unknown effect control {key}")
        value = num(raw)
        require(("min" not in spec or value >= F(str(spec["min"]))) and
                ("max" not in spec or value <= F(str(spec["max"]))), f"{key}: effect value out of range")
        result[key] = value
    return result


def effect_bindings(entries):
    result = {}
    require(isinstance(entries, list), "effects must be a list of return bindings")
    for b in entries:
        require(isinstance(b, dict) and all(isinstance(b.get(k), str) and b[k] for k in
                ("id", "synthDef", "file")), "invalid effect binding")
        require(set(b) <= {"id", "synthDef", "file", "controls", "defaults", "input", "output"},
                "unknown effect binding field")
        key = b["id"]
        require(ident.fullmatch(key) and key not in result, "effect names must be unique identifiers")
        require(all(isinstance(b.get(k, default), str) and b.get(k, default)
                    for k, default in (("input", "inBus"), ("output", "outBus"))), "invalid effect routing ports")
        require(isinstance(b.get("controls", {}), dict) and isinstance(b.get("defaults", {}), dict),
                "effect controls and defaults must be records")
        ports = {b.get("input", "inBus"), b.get("output", "outBus")}
        require(len(ports) == 2, "effect routing ports must differ")
        for alias, spec in b.setdefault("controls", {}).items():
            require(isinstance(spec, dict) and set(spec) <= {"control", "unit", "min", "max"},
                    "invalid effect control specification")
            target = spec.get("control", alias)
            require(isinstance(target, str) and target, "invalid SynthDef control name")
            if "min" in spec and "max" in spec:
                require(F(str(spec["min"])) <= F(str(spec["max"])), "invalid effect control range")
            require(ident.fullmatch(alias) and alias != "effect" and target not in ports and
                    spec.get("unit", "raw") in ("raw", "beats"), "invalid effect control " + alias)
            ports.add(target)
        if b.get("defaults"):
            checked_values(b, {k: F(str(v)) for k, v in b["defaults"].items()})
        result[key] = b
    return result


def load_effect_definitions(bindings, directory, definitions):
    from .instruments import definition_controls
    names = {}
    for key, b in bindings.items():
        data = (Path(directory) / b["file"]).read_bytes()
        name, ports = definition_controls(data)
        require(name == b["synthDef"], f"{key}: unexpected effect SynthDef {name}")
        for port in (b.get("input", "inBus"), b.get("output", "outBus")):
            require(port in ports, f"{key}: missing audio bus control {port}")
        for alias, spec in b["controls"].items():
            port = spec.get("control", alias)
            require(port in ports and not ports[port][1], f"{key}: missing or initial-rate control {port}")
        # Namespace the loaded copy, leaving user files intact and allowing same-name revisions.
        name = "boustroFx_" + hashlib.sha256(data).hexdigest()
        renamed = data[:10] + bytes([len(name)]) + name.encode() + data[11+data[10]:]
        while name in definitions and definitions[name][1] != renamed:
            name += "_"
            renamed = data[:10] + bytes([len(name)]) + name.encode() + data[11+data[10]:]
        definitions[name] = (None, renamed)
        names[key] = name
    return names


# Public names are also the suggested score identifiers. Graph defaults live in
# the SynthDefs; the tempo delay has a score-unit default in beats.
HALL_RANGES = {"midDecay": (0.1, 30), "bassDecay": (0.1, 30), "trebleRatio": (0.05, 1),
               "lowFreq": (50, 1000), "hiFreq": (1500, 12000), "early": (0, 0.95),
               "late": (0, 0.95), "width": (0, 1), "rate": (0, 1), "depth": (0, 1),
               "predelay": (0, 0.2)}

STOCK_RETURNS = {
    "smallHall": ("Small Hall · NHHall", "boustroDiffuseHall", HALL_RANGES),
    "concertHall": ("Concert Hall · NHHall", "boustroDiffuseHall", HALL_RANGES),
    "dub": ("Tempo Delay", "boustroEcho", {"time": (0, None), "decay": (0, None)}),
    "body": ("Tuned Body", "boustroTunedBody", {
        "note": (12, 108), "structure": (0, 1), "brightness": (0, 1), "damping": (0, 1),
        "pan": (-1, 1), "level": (0, 4)}),
    "tape": ("Tape Damage", "boustroTapeDamage", {
        "depth": (0, 1), "rate": (0, 1), "variance": (0, 1), "speed": (0, 1),
        "pan": (-1, 1), "level": (0, 4)}),
    "metal": ("Metal Shift", "boustroMetalShift", {"hz": (-12000, 12000), "pan": (-1, 1), "level": (0, 4)}),
    "room": ("Shared Room", "boustroSharedRoom", {
        "room": (0, 1), "damp": (0, 1), "lowcut": (20, 8000), "predelay": (0, 0.25)}),
    "crush": ("Parallel Drum Compressor", "boustroDrumCrush", {
        "threshold": (-80, 0), "ratio": (1, 40), "attack": (0.0001, 0.2), "release": (0.001, 2),
        "makeup": (-24, 24)}),
    "smash": ("Break Smash", "boustroBreakSmash", {
        "crush": (0, 36), "crunch": (0, 24), "attack": (0.0002, 0.05), "release": (0.015, 1),
        "tone": (500, 18000), "trim": (-36, 6)}),
    "spread": ("Pitch Spread", "boustroPitchSpread", {
        "left": (-2400, 2400), "right": (-2400, 2400), "dispersion": (0, 0.2), "timeDispersion": (0, 0.1)}),
    "hall": ("Long Hall · JPverb", "boustroLongHall", {
        "decay": (0.1, 60), "damp": (0, 0.999), "size": (0.5, 3), "diffusion": (0, 0.99),
        "depth": (0, 1), "rate": (0, 10), "low": (0, 1), "mid": (0, 1), "high": (0, 1),
        "lowcut": (100, 6000), "highcut": (1000, 10000)}),
}


def stock_return(preset):
    _, name, ranges = STOCK_RETURNS[preset]
    controls = {k: {"min": lo, **({"max": hi} if hi is not None else {})}
                for k, (lo, hi) in ranges.items()}
    binding = dict(id=preset, synthDef=name, file=f"synthdefs/effects/{name}.scsyndef", controls=controls)
    if preset == "dub":
        controls["time"].update(control="delaySeconds", unit="beats")
        controls["decay"]["control"] = "decaySeconds"
        binding["defaults"] = {"time": "3/4", "decay": 2}
    if preset == "smallHall":
        binding["defaults"] = dict(midDecay=1.2, bassDecay=1.35, trebleRatio=0.5,
                                   early=0.78, late=0.82, width=0.56, rate=0.16,
                                   depth=0.06, predelay=0.008)
    return binding
