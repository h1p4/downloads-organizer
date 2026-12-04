import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import organizer


def make(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = organizer.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_categorize_by_extension(self):
        index = organizer.build_ext_index(organizer.DEFAULT_CATEGORIES)
        self.assertEqual(organizer.categorize(Path("a.JPG"), index), "Images")
        self.assertEqual(organizer.categorize(Path("b.pdf"), index), "Documents")
        self.assertEqual(organizer.categorize(Path("c.unknown"), index), "Others")
        self.assertEqual(organizer.categorize(Path("noext"), index), "Others")

    def test_organize_moves_files(self):
        make(self.root / "photo.png")
        make(self.root / "report.pdf")
        make(self.root / "song.mp3")
        make(self.root / "weird.xyz")
        code, out, _ = self.run_cli(str(self.root), "-q")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "Images" / "photo.png").exists())
        self.assertTrue((self.root / "Documents" / "report.pdf").exists())
        self.assertTrue((self.root / "Audio" / "song.mp3").exists())
        self.assertTrue((self.root / "Others" / "weird.xyz").exists())
        self.assertIn("Total: 4", out)

    def test_dry_run_does_not_move(self):
        make(self.root / "photo.png")
        code, out, _ = self.run_cli(str(self.root), "--dry-run")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "photo.png").exists())
        self.assertFalse((self.root / "Images").exists())
        self.assertIn("[dry-run]", out)

    def test_name_conflicts_get_suffix(self):
        make(self.root / "Images" / "photo.png", "old")
        make(self.root / "photo.png", "new")
        self.run_cli(str(self.root), "-q")
        self.assertEqual((self.root / "Images" / "photo.png").read_text(), "old")
        self.assertEqual((self.root / "Images" / "photo (1).png").read_text(), "new")

    def test_by_date(self):
        f = make(self.root / "doc.txt")
        ts = time.mktime((2023, 5, 17, 12, 0, 0, 0, 0, -1))
        os.utime(f, (ts, ts))
        self.run_cli(str(self.root), "--by-date", "-q")
        self.assertTrue((self.root / "Documents" / "2023" / "05" / "doc.txt").exists())

    def test_skips_hidden_partial_and_dirs(self):
        make(self.root / ".hidden.png")
        make(self.root / "movie.mp4.crdownload")
        (self.root / "SomeFolder").mkdir()
        code, out, _ = self.run_cli(str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("No hay archivos", out)
        self.assertTrue((self.root / ".hidden.png").exists())
        self.assertTrue((self.root / "movie.mp4.crdownload").exists())

    def test_include_hidden(self):
        make(self.root / ".hidden.png")
        self.run_cli(str(self.root), "--include-hidden", "-q")
        self.assertTrue((self.root / "Images" / ".hidden.png").exists())

    def test_custom_config(self):
        cfg = make(self.root.parent / f"{self.root.name}_cfg.json",
                   json.dumps({"Books": ["epub", ".MOBI"]}))
        self.addCleanup(cfg.unlink)
        make(self.root / "novel.mobi")
        make(self.root / "photo.png")
        self.run_cli(str(self.root), "-c", str(cfg), "-q")
        self.assertTrue((self.root / "Books" / "novel.mobi").exists())
        self.assertTrue((self.root / "Others" / "photo.png").exists())

    def test_invalid_config(self):
        cfg = make(self.root.parent / f"{self.root.name}_bad.json", '{"A": "notalist"}')
        self.addCleanup(cfg.unlink)
        code, _, err = self.run_cli(str(self.root), "-c", str(cfg))
        self.assertEqual(code, 2)
        self.assertIn("Config", err)

    def test_target_folder(self):
        src = self.root / "src"
        dst = self.root / "dst"
        make(src / "a.png")
        dst.mkdir()
        self.run_cli(str(src), "-t", str(dst), "-q")
        self.assertTrue((dst / "Images" / "a.png").exists())
        self.assertFalse((src / "a.png").exists())

    def test_undo_restores_files_and_cleans_folders(self):
        make(self.root / "photo.png", "p")
        make(self.root / "report.pdf", "r")
        self.run_cli(str(self.root), "--by-date", "-q")
        self.assertFalse((self.root / "photo.png").exists())
        code, out, _ = self.run_cli(str(self.root), "--undo")
        self.assertEqual(code, 0)
        self.assertEqual((self.root / "photo.png").read_text(), "p")
        self.assertEqual((self.root / "report.pdf").read_text(), "r")
        self.assertFalse((self.root / "Images").exists())
        self.assertFalse((self.root / organizer.LOG_FILENAME).exists())
        self.assertIn("2 archivo(s)", out)

    def test_undo_without_log(self):
        code, _, err = self.run_cli(str(self.root), "--undo")
        self.assertEqual(code, 2)
        self.assertIn("Nothing to undo", err)

    def test_no_log(self):
        make(self.root / "photo.png")
        self.run_cli(str(self.root), "--no-log", "-q")
        self.assertFalse((self.root / organizer.LOG_FILENAME).exists())

    def test_missing_folder(self):
        code, _, err = self.run_cli(str(self.root / "nope"))
        self.assertEqual(code, 2)
        self.assertIn("Not a directory", err)

    def test_log_file_is_not_organized(self):
        make(self.root / "a.png")
        self.run_cli(str(self.root), "-q")
        make(self.root / "b.png")
        self.run_cli(str(self.root), "-q")
        self.assertTrue((self.root / organizer.LOG_FILENAME).exists())
        history = json.loads((self.root / organizer.LOG_FILENAME).read_text(encoding="utf-8"))
        self.assertEqual(len(history), 2)


if __name__ == "__main__":
    unittest.main()
