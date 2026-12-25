import heapq
from pathlib import Path
import tempfile
import unittest

from boustro.core import EMPTY
from boustro.files import authored_for_save, load, new_project, snapshot, write
from boustro.history import EditHistory
from boustro.syntax import parse


class ManualEdits(unittest.TestCase):
    def setUp(self):
        self.e = new_project()
        self.h = EditHistory(self.e)

    def commit(self):
        while self.e.edits:
            self.e.apply_editor(*heapq.heappop(self.e.edits)[2:])

    def test_atomic_patch_preserves_sparse_authored_score(self):
        self.e.project["cells"][0]["source"] = "note( 0 )"
        self.h.submit([(0, 0, "note(4)"), (1, 0, "v")], 0)
        self.commit()
        self.e.commit({(0, 0): parse("note(6)"), (2, 0): parse(">")}, 0)
        self.h.reverse(False, 0)
        self.commit()
        self.assertEqual(self.e.project["cells"], [dict(x=0, y=0, source="note( 0 )")])
        self.assertEqual(self.e.grid[0, 0], parse("note(0)"))
        self.assertEqual(self.e.grid[1, 0], EMPTY)
        self.assertEqual(self.e.grid[2, 0], parse(">"))
        self.h.reverse(True, 0)
        self.commit()
        self.assertEqual(self.e.grid[1, 0], parse("v"))

    def test_cancels_before_publication_and_invalid_edit_preserves_redo(self):
        self.h.submit([(0, 0, "note(1)")], 1)
        self.h.submit([(0, 0, "note(2)")], 1)
        self.h.reverse(False, 1)
        self.assertEqual(len(self.e.edits), 1)
        self.assertEqual(authored_for_save(self.e)["cells"][0]["source"], "note(1)")
        with self.assertRaises(ValueError):
            self.h.submit([(0, 0, "invalid()")], 1)
        self.h.reverse(True, 1)
        self.commit()
        self.h.reverse(False, 2)
        self.h.reverse(True, 2)
        self.assertFalse(self.e.edits)
        self.assertEqual(self.e.grid[0, 0], parse("note(2)"))
        self.h.reverse(False, 2)
        self.h.submit([(1, 0, "<")], 0)
        self.assertFalse(self.h.redo)
        self.assertEqual([q[0] for q in self.e.edits], [2, 2])

    def test_snapshot_replays_pending_sparse_undo_and_old_queue(self):
        self.h.submit([(1, 0, ">")], 0)
        self.commit()
        self.h.reverse(False, 1)
        self.assertEqual(len(authored_for_save(self.e)["cells"]), 1)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "saved.json"
            write(path, snapshot(self.e))
            restored = load(path)
        while restored.next_due() <= 1:
            restored.advance()
        self.assertEqual(restored.grid[1, 0], EMPTY)
        self.e.edits.clear()
        self.e.edits.append((0, 123, {(1, 0): parse("v")}))
        self.assertEqual(authored_for_save(self.e)["cells"][-1]["source"], "v")

    def test_editor_transaction_shares_work_limit_with_its_source_transform(self):
        self.e.limit = 32
        grid = self.e.grid.copy()
        with self.assertRaisesRegex(ValueError, "too much work"):
            self.h.submit([(0, 0, "note(1)")], 0, prior_work=31)
        self.assertGreater(self.e.work, self.e.limit)
        self.assertFalse(self.e.edits)
        self.assertFalse(self.h.undo)
        self.assertEqual(self.e.grid, grid)
        self.h.submit([(0, 0, "note(1)")], 0)
        self.commit()
        self.assertEqual(self.e.grid[0, 0], parse("note(1)"))

    def test_history_is_bounded(self):
        for i in range(140):
            self.h.submit([(0, 0, f"note({i})")], 0)
            self.commit()
        self.assertEqual(len(self.h.undo), 128)
