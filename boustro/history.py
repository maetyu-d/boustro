"""Session-local history of validated manual grid transactions."""

from __future__ import annotations
from collections import deque
from dataclasses import dataclass
import heapq

from .syntax import source


@dataclass
class GridEdit:
    before: dict
    after: dict
    pending_id: int | None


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
