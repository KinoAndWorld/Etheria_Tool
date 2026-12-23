from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile
import json

from etheria_tool.diagnostics import export_bundle


class SupportBundleTests(unittest.TestCase):
    def test_scope_redaction_and_screenshot_opt_in(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for i in range(4):
                run = folder / f"20261223-00000{i}-123456"
                run.mkdir()
                (run / "run.log").write_text(r"C:\Users\Someone\file token=private", encoding="utf8")
                (run / "worker.log").write_text("识别失败", encoding="utf8")
                (run / "last.jpg").write_bytes(b"x")
                (run / "notes.txt").write_text("private")
                for k in range(6):
                    (run / f"step-{k:03}.jpg").write_bytes(b"x")
            (folder / "campaign.sqlite3").write_bytes(b"private")
            (folder / "preferences.ini").write_bytes(b"private")
            archive = folder / "report.zip"
            export_bundle(archive, folder, notes="卡在结算", live={"冠军预言家":"abc"})
            with zipfile.ZipFile(archive) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(json.loads(z.read("environment.json"))["runs"]),3)
                self.assertEqual(z.read("问题描述.txt").decode(),"卡在结算")
                self.assertEqual(z.read("界面/冠军预言家.txt"),b"abc")
                self.assertEqual(len(z.namelist()),9)
                self.assertFalse(any(n.endswith((".jpg",".sqlite3",".ini")) for n in z.namelist()))
                self.assertFalse(any("Someone" in z.read(n).decode() or "private" in z.read(n).decode()
                                     for n in z.namelist()))
            export_bundle(archive, folder, images=True,limit=1)
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(len([n for n in z.namelist() if n.endswith(".jpg")]),3)
                self.assertIn(run.name+"/last.jpg",z.namelist())

    def test_clean_install(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp)/"report.zip"
            export_bundle(output,Path(tmp)/"missing")
            with zipfile.ZipFile(output) as z:
                self.assertEqual(json.loads(z.read("environment.json"))["runs"],[])
