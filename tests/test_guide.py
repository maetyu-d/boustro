"""Run every example in GUIDE.md, so that the guide always matches the language.

Each example follows an HTML comment such as <!-- test {"beats": 2, "hear": "0@0 2@1"} -->.
A grid block is a small score, a cells block lists instructions to try one at a time,
an entry block lists section entries, and an errors block pairs a cell with its message.
"""

import copy
import functools
import json
import re
import unittest
from fractions import Fraction as F
from pathlib import Path

from boustro.core import Engine, mapped_pitch
from boustro.effects import STOCK_RETURNS, stock_return
from boustro.files import EXAMPLES, new_project
from boustro.instruments import standard_banks
from boustro.syntax import Error

GUIDE = Path(__file__).resolve().parents[1] / "GUIDE.md"
BLOCK = re.compile(r"^(?:<!-- test (\{.*\}) -->\n)?```(\w*)\n((?:(?!```).*\n)*)```$", re.M)


def examples():
    text = GUIDE.read_text()
    for match in BLOCK.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        yield line, match[1] and json.loads(match[1]), match[2], match[3].rstrip("\n").split("\n")


@functools.cache
def reader_project():
    """A new project with the instruments and the effect that the guide adds."""
    project = new_project().project
    acid = standard_banks(EXAMPLES)["Acid"]
    project["bindings"] += [acid[name] for name in ("accent303", "kick309", "snare309", "hat")]
    project["effects"] = [stock_return("dub")]
    return project


def score(cells, options):
    project = copy.deepcopy(reader_project())
    width = max(8, *(x + 1 for x, _ in cells))
    height = max(4, *(y + 1 for _, y in cells))
    project["grid"] = {"width": width, "height": height}
    project["sequences"] = [{"id": "main", "x": 0, "y": 0, "width": width, "height": height}]
    for name, (x, y, w, h) in options.get("sequences", {}).items():
        project["sequences"].append({"id": name, "x": x, "y": y, "width": w, "height": h})
    # A playhead never starts on a definition.
    row = next(y for y in range(height) if any(
        cells.get((x, y), "def").split()[0] != "def" for x in range(width)))
    heads = options.get("heads") or [[0, row, options.get("instrument", "glass")]]
    project["playheads"] = [
        {"id": i, "x": h[0], "y": h[1], "direction": "right", "instrument": h[2],
         "sequence": h[3] if len(h) > 3 else "main"} for i, h in enumerate(heads)]
    project["cells"] = [{"x": x, "y": y, "source": s} for (x, y), s in cells.items()]
    return project


def play(project, beats):
    """Every note that starts before this beat."""
    engine = Engine(project)
    events = []
    while (due := engine.next_due()) is not None and due < beats:
        events += [e for e in engine.advance() if hasattr(e, "degree")]
        for head in engine.heads.values():
            if head.error:
                raise AssertionError(head.error)
    return engine, sorted((e for e in events if e.beat < beats), key=lambda e: (e.beat, e.degree))


def heard(events):
    return " ".join(f"{e.degree}@{e.beat}" for e in events)


class GuideTests(unittest.TestCase):
    maxDiff = None

    def each(self, kind):
        found = [(line, options, body) for line, options, k, body in examples() if k == kind]
        self.assertTrue(found, f"no {kind} examples")
        for line, options, body in found:
            self.assertIsInstance(options, dict, f"the example on line {line} has no test comment")
        return found

    def test_every_block_is_tested(self):
        self.assertLessEqual({kind for _, _, kind, _ in examples()}, {"grid", "cells", "entry", "errors"})

    def test_grids_play_what_the_guide_says(self):
        for line, options, body in self.each("grid"):
            with self.subTest(line=line):
                cells = {}
                for y, row in enumerate(body):
                    for x, cell in enumerate(row.split(" | ") if " | " in row else [row]):
                        if cell := cell.strip().strip("|").strip():
                            cells[x, y] = cell
                self.assertTrue({"hear", "hearhead", "hz", "count"} & set(options), "nothing is checked")
                engine, events = play(score(cells, options), options["beats"])
                if "hear" in options:
                    self.assertEqual(heard(events), options["hear"])
                for head, notes in options.get("hearhead", {}).items():
                    self.assertEqual(heard(e for e in events if e.lane[0] == int(head)), notes)
                if "holds" in options:
                    self.assertEqual(" ".join(str(e.hold) for e in events), options["holds"])
                if "count" in options:
                    self.assertEqual(len(events), options["count"])
                if "param" in options:
                    name, values = options["param"]
                    self.assertEqual([dict(e.controls)[name] for e in events], [F(v) for v in values.split()])
                if "hz" in options:
                    for event, hz in zip(events, map(float, options["hz"].split()), strict=True):
                        pitch = mapped_pitch(engine.bindings[event.binding], event.degree)
                        self.assertAlmostEqual(pitch * 2 ** (float(event.semitones) / 12), hz, delta=1)

    def test_single_cells_run(self):
        for _, options, body in self.each("cells"):
            for source in body:
                with self.subTest(source=source):
                    row = options.get("headrow", 0)
                    setup = options["setup"]
                    lines = [s for s in setup if not s.startswith("def ")] + [source, "rest(1)"]
                    cells = {(x, row): s for x, s in enumerate(lines)}
                    cells |= {(x, 3): s for x, s in enumerate(s for s in setup if s.startswith("def "))}
                    for at, s in options.get("extra", {}).items():
                        cells[tuple(map(int, at.split(",")))] = s
                    play(score(cells, {"heads": [[0, 0, "glass"]], **options}), 9)

    def test_section_entries_run(self):
        for _, options, body in self.each("entry"):
            for source in body:
                with self.subTest(source=source):
                    cells = {(0, 0): "note(0, step: 1)"}
                    for at, s in options["extra"].items():
                        cells[tuple(map(int, at.split(",")))] = s
                    project = score(cells, options)
                    project["song"] = {
                        "beatsPerBar": 4, "scenes": {"Intro": [0]},
                        "timeline": [{"scene": "Intro", "beats": 8}],
                        "entryCells": {"Intro": {"0": source}}}
                    _, events = play(project, 8)
                    self.assertTrue(events)

    def test_mistakes_give_the_messages_shown(self):
        for _, _, body in self.each("errors"):
            for line in body:
                source, message = re.split(r"\s{2,}", line.strip(), maxsplit=1)
                with self.subTest(source=source), self.assertRaises((Error, AssertionError)) as caught:
                    play(score({(0, 0): source}, {}), 1)
                self.assertIn(message, str(caught.exception))

    def test_links_reach_their_headings(self):
        text = GUIDE.read_text()
        anchors = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
                   for h in re.findall(r"^#+ (.+)$", text, re.M)}
        for link in re.findall(r"\]\(#([^)]+)\)", text):
            self.assertIn(link, anchors)
        for name in re.findall(r"\]\((\w+\.md)\)", text):
            self.assertTrue((GUIDE.parent / name).exists(), name)


if __name__ == "__main__":
    unittest.main()
