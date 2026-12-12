from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from boustro.core import Cell, Engine, Rect, EMPTY
from boustro.files import load, new_project, snapshot, write
from boustro.syntax import parse


class GridResize(unittest.TestCase):
    def setUp(self):
        self.e = new_project()

    def test_expand_wrap_use_new_cell_and_reopen(self):
        e = self.e
        e.resize_grid(12, 6)
        self.assertEqual(e.frames["main"], Rect(0, 0, 12, 6))
        e.edit([(11, 0, "note(7)")])
        self.assertEqual(e.advance()[0].degree, 0)
        self.assertEqual(e.advance()[0].degree, 7)
        self.assertEqual(e.heads[0].x, 0)
        with TemporaryDirectory() as d:
            p = Path(d) / "project.json"
            write(p, e.project)
            fresh = load(p)
            self.assertEqual((fresh.w, fresh.h), (12, 6))
            self.assertEqual(fresh.grid[11, 0], parse("note(7)"))
            write(p, snapshot(e))
            self.assertEqual(load(p).advance(), e.advance())

    def test_safe_shrink_removes_blanks_and_preserves_state(self):
        e = self.e
        e.name_region("motif", e.rect(1, 0, 2, 1))
        e.edit([(7, 3, "   ")])
        e.advance()
        now = e.now
        due = e.heads[0].due
        e.resize_grid(4, 2)
        self.assertNotIn((7, 3), e.grid)
        self.assertEqual((now, due), (e.now, e.heads[0].due))
        self.assertEqual(Engine(e.project).regions["motif"], Rect(1, 0, 2, 1))
        self.assertEqual(e.advance()[0].beat, due)

    def rejected(self, pattern):
        e = self.e
        import copy

        before = copy.deepcopy(snapshot(e))
        with self.assertRaisesRegex(ValueError, pattern):
            e.resize_grid(4, 2)
        self.assertEqual(snapshot(e), before)

    def test_live_and_authored_cells(self):
        self.e.grid[6, 0] = parse(">")
        self.rejected("Live instruction")
        self.e.grid[6, 0] = EMPTY
        self.e.project["cells"].append(dict(x=6, y=0, source=">"))
        self.rejected("Authored instruction")

    def test_heads_and_nested_live_handles(self):
        h = self.e.add_head(6, 0, "left", "main", "glass", False)
        self.rejected("Playhead 1")
        h.x = 0
        self.rejected("Start of playhead 1")
        self.e.project["playheads"][1]["x"] = 0
        for value in (Cell(6, 0), Rect(2, 1, 2, 2)):
            h.locals["saved"] = ({"target": value},)
            self.rejected("variable saved")

    def test_regions_frames_and_pending_edits(self):
        e = self.e
        e.name_region("motif", e.rect(3, 1, 2, 1))
        self.rejected("Region motif")
        e = self.e = new_project()
        e.instantiate("copy", "main", 0, 0)
        self.rejected("Sequence copy")
        e = self.e = new_project()
        e.edit([(7, 2, "v")], 1)
        self.rejected("Pending edit")

    def test_dimensions_and_partial_main(self):
        for dims in [(0, 2), (3, -1), (1_000_001, 1)]:
            with self.assertRaises(ValueError):
                self.e.resize_grid(*dims)
        self.e.project["sequences"][0]["width"] = 3
        e = Engine(self.e.project)
        e.resize_grid(12, 5)
        self.assertEqual(e.frames["main"], Rect(0, 0, 3, 4))
