"""OCR guards and bundled-first reference snapshots."""
import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.ai.augment_ocr import compact, extract_offers, read_game_cards
from app.ai.reference_store import ReferenceStore, version_key
from app.ai.guide import bundled_data


class OcrTests(unittest.TestCase):
    def augments(self):
        return {
            "a": {"id": "a", "name": "珠光护手", "pools": ["KIWI"], "retiredPatch": None},
            "b": {"id": "b", "name": "炼狱导管", "pools": ["KIWI"], "retiredPatch": None},
            "c": {"id": "c", "name": "万用瞄准镜", "pools": ["KIWI"], "retiredPatch": None},
            "d": {"id": "d", "name": "旧强化", "pools": ["KIWI"], "retiredPatch": "26.01"},
            "e": {"id": "e", "name": "其他模式", "pools": ["OTHER"], "retiredPatch": None},
        }

    def lines(self, texts, count=3):
        return [{"text": text, "rect": {"x": 140 + index * 320, "y": 300, "width": 120, "height": 30}}
                for index, text in enumerate(texts[:count])]

    def test_compact_normalizes_case_and_punctuation(self):
        self.assertEqual(compact(" 珠 光-护手！ "), "珠光护手")
        self.assertEqual(compact("SpellCrit!"), "spellcrit")

    def test_extract_accepts_four_cards_and_fuzzy_glyph_only_when_unique(self):
        self.assertEqual(extract_offers(self.lines(["珠光护手", "炼狱导管", "万用瞄隹镜", "珠光护手"], count=4), 1400, 720, self.augments()), [])
        self.assertEqual(extract_offers(self.lines(["珠光护手", "炼狱导管", "万用瞄隹镜"]), 1200, 720, self.augments()),
                         ["a", "b", "c"])
        self.assertEqual(extract_offers(self.lines(["旧强化", "炼狱导管", "万用瞄隹镜"]), 1200, 720, self.augments()), [])
        self.assertEqual(extract_offers(self.lines(["其他模式", "炼狱导管", "万用瞄隹镜"]), 1200, 720, self.augments()), [])
        self.assertEqual(extract_offers(self.lines(["珠光护手", "炼狱导管", "万用瞄隹镜"]), 0, 720, self.augments()), [])

    def test_read_game_cards_runs_local_powershell_and_reports_failures(self):
        success = MagicMock(returncode=0, stdout=json.dumps({"lines": [], "width": 1200, "height": 720}))
        with patch("app.ai.augment_ocr.subprocess.run", return_value=success) as run:
            self.assertEqual(read_game_cards(b"png")["width"], 1200)
            command = run.call_args.args[0]
            self.assertIn("powershell.exe", command[0])
            self.assertIn("-NoProfile", command)
        self.assertIsNone(read_game_cards(None))
        failure = MagicMock(returncode=1, stdout="")
        with patch("app.ai.augment_ocr.subprocess.run", return_value=failure):
            with self.assertRaises(RuntimeError):
                read_game_cards(b"png")


class ReferenceTests(unittest.TestCase):
    def write_snapshot(self, root, data):
        destination = root / "snapshot"
        destination.mkdir(parents=True, exist_ok=True)
        for name, value in data.items():
            (destination / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
        (root / "current.json").write_text(json.dumps({"folder": "snapshot"}), encoding="utf-8")
        return destination

    def test_version_key_ignores_non_numeric_versions(self):
        self.assertEqual(version_key("16.23.1"), (16, 23, 1))
        self.assertEqual(version_key("bad.version"), ())

    def test_read_folder_rejects_incomplete_or_mismatched_snapshots(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = copy.deepcopy(bundled_data())
            destination = self.write_snapshot(root / "ok", data)
            self.assertEqual(len(ReferenceStore.read_folder(destination)["champions"]), 173)
            broken = copy.deepcopy(data)
            broken["manifest"]["counts"]["champions"] = 1
            destination = self.write_snapshot(root / "mismatch", broken)
            with self.assertRaises(ValueError):
                ReferenceStore.read_folder(destination)
            broken = copy.deepcopy(data)
            broken["mayhem"]["augments"] = {}
            destination = self.write_snapshot(root / "empty", broken)
            with self.assertRaises(ValueError):
                ReferenceStore.read_folder(destination)

    def test_load_prefers_bundled_for_older_or_corrupt_snapshots(self):
        bundled = bundled_data()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = ReferenceStore(root)
            self.assertIs(store.load()["manifest"], bundled["manifest"])
            older = copy.deepcopy(bundled)
            older["manifest"]["contentVersion"] = bundled["manifest"]["contentVersion"] - 1
            self.write_snapshot(root, older)
            self.assertIs(store.load()["manifest"], bundled["manifest"])
            older = copy.deepcopy(bundled)
            older["manifest"]["ddragonVersion"] = "1.2.3"
            self.write_snapshot(root, older)
            self.assertIs(store.load()["manifest"], bundled["manifest"])

    def test_load_backfills_inventory_from_bundled_when_cache_lacks_it(self):
        data = copy.deepcopy(bundled_data())
        data.pop("inventory", None)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.write_snapshot(root, data)
            loaded = ReferenceStore(root).load()
            self.assertEqual(loaded["inventory"], bundled_data()["inventory"])

    def test_refresh_skips_recent_check_and_rejects_older_patch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            root.mkdir(parents=True, exist_ok=True)
            (root / "last-check.json").write_text(json.dumps({"time": time.time()}), encoding="utf-8")
            builder = MagicMock()
            self.assertIsNone(ReferenceStore(root).refresh(builder=builder))
            builder.assert_not_called()
            (root / "last-check.json").write_text(json.dumps({"time": time.time() - 90000}), encoding="utf-8")
            older = copy.deepcopy(bundled_data())
            older["manifest"]["ddragonVersion"] = "1.2.3"

            def build(_raw, destination, refresh):
                destination.mkdir(parents=True, exist_ok=True)
                for name, value in older.items():
                    (destination / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")

            self.assertIsNone(ReferenceStore(root).refresh(force=True, builder=build))
            self.assertFalse((root / "current.json").exists())


if __name__ == "__main__":
    unittest.main()
