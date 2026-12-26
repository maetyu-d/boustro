"""Small playable scores to begin a piece from."""

from typing import NamedTuple

from .files import EXAMPLES, new_project
from .core import Engine
from .instruments import standard_banks
from .parts import add_part


class Starter(NamedTuple):
    label: str
    tempo: int
    parts: tuple  # Each part's instrument, then its row of cells.

    def build(self):
        """Lay the parts out as ordinary rows. Change the harmony cell to move them all."""
        glass = new_project().project["bindings"][0]
        voices = {"glass": glass}
        for bank in standard_banks(EXAMPLES).values():
            voices.update(bank)
        first = self.parts[0][0]
        project = dict(version=1, tempo=self.tempo, grid=dict(width=8, height=1),
                       bindings=[voices[first]], playheads=[], cells=[],
                       sequences=[dict(id="main", x=0, y=0, width=8, height=1)])
        for name, cells in self.parts:
            project = add_part(project, voices[name], cells)[0]
        # Leave a free row to write in.
        project["grid"]["height"] += 1
        project["sequences"][0]["height"] += 1
        return Engine(project)


STARTERS = (
    Starter("Beat", 124, (
        ("kick309", ("note(1, step: 3/2)", "note(1, step: 1)", "note(1, step: 3/2)")),
        ("snare309", ("rest(1)", "note(50, step: 7/4)", "note(50, step: 1/4, amp: 0.05)", "note(50, step: 1)")),
        ("hat", ("note(8000, step: 1/2, amp: 0.12)", "note(8000, step: 1/2, amp: 0.07)",
                 "note(8000, step: 1/2, amp: 0.12)", "note(8000, step: 1/2, hits: 2, amp: 0.06)")),
        ("sosTom", ("rest(13/2)", "note(48, step: 1/2)", "note(43, step: 1)")),
    )),
    Starter("Acid Line", 130, (
        ("accent303", (r"harmony(\song, C2, \minor)", r"followHarmony(\song)",
                       "note(0, step: 1/2)", "note(0, step: 1/4)", "note(7, step: 1/4, accent: 1)",
                       "note(2, step: 1/2)", "note(6, step: 1/4, accent: 1)",
                       "note(7, step: 1/4, hit: 0, slide: 0.1)")),
        ("kick309", ("note(1, step: 1)",)),
        ("clap309", ("rest(1)", "note(0, step: 1)")),
        ("hat", ("rest(1/2)", "note(8000, step: 1/2)")),
    )),
    Starter("Chords and Bass", 92, (
        ("glass", (r"harmony(\song, C4, \major)", r"followHarmony(\song)",
                   "chord(0, voices: 4, step: 4, hold: 7/2)", "chord(5, voices: 4, step: 4, hold: 7/2, voiceLead: true)",
                   "chord(3, voices: 4, step: 4, hold: 7/2, voiceLead: true)",
                   "chord(4, voices: 4, step: 4, hold: 7/2, voiceLead: true)")),
        ("fmBass", (r"followHarmony(\song)", "note(-14, step: 4, hold: 3)", "note(-16, step: 4, hold: 3)",
                    "note(-11, step: 4, hold: 3)", "note(-17, step: 4, hold: 3)")),
        ("kick309", ("note(1, step: 5/2)", "note(1, step: 3/2)")),
        ("snare309", ("rest(1)", "note(50, step: 2)", "note(50, step: 1)")),
        ("hat", ("note(8000, step: 1/2, amp: 0.08)", "note(8000, step: 1/2, amp: 0.05)")),
    )),
    Starter("Ambient", 66, (
        ("galdrFrozenChoir", (r"harmony(\song, D3, \dorian)", r"followHarmony(\song)",
                              "note([0, 4, 8], step: 8, hold: 7)", "note([-1, 3, 7], step: 8, hold: 7)")),
        ("galdrCavernDrone", (r"followHarmony(\song)", "note(-7, step: 16, hold: 15)")),
        ("galdrRitualBells", (r"followHarmony(\song)", "rest(2)", "note(choose([7, 9, 11, 14]), step: 3, hold: 1)",
                              "note(choose([8, 11, 13]), step: 2, hold: 1)")),
    )),
)
