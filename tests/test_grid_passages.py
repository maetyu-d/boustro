import copy
import unittest

from boustro.core import Engine
from boustro.files import EXAMPLES, load
from boustro.flow_view import passages
from boustro.notation import notation
from boustro.syntax import parse


class TapeLabels(unittest.TestCase):
    def test_each_kind_of_cut_reads_differently(self):
        for source, label in (
            (r"chop(\break,16,[0,1,2,3,8,9,5],1/4)", ("✂ 0–3 8 9 5", "7 × ¼")),
            (r"chop(\break,16,[4,5],1/2,reverse:true)", ("✂ 4 5", "back · 2 × ½")),
            (r"chop(\break,16,order,1/4)", (r"Chop \break", "order")),
            (r"replayAudio(\break,slice:8,slices:64,hits:6,step:1/2)", ("Roll ×6", "slice 8 · ½")),
            (r"replayAudio(\break,speed:-1)", ("◀ break", "-1× speed")),
            (r"replayAudio(\break)", ("▶ break", "1× duration")),
            (r"recordAudio(\break,beats:8)", ("● Rec break", "8 beats")),
        ):
            with self.subTest(source=source):
                self.assertEqual(notation(parse(source))[:2], label)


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
