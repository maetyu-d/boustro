import copy
import unittest

from boustro.core import Engine
from boustro.files import EXAMPLES, load
from boustro.flow_view import passages


class GridPassages(unittest.TestCase):
    def test_entries_name_the_rows_they_play(self):
        engine = next((e for e in (load(p) for p in sorted(EXAMPLES.glob("*.json"))) if e.song), None)
        project = copy.deepcopy(engine.project)
        song = project["song"]
        first = song["timeline"][0]["scene"]
        song["timeline"] = [dict(scene=first, beats=4)]
        song["scenes"] = {first: song["scenes"][first]}
        head = project["playheads"][0]
        row = project["grid"]["height"] - 1
        last = project["grid"]["width"] - 1
        launch = "flow(from:world.cell({},{}),direction:\\right,beats:1)"
        song["entryCells"] = {first: {str(head["id"]): "gain(0); " + launch.format(0, row) + "; " + launch.format(last, row)}}
        rows = passages(Engine(project))
        self.assertEqual(list(rows), [row])
        self.assertEqual([(p["x"], p["end"], p["id"], p["section"]) for p in rows[row]],
                         [(0, last, head["id"], first), (last, last + 1, head["id"], first)])

    def test_scores_without_an_arrangement_have_none(self):
        engine = next(e for e in (load(p) for p in sorted(EXAMPLES.glob("*.json"))) if not e.song)
        self.assertEqual(passages(engine), {})
