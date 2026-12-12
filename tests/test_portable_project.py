import copy
import tempfile
import unittest
from pathlib import Path

from boustro.files import (
    EXAMPLES,
    authored_for_save,
    load,
    new_project,
    save_project_folder,
)


class PortableProjects(unittest.TestCase):
    def test_pending_edit_survives_relocation(self):
        engine = new_project()
        self.assertEqual((engine.w, engine.h, len(engine.heads)), (8, 4, 1))
        engine.edit([(0, 0, "note([0, 2, 4])")], 1)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Chord.boustro"
            document = save_project_folder(folder, authored_for_save(engine), EXAMPLES)
            moved = folder.rename(folder.with_name("Relocated.boustro"))
            asset = document["bindings"][0]["file"]
            self.assertEqual(
                (moved / asset).read_bytes(), (EXAMPLES / engine.project["bindings"][0]["file"]).read_bytes()
            )
            self.assertEqual(
                [e.degree for e in load(moved / "project.json").advance()], [0, 2, 4]
            )
            self.assertEqual(len(engine.edits), 1)
            with self.assertRaises(FileExistsError):
                save_project_folder(moved, document, EXAMPLES)

    def test_missing_asset_and_colliding_filenames(self):
        project = copy.deepcopy(new_project().project)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index in (0, 1):
                directory = root / str(index)
                directory.mkdir()
                (directory / "tone.scsyndef").write_bytes(bytes([index]))
            project["bindings"] = [
                dict(project["bindings"][0], id=str(i), file=f"{i}/tone.scsyndef")
                for i in (0, 1, 2)
            ]
            folder = root / "Score.boustro"
            with self.assertRaises(FileNotFoundError):
                save_project_folder(folder, project, root)
            self.assertFalse(folder.exists())
            project["bindings"].pop()
            result = save_project_folder(folder, project, root)
            self.assertEqual(
                [(folder / b["file"]).read_bytes() for b in result["bindings"]],
                [bytes([0]), bytes([1])],
            )
