import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.build_macos import copy_examples
from boustro.effects import STOCK_RETURNS, stock_return
from boustro.catalogue import BUNDLED
from boustro.core import Engine
from boustro.files import DEMOS, EXAMPLES, SHOWCASES, load, new_project
from boustro.instruments import binding_ramps, binding_timing, standard_banks
from boustro.render import Score
from boustro.server import decode
from boustro.voice_browser import voice_catalog


class StandardVoiceTests(unittest.TestCase):
    def test_shipped_scores_and_catalog_use_only_included_graphs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "examples"
            copy_examples(root)
            banks = standard_banks(root)
            self.assertEqual({k: len(v) for k, v in banks.items()},
                             {"Acid": 13, "GutterSynth": 2, "Galdr": 27})
            files = {root / "synthdefs/boustroCountIn.scsyndef"}
            for family, bank in banks.items():
                for name, b in bank.items():
                    path = root / b["file"]
                    native = binding_ramps(b, path.read_bytes())
                    if family != "Acid" or name == "hotrod309":
                        self.assertIn("amp", native)
                        self.assertIn(b"OffsetOut", path.read_bytes())
                    files.add(path)
            bell = root / "synthdefs/collections/galdr/bell-siphon"
            performance_graphs = {bell / f"galdrBell{voice}.scsyndef" for voice in ("Organ", "Choir")}
            self.assertEqual(files | performance_graphs | {root / stock_return(k)["file"] for k in STOCK_RETURNS}, set(root.rglob("*.scsyndef")))
            projects = {root / name for _, name in DEMOS}
            projects.update(root / "showcases" / name for _, name in SHOWCASES)
            paths = [item.path for item in BUNDLED]
            self.assertEqual(len(paths), len(set(paths)))
            source = list(EXAMPLES.glob("*.json")) + list((EXAMPLES / "showcases").glob("*.json"))
            self.assertEqual(set(paths), {p.relative_to(EXAMPLES).as_posix() for p in source})
            standard = {(root / b["file"], b["synthDef"]) for bank in banks.values() for b in bank.values()}
            for path in projects:
                for b in load(path).bindings.values():
                    graph = (path.parent / b["file"]).resolve()
                    self.assertIn((graph, b["synthDef"]), standard, path.name)
                    binding_ramps(b, graph.read_bytes())

    def test_bell_siphon_binds_timed_standard_patches(self):
        path = EXAMPLES / "showcases/bell-siphon.json"
        score = load(path)
        for part in ("galdrFuneralOrgan", "galdrFrozenChoir"):
            with self.subTest(part=part):
                binding = score.bindings[part]
                self.assertEqual(binding["synthDef"], standard_banks(EXAMPLES)["Galdr"][part]["synthDef"])
                graph = (path.parent / binding["file"]).read_bytes()
                ramps, timed = binding_timing(binding, graph)
                self.assertTrue(timed)
                self.assertIn("amp", ramps)
                self.assertIn(b"GaldrOsc", graph)

    def test_stock_auditions_and_project_alias(self):
        voices = voice_catalog(new_project(), EXAMPLES)
        self.assertEqual([v.binding["id"] for v in voices if v.family == "Project"], ["glass"])
        stock = [v for v in voices if v.family != "Project"]
        self.assertEqual(len({v.binding["id"] for v in stock}), 42)
        for v in stock:
            with self.subTest(voice=v.binding["id"]):
                e = Engine(v.score())
                while e.next_due() is not None:
                    e.advance()
                self.assertFalse(e.heads[0].error, e.heads[0].error)
                if v.binding["id"] in ("hat", "snare309", "clap309"):
                    self.assertEqual(len(e.history), 6)
                if v.binding["policy"] == "persistent":
                    self.assertEqual(dict(e.history[1].controls)["hit"], 0)

    def test_audition_steps_can_play_on_a_differently_bound_head(self):
        voices = voice_catalog(new_project(), EXAMPLES)
        for name in ("accent303", "gutterBody", "galdrBlastFurnace", "hat"):
            voice = next(v for v in voices if v.binding["id"] == name)
            project = new_project().project
            project["bindings"].append(voice.binding)
            cells = voice.note_cells(explicit=True)
            cells.append(dict(x=len(cells), y=0, source="stop()"))
            project.update(grid=dict(width=len(cells), height=1), cells=cells)
            project.pop("sequences")
            engine = Engine(project)
            while engine.next_due() is not None:
                engine.advance()
            self.assertFalse(engine.heads[0].error, engine.heads[0].error)
            self.assertEqual({e.binding for e in engine.history}, {name})

    def test_galdr_uses_song_tempo_and_accepts_note_override(self):
        voice = next(v for v in voice_catalog(new_project(), EXAMPLES)
                     if v.binding["id"] == "galdrCourtOfIcicles")
        project = voice.score(tempo=143)
        for source, expected in (("note(60)", 143), ("note(60, bpm:90)", 90)):
            with self.subTest(source=source):
                project["cells"][0]["source"] = source
                engine = Engine(project)
                score = Score(engine)
                message, = score.commands(0, engine.advance())
                address, args = decode(message)
                self.assertEqual(address, "/s_new")
                self.assertEqual(dict(zip(args[4::2], args[5::2]))["bpm"], expected)

