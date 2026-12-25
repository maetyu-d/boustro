"""Editor views of written phrases: reading one from a cell, and writing one from a row."""

import copy
from math import gcd, lcm

from .core import F, is_constant, num, positive
from .material import Material
from .syntax import bind, ident, node, require, source


def cell_phrase(engine, head, n):
    """Return (name, finished phrase) for a cell that writes or plays one, else None.

    Works on copies, so reading a cell never moves the performance or its random draws.
    """
    shifts = []
    body = n
    while body.op in ("transpose", "mask"):
        if body.op == "transpose":
            shifts.append(body.args[0])
        body = body.args[1]
    if body.op == "definition" and body.args[1] is None:
        name, expression = body.args[0], body.args[2]
    elif body.op == "assign" and body.args[1].op == "phrase":
        name, expression = body.args
    elif body.op == "call" and body.args[0] == "play":
        expression = bind(*body.args)["phrase"]
        name = source(expression) if expression.op != "phrase" else "phrase"
    else:
        return None
    engine = copy.copy(engine)
    engine.named_phrases = dict(engine.named_phrases)
    engine.work = 0
    head = copy.deepcopy(head)
    phrase = engine.constant_phrase(expression) if body.op == "definition" else engine.value(expression, head)
    require(isinstance(phrase, Material) and phrase.span, f"{name} is not a phrase on this playhead")
    phrase = engine.resolved_phrase(head, phrase)
    if shifts:
        phrase = engine.transposed_phrase(phrase, sum(num(engine.value(s, head)) for s in shifts))
    return name, phrase


def unused_name(engine):
    taken = {*engine.definitions, *engine.frames, *engine.regions, *(k for h in engine.heads.values() for k in h.locals)}
    return next(name for i in range(1, len(taken) + 2) if (name := f"phrase{i}") not in taken)


def needs_step(cells):
    """Whether any note or rest in the row relies on the playhead's default step."""
    for _, n in cells:
        if n.op == "call" and n.args[0] in ("note", "rest", "wait"):
            if ("step" if n.args[0] == "note" else "beats") not in bind(*n.args):
                return True
    return False


def row_phrase(engine, cells, step):
    """Write constant note and rest cells, given as (position, instruction), as one phrase."""
    beat = F(0)
    events = []
    for pos, n in cells:
        if n.op == "empty":
            continue
        require(n.op == "call" and n.args[0] in ("note", "rest", "wait") and is_constant(tuple(v for _, v in n.args[1])),
                f"Cell {pos} is not a note or rest with fixed values: {source(n)}")
        fields = bind(*n.args)
        length = fields.get("step" if n.args[0] == "note" else "beats")
        length = step if length is None else positive(num(engine.eval(length, None)))
        if n.args[0] == "note":
            degree = fields.pop("degree")
            if "hits" in fields:
                fields["step"] = node("number", length)
            else:
                fields.pop("step", None)  # A phrase event only needs it to spread its hits.
            events.append((beat, degree, fields))
        beat += length
    require(events, "Select a row containing at least one note")
    # Write a value once when most of the phrase shares it.
    shared = {}
    for key in dict.fromkeys(k for *_, fields in events for k in fields):
        values = [fields[key] for *_, fields in events if key in fields]
        common = max(dict.fromkeys(values), key=values.count)
        if len(values) == len(events) and values.count(common) > 1:
            shared[key] = common
    written_events = tuple(
        (("at", node("number", at)), ("degree", degree),
         *((k, v) for k, v in fields.items() if shared.get(k) != v))
        for at, degree, fields in events)
    options = [("beats", node("number", beat))]
    if (beat / engine.tick).denominator != 1:
        denominator = lcm(beat.denominator, engine.tick.denominator)
        options.append(("column", node("number", F(gcd(int(beat * denominator), int(engine.tick * denominator)), denominator))))
    return node("phrase", written_events, (*options, *shared.items()))


def converted_row(engine, cells, name, step):
    """Edits that play a new definition from the row's first cell and clear the rest."""
    require(ident.fullmatch(name), "Choose a name made of letters, digits and underscores")
    require(len(cells) >= 2, "Select at least two cells of one row")
    require(name not in engine.definitions, f"{name} is already in use")
    phrase = row_phrase(engine, cells, step)
    (first, _), (second, _), *rest = cells
    return [(*first, f"play({name})"), (*second, f"def {name} = {source(phrase)}"),
            *((*pos, None) for pos, _ in rest)]
