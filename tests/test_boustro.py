import copy
import json
import random
import tempfile
import unittest
from pathlib import Path
from boustro.core import Engine, F, Material, Cell, source, parse
from boustro.files import load, snapshot, write, restart
from boustro.material import transformed
from boustro.server import Server, decode
from unittest.mock import Mock

BASE = json.loads(Path("tests/fixtures/rewrite.json").read_text())


def engine(*rows):
    d = copy.deepcopy(BASE)
    w = max(map(len, rows))
    h = len(rows)
    d["grid"] = dict(width=w, height=h)
    d["sequences"][0].update(d["grid"])
    d["cells"] = [
        dict(x=x, y=y, source=s)
        for y, row in enumerate(rows)
        for x, s in enumerate(row)
    ]
    return Engine(d)


def run(e, n):
    return [v for _ in range(n) for v in e.advance()]


def degrees(e):
    return [v.degree for v in e]


class Interpreter(unittest.TestCase):
    def test_syntax(self):
        e = engine(["a = 1 + 2 * 3", "note((t * 3) % 7, amp: 0.2)"])
        e.advance()
        self.assertEqual(e.heads[0].locals["a"], 7)
        for s in [
            "x = note(3)",
            "note(1); stop()",
            "note(0) junk",
            "foo()",
            r"cell(0,0).replace({ unknown() })",
            "note(0, degree: 1)",
            "emit(0,step:1)",
        ]:
            with self.subTest(s=s), self.assertRaises(ValueError):
                parse(s)
        for s in ["note(z)", "wait(true)", "x = 1/0", "x = 1 << 64"]:
            e = engine([s])
            self.assertFalse(e.advance())
            self.assertEqual(e.heads[0].status, "paused")
        e = engine(["note(4)", "<"])
        self.assertEqual(degrees(run(e, 3)), [4, 4, 4])

    def test_time(self):
        e = engine(
            [
                "emit(0)",
                "emit(2)",
                "note([4,6], hold: 1)",
                "rest()",
                "wait(2)",
                "note(7)",
            ]
        )
        events = run(e, 4)
        self.assertEqual(degrees(events), [0, 2, 4, 6, 7])
        self.assertEqual([v.ordinal for v in events], [0, 1, 2, 3, 0])
        self.assertEqual(events[-1].beat, F(5, 2))
        e = engine(["note(1,step:1/3)"])
        self.assertEqual(run(e, 6001)[-1].beat, 2000)

    def test_empty_cells_and_wrap_in_both_axes(self):
        for direction in ("left", "right", "up", "down"):
            with self.subTest(direction=direction):
                e = engine(["note(5)", ""], ["", ""])
                e.heads[0].direction = direction
                events = run(e, 3)
                self.assertEqual(degrees(events), [5, 5, 5])
                self.assertEqual(
                    [event.beat for event in events], [0, F(1, 4), F(1, 2)]
                )

    def test_budget_isolation(self):
        e = engine([">"], ["note(5)"])
        h = copy.deepcopy(e.heads[0])
        h.id = 1
        h.y = 1
        e.heads[1] = h
        e.limit = 30
        self.assertEqual(degrees(e.advance()), [5])
        self.assertEqual(e.heads[0].status, "paused")

    def test_fixture_and_replace(self):
        e = Engine(BASE)
        events = run(e, 9)
        self.assertEqual(degrees(events), list(range(8)) + [0])
        self.assertEqual([v.beat for v in events], [F(i, 4) for i in range(9)])
        e = engine(["cell(0,0).replace({ note(t) })", "wait(1)"])
        self.assertEqual(degrees(run(e, 2)), [4])
        for s in [r"cell(1,0).set(\mistake, 2)", r"cell(1,0).set(\step, 0)"]:
            e = engine([s, "note(0)"])
            old = e.grid.copy()
            e.advance()
            self.assertEqual(old, e.grid)
            self.assertEqual(e.heads[0].x, 0)

    def test_frames(self):
        d = copy.deepcopy(BASE)
        d["grid"] = dict(width=24, height=12)
        e = Engine(d)
        e.instantiate("copy", "main", 20, 10)
        h = e.heads[0]
        h.x, h.y = 20, 10
        h.sequence = "copy"
        run(e, 2)
        self.assertEqual(source(e.grid[21, 10]), "note(degree: 1)")
        self.assertEqual(source(e.grid[1, 0]), "note(0)")
        h.x, h.y = 0, 0
        self.assertEqual(e.eval(parse("cell(1,0)"), h), Cell(21, 10))
        self.assertEqual(e.eval(parse("here.offset(1,0)"), h), Cell(1, 0))
        with self.assertRaises(ValueError):
            e.instantiate("outside", "main", 23, 11)

    def test_snapshot_overlap(self):
        e = engine(
            [
                "place(world.region(1,0,2,1), into: world.region(2,0,2,1))",
                "note(1)",
                "note(2)",
                "note(3)",
            ]
        )
        e.advance()
        self.assertEqual([source(e.grid[i, 0]) for i in (2, 3)], ["note(1)", "note(2)"])

    def test_limits_rollback(self):
        e = engine(["a = region(0,0,1,1).repeat(x: 100).repeat(y: 100)"])
        e.limit = 500
        e.advance()
        self.assertFalse(e.heads[0].locals)
        self.assertGreater(e.work, e.limit)
        self.assertEqual(e.now, 0)
        e = engine(
            [
                r"a = region(0,0,1,1).randomise(target: \cells, method: \replace, values: [rand(9)])"
            ]
        )
        rng = e.heads[0].rng.getstate()
        e.advance()
        self.assertEqual(e.heads[0].rng.getstate(), rng)
        self.assertTrue(e.heads[0].error)

    def test_capture(self):
        e = engine(["note(t, step: 1/3, hold: 3)"])
        e.heads[0].audible = False
        run(e, 4)
        p = e.capture(dict(source="main", start=F(0), end=F(1)))
        self.assertEqual(p.w, 4)
        self.assertEqual(p.rows[0][1][0][0], F(1, 12))
        self.assertFalse(p.rows[0][3])
        self.assertEqual(p.rows[0][2][0][1].hold, 3)
        with self.assertRaises(ValueError):
            e.capture(dict(source="main", start=0, end=2))
        e.heads[0].locals["p"] = p
        e.grid[0, 0] = parse("play(p.mirror(axis: \\x))")
        replay = run(e, 4)
        self.assertTrue(all(v.identity > 4 for v in replay))
        self.assertEqual(degrees(replay[:3]), [2, 1, 0])

    def test_persistence_and_edits(self):
        e = load("tests/fixtures/phrase-transforms.json")
        run(e, 6)
        e.edit([(0, 0, "note(rand(4))")], 2)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.json"
            write(path, snapshot(e))
            restored = load(path)
            self.assertEqual(run(e, 20), run(restored, 20))
        e = Engine(BASE)
        run(e, 3)
        self.assertEqual(degrees(restart(e).advance()), [2])
        self.assertEqual(degrees(Engine(e.project).advance()), [0])

    def test_examples(self):
        from boustro.files import DEMOS, EXAMPLES

        paths = [EXAMPLES / filename for _, filename in DEMOS]
        self.assertEqual(len(paths), 10)
        self.assertCountEqual(paths, EXAMPLES.glob("*.json"))
        for path in paths:
            with self.subTest(path=path.name):
                engine = load(path)
                end = engine.song.end if engine.song else 16
                played = set()
                while engine.next_due() is not None and engine.next_due() <= end:
                    played.update(e.lane[0] for e in engine.advance() if e.audible)
                    self.assertFalse([h.error for h in engine.heads.values() if h.error])
                expected = {h["id"] for h in engine.project["playheads"] if h.get("audible", True)}
                self.assertEqual(played, expected)
                if engine.song:
                    self.assertIsNone(engine.next_due())


class Transforms(unittest.TestCase):
    def setUp(self):
        self.a = Material(((0, 2, 4, 7),))
        self.b = Material(((1, 3, 5, 6),))

    def op(self, op, materials=None, **params):
        return transformed(
            op, materials or [self.a], params, random.Random(17), lambda n: None
        )

    def test_slices_repeat_mirror(self):
        self.assertEqual(self.op("sliceX", start=1, end=3).rows, ((2, 4),))
        m = Material(((1, 2, 3, 4, 5),))
        self.assertEqual([p.w for p in self.op("sliceX", [m], width=2)], [2, 2, 1])
        self.assertEqual(self.op("mirror", axis="x").rows, ((7, 4, 2, 0),))
        self.assertEqual(self.op("repeat", x=2, y=3).rows, ((0, 2, 4, 7) * 2,) * 3)

    def test_interleave(self):
        for strip, result in [
            (1, (0, 1, 2, 3, 4, 5, 7, 6)),
            (2, (0, 2, 1, 3, 4, 7, 5, 6)),
        ]:
            self.assertEqual(
                self.op("interleaveX", [self.a, self.b], strip=strip).rows, (result,)
            )
        self.assertEqual(
            self.op("interleaveY", [self.a, self.b]).rows, self.a.rows + self.b.rows
        )
        short = Material(((8,), (9,)))
        m = self.op("interleaveX", [self.a, short, self.b])
        self.assertEqual((m.w, m.h), (9, 2))
        with self.assertRaises(ValueError):
            self.op("interleaveX", [self.a, short], strict=True)

    def test_randomise(self):
        m = Material((tuple(parse("note(" + str(i) + ")") for i in range(9)),))
        for target in ["cells", "columns", "numeric"]:
            p = self.op("randomise", [m], target=target, seed=17)
            self.assertEqual(p, self.op("randomise", [m], target=target, seed=17))
            self.assertEqual(m, self.op("randomise", [m], target=target, amount=0))
        p = self.op("randomise", [m], target="numeric", method="replace", values=[9])
        self.assertTrue(all(source(n) == "note(9)" for n in p.rows[0]))


class OSC(unittest.TestCase):
    def test_lifetimes(self):
        e = engine(["note([1,2],hold:1)"])
        s = object.__new__(Server)
        s.prepare_ramps()
        s.bindings = e.bindings
        s.live = set()
        s.persistent = {}
        s.releases = []
        s.next_id = 1000
        s.group = 10
        s.horizon = 0
        s.send = Mock()

        def messages():
            import struct

            data = s.send.call_args.args[0]
            i = 16
            out = []
            while i < len(data):
                size = struct.unpack_from(">I", data, i)[0]
                i += 4
                out.append(decode(data[i : i + size]))
                i += size
            return out

        events = e.advance()
        s.dispatch(0, events, 100)
        self.assertEqual([p for p, a in messages()], ["/s_new"] * 2)
        self.assertEqual(len(s.live), 2)
        s.dispatch(1, events, 101)
        self.assertEqual([p for p, a in messages()], ["/n_set"] * 2 + ["/s_new"] * 2)
        e.bindings["glass"]["policy"] = "persistent"
        s.dispatch(1, events, 102)
        self.assertEqual([p for p, a in messages()], ["/s_new", "/n_set"])


if __name__ == "__main__":
    unittest.main()
