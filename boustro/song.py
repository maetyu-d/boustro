"""Named playhead sets scheduled on exact beat boundaries."""

from bisect import bisect_right
from fractions import Fraction
from .syntax import base_instruction, parse, require


def entry_instruction(text):
    require(isinstance(text, str), "Entry instruction must be text")
    node = parse(text, entry=True)
    for action in node.args if node.op == "entry_list" else (node,):
        validate_entry_action(action)
    return node


def validate_entry_action(action):
    base = base_instruction(action)
    if action.op == "call" and action.args[0] == "if":
        for _, body in action.args[1][1:]:
            validate_entry_action(body.args[0])
        return
    require(base.op in ("empty", "assign", "dir") or
            (base.op == "call" and base.args[0] in ("section","evolve","when","follow","mod","modulate","unmod","groove", "useGroove", "harmony", "followHarmony", "scale", "set", "ramp", "gain", "fx", "send", "spectral", "vocode", "use", "branch", "turn", "jump", "flow", "play", "resetCounter", "cancelReset", "rampCounter")) or
            (base.op == "method" and base.args[1] == "transpose"),
            "Use an assignment, arrow, harmony, followHarmony, scale, set, ramp, gain, send, fx, use, turn, jump, branch, if, flow, play, counter ramp/reset or cell transposition at section entry")


class Song:
    def __init__(self, data, heads):
        require(
            isinstance(data, dict)
            and set(data) - {"entryCells"} == {"beatsPerBar", "scenes", "timeline"},
            "Invalid song fields",
        )
        self.meter = data["beatsPerBar"]
        require(
            type(self.meter) is int and self.meter > 0,
            "Beats per bar must be a positive integer",
        )
        self.scenes = data["scenes"]
        require(
            isinstance(self.scenes, dict) and self.scenes, "Define at least one scene"
        )
        for name, parts in self.scenes.items():
            require(
                isinstance(name, str)
                and name == name.strip()
                and name
                and len(name.splitlines()) == 1
                and "=" not in name
                and isinstance(parts, list)
                and all(type(i) is int and i in heads for i in parts)
                and len(parts) == len(set(parts)),
                f"Invalid name or playheads in scene {name}",
            )
        self.entries = {}
        entries = data.get("entryCells", {})
        require(isinstance(entries, dict), "Invalid scene entry cells")
        part_ids = {str(i): i for i in heads}
        for scene, cells in entries.items():
            require(scene in self.scenes and isinstance(cells, dict), "Unknown entry scene")
            for part, text in cells.items():
                require(part in part_ids, "Unknown entry playhead")
                self.entries[scene, part_ids[part]] = entry_instruction(text)
        timeline = data["timeline"]
        require(
            isinstance(timeline, list) and timeline, "Add at least one timeline section"
        )
        self.names, self.starts = [], []
        self.overrides = []
        self.end = Fraction(0)
        for section in timeline:
            require(
                isinstance(section, dict)
                and set(section) - {"overrides"} == {"scene", "beats"}
                and isinstance(section["scene"], str)
                and section["scene"] in self.scenes,
                "Timeline refers to an unknown scene",
            )
            overrides = section.get("overrides", {})
            require(isinstance(overrides, dict), "Invalid occurrence overrides")
            compiled = {}
            for part, cell in overrides.items():
                require(part in part_ids and isinstance(cell, dict)
                        and set(cell) == {"enabled", "source"} and type(cell["enabled"]) is bool,
                        "Invalid occurrence cell")
                compiled[part_ids[part]] = (cell["enabled"], entry_instruction(cell["source"]))
            self.overrides.append(compiled)
            beats = Fraction(str(section["beats"]))
            require(beats > 0, "Section duration must be positive")
            self.starts.append(self.end)
            self.names.append(section["scene"])
            self.end += beats
        self.starts.append(self.end)

    def parts(self, index):
        members = set(self.scenes[self.names[index]])
        for part, (enabled, _) in self.overrides[index].items():
            if enabled:
                members.add(part)
            else:
                members.discard(part)
        return members

    def instruction(self, index, part):
        if part in self.overrides[index]:
            return self.overrides[index][part][1]
        return self.entries.get((self.names[index], part))

    def label(self, beat):
        index = bisect_right(self.starts, beat) - 1
        return self.names[index] if index < len(self.names) else "End"
