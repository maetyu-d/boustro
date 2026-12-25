"""User-local proportions for the two grid dividers."""

import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


def preference_path():
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "boustro" / "grid-layout.json"


def load_code_side():
    """Where Arrangement shows a cell's code: below the timeline or to its right."""
    try:
        side = json.loads(preference_path().with_name("arrangement-layout.json").read_text())
    except (OSError, ValueError):
        side = None
    return side if side in ("below", "right") else "below"


def save_code_side(side):
    path = preference_path().with_name("arrangement-layout.json")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(side))
    except OSError:
        pass  # The panel still moves for this session.


# The panels beside the grid open at this width, and Reset Grid Layout returns to it.
INSPECTOR_WIDTH = 272


class GridLayout:
    def __init__(self, split, inspectors, cell):
        self.path = preference_path()
        self.splits = (split, inspectors)
        self.cell = cell
        self.ratios = None
        self.changed = False
        self.extents = [None, None]
        try:
            ratios = json.loads(self.path.read_text())
            if isinstance(ratios, list) and len(ratios) == 2 and all(
                type(r) in (float, int) and 0 < r < 1 for r in ratios
            ):
                self.ratios = ratios
        except (OSError, ValueError):
            pass

        for axis, pane in enumerate(self.splits):
            for event in ("<Configure>", "<Map>"):
                pane.bind(event, lambda _, i=axis, p=pane: p.after_idle(self.restore, i))
            pane.bind("<ButtonRelease-1>", self.remember)

    def extent(self, axis):
        pane = self.splits[axis]
        size = pane.winfo_height() if axis else pane.winfo_width()
        return size - pane.winfo_pixels(pane.cget("sashwidth"))

    def remember(self, event):
        sizes = [self.extent(i) for i in range(2)]
        if min(sizes) > 0:
            self.ratios = [pane.sash_coord(0)[i] / sizes[i]
                           for i, pane in enumerate(self.splits)]
            self.changed = True

    def restore(self, axis):
        pane = self.splits[axis]
        extent = self.extent(axis)
        if not pane.winfo_ismapped() or extent < 1 or self.extents[axis] == extent:
            return
        self.extents[axis] = extent
        if self.ratios is None and not self.changed:
            return
        if self.ratios is None:
            target = self.cell.winfo_reqheight() if axis else extent - INSPECTOR_WIDTH
        else:
            target = round(extent * self.ratios[axis])
        first, second = pane.panes()
        target = max(pane.winfo_pixels(pane.panecget(first, "minsize")),
                     min(target, extent - pane.winfo_pixels(pane.panecget(second, "minsize"))))
        dimension = "height" if axis else "width"
        pane.paneconfigure(first, **{dimension: target})
        pane.paneconfigure(second, **{dimension: extent - target})

    def reset(self):
        self.ratios = None
        self.changed = True
        self.extents = [None, None]
        for axis in range(2):
            self.restore(axis)

    def save(self):
        if not self.changed:
            return
        if self.ratios is None:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        out = NamedTemporaryFile(dir=self.path.parent, mode="w", delete=False)
        temporary = Path(out.name)
        try:
            with out:
                json.dump(self.ratios, out)
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)
