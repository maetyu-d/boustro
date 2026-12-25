"""Versioned JSON state. Only explicitly listed value types can be reconstructed."""

import copy
import json
import os
import tempfile
import shutil
from collections import deque
from dataclasses import fields
from pathlib import Path
from random import Random
from .catalogue import DEMOS, SHOWCASES, LANGUAGE_STUDIES
from .core import (
    Engine,
    F,
    Node,
    Rect,
    Cell,
    DIR,
    MAX_FLOW_DEPTH,
    MAX_CURVE_SEGMENTS,
    TimedRoute,
    ControlRamp,
    EffectSend,
    PartGain,
    CounterRamp,
    CounterReset,
    RESET_CLOCKS,
    ramp_control,
    ramp_level,
    Symbol,
    Material,
    WrittenEvent,
    WrittenPhrase,
    Event,
    TransposedEvent,
    Head,
    require,
    source,
)

from .composition import Pattern, Wave, definitions
from .core import LinearRamp
from .sampling import AudioReplay

classes = {c.__name__: c for c in (Pattern, Wave, LinearRamp, Rect, Cell, TimedRoute, ControlRamp, EffectSend, PartGain, CounterRamp, CounterReset, Material, WrittenPhrase, WrittenEvent, Event, TransposedEvent, Head)}


def pack(v):
    if isinstance(v, Symbol):
        return ["symbol", str(v)]
    if isinstance(v, F):
        return ["fraction", str(v)]
    if isinstance(v, Node):
        return ["ast", v.op, pack(v.args)]
    if isinstance(v, Random):
        return ["rng", pack(v.getstate())]
    if type(v).__name__ in classes:
        return [type(v).__name__, {f.name: pack(getattr(v, f.name)) for f in fields(v)}]
    if isinstance(v, tuple):
        return ["tuple", [pack(x) for x in v]]
    if isinstance(v, list):
        return ["list", [pack(x) for x in v]]
    if isinstance(v, dict):
        return ["map", [[pack(k), pack(x)] for k, x in v.items()]]
    return v


def unpack(v):
    if not isinstance(v, list):
        return v
    tag, d = v[:2]
    if tag == "symbol":
        return Symbol(d)
    if tag == "fraction":
        return F(d)
    if tag == "ast":
        return Node(d, unpack(v[2]))
    if tag == "rng":
        rng = Random()
        rng.setstate(unpack(d))
        return rng
    if tag == "tuple":
        return tuple(map(unpack, d))
    if tag == "list":
        return list(map(unpack, d))
    if tag == "map":
        return {unpack(k): unpack(x) for k, x in d}
    return classes[tag](**{k: unpack(x) for k, x in d.items()})


def write(path, data):
    p = Path(path)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf8", dir=p.parent, delete=False
    ) as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(f.name, p)


def authored(e):
    return dict(
        e.project,
        cells=[
            dict(x=x, y=y, source=text)
            for x, y in e.grid
            if (text := e.cell_text((x, y)))
        ],
        sequences=[
            dict(id=k, x=r.x, y=r.y, width=r.w, height=r.h) for k, r in e.frames.items()
        ],
    )


def snapshot(e):
    keys = "grid frames heads voices now ordinal ordinal_beat history_floor evicted_through serial counter queue edits".split()
    # PCM belongs to the server and is not serialised. Do not save dangling reads.
    state = {k: pack(getattr(e, k)) for k in keys if k != "queue"}
    state["queue"] = pack([q for q in e.queue if not isinstance(q[2],AudioReplay)])
    for key in ("grooves","mods","evolution","automation"):
        state[key] = pack(getattr(e,key))
    state["places"] = pack(e.places)
    state["forks"] = pack([(h,h.locals,h.defaults) for h in e.forks])
    state["harmonies"] = pack(e.harmonies)
    state["vocoders"] = pack({i: (v.mode, v.source, v.controls) for i,v in e.vocoders.items()})
    state["spectral"] = pack({i: (v.mode, v.source, v.amount, v.decay, v.after)
                              for i, v in e.spectral.items()})
    state["effect_values"] = pack(e.effect_values)
    state["ramps"] = pack(e.ramps)
    state["song_index"] = e.song_index
    state["next_head_id"] = e.next_head_id
    state["history"] = pack(list(e.history))
    state["locals"] = pack({i: (h.locals, h.defaults) for i, h in e.heads.items()})
    return {"snapshotVersion": 1, "project": e.project, "state": state}


def load(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON field " + key)
            result[key] = value
        return result

    data = json.loads(Path(path).read_text(encoding="utf8"), object_pairs_hook=unique)
    if "snapshotVersion" not in data:
        return Engine(data)
    require(data["snapshotVersion"] == 1, "unknown snapshot version")
    e = Engine(data["project"])
    s = data["state"]
    for k in "grid frames heads voices now ordinal ordinal_beat history_floor evicted_through serial counter queue edits".split():
        setattr(e, k, unpack(s[k]))
    e.places = unpack(s["places"]) if "places" in s else e.places
    require(isinstance(e.places, dict) and len(set(e.places.values())) == len(e.places), "invalid saved places")
    for name, pos in e.places.items():
        require(isinstance(name, str) and isinstance(pos, tuple) and len(pos) == 2, "invalid saved place")
        e.pos(*pos)
    e.definitions = definitions(e.grid)
    e.check_places(e.places, e.definitions)
    for name, (params, _) in e.definitions.items():
        if params is None:
            e.named_phrase(name)
    for key in ("grooves","mods","evolution","automation"):
        if key in s:
            saved = unpack(s[key])
            require(isinstance(saved,dict),"invalid composition state")
            setattr(e,key,saved)
    for div,offsets in e.grooves.values():
        require(div>0 and offsets and all(0<=v<div for v in offsets),"invalid groove")
    for wave in e.mods.values():
        require(isinstance(wave,Wave) and wave.period>0,"invalid wave")
    for ramp in e.evolution.values():
        require(isinstance(ramp,LinearRamp) and ramp.end>ramp.start,"invalid evolution")
    for h,local,defaults in unpack(s.get("forks",[])):
        require(isinstance(h,Head) and h.id in e.heads and h.flow_returns and
                h.due>=e.now and len(e.forks)<64,"invalid split branch")
        h.locals,h.defaults = local,defaults
        e.forks.append(h)
    from .harmony import tuning
    if "harmonies" in s:
        e.harmonies = unpack(s["harmonies"])
        require(isinstance(e.harmonies, dict) and len(e.harmonies) <= 128, "invalid harmonies")
        for key, value in e.harmonies.items():
            require(isinstance(key, str) and isinstance(value, tuple) and len(value) == 2, "invalid harmony")
            tuning(*value)
    for head in e.heads.values():
        require(isinstance(head.last_chord, tuple) and len(head.last_chord) <= 17
                and all(type(n) in (int, F) for n in head.last_chord), "invalid previous chord")
        if head.scale is not None and not isinstance(head.scale, str):
            require(isinstance(head.scale, tuple) and len(head.scale) == 2, "invalid scale")
            tuning(*head.scale)
    from .effects import checked_values
    from .vocoder import patch
    for i, params in unpack(s.get("vocoders", {})).items():
        require(i in e.heads and isinstance(params, tuple) and len(params)==3
                and isinstance(params[2], dict), "invalid saved vocoder")
        e.vocoders[i] = patch(e, i, params[0], params[1], **params[2])
    for i, params in unpack(s.get("spectral", {})).items():
        require(i in e.heads and isinstance(params, tuple) and len(params) == 5,
                "invalid saved spectral settings")
        e.spectral[i] = e.spectral_change(i, *params)
    for effect, values in unpack(s.get("effect_values", {})).items():
        require(effect in e.effects, "unknown saved effect")
        e.effect_values[effect] = checked_values(e.effects[effect], values)
    if "ramps" in s:
        e.ramps = unpack(s["ramps"])
        require(isinstance(e.ramps, dict), "invalid saved ramps")
        for (head, binding, control), r in e.ramps.items():
            require(head in e.heads and binding in e.bindings and isinstance(r, ControlRamp)
                    and all(type(v) is F for v in (r.start, r.end, r.due))
                    and 0 <= r.start <= e.now <= r.due <= r.end and r.start < r.due,
                    "invalid saved ramp timing or owner")
            spec = ramp_control(e.bindings[binding], control)
            ramp_level(spec, r.initial)
            ramp_level(spec, r.target)
    e.next_head_id = max(e.next_head_id, s.get("next_head_id", e.next_head_id))
    e.song_index = s.get("song_index", 0)
    require(
        type(e.song_index) is int
        and 0 <= e.song_index <= (len(e.song.starts) if e.song else 0),
        "Invalid saved song position",
    )
    e.history = deque(unpack(s["history"]))
    for i, (loc, defaults) in unpack(s["locals"]).items():
        e.heads[i].locals = loc
        e.heads[i].defaults = defaults
    for pos, instr in e.grid.items():
        e.pos(*pos)
        require(isinstance(instr, Node), "invalid saved cell")
    for h in [*e.heads.values(),*e.forks]:
        require(not h.groove or h.groove[0] in e.grooves,"unknown saved groove")
        e.pos(h.x, h.y)
        require(type(h.step_index) is int and h.step_index >= 0, "invalid saved rhythm step")
        require(isinstance(h.flow_returns, list) and len(h.flow_returns) <= MAX_FLOW_DEPTH, "invalid saved flow stack")
        require(isinstance(h.counter_resets, dict) and isinstance(h.counter_origins, dict),
                "invalid saved counter state")
        for target, rule in h.counter_resets.items():
            require(isinstance(target, str) and (target in RESET_CLOCKS or type(h.locals.get(target)) in (F, int))
                    and isinstance(rule, CounterReset) and all(type(v) is F for v in (rule.every, rule.chance, rule.due))
                    and rule.every > 0 and 0 <= rule.chance <= 1 and rule.due >= 0,
                    "invalid saved counter reset")
        for key, origin in h.counter_origins.items():
            require((key in ("t","beat","sectionBeat","sectionProgress") or
                     type(key) is int and 1 <= key <= len(h.flow_returns)) and type(origin) is F
                    and 0 <= origin <= e.now, "invalid saved counter origin")
        require(isinstance(h.counter_ramps, dict) and isinstance(h.counter_bases, dict),
                "invalid saved counter ramps")
        for key, ramp in h.counter_ramps.items():
            scoped = (isinstance(key, tuple) and len(key) == 2 and key[0] in ("flowStep", "flowProgress")
                      and type(key[1]) is int and 1 <= key[1] <= len(h.flow_returns))
            named = isinstance(key, str) and (key in ("beat", "t", "sectionBeat", "sectionProgress")
                                              or type(h.locals.get(key)) in (F, int))
            require((scoped or named) and isinstance(ramp, CounterRamp)
                    and all(type(v) is F for v in (ramp.start, ramp.end, ramp.initial, ramp.target))
                    and 0 <= ramp.start <= e.now and ramp.start < ramp.end and type(ramp.stepped) is bool
                    and (not ramp.stepped or ramp.initial.denominator == ramp.target.denominator == 1),
                    "invalid saved counter ramp")
        for key, base in h.counter_bases.items():
            require(key in h.counter_origins and type(base) is F, "invalid saved counter base")
        for effect, send in h.sends.items():
            require(isinstance(send, EffectSend) and effect == send.effect and effect in e.effects
                    and send.head == h.id and 0 <= send.start <= e.now and send.start <= send.end
                    and 0 <= send.initial <= 1 and 0 <= send.target <= 1, "invalid saved send")
        if h.gain is not None:
            g = h.gain
            require(isinstance(g, PartGain) and g.head == h.id
                    and all(type(v) is F for v in (g.start, g.end, g.initial, g.target))
                    and 0 <= g.start <= e.now and g.start <= g.end
                    and -160 <= g.initial <= 60 and -160 <= g.target <= 60,
                    "invalid saved part gain")
        outer_end = None
        for route in h.flow_returns:
            require(isinstance(route, TimedRoute) and isinstance(route.cell, Cell)
                    and isinstance(route.direction, str) and route.direction in DIR
                    and type(route.start) is F and type(route.end) is F
                    and 0 <= route.start <= e.now and route.start < route.end
                    and (outer_end is None or route.end <= outer_end), "invalid saved flow return")
            knots = route.knots
            require(type(knots) is tuple and (not knots or (
                2 <= len(knots) <= MAX_CURVE_SEGMENTS + 1 and knots[0] == 0 and knots[-1] == 1
                and all(type(t) is F for t in knots)
                and all(a < b for a, b in zip(knots, knots[1:]))
            )), "invalid saved flow curve")
            require((route.target is None and route.heading is None) or
                    (isinstance(route.target, Cell) and route.heading in DIR),
                    "invalid saved flow launch")
            require(type(route.semitones) is F, "invalid saved flow transposition")
            require(type(route.resume_step) is int and route.resume_step >= 0, "invalid saved flow step")
            for point in (route.target, route.caller):
                # A historical launch can be outside a subsequently resized world.
                require(point is None or isinstance(point, Cell) and
                        all(type(n) is int and 0 <= n < 1_000_000 for n in (point.x, point.y)),
                        "invalid saved flow address")
            e.pos(route.cell.x, route.cell.y)
            outer_end = route.end
        require(
            h.sequence in e.frames
            and h.binding in e.bindings
            and h.status in ("running", "paused", "stopped"),
            "invalid saved playhead",
        )
    for item in e.queue:
        require(len(item) in (3, 4), "invalid saved onset")
        due, _, event = item[:3]
        if len(item) == 4:
            origin = item[3]
            require(isinstance(origin, tuple) and len(origin) == 2 and
                    all(type(n) is int and 0 <= n < 1_000_000 for n in origin),
                    "invalid saved onset address")
        require(due >= e.now, "queued onset precedes frontier")
        e.validate_event(event)
    return e


def restart(e):
    fresh = Engine(authored(e))
    fresh.project["cells"] = copy.deepcopy(e.project["cells"])
    return fresh


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def new_project():
    instrument = load(EXAMPLES / DEMOS[0][1]).project["bindings"][0]
    return Engine(
        {
            "version": 1,
            "grid": {"width": 8, "height": 4},
            "bindings": [instrument],
            "cells": [{"x": 0, "y": 0, "source": "note(0)"}],
        }
    )


def authored_for_save(engine):
    """Include scheduled author edits without advancing the running performance."""
    if not engine.edits:
        return engine.project
    result = Engine(engine.project)
    for entry in sorted(engine.edits):
        result.apply_editor(*entry[2:])
    return result.project


def engine_at_section(engine, index):
    """Rebuild the performance up to, but not including, this occurrence's downbeat."""
    require(engine.song and 0 <= index < len(engine.song.names), "Select a song section first")
    fresh = Engine(authored_for_save(engine))
    target = fresh.song.starts[index]
    while fresh.next_due() < target:
        fresh.advance()
    # The boundary remains due, even if the last grid event was much earlier.
    fresh.now = target
    return fresh


def captured_project(engine, phrase):
    """Build a looping authored score from exact lane onsets and resolved controls."""
    from .syntax import ident

    duration = phrase.span * phrase.w
    cells, heads, used = [], [], set()
    width = 1
    for y, row in enumerate(phrase.rows):
        instructions = []
        beat = F(0)
        for column, bundle in enumerate(row):
            for offset, event in bundle:
                onset = column * phrase.span + offset
                if onset > beat:
                    instructions.append(f"wait({onset - beat})")
                beat = onset
                used.add(event.binding)
                args = [
                    str(event.degree),
                    f"instrument: {json.dumps(event.binding)}",
                    f"hold: {event.hold}",
                ]
                if event.controls:
                    require(
                        all(ident.fullmatch(k) for k, _ in event.controls),
                        "A captured control name cannot be represented in boustro source",
                    )
                    controls = ", ".join(f"{k}: {v}" for k, v in event.controls)
                    args.append(f"params: ({controls})")
                instruction = "emit(" + ", ".join(args) + ")"
                if event.semitones:
                    instruction = f"transpose({event.semitones}, {{ {instruction} }})"
                instructions.append(instruction)
        instructions.append(f"wait({duration - beat})")
        width = max(width, len(instructions))
        cells.extend(dict(x=x, y=y, source=src) for x, src in enumerate(instructions))
        heads.append(dict(id=y, sequence="main", x=0, y=y, direction="right"))
    bindings = [
        b for b in engine.project["bindings"] if b["id"] in used
    ] or engine.project["bindings"][:1]
    for head in heads:
        head["instrument"] = bindings[0]["id"]
    project = dict(
        version=1,
        grid=dict(width=width, height=len(heads)),
        cells=cells,
        playheads=heads,
        bindings=bindings,
        tempo=str(engine.tempo),
        tick=str(engine.tick),
        workLimit=engine.limit,
    )
    playback = Engine(project)
    while playback.next_due() is not None and playback.next_due() <= duration:
        playback.advance()
        for head in playback.heads.values():
            require(not head.error, head.error)
    return playback.project


def save_project_folder(folder, project, source_dir):
    """Publish a complete new project folder only after all assets have copied."""
    folder = Path(folder)
    if folder.exists():
        raise FileExistsError(
            f"Choose a new folder name. {folder.name} already exists."
        )
    document = copy.deepcopy(project)
    with tempfile.TemporaryDirectory(dir=folder.parent) as staging:
        root = Path(staging) / "project"
        assets = root / "synthdefs"
        assets.mkdir(parents=True)
        copies = {}
        names = set()
        for binding in document["bindings"] + document.get("effects", []):
            original = (Path(source_dir) / binding["file"]).resolve(strict=True)
            if original not in copies:
                name = original.name
                index = 1
                while name.casefold() in names:
                    index += 1
                    name = f"{original.stem}-{index}{original.suffix}"
                shutil.copyfile(original, assets / name)
                names.add(name.casefold())
                copies[original] = "synthdefs/" + name
            binding["file"] = copies[original]
        write(root / "project.json", document)
        root.rename(folder)
    return document


def store_instrument(path, folder):
    """Keep a newly imported asset portable in an already-saved project."""
    directory = folder / "synthdefs"
    directory.mkdir(exist_ok=True)
    data = path.read_bytes()
    index = 1
    while True:
        target = directory / (
            path.name if index == 1 else f"{path.stem}-{index}{path.suffix}"
        )
        try:
            with target.open("xb") as f:
                f.write(data)
            break
        except FileExistsError:
            if target.read_bytes() == data:
                break
            index += 1
    return target.relative_to(folder).as_posix()
