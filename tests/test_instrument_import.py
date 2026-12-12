from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from boustro.files import EXAMPLES, new_project
from boustro.instruments import bound_definitions, definition_controls, suggest_import, imported_binding
from boustro.voice_browser import Voice


def packed_name(name):
    return bytes([len(name)]) + name


class ImportMappingTests(unittest.TestCase):
    def test_aliases_of_the_same_graph_and_two_different_revisions(self):
        b = next(iter(new_project().bindings.values()))
        data = (EXAMPLES / b["file"]).read_bytes()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "alternate.scsyndef"
            # Rename the private trigger only. The second graph exposes ordinary amp.
            alternate = data.replace(packed_name(b"t_boustroRamp_amp"), packed_name(b"t_userRamp_amp"))
            path.write_bytes(alternate)
            bindings = {"one": b, "copy": dict(b), "two": dict(b, file=str(path))}
            definitions, names, native = bound_definitions(bindings, EXAMPLES)
            self.assertEqual(names["one"], names["copy"])
            self.assertNotEqual(names["one"], names["two"])
            self.assertEqual(len(definitions), 2)
            self.assertEqual(native, {"one":{"amp"}, "copy":{"amp"}, "two":set()})
            self.assertEqual(definition_controls(definitions[names["two"]][1])[0], names["two"])
            self.assertEqual(path.read_bytes(), alternate)

    def test_legacy_portable_graph_keeps_native_timing(self):
        b = next(iter(new_project().bindings.values()))
        graph = (EXAMPLES / b["file"]).read_bytes()
        name, params = definition_controls(graph)
        for field in (name, *params):
            if "boustro" in field:
                graph = graph.replace(packed_name(field.encode()),
                                      packed_name(field.replace("boustro", "wend").encode()))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.scsyndef"
            path.write_bytes(graph)
            old_name = name.replace("boustro", "wend")
            binding = dict(b, file=str(path), synthDef=old_name)
            gates = set()
            definitions, names, ramps = bound_definitions({"voice": binding}, tmp, timed_gates=gates)
            self.assertEqual((names["voice"], ramps["voice"], gates), (old_name, {"amp"}, {"voice"}))
            self.assertIsNone(definitions[old_name][0])
            self.assertEqual(path.read_bytes(), graph)

    def test_pitched_gate_and_alias(self):
        engine = new_project()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "filename differs.scsyndef"
            data = (EXAMPLES / "synthdefs/boustroTone.scsyndef").read_bytes()
            path.write_bytes(data.replace(packed_name(b"boustroTone"), packed_name(b"2nd-lead"), 1))
            b = suggest_import(engine, path, {"voice_2nd_lead"})
            self.assertEqual(b["id"], "voice_2nd_lead_2")
            self.assertEqual(b["synthDef"], "2nd-lead")
            self.assertEqual(b["pitch"], {"control": "freq", "mode": "midi"})
            self.assertEqual(b["gate"]["control"], "gate")
            self.assertNotIn("out", b["controls"])
            self.assertNotIn(b["id"], engine.bindings)

    def test_unpitched_and_remapping(self):
        path = EXAMPLES / "synthdefs/sclork/drums/kick_electro.scsyndef"
        engine = new_project()
        b = suggest_import(engine, path)
        self.assertEqual(b["pitch"]["mode"], "raw")
        self.assertNotIn(b["pitch"]["control"], ("out", "gate"))
        self.assertEqual(b["policy"], "oneShot")
        self.assertTrue(Voice("Opened file", b, path.parent).score()["cells"])

        glass = engine.bindings["glass"]
        alias = imported_binding(engine, EXAMPLES / glass["file"], "bell", "freq",
                                 "scaleDegree", "gated", "gate", "level=amp", glass)
        self.assertEqual(alias["defaults"]["level"], glass["defaults"]["amp"])
        self.assertEqual(alias["pitch"], glass["pitch"])
