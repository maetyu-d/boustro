import copy
import tempfile
import unittest
from pathlib import Path
from fractions import Fraction as F
from unittest.mock import Mock, patch
from boustro.core import Engine
from boustro.files import load
from boustro.server import Server, Transport, decode
from boustro.syntax import parse, source
from tests.test_boustro import BASE, engine, run, degrees


class SharedGrid(unittest.TestCase):
    def test_same_beat_read_after_atomic_commit(self):
        e = engine(
            [r"world.cell(0,1).set(\degree, 6)", "stop()"], ["note(0)", "stop()"]
        )
        reader = copy.deepcopy(e.heads[0])
        reader.id = 2
        reader.y = 1
        e.heads = {2: reader, 0: e.heads[0]}
        self.assertEqual(degrees(e.advance()), [6])

    def test_frozen_and_quoted_fields(self):
        e = engine(
            [
                "k=1",
                r"world.cell(0,1).set(\degree,k)",
                r"world.cell(1,1).replace({ emit(k) })",
                "stop()",
            ],
            ["emit(0)", "emit(0)", "wait(1)", "stop()"],
        )
        reader = copy.deepcopy(e.heads[0])
        reader.id = 1
        reader.y = 1
        reader.locals["k"] = 7
        e.heads[1] = reader
        self.assertEqual(degrees(e.advance()), [1, 7])

    def test_invalid_literal_replacement(self):
        for s in [
            r"cell(1,0).replace({ note(2, amp: 3) })",
            r"cell(1,0).replace({ note(2, hold: -1) })",
            r"cell(1,0).replace({ wait(1 - 2) })",
            r"cell(1,0).replace({ turn(\north) })",
            r"cell(1,0).replace({ use(\missing) })",
        ]:
            e = engine([s, "note(0)"])
            old = e.grid.copy()
            e.advance()
            self.assertEqual(old, e.grid)
            self.assertTrue(e.heads[0].error)

    def test_invalid_destination(self):
        e = engine(["place(region(0,0,2,1),into:region(0,0,1,1))", "note(0)"])
        old = e.grid.copy()
        e.advance()
        self.assertEqual(old, e.grid)
        self.assertEqual(e.heads[0].due, 0)

    def test_editor_and_authored_separation(self):
        e = Engine(BASE)
        run(e, 3)
        self.assertNotEqual(source(e.grid[1, 0]), "note(0)")
        self.assertEqual(degrees(Engine(e.project).advance()), [0])
        e.edit([(1, 0, "note(6)")], 1)
        run(e, 2)
        self.assertEqual(degrees(Engine(e.project).advance()), [6])
        with self.assertRaises(ValueError):
            e.edit([(0, 0, "<"), (0, 0, ">")])
        with self.assertRaises(ValueError):
            e.edit([(1, 0, "note(7, amp: 2)")])

    def test_invalid_documents(self):
        for change in [
            dict(version=99),
            dict(grid=dict(width=-1, height=2)),
            dict(bindings=[]),
            dict(extra=True),
            dict(cells=BASE["cells"] * 2),
        ]:
            with self.subTest(change=change.keys()), self.assertRaises(ValueError):
                Engine(dict(BASE, **change))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "p.json"
            path.write_text('{"version":1,"version":1}')
            with self.assertRaisesRegex(ValueError, "duplicate JSON"):
                load(path)


class Phrases(unittest.TestCase):
    def phrase(self):
        e = engine(["note([0,2], hold:2)", "note([4,6], hold:3)"])
        run(e, 5)
        h = e.heads[0]
        h.locals["p"] = e.capture(dict(source="main", start=0, end=1))
        return e, h

    def test_pitch_and_column_shuffle(self):
        e, h = self.phrase()
        before = h.locals["p"]

        def flat(m):
            return [event for row in m.rows for bundle in row for _, event in bundle]

        after = e.eval(parse(r"p.randomise(target: \pitch,seed:7)"), h)
        self.assertEqual(sorted(degrees(flat(before))), sorted(degrees(flat(after))))
        self.assertEqual([v.hold for v in flat(before)], [v.hold for v in flat(after)])
        columns = e.eval(parse(r"p.randomise(target: \columns,seed:3)"), h)
        self.assertCountEqual(before.rows[0], columns.rows[0])

    def test_invalid_replacement_set_checked_at_zero_amount(self):
        e, h = self.phrase()
        for args in [
            r"target: \hold, values:[1,-1]",
            r"target: \parameter, param:\amp, values:[2]",
            r"target: \instrument, values:[\missing]",
        ]:
            with self.assertRaises((ValueError, KeyError)):
                e.eval(
                    parse(
                        "p.randomise(method: "
                        + chr(92)
                        + "replace, amount:0, "
                        + args
                        + ")"
                    ),
                    h,
                )

    def test_parallel_lanes_and_replay(self):
        e, h = self.phrase()
        before = h.locals["p"]
        h.locals["multi"] = e.eval(parse("p.repeat(y:2)"), h)
        self.assertEqual(e.eval(parse("multi.sliceY(start:1,end:2)"), h), before)
        h.locals["p"] = e.eval(parse(r"multi.mirror(axis:\y)"), h)
        e.grid[0, 0] = e.grid[1, 0] = parse("play(p)")
        events = e.advance()
        self.assertEqual({v.lane for v in events}, {(0, 0), (0, 1)})
        self.assertEqual(len({v.identity for v in events}), 4)

    def test_retention_and_rng(self):
        e = Engine(dict(BASE, retention="1/2"))
        run(e, 8)
        with self.assertRaisesRegex(ValueError, "evicted"):
            e.capture(dict(source="main", start=0, end=1))
        h = e.heads[0]
        state = h.rng.getstate()
        e.capture(dict(source="main", start=F(5, 4), end=F(7, 4)))
        self.assertEqual(state, h.rng.getstate())


class Audio(unittest.TestCase):
    def test_ready_barrier_and_external_ownership(self):
        fake = Mock()
        # Large filter banks use d_load to stay below the macOS UDP limit.
        loads = (["/d_recv"] * 7 + ["/d_load"] + ["/d_recv"] * 3
                 + ["/d_load"] * 3 + ["/d_recv"] * 2)
        replies = iter(
            [
                ("/status.reply", []),
                ("/done", ["/notify", 2, 32]),
                *(("/done", [command]) for command in loads),
                ("/synced", [123]),
                ("/boustro/timing", [(2 << 26) + 1002, -1, 1, 16384, 48000, 1024, 8, 1024]),
            ]
        )
        with (
            patch("boustro.server.socket.socket", return_value=fake),
            patch.object(Server, "receive", side_effect=lambda: next(replies)),
        ):
            s = Server(Engine(BASE).bindings, "examples", managed=False)
        paths = [decode(call.args[0])[0] for call in fake.sendto.call_args_list]
        self.assertEqual(paths, ["/status", "/notify", *loads, "/g_new", "/sync", "/s_new"])
        self.assertTrue(s.single_sample)
        self.assertEqual(s.free_buses, list(range(1280, 1536)))
        self.assertTrue(s.ready)
        self.assertIsNone(s.process)
        with patch.object(s, "sync"), patch("boustro.server.time.sleep"):
            s.close()
        self.assertFalse(
            any(b"/quit" in call.args[0] for call in fake.sendto.call_args_list)
        )

    def test_resume_recreates_logical_voices(self):
        e = engine(["note([0,2],hold:2)"])
        e.advance()
        server = Mock()
        transport = Transport(e, server)
        transport.start()
        active = server.dispatch.call_args.args[1]
        self.assertEqual(degrees(active), [0, 2])
        self.assertEqual([v.hold for v in active], [2, 2])

    def test_defaults_and_mapping(self):
        d = copy.deepcopy(BASE)
        b = dict(copy.deepcopy(d["bindings"][0]), id="other")
        d["bindings"].append(b)
        d["cells"] = [
            dict(x=x, y=0, source=s)
            for x, s in enumerate([r"set(amp:0.25)", r"use(\other)", "note(-1)"])
        ]
        e = Engine(d)
        event = e.advance()[0]
        self.assertEqual(dict(event.controls)["amp"], F(12, 100))
        h = e.heads[0]
        e.eval(parse(r"use(\glass)"), h)
        self.assertEqual(h.defaults["glass"]["amp"], F(1, 4))


if __name__ == "__main__":
    unittest.main()
