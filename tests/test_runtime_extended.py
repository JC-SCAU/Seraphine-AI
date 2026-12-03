"""Extended GuideRuntime coverage: phase resets, OCR, references and draft wiring."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication  # noqa: E402
from qasync import QEventLoop  # noqa: E402
from app.ai.guide import bundled_data  # noqa: E402
from app.ai.guide_runtime import GuideRuntime  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class Transport:
    async def lcu(self, path):
        return None

    async def live(self):
        return None

    async def close(self):
        pass


class Store:
    def __init__(self, data):
        self.data = data
        self.refreshed = None

    def load(self):
        return self.data

    def refresh(self):
        return self.refreshed


class RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.loop = QEventLoop(cls.app)
        asyncio.set_event_loop(cls.loop)

    @classmethod
    def tearDownClass(cls):
        cls.loop.close()

    def runtime(self, store=None):
        return GuideRuntime(bundled_data()["champions"], Transport(),
                            store=store or Store(bundled_data()))

    def test_phase_change_resets_ocr_draft_and_epoch(self):
        runtime = self.runtime()
        runtime.stopped = True  # avoid background polling during the unit test
        runtime.tracker.context.phase = "ChampSelect"
        runtime.tracker.context.champion = "103"
        runtime.tracker.context.offered = ["a"]
        runtime.draft_input = {"ally": []}
        updates = []
        runtime.contextChanged.connect(updates.append)
        runtime.on_phase("EndOfGame")
        self.assertEqual(runtime.epoch, 1)
        self.assertIsNone(runtime.tracker.context.champion)
        self.assertEqual(runtime.tracker.context.offered, [])
        self.assertIsNone(runtime.draft_input)
        self.assertEqual(updates[-1]["phase"], "EndOfGame")
        self.assertEqual(runtime.stabilizer.feed(["a"]), [])
        runtime.on_phase("InProgress")
        self.assertEqual(runtime.tracker.context.phase, "InProgress")

    def test_champ_select_delete_preserves_roster_but_clears_offers(self):
        runtime = self.runtime()
        runtime.stopped = True
        runtime.tracker.context.offered = ["a"]
        runtime.tracker.context.enemies = ["238"]
        runtime.on_champ_select({"eventType": "Delete"})
        self.assertEqual(runtime.tracker.context.offered, [])
        self.assertEqual(runtime.tracker.context.enemies, ["238"])

    def test_disconnect_clears_only_when_live_data_is_stale(self):
        runtime = self.runtime()
        runtime.stopped = True
        runtime.tracker.context.live = True
        runtime.tracker.context.champion = "103"
        runtime.on_disconnect()
        self.assertEqual(runtime.tracker.context.champion, "103")
        runtime.tracker.context.live = False
        runtime.on_disconnect()
        self.assertIsNone(runtime.tracker.context.champion)

    def test_read_cards_requires_confirmation_and_rejects_stale_epoch(self):
        runtime = self.runtime()

        async def scenario():
            runtime.tracker.context.live = True
            runtime.tracker.context.mode = "mayhem"
            lines = [{"text": name, "rect": {"x": 100 + i * 300, "y": 300, "width": 100, "height": 30}}
                     for i, name in enumerate(("A", "B", "C"))]
            with patch("app.ai.guide_runtime.read_game_cards", return_value={"lines": lines, "width": 1200, "height": 720}), \
                 patch("app.ai.guide_runtime.extract_offers", return_value=["a", "b", "c"]) as extract:
                await runtime.read_cards(b"png", runtime.epoch)
                self.assertEqual(runtime.tracker.context.offered, [])
                self.assertEqual(runtime.ocr_status, "waiting")
                await runtime.read_cards(b"png", runtime.epoch)
                self.assertEqual(runtime.tracker.context.offered, ["a", "b", "c"])
                self.assertEqual(runtime.ocr_status, "ready")
                self.assertEqual(extract.call_args.args[0], lines)
                with patch("app.ai.guide_runtime.extract_offers", return_value=["x", "y", "z"]):
                    await runtime.read_cards(b"png", runtime.epoch + 1)
                self.assertEqual(runtime.tracker.context.offered, ["a", "b", "c"])
            with patch("app.ai.guide_runtime.read_game_cards", side_effect=OSError("ocr")):
                await runtime.read_cards(b"png", runtime.epoch)
            self.assertEqual(runtime.ocr_status, "unavailable")

        self.loop.run_until_complete(scenario())

    def test_mayhem_statistics_requests_are_throttled(self):
        runtime = self.runtime()
        runtime.started = True
        data = {"patch": "16.23.1", "dataDate": "2026-12-01", "champion": {"id": 63}, "pools": []}
        events = []
        runtime.mayhemStatisticsReady.connect(events.append)

        async def scenario():
            with patch("app.ai.mayhem_statistics.MayhemStatistics.load", return_value=data) as load:
                runtime.request_mayhem_statistics("63", "16.23.1")
                await runtime.mayhem_task
                self.assertEqual(load.call_count, 1)
                self.assertEqual(events[0]["champion"], "63")
                runtime.request_mayhem_statistics("63", "16.23.1")
                if runtime.mayhem_task and not runtime.mayhem_task.done():
                    await runtime.mayhem_task
                self.assertEqual(load.call_count, 1)

        self.loop.run_until_complete(scenario())

    def test_reference_refresh_publishes_new_snapshot(self):
        updated = bundled_data()
        store = Store(bundled_data())
        store.refreshed = updated
        runtime = self.runtime(store)
        events = []
        runtime.referencesChanged.connect(events.append)

        async def scenario():
            await runtime.refresh_references()
            self.assertEqual(len(events), 1)
            self.assertIs(runtime.references, updated)
            self.assertIs(runtime.tracker.champions, updated["champions"])
            store.refreshed = None
            await runtime.refresh_references()
            self.assertEqual(len(events), 1)

        self.loop.run_until_complete(scenario())

    def test_statistics_refresh_uses_cache_and_reports_failures(self):
        runtime = self.runtime()

        async def scenario():
            with tempfile.TemporaryDirectory() as folder:
                cache = Path(folder)
                current, full = cache / "current-patch.json", cache / "30-days.json"
                current.write_text("{}", encoding="utf-8")
                full.write_text("{}", encoding="utf-8")

                class Service:
                    def __init__(self):
                        self.cache = cache

                    def download(self):
                        return [str(current), str(full)]

                paths, statuses = [], []
                runtime.statisticsReady.connect(paths.append)
                runtime.draftStatus.connect(statuses.append)
                with patch("app.ai.service.DraftService", Service):
                    await runtime.refresh_statistics()
                self.assertEqual(paths[0], [str(current), str(full)])
                current.unlink()
                full.unlink()
                (cache / "last-auto-success.json").unlink(missing_ok=True)

                class Failing(Service):
                    def download(self):
                        raise OSError("offline")

                with patch("app.ai.service.DraftService", Failing):
                    await runtime.refresh_statistics()
                self.assertTrue(any("统计更新失败" in text for text in statuses))

        self.loop.run_until_complete(scenario())

    def test_draft_request_applies_manual_role_without_mutating_input(self):
        runtime = self.runtime()
        runtime.draft_input = {"ally": [{"role": 2, "championKey": "103"}], "bans": []}
        self.assertEqual(runtime.draft_request(), runtime.draft_input)
        runtime.draft_role = 2
        request = runtime.draft_request()
        self.assertEqual(request["role"], 2)
        self.assertTrue(request["replaceRole"])
        runtime.draft_role = 1
        self.assertFalse(runtime.draft_request()["replaceRole"])
        self.assertNotIn("role", runtime.draft_input)


if __name__ == "__main__":
    unittest.main()
