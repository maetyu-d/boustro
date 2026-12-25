import unittest

from boustro.arranger import entry_actions, entry_caption
from boustro.song import entry_instruction


class EntryCode(unittest.TestCase):
    def test_lines_and_semicolons_separate_instructions(self):
        self.assertEqual(entry_actions("gain(0); set(a:1,\n b:2)\n\nplay(x);\n"), ["gain(0)", "set(a:1, b:2)", "play(x)"])
        self.assertEqual(entry_actions(" \n"), [])
        text = r"fx(\hall,decay:2.85); when(0,\onset,{x = 1}); flow(from:world.cell(0,12),direction:\right,beats:60)"
        self.assertEqual("; ".join(entry_actions("\n".join(entry_actions(text)))), text)

    def test_unreadable_code_is_kept_for_the_error(self):
        for text in ("gain(0", "gain(0) @ x", "gain(0))"):
            joined = "; ".join(entry_actions(text))
            self.assertEqual(joined, text)
            with self.assertRaises(ValueError):
                entry_instruction(joined)

    def test_caption_names_what_plays(self):
        self.assertEqual(entry_caption(r"gain(0); send(\hall,0.1); play(riff,beats:60)"), "Play · riff · 60 beats")
        self.assertTrue(entry_caption(r"gain(0); flow(from:world.cell(0,12),direction:\right,beats:60)").startswith("Flow"))
        self.assertEqual(entry_caption("gain(0); set(step:1)"), "gain(0); set(step: 1)")
