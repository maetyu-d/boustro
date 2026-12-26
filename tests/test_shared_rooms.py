"""Galdr notes share one echo and reverb per part, so a voice can end with its note."""

import unittest

from boustro.core import Engine
from boustro.files import EXAMPLES, new_project
from boustro.instruments import controls, standard_banks
from boustro.render import Score
from boustro.server import decode, is_dry


def play(cells, voices=("galdrFrozenChoir",)):
    """Every server message for one playhead reading a row of cells."""
    project = new_project().project
    bank = standard_banks(EXAMPLES)["Galdr"]
    project["bindings"] = [bank[v] for v in voices]
    head = {**project["playheads"][0], "x": 0, "y": 0, "direction": "right", "sequence": "main",
            "instrument": voices[0]}
    project["playheads"] = [head]
    project["sequences"] = [dict(id="main", x=0, y=0, width=len(cells) + 1, height=1)]
    project["grid"] = dict(width=len(cells) + 1, height=1)
    project["cells"] = [dict(x=x, y=0, source=s) for x, s in enumerate([*cells, "stop()"])]
    engine = Engine(project)
    score = Score(engine)
    definitions = score.instrument_definitions(engine.bindings, EXAMPLES)
    score.assign_ramp_buses(16384, 4096, 2)
    messages = []
    while (due := engine.next_due()) is not None:
        events = engine.advance(audio=True)
        messages += [decode(m) for m in score.commands(due, events, engine.stopped_parts)]
    assert not engine.heads[0].error, engine.heads[0].error
    return score, definitions, messages


def fields(args):
    return dict(zip(args[4::2], args[5::2]))


def created(messages, name):
    return [args for address, args in messages if address == "/s_new" and args[0] == name]


class SharedRooms(unittest.TestCase):
    def test_every_chord_of_a_part_uses_one_room(self):
        score, _, messages = play(["note([60,63,67], step:2, hold:1)"] * 4)
        rooms, voices = created(messages, score.room_synth), created(messages, "galdrFrozenChoir")
        self.assertEqual((len(rooms), len(voices)), (1, 12))
        room = fields(rooms[0])
        for voice in voices:
            for bus in ("boustroEchoBus", "boustroRoomBus"):
                self.assertEqual(fields(voice)[bus], room[bus])
            # Voices join in front of the room, which reads them in the same block.
            self.assertEqual(voice[2:4], [2, rooms[0][1]])

    def test_the_patch_sets_the_room_and_later_notes_change_it(self):
        score, _, messages = play(["note(60)", "note(60)", "note(60, revSize:0.2)"])
        room, = created(messages, score.room_synth)
        self.assertAlmostEqual(fields(room)["revSize"], 0.85, 5)
        changes = [args for address, args in messages if address == "/n_set" and args[0] == room[1]]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0][1], "revSize")
        self.assertAlmostEqual(changes[0][2], 0.2, 5)

    def test_dry_notes_need_no_room(self):
        score, _, messages = play(["note(60, revMix:0)"])
        self.assertEqual(created(messages, score.room_synth), [])
        self.assertNotIn("boustroRoomBus", fields(created(messages, "galdrFrozenChoir")[0]))
        self.assertTrue(is_dry({"revMix": 0, "delayMix": 0, "modSrc1": 2, "modAmt1": 1, "modDst1": 5}))
        self.assertFalse(is_dry({"revMix": 0, "delayMix": 0, "modSrc1": 2, "modAmt1": 1, "modDst1": 14}))
        self.assertFalse(is_dry({"revMix": "c12"}))

    def test_room_stays_before_the_part_fader(self):
        score, _, messages = play(["note(60)", "gain(-6)", "note(60)"])
        order = [args[0] for address, args in messages if address == "/s_new"]
        room, = created(messages, score.room_synth)
        self.assertLess(order.index(score.room_synth), order.index(score.part_output_synth))
        self.assertEqual(created(messages, "galdrFrozenChoir")[-1][2:4], [2, room[1]])
        score, _, messages = play(["gain(-6)", "note(60)"])
        fader, = created(messages, score.part_output_synth)
        self.assertEqual(created(messages, score.room_synth)[0][2:4], [2, fader[1]])

    def test_a_swept_setting_reaches_the_room_and_is_held_afterwards(self):
        score, _, messages = play(["ramp(\\revMix, from:0.1, to:0.6, beats:4)", "note(60, step:2, hold:1)",
                                   "note(60, step:4, hold:1)"])
        room, = created(messages, score.room_synth)
        self.assertRegex(str(fields(room)["revMix"]), r"^c\d+$")
        last = [args for address, args in messages if address == "/n_set" and args[0] == room[1]
                and "revMix" in args][-1]
        self.assertAlmostEqual(last[last.index("revMix") + 1], 0.6, 5)

    def test_voices_have_no_reverb_and_hide_their_private_buses(self):
        for name, binding in standard_banks(EXAMPLES)["Galdr"].items():
            path = EXAMPLES / binding["file"]
            with self.subTest(voice=name):
                self.assertNotIn(b"LocalIn", path.read_bytes())
                self.assertFalse({"boustroEchoBus", "boustroRoomBus"} & controls(path)[1].keys())
                self.assertFalse({"boustroEchoBus", "boustroRoomBus"} & binding["controls"].keys())

    def test_an_older_copy_of_a_voice_plays_as_before(self):
        # Projects may carry graphs that still contain their own reverb.
        score, definitions, messages = play(["note(48)"], ("galdrFrozenChoir",))
        self.assertIn("galdrFrozenChoir", score.room_defaults)
        score.room_defaults.clear()
        score.rooms.clear()
        self.assertEqual(score.room_sends(0, "galdrFrozenChoir", {"revMix": 1.0}, []), {})


if __name__ == "__main__":
    unittest.main()
