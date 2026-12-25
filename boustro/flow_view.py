"""Grid overlays for authored flow launches and the routes heard in playback."""

from collections import deque
from functools import lru_cache

from .core import DIR
from .notation import literal, part_colour
from .syntax import base_instruction, bind, node


def preview_launch(instruction, caller, frame, size, places={}):
    """Resolve literal grid addresses and place names without running any part of the program."""
    instruction = base_instruction(instruction)
    if instruction.op != "call" or instruction.args[0] not in ("flow", "jump"):
        return None
    args = bind(*instruction.args)
    if instruction.args[0] == "jump":  # A jump keeps the playhead's direction unless it gives one.
        args = {"from": args["to"], "direction": args.get("direction", node("id", "same"))}
    address = args["from"]
    if address == node("id","here"):
        direction = args["direction"]
        if direction.op not in ("symbol","string") or direction.args[0] not in DIR:
            return None
        heading = direction.args[0]
        if args.get("reverse")==node("bool",True):
            path = args.get("path")
            if path and path.op=="array" and path.args and path.args[-1].op=="symbol":
                heading = path.args[-1].args[0]
            heading = dict(left="right",right="left",up="down",down="up").get(heading)
            if heading is None:
                return None
        dx,dy = DIR[heading]
        return ((caller[0]+dx)%size[0],(caller[1]+dy)%size[1]),heading
    if address.op == "id" and address.args[0] in places:
        return heading_from(places[address.args[0]], args)
    if address.op not in ("call", "method"):
        return None
    name, arguments = address.args[-2:]
    receiver = address.args[0] if address.op == "method" else None
    if (name, receiver) == ("offset", node("id", "here")):
        base = caller
        names = ("dx", "dy")
        limit = None
    elif name == "cell" and receiver in (None, node("id", "world")):
        if receiver is None and frame is None:
            return None
        base = (frame.x, frame.y) if receiver is None else (0, 0)
        limit = (frame.w, frame.h) if receiver is None else size
        names = ("x", "y")
    else:
        return None
    fields = bind(name, arguments, address.op == "method")
    values = [literal(fields[k]) for k in names]
    if any(v is None or v.denominator != 1 for v in values):
        return None
    if limit and any(not 0 <= v < n for v, n in zip(values, limit)):
        return None
    target = tuple(a + int(b) for a, b in zip(base, values))
    if any(not 0 <= v < n for v, n in zip(target, size)):
        return None
    return heading_from(target, args)


def heading_from(target, args):
    direction = args["direction"]
    heading = direction.args[0] if direction.op in ("symbol", "string") else None
    if heading and args.get("reverse")==node("bool",True):
        heading = dict(left="right",right="left",up="down",down="up").get(heading)
    return target, heading


def audible_flows(heads, traces, beat):
    """Undo scheduler lookahead, then collect recent real visits for those frames."""
    stacks = {i: h.flow_returns for i, h in heads.items()}
    for when, i, kind, previous in reversed(traces):
        if float(when) <= beat:
            break
        if kind == "flow" and i in heads:
            stacks[i] = previous
    stacks = {i: tuple(r for r in frames if float(r.start) <= beat < float(r.end))
              for i, frames in stacks.items() if frames}
    trails = {id(r): deque(maxlen=32) for frames in stacks.values() for r in frames}
    if trails:
        for when, _, kind, data in traces:
            if float(when) > beat:
                break
            if kind == "visit" and len(data) == 4 and id(data[3]) in trails:
                trails[id(data[3])].append(data[:3])
    return stacks, trails


def flow_cells(stacks, trails, focus):
    """Keep the current cell visible when playheads share a trail."""
    cells, cursors = {}, {}
    for i in sorted(stacks, key=lambda k: k == focus):
        for route in stacks[i]:
            visits = trails[id(route)]
            for visit in visits:
                cells[visit[:2]] = (i, False)
            if visits and route is stacks[i][-1]:
                cursors[visits[-1][:2]] = (i, True)
    cells.update(cursors)
    return cells


@lru_cache(maxsize=512)
def flow_fill(base, part, current):
    colour = part_colour(part)
    weight = .5 if current else .22
    channels = []
    for j in (1, 3, 5):
        paper = int(base[j:j+2], 16)
        pigment = int(colour[j:j+2], 16)
        channels.append(round(paper + weight * (pigment - paper)))
    return "#%02x%02x%02x" % tuple(channels)


def draw_flows(canvas, box, grid, selected, preview, stacks, trails, beat, focus):
    """Use the lower and left edges of cells to leave the notation readable."""
    left, top, right, bottom = box((0, 0))
    w, h = right - left, bottom - top
    radius = min(6, w * .18, h * .18)
    stroke = max(1, min(3, min(w, h) * .065))

    def inside(pos):
        return 0 <= pos[0] < grid[0] and 0 <= pos[1] < grid[1]

    def point(pos, lane):
        x, y, _, b = box(pos)
        inset = radius + 2 + lane
        return x + min(w * .32, inset), b - min(h * .32, inset)

    def rail(a, b, x, y, colour):
        canvas.create_line(a, b, x, y, width=stroke+2, fill="white", tags="flow_halo")
        canvas.create_line(a, b, x, y, width=stroke, fill=colour, tags="flow_path")

    def launch(caller, target, heading, colour, lane, tag):
        x, y = point(target, lane)
        if caller is not None and inside(caller) and caller != target:
            a, b = point(caller, lane)
            canvas.create_line(a, b, x, b, x, y, fill="white", width=stroke+1, tags=tag)
            canvas.create_line(a, b, x, b, x, y, fill=colour, width=max(1,stroke-1), dash=(5, 4),
                               tags=(tag, "flow_link"))
        if heading in DIR:
            dx, dy = DIR[heading]
            extent = w if dx else h
            length = min(14, extent * .36)
            gap = min(radius + 2, extent * .24)
            # Keep both ends clear of the entry diamond, even when pointing towards it.
            near = (x + gap, y) if dx else (x, y - gap)
            far = (near[0] + length, y) if dx else (x, near[1] - length)
            start, end = (near, far) if dx > 0 or dy < 0 else (far, near)
            canvas.create_line(*start, *end, arrow="last",
                               arrowshape=(4, 5, 2), width=2, fill=colour, tags=(tag, "flow_heading"))
        canvas.create_polygon(x-radius, y, x, y-radius, x+radius, y, x, y+radius,
                              fill=colour, outline="white", width=2, tags=(tag, "flow_entry"))

    if preview:
        launch(selected, *preview, "#82a99f", 0, "flow_preview")
    active = [i for i in stacks if stacks[i]]
    lanes = {i: (index % 4) * (stroke + 1) for index, i in enumerate(active)}
    for i in sorted(active, key=lambda k: k == focus):
        colour = part_colour(i)
        lane = lanes[i]
        for route in stacks[i]:
            visits = trails[id(route)]
            prev = None
            for visit in visits:
                x, y = point(visit[:2], lane)
                if prev:
                    ax, ay, heading = prev
                    dx, dy = DIR[heading]
                    expected = ax + dx, ay + dy
                    a, b = point((ax, ay), lane)
                    if expected == visit[:2]:
                        rail(a, b, x, y, colour)
                    elif (expected[0] % grid[0], expected[1] % grid[1]) == visit[:2]:
                        # A wrap exits and re-enters at opposite grid boundaries.
                        edge_x = left if dx < 0 else left + grid[0]*w
                        edge_y = top if dy < 0 else top + grid[1]*h
                        rail(a, b, edge_x if dx else a, edge_y if dy else b, colour)
                        rail(edge_x-dx*grid[0]*w if dx else x,
                             edge_y-dy*grid[1]*h if dy else y, x, y, colour)
                prev = visit
            if route.target and inside((route.target.x, route.target.y)):
                caller = (route.caller.x, route.caller.y) if route.caller else None
                target = route.target.x, route.target.y
                launch(caller, target, route.heading, colour, lane, "flow_live")
            if visits and route is stacks[i][-1]:
                l, t, r, b = box(visits[-1][:2])
                inset = min(3 + lane, w/5, h/5)
                canvas.create_rectangle(l+inset, t+inset, r-inset, b-inset, width=stroke+2,
                                        outline="white", tags="flow_halo")
                canvas.create_rectangle(l+inset, t+inset, r-inset, b-inset, width=stroke,
                                        outline=colour, tags="flow_current_cell")
                dx, dy = DIR[visits[-1][2]]
                # A separate arrowhead leaves the entry diamond visible on the first note.
                x, y = (l+r)/2, b-min(h*.32, radius+2+lane)
                canvas.create_polygon(x+dx*radius*1.4, y+dy*radius*1.4,
                                      x-dx*radius-dy*radius, y-dy*radius+dx*radius,
                                      x-dx*radius+dy*radius, y-dy*radius-dx*radius,
                                      fill=colour, outline="white", width=1, tags="flow_cursor")
            cell = route.caller or route.target
            if cell and inside((cell.x, cell.y)):
                x, _, end, b = box((cell.x, cell.y))
                progress = (beat - float(route.start)) / float(route.end - route.start)
                canvas.create_line(x, b-1, x+(end-x)*progress, b-1,
                                   width=2, fill=colour, tags="flow_progress")
                if w >= 42 and h >= 18 and route.knots:
                    # At most eight markers, even for long user-defined curves.
                    stride = max(1, (len(route.knots) - 1 + 7) // 8)
                    last = x
                    for knot in route.knots[stride:-1:stride]:
                        marker = x + w * float(knot)
                        if marker - last >= 3 and end - marker >= 3:
                            canvas.create_line(marker, b-4, marker, b-1, fill=colour,
                                               tags="flow_curve_tick")
                            last = marker


def passages(engine):
    """The runs of cells that arrangement entries play, as {row: [passage, ...]}.

    A run goes from the cell its flow starts on to the next start in that row.
    Several sections can share one run, so it lists every section name once.
    """
    song = engine.project.get("song")
    if not song:
        return {}
    from .song import entry_instruction

    heads = {p["id"]: p for p in engine.project["playheads"]}
    starts = {}
    read = {}
    for section in song["timeline"]:
        scene = section["scene"]
        sources = dict(song.get("entryCells", {}).get(scene, {}))
        sources.update({k: v["source"] for k, v in section.get("overrides", {}).items()})
        for part, source in sources.items():
            head = heads.get(int(part))
            if not head or not source.strip():
                continue
            if source not in read:
                entry = entry_instruction(source)
                read[source] = entry.args if entry.op == "entry_list" else (entry,)
            for instruction in read[source]:
                launch = preview_launch(instruction, (head["x"], head["y"]), engine.frames[head["sequence"]],
                                        (engine.w, engine.h), engine.places)
                if launch and launch[1] == "right":
                    sections = starts.setdefault(launch[0], {}).setdefault(head["id"], [])
                    if scene not in sections:
                        sections.append(scene)
    rows = {}
    for (x, y), parts in sorted(starts.items()):
        part = next(iter(parts))
        sections = list(dict.fromkeys(name for names in parts.values() for name in names))
        more = f" + {len(sections) - 1} more" if len(sections) > 1 else ""
        row = rows.setdefault(y, [])
        if row:
            row[-1]["end"] = x
        row.append(dict(x=x, end=engine.w, id=part, part=heads[part]["sequence"], section=sections[0] + more))
    return rows
