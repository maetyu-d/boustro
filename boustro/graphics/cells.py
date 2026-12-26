"""Score tile notation shared by the embedded view and the standalone study."""
from ..core import EMPTY
from ..notation import ARROWS, PITCH_NAMES, WHEEL, in_scale, literal, notation, pitch_colours, written_interval
from ..syntax import base_instruction, bind, functions

def describe(engine, pos, node, owners, scale=None):
    title, detail, degrees, explicit, arrow = notation(node)
    base = base_instruction(node)
    aligned = [p for p in owners if (p["y"] == pos[1] if p["direction"] in ("left","right") else p["x"] == pos[0])]
    names = {p["instrument"] for p in aligned or owners}
    b = engine.bindings.get(explicit or (next(iter(names)) if len(names) == 1 else ""))
    degrees, b = in_scale(degrees, b, scale)
    colours = pitch_colours(degrees, b, written_interval(node))
    ink = colours[0] if colours else ""
    kind = base.args[0] if base.op == "call" else base.op
    mark = {"rest":"–", "wait":"·", "assign":"≔", "set":"=", "stop":"■", "branch":"⑂", "play":"♫", "def":"ƒ"}.get(
        kind, "ƒ" if base.op == "call" and kind not in functions else "·")
    if title.startswith("♫"):
        mark = title[2:4]  # Two letters tell the named phrases apart in a small cell.
    elif kind == "chop":
        mark = "✂"
    elif kind == "recordAudio":
        mark = "●"
    elif kind == "replayAudio":
        mark = "×" + title.split("×")[1] if title.startswith("Roll") else title[0]
    if degrees and b and b["pitch"]["mode"] in ("raw", "variant"):
        detail = title if not detail else title + " · " + detail
        title = b["id"]
    if arrow:
        mark = title
    if degrees:
        mark = "●" if b and b["pitch"]["mode"] in ("raw", "variant") else "♪"
        if ink and b["pitch"]["mode"] == "midi" and len(degrees) == 1:
            midi = degrees[0] + written_interval(node)
            if midi.denominator == 1:
                mark = title = PITCH_NAMES[WHEEL.index(ink)] + str(int(midi)//12-1)
    hits, slide = 0, False
    if kind in ("note","emit","flow"):
        args = bind(kind, base.args[1])
        hits_literal = literal(args["hits"]) if "hits" in args else None
        hits = min(64, int(hits_literal)) if hits_literal else 0
        slide = "slide" in args and bool(literal(args["slide"]))
        if kind == "flow":
            direction = args["direction"]
            mark = ARROWS.get(direction.args[0], "ƒ") if direction.op in ("symbol","string") else "ƒ"
    return dict(idx=pos[1]*engine.w+pos[0], caption=title, detail=detail, hue=ink,
                mark=mark, kind=kind, hits=hits, slide=slide, filled=node != EMPTY,
                place=next((name for name, at in engine.places.items() if at == pos), ""))
