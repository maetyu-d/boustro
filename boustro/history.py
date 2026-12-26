"""Session-local history of validated manual grid transactions."""

from __future__ import annotations
from collections import deque
import copy
from dataclasses import dataclass
import heapq

from .syntax import require, source


@dataclass
class GridEdit:
    before: dict
    after: dict
    pending_id: int | None


def items(project):
    """Every separately editable piece of a score, so one change can be undone among others."""
    found = {}
    for key, value in project.items():
        if key == "cells":
            found.update({(key, (c["x"], c["y"])): c for c in value if c["source"].strip()})
        elif key in ("bindings", "effects", "sequences", "regions", "playheads"):
            found.update({(key, v["id"]): v for v in value})
        else:
            found[key, None] = value
    return found


def carry_change(current, source, target):
    """Apply the difference between two versions of a score to its current version."""
    now, old, new = items(current), items(source), items(target)

    def same(key, a, b):
        if key[0] == "bindings" and a and b:  # Saving moves an instrument's file.
            a, b = dict(a, file=""), dict(b, file="")
        return a == b

    changed = [k for k in {**old, **new} if not same(k, old.get(k), new.get(k))]
    for key in changed:
        require(same(key, now.get(key), old.get(key)),
                "The score has changed too much since then to undo or redo this step")
        if key in new:
            now[key] = new[key]
        else:
            del now[key]
    result = {}
    for (key, name), value in now.items():
        if name is None:
            result[key] = value
        else:
            result.setdefault(key, []).append(value)
    for key in current:  # A list can end up empty.
        if isinstance(current[key], list):
            result.setdefault(key, [])
    return copy.deepcopy(result)


@dataclass
class ScoreEdit:
    """A step that changed more than cells, such as adding a part."""
    label: str
    source: dict
    target: dict
    pending_id: None = None
    after = ()  # It has no cell patch of its own.


class EditHistory:
    def __init__(self, engine):
        self.engine = engine
        self.undo = deque(maxlen=128)
        self.redo = deque(maxlen=128)

    def submit(self, cells, beat, *, prior_work=0):
        cells = list(cells)
        after = {(x, y): text for x, y, text in cells}
        before = dict.fromkeys(after)
        for cell in self.engine.project["cells"]:
            pos = cell["x"], cell["y"]
            if pos in before:
                before[pos] = cell["source"]
        for queued in sorted(self.engine.edits):
            for pos in before.keys() & queued[2].keys():
                before[pos] = (
                    queued[3][pos] if len(queued) == 4 else source(queued[2][pos])
                )
        edit_id = self.engine.edit(
            cells, self.ordered_beat(beat), prior_work=prior_work
        )
        self.undo.append(GridEdit(before, after, edit_id))
        self.redo.clear()

    def follow(self, previous, edit):
        """Continue another version's history, whose scheduled edits are now in the score."""
        self.undo.extend(previous.undo)
        for action in self.undo:
            action.pending_id = None
        self.undo.append(edit)

    def ordered_beat(self, beat):
        # A paused edit can follow an edit already scheduled beyond the frontier.
        return max([beat] + [entry[0] for entry in self.engine.edits])

    def reverse(self, redo, beat):
        origin, destination = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if not origin:
            return
        action = origin[-1]
        for index, entry in enumerate(self.engine.edits):
            if entry[1] == action.pending_id:
                self.engine.edits.pop(index)
                heapq.heapify(self.engine.edits)
                action.pending_id = None
                break
        else:
            patch = action.after if redo else action.before
            action.pending_id = self.engine.edit(
                [(x, y, text) for (x, y), text in patch.items()],
                self.ordered_beat(beat),
            )
        destination.append(origin.pop())
