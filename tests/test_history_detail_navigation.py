"""Exercise real match rows and Qt page buttons all the way to detail rendering."""
import asyncio
import gc
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QCoreApplication, QEvent
from qasync import QEventLoop
from app.ai.guide import DATA
from app.view.search_interface import SearchInterface


def games():
    return [{'gameId': i, 'queueId': 420, 'championIcon': str(DATA / 'images/champions/103.png'),
             'name': '排位赛 单排', 'kills': i, 'deaths': 1, 'assists': 2,
             'shortTime': str(i), 'remake': False, 'win': bool(i % 2)} for i in range(1, 26)]


class HistoryDetailNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.loop = QEventLoop(cls.app)
        asyncio.set_event_loop(cls.loop)

    @classmethod
    def tearDownClass(cls):
        gc.collect()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        cls.loop.close()

    def setUp(self):
        self.page = SearchInterface()
        self.page.puuid = 'test-player'
        self.page.gamesView.gamesTab.updateQueueIdMap(games())
        self.page.gamesView.gamesTab.showTheFirstPage()
        self.page.resize(1100, 850)
        self.page.show()
        self.rendered = []
        self.page.gamesView.gameDetailView.updateGame = Mock(side_effect=lambda data: self.rendered.append(data['gameId']))

    def tearDown(self):
        self.loop.run_until_complete(asyncio.sleep(.01))
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()
        self.page = None
        gc.collect()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    async def wait_for(self, predicate):
        for _ in range(100):
            if predicate(): return
            await asyncio.sleep(.01)
        self.fail('match details did not follow the page selection')

    def test_next_and_previous_buttons_select_current_page_and_update_details(self):
        async def run():
            tabs = self.page.gamesView.gamesTab
            with patch('app.view.search_interface.connector.getGameDetailByGameId', AsyncMock(side_effect=lambda game_id: {'gameId': game_id})) as fetch, \
                 patch('app.view.search_interface.parseGameDetailData', AsyncMock(side_effect=lambda puuid, data: data)):
                tabs.clickFirstTab()
                await self.wait_for(lambda: self.rendered == [1])
                for button, expected in ((tabs.nextButton, 11), (tabs.nextButton, 21), (tabs.prevButton, 11), (tabs.prevButton, 1)):
                    button.click()
                    await self.wait_for(lambda: self.rendered[-1] == expected)
                    self.assertEqual(tabs.currentTabSelected.gameId, expected)
                    self.assertTrue(tabs.currentTabSelected.property('selected'))
                    self.assertEqual(fetch.await_args.args, (expected,))
                self.assertEqual(self.rendered, [1, 11, 21, 11, 1])
        self.loop.run_until_complete(run())

    def test_old_network_response_cannot_restore_previous_page_details(self):
        async def run():
            old = self.loop.create_future()
            started = asyncio.Event()
            async def fetch(game_id):
                if game_id == 1:
                    started.set()
                    return await old
                return {'gameId': game_id}
            with patch('app.view.search_interface.connector.getGameDetailByGameId', side_effect=fetch), \
                 patch('app.view.search_interface.parseGameDetailData', AsyncMock(side_effect=lambda puuid, data: data)):
                self.page.gamesView.gamesTab.clickFirstTab()
                await started.wait()
                self.page.gamesView.gamesTab.nextButton.click()
                await self.wait_for(lambda: self.rendered == [11])
                old.set_result({'gameId': 1})
                await asyncio.sleep(.05)
                self.assertEqual(self.rendered, [11])
                self.assertEqual(self.page.loadingGameId, 11)
        self.loop.run_until_complete(run())

    def test_old_parse_result_and_filter_switch_do_not_restore_stale_details(self):
        async def run():
            old = self.loop.create_future()
            parsing = asyncio.Event()
            async def parse(puuid, data):
                if data['gameId'] == 1:
                    parsing.set()
                    return await old
                return data
            with patch('app.view.search_interface.connector.getGameDetailByGameId', AsyncMock(side_effect=lambda game_id: {'gameId': game_id})), \
                 patch('app.view.search_interface.parseGameDetailData', side_effect=parse):
                self.page.gamesView.gamesTab.clickFirstTab()
                await parsing.wait()
                self.page.filterComboBox.setCurrentIndex(2)  # Empty ARAM filter.
                old.set_result({'gameId': 1})
                await asyncio.sleep(.05)
                self.assertEqual(self.rendered, [])
                self.assertEqual(self.page.gamesView.gamesTab.currentPageNum, 0)
        self.loop.run_until_complete(run())

    def test_rapid_page_changes_ignore_queued_clicks_from_hidden_pages(self):
        async def run():
            tabs = self.page.gamesView.gamesTab
            with patch('app.view.search_interface.connector.getGameDetailByGameId', AsyncMock(side_effect=lambda game_id: {'gameId': game_id})) as fetch, \
                 patch('app.view.search_interface.parseGameDetailData', AsyncMock(side_effect=lambda puuid, data: data)):
                tabs.nextButton.click()
                tabs.nextButton.click()
                await self.wait_for(lambda: self.rendered == [21])
                self.assertEqual([call.args[0] for call in fetch.await_args_list], [21])
        self.loop.run_until_complete(run())

    def test_rapid_round_trip_reloads_the_original_page_after_details_were_cleared(self):
        async def run():
            tabs = self.page.gamesView.gamesTab
            with patch('app.view.search_interface.connector.getGameDetailByGameId', AsyncMock(side_effect=lambda game_id: {'gameId': game_id})), \
                 patch('app.view.search_interface.parseGameDetailData', AsyncMock(side_effect=lambda puuid, data: data)):
                tabs.clickFirstTab()
                await self.wait_for(lambda: self.rendered == [1])
                tabs.nextButton.click()
                tabs.prevButton.click()
                await self.wait_for(lambda: self.rendered == [1, 1])
                self.assertEqual(tabs.currentTabSelected.gameId, 1)
        self.loop.run_until_complete(run())
