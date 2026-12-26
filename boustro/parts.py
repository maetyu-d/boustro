"""Add a playable part to a score: an instrument, a playhead and a starter pattern."""

import copy
from fractions import Fraction

from .core import Engine
from .harmony import tuning
from .instruments import controls
from .syntax import Node, bind, declarations, parse_cell

# Each standard voice, by SynthDef, and the kind of part it starts as.
KINDS = {
    "boustroSlide303": "acid", "boustroAccent303": "acid", "boustroHotrod309": "pluck",
    "acidOto3091": "bass", "acidOto3092": "pluck", "fmBass": "bass",
    "kick_oto309": "kick", "kick808": "kick", "snareOto309": "snare", "clapOto309": "clap",
    "hihatElectro": "hat", "cymbal808": "cymbal", "sosTom": "tom",
    "gutterBody": "bell", "gutterSynth": "drone",
    "galdr": "lead", "galdrAshHarpsichord": "pluck", "galdrAuroraVeil": "pad",
    "galdrBlackenedBass": "bass", "galdrBlastFurnace": "arp", "galdrBoneChimes": "bell",
    "galdrBuzzsawWall": "lead", "galdrCavernDrone": "drone", "galdrCourtOfIcicles": "arp",
    "galdrDoomProcession": "bass", "galdrFrostStatic": "drone", "galdrFrostWhistle": "lead",
    "galdrFrostbittenPad": "pad", "galdrFrozenChoir": "pad", "galdrFuneralOrgan": "pad",
    "galdrHowlingSync": "lead", "galdrIronBell": "bell", "galdrIronThroat": "pad",
    "galdrNecroLead": "lead", "galdrPermafrost": "pad", "galdrRitualBells": "bell",
    "galdrShriekingGale": "pad", "galdrSpectralMass": "pad", "galdrTundraBass": "bass",
    "galdrWhiteout": "pad", "galdrWinterSigil": "pad", "galdrWolvesInTheWalls": "pad",
}
DRUMS = {"kick", "snare", "clap", "hat", "cymbal", "tom"}

# The number in a drum's note belongs to its own SynthDef, not to a scale.
DRUM_NOTES = {"kick_oto309": "1", "kick808": "36", "snareOto309": "50", "clapOto309": "0",
              "hihatElectro": "8000", "cymbal808": "4", "sosTom": "48"}
DRUM_PATTERNS = {
    "kick": ("note({n}, step: 1)",),
    "snare": ("rest(1)", "note({n}, step: 1)"),
    "clap": ("rest(1)", "note({n}, step: 1)"),
    "hat": ("rest(1/2)", "note({n}, step: 1/2)"),
    "cymbal": ("note({n}, step: 8)",),
    "tom": ("rest(5/2)", "note({n}, step: 1/2)", "note({n}, step: 1/2, amp: 0.07)", "note({n}, step: 1/2)"),
}
# Register, then scale steps with the rest of each note. Roots, fourths, fifths, octaves
# and ninths sit in major and minor keys alike.
PATTERNS = {
    "acid": (36, ((0, "step: 1/2"), (0, "step: 1/4"), (7, "step: 1/4, accent: 1"), (0, "step: 1/2"),
                  (4, "step: 1/4, accent: 1"), (7, "step: 1/4, hit: 0, slide: 0.1"))),
    "bass": (36, ((0, "step: 3/2, hold: 1"), (0, "step: 1/2, hold: 1/3"), (4, "step: 1, hold: 2/3"),
                  (7, "step: 1, hold: 2/3"))),
    "pluck": (60, ((0, "step: 1/2, hold: 1/4"), (4, "step: 1/2, hold: 1/4"), (7, "step: 1, hold: 1/2"),
                   (4, "step: 1/2, hold: 1/4"), (8, "step: 3/2, hold: 1/2"))),
    "arp": (60, ((0, "step: 1/4, hold: 1/6"), (4, "step: 1/4, hold: 1/6"), (7, "step: 1/4, hold: 1/6"),
                 (11, "step: 1/4, hold: 1/6"))),
    "lead": (60, ((4, "step: 3/2, hold: 5/4"), (7, "step: 1/2, hold: 1/3"), (8, "step: 1, hold: 3/4"),
                  (4, "step: 1, hold: 3/4"))),
    "bell": (72, ((0, "step: 2, hold: 1"), (4, "step: 1, hold: 1"), (1, "step: 1, hold: 1"))),
    "pad": (48, (((0, 4, 7), "step: 8, hold: 7"), ((0, 3, 7), "step: 8, hold: 7"))),
    "drone": (36, ((0, "step: 16, hold: 15"),)),
}
# Voices whose own level is far from the others when they play their pattern.
AMPS = {"boustroSlide303": 0.35, "cymbal808": 0.6, "clapOto309": 0.3, "acidOto3092": 0.2, "gutterBody": 0.3,
        "galdrFrostStatic": 0.2, "galdrFrozenChoir": 0.06, "galdrWhiteout": 0.07}
MAJOR = (0, 2, 4, 5, 7, 9, 11)


def kind(binding):
    return KINDS.get(binding["synthDef"])


def walk(value):
    if isinstance(value, Node):
        yield value
        value = value.args
    if isinstance(value, (tuple, list)):
        for entry in value:
            yield from walk(entry)


def instructions(project):
    """Yield each written cell with its position."""
    custom = declarations(c["source"] for c in project["cells"])
    for cell in project["cells"]:
        if cell["source"].strip():
            yield (cell["x"], cell["y"]), parse_cell(cell["source"], custom=custom)[1]


def shared_harmony(project):
    """The first shared harmony in the score, as its name and MIDI root (None if it varies)."""
    for _, instruction in instructions(project):
        for node in walk(instruction):
            if node.op != "call" or node.args[0] != "harmony":
                continue
            given = bind(*node.args)
            name, root = given["name"], given.get("root")
            if name.op != "symbol":
                continue
            value = str(root.args[0]) if root is not None and root.op in ("id", "number", "string") else ""
            try:
                return name.args[0], tuning(int(value) if value.isdigit() else value, "major")[0]
            except ValueError:
                return name.args[0], None
    return None


def starter_cells(binding, directory, harmony=None):
    """A short looping pattern for this instrument, one instruction per cell."""
    role = kind(binding)
    amp = AMPS.get(binding["synthDef"])
    level = f", amp: {amp}" if amp and "amp" in binding.get("controls", {}) else ""
    if role in DRUMS:
        return [text if text.startswith("rest") else text[:-1] + level + ")" for text in (
            text.format(n=DRUM_NOTES[binding["synthDef"]]) for text in DRUM_PATTERNS[role])]
    mode = binding["pitch"]["mode"]
    if role is None or mode not in ("midi", "scaleDegree"):
        return [f"note({plain_note(binding, directory)}, step: 1, hold: 1/2)"]
    register, notes = PATTERNS[role]
    if mode == "scaleDegree" and not harmony:
        register = 60  # Such an instrument starts its own scale at step 0.

    def number(degree):
        if harmony:
            root = harmony[1]
            return degree + (7 * round((register - root) / 12) if root is not None else 0)
        if mode == "scaleDegree":
            return degree
        return register + 12 * (degree // 7) + MAJOR[degree % 7]

    cells = [f"followHarmony(\\{harmony[0]})"] if harmony else []
    for degree, rest in notes:
        value = (f"[{', '.join(str(number(d)) for d in degree)}]" if isinstance(degree, tuple)
                 else number(degree))
        cells.append(f"note({value}, {rest}{level})")
    return cells


def plain_note(binding, directory):
    mode = binding["pitch"]["mode"]
    if mode == "midi":
        return 60
    if mode == "frequency":
        return 220
    if mode in ("scaleDegree", "table", "nTet"):
        return 0
    if mode == "ratio":
        return 1
    _, params = controls(directory / binding["file"])
    return Fraction(format(params[binding["pitch"]["control"]][0], ".7g"))


def rows_stand_alone(project, frame):
    """Whether every playhead keeps to its own row, so that a new row is out of the way."""
    if any(h["direction"] in ("up", "down") for h in project["playheads"]):
        return False
    for _, instruction in instructions(project):
        for node in walk(instruction):
            if node.op == "dir" and node.args[0] not in ("<", ">", "←", "→"):
                return False
            if node.op == "symbol" and node.args[0] in ("up", "down"):
                return False
            if node.op == "id" and node.args[0] in ("world", frame):
                return False
            if node.op == "call" and node.args[0] in ("turn", "branch"):
                return False
    return True


def unused(name, taken):
    result, suffix = name, 2
    while result in taken:
        result, suffix = f"{name}_{suffix}", suffix + 1
    return result


def add_part(project, binding, cells):
    """Return a copy of the score with a new part on a row of its own, and its playhead."""
    project = copy.deepcopy(project)
    known = next((b for b in project["bindings"] if b["id"] == binding["id"]), None)
    if known is None:
        project["bindings"].append(copy.deepcopy(binding))
    width, height = project["grid"]["width"], project["grid"]["height"]
    full = next((s for s in project["sequences"]
                 if (s["x"], s["y"], s["width"], s["height"]) == (0, 0, width, height)), None)
    if full and not rows_stand_alone(project, full["id"]):
        full = None
    used = [c["y"] for c in project["cells"] if c["source"].strip()]
    used += [h["y"] for h in project["playheads"]]
    used += [r["y"] + r["height"] - 1 for r in (*project["sequences"], *project.get("regions", ())) if r is not full]
    row = max(used, default=-1) + 1 if full else height
    width, height = max(width, len(cells)), max(height, row + 1)
    project["grid"] = dict(project["grid"], width=width, height=height)
    if full:
        full.update(width=width, height=height)
        sequence = full["id"]
    else:
        # Other playheads can cross rows, so this part gets a sequence they never enter.
        taken = {r["id"] for r in (*project["sequences"], *project.get("regions", ()))}
        sequence = unused(binding["id"] + "_part", taken)
        project["sequences"].append(dict(id=sequence, x=0, y=row, width=len(cells), height=1))
    head = max((h["id"] for h in project["playheads"]), default=-1) + 1
    project["cells"] = [c for c in project["cells"] if c["y"] != row]
    project["cells"] += [dict(x=x, y=row, source=text) for x, text in enumerate(cells)]
    project["playheads"].append(dict(id=head, sequence=sequence, x=0, y=row, direction="right",
                                     instrument=binding["id"]))
    for members in project.get("song", {}).get("scenes", {}).values():
        members.append(head)
    Engine(project)
    return project, head, row
