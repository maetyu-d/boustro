"""Read scalar control metadata from a compiled SuperCollider SynthDef v2."""

import json
import hashlib
import re
import struct
import math
from pathlib import Path
from .core import require, Engine


def definition_controls(data, *, audio_controls=None, name_offsets=None):
    data = memoryview(data)
    pos = 0

    def take(count):
        nonlocal pos
        require(count >= 0 and pos + count <= len(data), "Truncated SynthDef")
        part = data[pos : pos + count]
        pos += count
        return part

    def number(fmt):
        return struct.unpack(">" + fmt, take(struct.calcsize(">" + fmt)))[0]

    def count():
        n = number("i")
        require(0 <= n <= len(data), "Invalid SynthDef count")
        return n

    def text():
        return bytes(take(number("B"))).decode("utf8")

    require(
        bytes(take(4)) == b"SCgf" and number("i") == 2 and number("h") == 1,
        "Choose a single-definition version 2 .scsyndef",
    )
    name = text()
    take(4 * count())
    params = [number("f") for _ in range(count())]
    names = {}
    for _ in range(count()):
        offset = pos
        key = text()
        if name_offsets is not None:
            name_offsets[key] = (offset, pos)
        idx = count()
        require(idx < len(params) and key not in names, "Invalid SynthDef parameter")
        names[key] = idx
    initial = set()
    audio = set()
    for _ in range(count()):
        ugen = text()
        rate = number("B")
        inputs = count()
        outputs = count()
        index = number("h")
        take(8 * inputs)
        take(outputs)
        if ugen == "Control" and rate == 0:
            initial.update(range(index, index + outputs))
        elif ugen == "AudioControl":
            audio.update(range(index, index + outputs))
    variants = number("h")
    require(variants >= 0, "Invalid variant count")
    for _ in range(variants):
        text()
        take(len(params) * 4)
    require(
        pos == len(data) and names and all(math.isfinite(v) for v in params),
        "Invalid SynthDef metadata or no named controls",
    )
    if audio_controls is not None:
        audio_controls.update(k for k, i in names.items() if i in audio)
    return name, {k: (params[i], i in initial) for k, i in names.items()}


# A graph with both of these sends its echo and reverb to one shared room per part.
ROOM_BUSES = ("boustroEchoBus", "boustroRoomBus")


def ramp_ports(params):
    """An opt-in linear segment has a destination, duration and restart trigger."""
    return {k for k in params if all(prefix + k in params and not params[prefix + k][1]
                                     for prefix in ("boustroTo_", "boustroTime_", "t_boustroRamp_"))}


def controls(path):
    name, params = definition_controls(Path(path).read_bytes())
    hidden = {prefix + k for k in ramp_ports(params)
              for prefix in ("boustroTo_", "boustroTime_", "t_boustroRamp_")}
    if params.get("i_boustroHold") == (-1.0, True):
        hidden.add("i_boustroHold")
    hidden.update(k for k in ROOM_BUSES if k in params)
    return name, {k: v for k, v in params.items() if k not in hidden}


def binding_timing(binding, data, *, audio_controls=None):
    # Other formats and multi-definition archives retain scsynth's own loading path.
    if data[:10] != b"SCgf\x00\x00\x00\x02\x00\x01":
        return set(), False
    name, params = definition_controls(data, audio_controls=audio_controls)
    require(name == binding["synthDef"],
            f"{binding['id']}: expected SynthDef {binding['synthDef']}, file contains {name}")
    mapped = {c.get("control", k) for k, c in binding.get("controls", {}).items()}
    mapped.add(binding["pitch"]["control"])
    mapped.update(binding[k]["control"] for k in ("gate", "stop") if "control" in binding.get(k, {}))
    mapped.update(binding[k] for k in ("durationControl", "tempoControl") if k in binding)
    missing = sorted(mapped - params.keys())
    require(not missing, f"{binding['id']} ({name}): missing SynthDef control(s): {', '.join(missing)}")
    timed_gate = (binding["policy"] == "gated" and params.get("i_boustroHold") == (-1.0, True)
                  and binding["gate"] == {"control": "gate", "start": 1, "release": 0}
                  and "i_boustroHold" not in mapped)
    return ramp_ports(params), timed_gate


def binding_ramps(binding, data):
    return binding_timing(binding, data)[0]


def upgrade_private_ports(data, binding):
    """Translate private timing ports of older portable graphs in the load buffer."""
    if data[:10] != b"SCgf\x00\x00\x00\x02\x00\x01" or b"wend" not in data:
        return data
    offsets = {}
    _, params = definition_controls(data, name_offsets=offsets)
    ports = set()
    if params.get("i_wendHold") == (-1.0, True):
        ports.add("i_wendHold")
    for name in params:
        trio = ("wendTo_" + name, "wendTime_" + name, "t_wendRamp_" + name)
        if all(k in params for k in trio):
            ports.update(trio)
    mapped = {spec.get("control", key) for key, spec in binding.get("controls", {}).items()}
    mapped.update(binding[k]["control"] for k in ("pitch", "gate", "stop") if "control" in binding.get(k, {}))
    mapped.update(binding[k] for k in ("tempoControl", "durationControl") if k in binding)
    for name in sorted(ports - mapped, key=offsets.get, reverse=True):
        target = name.replace("wend", "boustro", 1)
        if target not in params and len(target.encode()) <= 255:
            first, last = offsets[name]
            raw = target.encode()
            data = data[:first] + bytes([len(raw)]) + raw + data[last:]
    return data


def bound_definitions(bindings, directory, *, timed_gates=None, audio_controls=None):
    """Prepare one server definition per distinct file, including same-name revisions."""
    definitions, names, native = {}, {}, {}
    reserved = {b["synthDef"] for b in bindings.values()}
    versions = {}
    for key, b in bindings.items():
        path = (Path(directory) / b["file"]).resolve()
        original = path.read_bytes()
        data = upgrade_private_ports(original, b)
        if data != original:
            path = None
        native[key], timed_gate = binding_timing(
            b, data, audio_controls=audio_controls.setdefault(key, set()) if audio_controls is not None else None)
        if timed_gate and timed_gates is not None:
            timed_gates.add(key)
        name = b["synthDef"]
        digest = hashlib.sha256(data).hexdigest()
        revision = (name, digest)
        if revision not in versions:
            if name in definitions:
                require(data[:10] == b"SCgf\x00\x00\x00\x02\x00\x01",
                        f"{name}: overlapping SynthDef archives need distinct names")
                name = "boustroBound_" + digest
                while name in reserved or name in definitions:
                    name += "_"
                # Only the length-prefixed definition name changes. Its UGen graph,
                # controls and the musician's original file stay intact.
                data = data[:10] + bytes([len(name)]) + name.encode("ascii") + data[11 + data[10]:]
                path = None
            versions[revision] = name
            definitions[name] = (path, data)
        names[key] = versions[revision]
    return definitions, names, native


def suggest_import(engine, path, taken=()):
    name, params = controls(path)
    base = re.sub(r"[^A-Za-z_0-9]", "_", name) or "voice"
    if base[0].isdigit():
        base = "voice_" + base
    alias = base
    suffix = 2
    while alias in engine.bindings or alias in taken:
        alias = f"{base}_{suffix}"
        suffix += 1
    routing = {"out", "in", "outbus", "inbus", "bus", "gate"}
    candidates = [k for k in params if k.lower() not in routing]
    require(candidates, "This SynthDef needs a playable scalar control")
    by_name = {k.lower(): k for k in candidates}
    pitch = next((by_name[k] for k in ("freq", "frequency", "fundfreq", "midinote", "pitch",
                                        "tone", "cutoff", "amp", "pan") if k in by_name), candidates[0])
    mode = "midi" if pitch.lower() in ("freq", "frequency", "fundfreq") else "raw"
    gate = next((k for k in params if k.lower() == "gate" and not params[k][1]), None)
    mapping = []
    used = {"step", "hold", "instrument", "degree", "params"}
    for target in candidates:
        if target == pitch:
            continue
        key = re.sub(r"[^A-Za-z_0-9]", "_", target)
        if not key or key[0].isdigit():
            key = "param_" + key
        while key in used:
            key = "sc_" + key
        used.add(key)
        mapping.append(key if key == target else f"{key}={target}")
    return imported_binding(engine, path, alias, pitch, mode, "gated" if gate else "oneShot",
                            gate, ",".join(mapping))


def imported_binding(engine, path, alias, pitch, mode, policy, gate, mapping, original=None):
    name, params = controls(path)
    require(
        re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", alias) and alias not in engine.bindings,
        "Choose an unused instrument identifier",
    )
    require(
        pitch in params and (policy != "gated" or gate in params and gate != pitch),
        "Invalid pitch or gate control",
    )
    primary = dict(mode=mode, control=pitch)
    if mode == "scaleDegree":
        primary.update(
            rootHz=261.625565,
            period=2,
            ratios=[2 ** (n / 12) for n in (0, 2, 4, 5, 7, 9, 11)],
        )
    result = dict(
        id=alias,
        synthDef=name,
        file=str(Path(path).resolve()),
        policy=policy,
        pitch=primary,
        defaults={},
        controls={},
    )
    if policy == "gated":
        result["gate"] = dict(control=gate, start=1, release=0)
    used = {pitch}
    if policy == "gated":
        used.add(gate)
    for pair in filter(None, (s.strip() for s in mapping.split(","))):
        key, sep, target = pair.partition("=")
        key = key.strip()
        target = target.strip() if sep else key
        require(
            re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key)
            and key not in result["controls"]
            and key not in ("step", "hold", "instrument", "degree", "params")
            and target in params
            and target not in used,
            "Invalid or duplicate control mapping: " + pair,
        )
        used.add(target)
        value, initial = params[target]
        result["controls"][key] = dict(
            control=target, rate="initial" if initial else "control"
        )
        result["defaults"][key] = value
    if original:
        if original["pitch"]["mode"] == mode:
            result["pitch"] = dict(original["pitch"], control=pitch)
        if policy == original["policy"]:
            for key in ("stop", "durationControl"):
                if key in original:
                    result[key] = original[key]
            if policy == "gated":
                result["gate"] = dict(original["gate"], control=gate)
        if original.get("tempoControl") in params and original["tempoControl"] not in (pitch, gate):
            result["tempoControl"] = original["tempoControl"]
        old_names = {meta.get("control", key): key for key, meta in original["controls"].items()}
        for key, meta in result["controls"].items():
            old = old_names.get(meta["control"])
            if old is not None:
                meta.update(original["controls"][old])
                if old in original["defaults"]:
                    result["defaults"][key] = original["defaults"][old]
                else:
                    del result["defaults"][key]
    Engine(dict(engine.project, bindings=[*engine.project["bindings"], result]))
    return result


def compiled_voice(directory, path, name, params, pitch, gated, duration=None, amp_cap=0.1):
    binding = dict(id=name, synthDef=name, file=path.relative_to(directory).as_posix(),
                   pitch=dict(mode="midi" if pitch == "freq" else "raw", control=pitch),
                   policy="gated" if gated else "oneShot", defaults={}, controls={})
    if gated:
        binding["gate"] = dict(control="gate", start=1, release=0)
    if duration:
        binding["durationControl"] = duration
    for key, (value, initial) in params.items():
        if key in (pitch, "gate", "out", "outbus", duration, "i_doneAction"):
            continue
        binding["controls"][key] = {"rate": "initial"} if initial else {}
        if key == "amp":
            binding["defaults"][key] = min(round(value, 6), amp_cap)
        elif key == "pan":
            binding["defaults"][key] = 0
    return binding


def standard_banks(directory):
    """The same three banks supply the editor, browser and standalone bundle."""
    acid = json.loads((directory / "acid-techno.json").read_text())["bindings"]
    result = {"Acid": {binding["id"]: binding for binding in acid}}
    for family, folder in (("GutterSynth", "gutter"), ("Galdr", "galdr")):
        bank = {}
        for path in sorted((directory / "synthdefs/collections" / folder).glob("*.scsyndef")):
            name, params = controls(path)
            binding = compiled_voice(directory, path, name, params, "freq", True)
            if family == "Galdr":
                binding["tempoControl"] = "bpm"
            bank[name] = binding
        result[family] = bank
    return result


def collection_banks(directory):
    """Read installed collections for composition scripts, including source archives."""
    banks = standard_banks(directory)
    del banks["Acid"]
    primary = {"dxkClap1": "bp1", "dxkHh2": "lp", "dxkHh3": "hip1", "sdHihat": "ffreq",
               "sdKick": "sinfreq", "sdSnare": "sinfreq", "sdKick808": "freq2",
               "sdViolin": "midinote", "sdSamplerPlayBuf": "midiratio"}
    fixed = {"dxkCowbell1", "sdBellTubular", "sdFluteWaveguide", "sdGlockenspiel", "sdMarimba",
             "sdXilophone"}
    levels = {"sdPrayerBell": 0.025, "sdBellTubular": 0.035, "sdGlockenspiel": 0.035,
              "sdSOStom": 0.055, "sdChoruscompresseffect": 0.05}
    for folder, family in (("dxk", "dxkDrums"), ("synthdefaults", "SynthDEFaults"),
                           ("ported", "PortedPlugins")):
        for path in sorted((directory / "synthdefs/collections" / folder).glob("*.scsyndef")):
            name, params = controls(path)
            pitch = primary.get(name) or next(k for k in ("freq", "basefreq", "pan") if k in params)
            binding = compiled_voice(directory, path, name, params, pitch,
                                     "gate" in params and name not in fixed,
                                     "dur" if name == "sdFluteWaveguide" else None,
                                     levels.get(name, 0.1))
            banks.setdefault(family, {})[name] = binding
    return banks
