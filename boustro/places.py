"""Find and change place names in a score's text, leaving everything else as it was typed."""

import copy

from .syntax import cell_source, ident, node, require, split_name, token


def tokens(text):
    return [m for m in token.finditer(text) if not m[0].isspace()]


def mentions(text, name):
    """Where an instruction uses a name. Settings, methods and labels with the same spelling don't count."""
    found = tokens(text)
    words = [""] + [m[0] for m in found] + [""]
    return [m.span() for i, m in enumerate(found, 1)
            if m[0] == name and words[i - 1] != "." and words[i + 1] != ":"]


def addresses(text, pos):
    """Where an instruction gives this cell's fixed coordinates, as in world.cell(0, 9)."""
    found = tokens(text)
    wanted = ["world", ".", "cell", "(", str(pos[0]), ",", str(pos[1]), ")"]
    return [(found[i].start(), found[i + 7].end()) for i in range(len(found) - 7)
            if [m[0] for m in found[i:i + 8]] == wanted]


def replaced(text, spans, name):
    for start, end in reversed(spans):
        text = text[:start] + name + text[end:]
    return text


def entry_owners(song):
    """Every section entry in a song, as (dictionary, key) pairs that hold its text."""
    for cells in song.get("entryCells", {}).values():
        yield from ((cells, part) for part in cells)
    for section in song.get("timeline", []):
        yield from ((override, "source") for override in section.get("overrides", {}).values())


def score_texts(project):
    for cell in project["cells"]:
        yield split_name(cell["source"] or "")[1]
    for owner, key in entry_owners(project.get("song", {})):
        yield owner[key]


def count(project, find):
    """How many cells and section entries contain something."""
    return sum(bool(find(text)) for text in score_texts(project))


def rewritten(project, find, name, *, at=None):
    """Put a name wherever find looks, and optionally on the cell at a position.

    Returns the changed grid cells, the changed song or None, and how many texts now use the name.
    """
    edits, changed = [], 0
    cells = {(c["x"], c["y"]): c["source"] or "" for c in project["cells"]}
    if at is not None:
        cells.setdefault(at, "")
    for pos, text in cells.items():
        old, body = split_name(text)
        spans = find(body)
        changed += bool(spans)
        body = replaced(body, spans, name)
        label = name if pos == at else old
        if spans or label != old:
            edits.append((*pos, f"{label}: {body}".rstrip() if label else body))
    song = copy.deepcopy(project.get("song"))
    in_song = 0
    for owner, key in entry_owners(song or {}):
        spans = find(owner[key])
        in_song += bool(spans)
        owner[key] = replaced(owner[key], spans, name)
    return edits, song if in_song else None, changed + in_song


def check_rename(project, old, new):
    require(ident.fullmatch(new), "Choose a name made of letters, digits and underscores")
    for text in score_texts(project):
        words = [m[0] for m in tokens(text)[:2]]
        require(words != [old, "="], f"{old} is also a variable in this score. Change those cells by hand")


def names_in(places, rect):
    """The names inside a rectangle, by their position within it."""
    return {(x - rect.x, y - rect.y): name for name, (x, y) in places.items()
            if rect.x <= x < rect.x + rect.w and rect.y <= y < rect.y + rect.h}


MARK = "\0"


def marked(grid, places):
    """The grid with every named cell replaced by a mark, to follow names through a transform."""
    return {**grid, **{pos: node("id", MARK + name) for name, pos in places.items()}}


def followed(material):
    """Names after a transform of a marked grid. A repeated cell keeps its name once."""
    names = {}
    for y, row in enumerate(material.rows):
        for x, n in enumerate(row):
            if n.op == "id" and n.args[0].startswith(MARK):
                name = n.args[0][len(MARK):]
                if name not in names.values():
                    names[x, y] = name
    return names


def pasted(changes, corner, names, places):
    """Cell texts for a paste, and the names it leaves behind because another cell keeps them."""
    texts, left = [], []
    for (x, y), n in changes.items():
        name = names.get((x - corner[0], y - corner[1]), "")
        if name in places and places[name] not in changes:
            left.append(name)
            name = ""
        texts.append((x, y, cell_source(name, n)))
    return texts, left
