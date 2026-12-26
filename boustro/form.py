"""Turn a looping grid into a first arrangement."""

import copy

from .core import Engine, require
from .parts import DRUMS, instructions, kind, walk

FORM = (("Intro", 4), ("Main", 8), ("Break", 4), ("Main repeat", 8), ("Outro", 4))
# Settings other parts can depend on, so their writer stays in every section.
SHARED = {"harmony", "mod", "groove", "evolve"}


def silent_parts(project, beats=32):
    """Playheads that only steer the piece, found by playing the loop without sound."""
    engine = Engine(project)
    sounding = set()
    while engine.next_due() is not None and engine.next_due() < beats:
        sounding.update(event.lane[0] for event in engine.advance() if event.audible)
    return {h["id"] for h in project["playheads"]} - sounding


def section_parts(project):
    """Which playheads play in the opening, in full, and in the break."""
    heads = {h["id"]: h for h in project["playheads"]}
    bindings = {b["id"]: b for b in project["bindings"]}
    kinds = {i: kind(bindings[h["instrument"]]) for i, h in heads.items()}
    always = silent_parts(project)
    writers = {y for (_, y), instruction in instructions(project)
               if any(n.op == "call" and n.args[0] in SHARED for n in walk(instruction))}
    always |= {i for i, h in heads.items() if h["y"] in writers}
    players = [i for i in heads if i not in always]
    half = (len(players) + 1) // 2

    def thinned(leave_out, fallback):
        kept = [i for i in players if kinds[i] not in leave_out]
        if not kept or len(kept) == len(players):
            kept = fallback
        return [i for i in heads if i in always or i in kept]

    opening = thinned({"kick", "snare", "clap", "tom", "bass", "acid"}, players[:half])
    quiet = thinned(DRUMS, players[-half:] if players else [])
    return opening, list(heads), quiet


def song_from_grid(project, meter=4, bars=None):
    """Return a copy of the score with an intro, main, break, main and outro."""
    require("song" not in project, "This score already has an arrangement")
    require(meter > 0, "Beats per bar must be at least 1")
    bars = [n for _, n in FORM] if bars is None else list(bars)
    require(all(n >= 0 for n in bars) and any(bars), "Give at least one section a length")
    project = copy.deepcopy(project)
    opening, everyone, quiet = section_parts(project)
    parts = {"Intro": opening, "Main": everyone, "Break": quiet, "Outro": opening}
    timeline = [dict(scene=name.split()[0], beats=str(length * meter))
                for (name, _), length in zip(FORM, bars) if length]
    used = {section["scene"] for section in timeline}
    project["song"] = dict(beatsPerBar=meter, timeline=timeline,
                           scenes={name: list(ids) for name, ids in parts.items() if name in used})
    Engine(project)
    return project
