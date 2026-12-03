"""Qt-level review page regression: match switching through the real signal."""
import asyncio
import os
from copy import deepcopy
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication  # noqa: E402
from qasync import QEventLoop  # noqa: E402
from app.ai.review import demo_game  # noqa: E402
from app.view.ai_interface import AiInterface  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def game(game_id, duration=1800, identity=True):
    data = demo_game()
    data["gameId"] = game_id
    data["gameDuration"] = duration
    if identity:
        data["participantIdentities"] = [{"participantId": 1, "player": {"puuid": "local"}}]
    else:
        data.pop("participantIdentities", None)
    return data


def summary(data):
    result = deepcopy(data)
    result["participants"] = result["participants"][:1]
    return result


class FakeTransport:
    def __init__(self, games, summaries=None):
        self.games = games
        self.summaries = summaries or [summary(row) for row in games]

    async def lcu(self, path):
        if path == "/lol-summoner/v1/current-summoner":
            return {"puuid": "local"}
        if "/matches?" in path:
            return {"games": {"games": self.summaries}}
        for row in self.games:
            if path.endswith("/" + str(row["gameId"])):
                return row
        return None


class ReviewUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.loop = QEventLoop(cls.app)
        asyncio.set_event_loop(cls.loop)

    @classmethod
    def tearDownClass(cls):
        cls.loop.close()

    def test_switching_matches_and_fallback_identity(self):
        first = game("FIRST", 1800)
        # The second detail intentionally omits identities; the unique champion
        # id in its history summary must identify the local player.
        second = game("SECOND", 2400, identity=False)
        broken = game("BROKEN", 3000, identity=False)
        broken_summary = summary(broken)  # summary still points at the original champion
        broken["participants"][0]["championId"] = 999
        aram = game("ARAM", 1800)
        aram["queueId"] = 450
        page = AiInterface(transport=FakeTransport(
            [first, second, broken, aram],
            summaries=[summary(first), summary(second), broken_summary, summary(aram)]))

        async def scenario():
            await page.review_latest()
            self.assertEqual(page.context["duration"], 1800)
            self.assertEqual(page.matches.count(), 3)
            self.assertTrue(all(("单/双排" in page.matches.itemText(i) or "灵活排位" in page.matches.itemText(i))
                                for i in range(page.matches.count())))
            self.assertTrue(any("中单" in page.matches.itemText(i) for i in range(page.matches.count())))

            page.matches.setCurrentIndex(1)
            await asyncio.sleep(.05)
            self.assertEqual(page.context["duration"], 2400)
            self.assertIn("复盘已更新", page.status.text())
            self.assertTrue(page.export_button.isEnabled())

            good = page.context
            page.matches.setCurrentIndex(2)
            await asyncio.sleep(.05)
            self.assertIn("本局暂不可用", page.status.text())
            self.assertTrue(page.export_button.isEnabled())
            self.assertIs(page.context, good)
            page.close()

        self.loop.run_until_complete(scenario())


if __name__ == "__main__":
    unittest.main()
