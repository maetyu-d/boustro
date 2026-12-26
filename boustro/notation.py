"""Read-only score notation and pitch colours for the grid canvas."""

import math
from functools import lru_cache

from .core import mapped_pitch
from .harmony import pitch, tuning
from .syntax import base_instruction, bind, source

# Chromatic order, sampled from the supplied Scriabin colour wheel.
WHEEL = ("#ff0000", "#9000ff", "#ffff00", "#b7468b", "#c3f2ff", "#ab0034",
         "#7f8bfd", "#ff7f00", "#bb75fc", "#33cc33", "#a9677c", "#8ec9ff")
# Part identity follows the project ID across views and survives row reordering.
PART_COLOURS = ("#ce235a", "#007eae", "#428222", "#8545b3", "#c05a09",
                "#168778", "#4771bd", "#a83a83", "#916635", "#527466",
                "#87586a", "#50628e")
SELECTION = "#176679"


@lru_cache(maxsize=12)
def pitch_paper(colour):
    """Light pitch field behind notation, paired with a saturated pitch stripe."""
    return "#" + "".join(f"{round(int(colour[i:i+2], 16) * .58 + 255 * .42):02x}"
                         for i in (1, 3, 5))


def part_colour(part_id):
    return PART_COLOURS[part_id % len(PART_COLOURS)] if part_id is not None else "#454545"


ARROWS = {"left": "←", "right": "→", "up": "↑", "down": "↓"}
TURNS = dict(zip("<>^v", "←→↑↓"))
FRACTIONS = {"1/2": "½", "1/4": "¼", "3/4": "¾", "1/8": "⅛", "1/3": "⅓", "1/6": "⅙"}


def literal(n):
    if n.op == "number":
        return n.args[0]
    if n.op == "unary" and n.args[0] in ("-", "+"):
        value = literal(n.args[1])
        if value is not None:
            return -value if n.args[0] == "-" else value
    if n.op == "binary" and n.args[0] == "/":
        a, b = map(literal, n.args[1:])
        if a is not None and b:
            return a / b
    return None


def written_interval(n):
    total = 0
    while n.op in ("transpose", "mask"):
        if n.op == "mask":
            n = n.args[1]
            continue
        amount, n = n.args
        value = literal(amount)
        if value is None:
            return None
        total += value
    return total


def short(n):
    value = literal(n)
    if value is None:
        return source(n)
    text = str(value)
    return FRACTIONS.get(text, text)


def slice_runs(slices):
    """Write consecutive slices as ranges: 0, 1, 2, 3, 8 becomes 0–3 8."""
    runs = []
    for n in slices:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return " ".join(str(a) if a == b else f"{a}–{b}" if b > a + 1 else f"{a} {b}" for a, b in runs)


def interval_label(amount):
    value = literal(amount)
    shift = source(amount) if value is None else ("+" if value > 0 else "") + str(value)
    return f"{shift} st"


@lru_cache(maxsize=2048)
def notation(n):
    """Return the label, detail, literal pitches, explicit instrument and arrow flag."""
    if n.op == "mask":
        pattern, inner, rotation = n.args
        label, detail, degrees, binding, arrow = notation(inner)
        rhythm = "Mask " + source(pattern)
        if rotation is not None:
            rhythm += " ↻ " + short(rotation)
        return label, rhythm + (" · " + detail if detail else ""), degrees, binding, arrow
    if n.op == "transpose":
        amount, inner = n.args
        label, detail, degrees, explicit, arrow = notation(inner)
        detail = interval_label(amount) + (f" · {detail}" if detail else "")
        return label or "Empty", detail, degrees, explicit, arrow
    if n.op == "dir":
        return TURNS[n.args[0]], "", (), None, True
    if n.op == "method":
        target, method, args = n.args
        detail = source(target)
        if method == "transpose":
            shift = interval_label(bind(method, args, method=True)["semitones"])
            return f"Transpose {shift}", detail, (), None, False
        if method == "set":
            field = bind(method, args, method=True)["field"]
            detail = field.args[0] if field.op == "symbol" else detail
        return method.title(), detail, (), None, False
    if n.op == "phrase":
        events, options = n.args[:2]
        length = short(dict(options)["beats"])
        return "Phrase", f"{length} beat{'s' * (length != '1')} · {len(events)} note{'s' * (len(events) != 1)}", (), None, False
    if n.op == "definition" and n.args[1] is None:
        body = n.args[2]
        return "♫ " + n.args[0], notation(body)[1] if body.op == "phrase" else source(body), (), None, False
    if n.op == "definition":
        return "def " + n.args[0], ", ".join(n.args[1]), (), None, False
    if n.op == "invoke":
        return n.args[0], source(n), (), None, False
    if n.op == "assign":
        name, expr = n.args
        return (expr.args[0].title() if expr.op == "call" else "Assign"), name, (), None, False
    if n.op != "call":
        return source(n), "", (), None, False
    name, arguments = n.args
    fields = bind(name, arguments)
    if name == "chord":
        voices = short(fields["voices"]) if "voices" in fields else "3"
        details = [] if fields["degree"].op in ("symbol","string") else [voices + " voices"]
        for key in ("inversion", "spread", "drop", "voiceLead"):
            if key in fields:
                details.append(key + " " + short(fields[key]))
        return "Chord " + short(fields["degree"]), " · ".join(details), (), None, False
    if name == "followHarmony":
        return "Follow", short(bind(*n.args)["name"]), (), None, False
    if name in ("scale", "harmony"):
        root = short(fields["root"]) if "root" in fields else "C4"
        return root + " " + short(fields["mode"]), short(fields["name"]) if "name" in fields else "Local", (), None, False
    if name == "chop":
        order = fields["order"]
        slices = [literal(v) for v in order.args] if order.op == "array" else [None]
        if None in slices or not slices:
            return "Chop "+short(fields["name"]), short(order), (), None, False
        detail = f"{len(slices)} × {short(fields['step'])}" if "step" in fields else f"{len(slices)} slices"
        if "reverse" in fields and fields["reverse"].args[:1] == (True,):
            detail = "back · " + detail
        return "✂ " + slice_runs(slices), detail, (), None, False
    if name in ("recordAudio", "replayAudio"):
        target = fields["name"]
        label = target.args[0] if target.op in ("string", "symbol") else short(target)
        if "beats" in fields:
            detail = short(fields["beats"]) + " beats"
        elif "speed" in fields:
            detail = short(fields["speed"]) + "× speed"
        else:
            scale = short(fields["duration"]) if "duration" in fields else "1"
            detail = scale + "× duration"
        if "slice" in fields:
            detail = "Slice " + short(fields["slice"]) + "/" + short(fields["slices"])
        if "hits" in fields:
            detail += " ×" + short(fields["hits"])
        if name == "recordAudio":
            return f"● Rec {label}", detail, (), None, False
        hits = literal(fields["hits"]) if "hits" in fields else None
        if hits and hits > 1:
            part = "slice " + short(fields["slice"]) if "slice" in fields else label
            return f"Roll ×{hits}", part + (" · " + short(fields["step"]) if "step" in fields else ""), (), None, False
        speed = literal(fields["speed"]) if "speed" in fields else None
        return ("◀ " if speed is not None and speed < 0 else "▶ ") + label, detail, (), None, False
    if name == "gain":
        detail = f"{short(fields['beats'])} beats" if "beats" in fields else ""
        return f"Gain {short(fields['to'])} dB", detail, (), None, False
    if name == "ramp":
        control = fields["control"]
        label = control.args[0] if control.op == "symbol" else short(control)
        return f"Ramp {label}", f"→ {short(fields['to'])} · {short(fields['beats'])} beats", (), None, False
    if name == "flow":
        direction = fields["direction"]
        heading = ARROWS.get(direction.args[0]) if direction.op in ("symbol", "string") else None
        label = "Flow " + (heading or source(direction))
        curve = fields.get("curve")
        if curve is not None:
            shape = str(curve.args[0]) if curve.op in ("symbol", "string") else "curve"
            label += " " + shape
        if "beats" not in fields:
            return label, f"once · {source(fields['from'])}", (), None, False
        beats = fields["beats"]
        unit = "beat" if literal(beats) == 1 else "beats"
        return label, f"{short(beats)} {unit} · {source(fields['from'])}", (), None, False
    if name == "jump":
        direction = fields.get("direction")
        heading = ARROWS.get(direction.args[0], "") if direction is not None and direction.op == "symbol" else ""
        return ("Jump " + heading).strip(), source(fields["to"]), (), None, True
    if name in ("turn", "branch"):
        targets = [fields[k] for k in (("direction",) if name == "turn" else ("yes", "no"))]
        if all(t.op == "symbol" and t.args[0] in ARROWS for t in targets):
            return " ".join(ARROWS[t.args[0]] for t in targets), "", (), None, True
    if name in ("rest", "wait"):
        return name + (" " + short(fields["beats"]) if "beats" in fields else ""), "", (), None, False
    if name == "play":
        detail = source(fields["phrase"])
        if "beats" in fields:
            detail += f" · {short(fields['beats'])} beat{'s' * (literal(fields['beats']) != 1)}"
        return "Play", detail, (), None, False
    if name not in ("note", "emit"):
        return name.title(), source(arguments[0][1]) if arguments else "", (), None, False
    degree = fields["degree"]
    notes = degree.args if degree.op == "array" else (degree,)
    label = ("♪ " if name == "note" else "↗ ") + "·".join(short(v) for v in notes)
    details = []
    if name == "note" and "hits" in fields:
        details.append(short(fields["hits"]) + " hits")
    if "step" in fields:
        details.append(short(fields["step"]) + " beat")
    elif "hold" in fields:
        details.append("hold " + short(fields["hold"]))
    if "accent" in fields:
        details.append("accent " + short(fields["accent"]))
    instrument = fields.get("instrument")
    binding = None if instrument is None else instrument.args[0] if instrument.op == "symbol" else ""
    return label, " · ".join(details), tuple(literal(v) for v in notes), binding, False


def overview_label(instruction, label, arrow):
    """A short mark for an instruction when the grid is fitted to the window."""
    if arrow:
        return label
    if instruction.op == "assign":
        return "≔"
    if instruction.op != "call":
        return "·"
    name = instruction.args[0]
    if name == "flow":
        direction = bind(name, instruction.args[1])["direction"]
        return ARROWS.get(direction.args[0], "ƒ") if direction.op in ("symbol", "string") else "ƒ"
    return {"rest": "–", "wait": "W", "set": "=", "ramp": "↗", "gain": "dB", "stop": "■"}.get(name, "·")


def pitch_colours(degrees, binding, semitones=0):
    if not binding or semitones is None or binding["pitch"]["mode"] in ("raw", "variant"):
        return ()
    colours = []
    for degree in degrees:
        if degree is None:
            continue
        try:
            hz = mapped_pitch(binding, degree, semitones)
            pc = round(69 + 12 * math.log2(hz / 440)) % 12
        except (ArithmeticError, ValueError):
            continue
        colours.append(WHEEL[pc])
    return tuple(colours)


VARIES = "varies"


def written_scale(fields):
    """A scale or harmony written with a fixed root and mode, or VARIES."""
    root, mode = fields.get("root"), fields.get("mode")
    value = literal(root) if root is not None else 60
    if value is None and root.op in ("id", "string"):
        value = root.args[0]
    if mode is None or mode.op != "symbol" or value is None:
        return VARIES
    try:
        return tuning(value, mode.args[0])
    except ValueError:
        return VARIES


def row_scales(engine):
    """The scale that each row's notes count in, for rows that choose one scale.

    VARIES marks a row whose key changes, so its notes have no single pitch name.
    """
    shared, rows = {}, {}

    def calls(node):
        base = base_instruction(node)
        for action in base.args if base.op == "entry_list" else (base,):
            action = base_instruction(action)
            if action.op == "call" and action.args[0] in ("scale", "harmony", "followHarmony"):
                yield action.args[0], bind(*action.args)

    def share(fields):
        name = fields["name"].args[0] if fields["name"].op == "symbol" else None
        scale = written_scale(fields)
        shared[name] = scale if shared.get(name, scale) == scale else VARIES

    for (_, y), node in engine.grid.items():
        for call, fields in calls(node):
            if call == "harmony":
                share(fields)
            elif call == "scale":
                rows.setdefault(y, set()).add(written_scale(fields))
            else:
                rows.setdefault(y, set()).add(fields["name"].args[0] if fields["name"].op == "symbol" else VARIES)
    if engine.song:
        written = [*engine.song.entries.values(), *(node for cells in engine.song.overrides for _, node in cells.values())]
        for node in written:
            for call, fields in calls(node):
                if call == "harmony":
                    share(fields)
    result = {}
    for y, chosen in rows.items():
        choice = next(iter(chosen)) if len(chosen) == 1 else VARIES
        if choice != "off":
            result[y] = choice if isinstance(choice, tuple) else shared.get(choice, VARIES)
    return result


def in_scale(degrees, binding, scale):
    """Turn scale steps into the MIDI notes they play, with a binding that reads them."""
    if scale is None or not binding or not degrees or binding["pitch"]["mode"] in ("raw", "variant"):
        return degrees, binding
    if scale == VARIES or any(d is None or d.denominator != 1 for d in degrees):
        return degrees, None
    return tuple(type(d)(pitch(scale, d)) for d in degrees), dict(binding, pitch=dict(mode="midi", control=binding["pitch"]["control"]))


PITCH_NAMES = ("C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")


@lru_cache(maxsize=32)
def ink(colour):
    rgb = [int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
    luminance = sum(v * weight for v, weight in zip(linear, (.2126, .7152, .0722)))
    return "#000000" if luminance > .179 else "#ffffff"
