"""Search history pagination: real Qt buttons, partial pages and async loading."""
import asyncio
import gc
import os
import unittest
from unittest.mock import AsyncMock, patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtWidgets import QApplication, QWidget
from PyQt5.QtCore import QCoreApplication, QEvent
from qasync import QEventLoop
from app.view.search_interface import GamesTab, SearchInterface
from app.lol.exceptions import SummonerGamesNotFound
from app.lol.history import sgp_history_rows


def records(begin, end, queue=420):
    return [{'gameId': i, 'queueId': queue} for i in range(begin, end)]


class Tab(QWidget):
    def __init__(self, game):
        super().__init__()
        self.gameId = game['gameId']


def ids(tabs, page=None):
    widget = tabs.stackWidget.widget(page or tabs.currentPageNum)
    return [item.widget().gameId for i in range(widget.layout().count())
            if (item := widget.layout().itemAt(i)).widget() is not None]


class HistoryPaginationTests(unittest.TestCase):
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
        self.mock_tab = patch('app.view.search_interface.GameTab', Tab)
        self.mock_tab.start()
        self.mock_detail = patch.object(SearchInterface, 'updateGameDetailView', new_callable=AsyncMock)
        self.mock_detail.start()
        self.widgets = []

    def tearDown(self):
        self.loop.run_until_complete(asyncio.sleep(.01))
        for widget in self.widgets:
            if isinstance(widget, SearchInterface):
                widget.puuid = 0
                if widget.gameLoadingTask: widget.gameLoadingTask.cancel()
            widget.close()
            widget.deleteLater()
        self.app.processEvents()
        self.mock_tab.stop()
        self.mock_detail.stop()
        self.widgets.clear()
        gc.collect()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def tabs(self):
        tabs = GamesTab()
        self.widgets.append(tabs)
        return tabs

    def search(self):
        page = SearchInterface()
        self.widgets.append(page)
        return page

    def test_actual_buttons_stop_at_boundaries_and_do_not_duplicate_first_page(self):
        tabs = self.tabs()
        tabs.updateQueueIdMap(records(0, 25))
        tabs.showTheFirstPage()
        self.assertEqual(ids(tabs), list(range(10)))
        count = tabs.stackWidget.count()
        tabs.showTheFirstPage()
        self.assertEqual(tabs.stackWidget.count(), count)
        tabs.nextButton.click()
        self.assertEqual(ids(tabs), list(range(10, 20)))
        tabs.nextButton.click()
        self.assertEqual(ids(tabs), list(range(20, 25)))
        tabs.nextButton.click()
        self.assertEqual(tabs.currentPageNum, 3)
        tabs.prevButton.click(); tabs.prevButton.click(); tabs.prevButton.click()
        self.assertEqual(tabs.currentPageNum, 1)

    def test_partial_pages_are_filled_before_next_page_without_losing_selection(self):
        tabs = self.tabs()
        tabs.updateQueueIdMap(records(0, 8))
        tabs.showTheFirstPage()
        tabs.currentTabSelected = tabs.stackWidget.widget(1).layout().itemAt(5).widget()
        tabs.updateQueueIdMap(records(8, 15))
        self.assertEqual(ids(tabs), list(range(10)))
        self.assertEqual(tabs.currentTabSelected.gameId, 5)
        tabs.nextButton.click()
        self.assertEqual(ids(tabs), list(range(10, 15)))
        tabs.updateQueueIdMap(records(14, 24))
        self.assertEqual(ids(tabs), list(range(10, 20)))
        self.assertEqual(len(tabs.games), 24)
        tabs.nextButton.click()
        self.assertEqual(ids(tabs), list(range(20, 24)))

    def test_small_and_empty_filters_finish_without_waiting_for_ten_games(self):
        page = self.search()
        tabs = page.gamesView.gamesTab
        tabs.updateQueueIdMap(records(1, 4))
        page.filterComboBox.setCurrentIndex(3)
        self.assertEqual(ids(tabs), [1, 2, 3])
        self.assertEqual(page.gamesView.stackWidget.currentIndex(), 1)
        page.filterComboBox.setCurrentIndex(2)
        self.assertEqual(tabs.currentPageNum, 0)
        self.assertEqual(page.gamesView.stackWidget.currentIndex(), 1)
        self.assertFalse(tabs.nextButton.isEnabled())
        page.filterComboBox.setCurrentIndex(3)
        self.assertEqual(ids(tabs), [1, 2, 3])

    def test_filter_updates_when_background_data_arrives_or_ends(self):
        page = self.search()
        page.puuid, page._historyLoading = 'target', True
        page.filterComboBox.setCurrentIndex(2)
        self.assertEqual(page.gamesView.stackWidget.currentIndex(), 0)
        page.gamesView.gamesTab.updateQueueIdMap(records(0, 3, queue=450))
        page._refreshFilteredGames()
        self.assertEqual(page.gamesView.stackWidget.currentIndex(), 1)
        self.assertEqual(ids(page.gamesView.gamesTab), [0, 1, 2])
        page.filterComboBox.setCurrentIndex(4)
        page._historyLoading = False
        page._refreshFilteredGames()
        self.assertEqual(page.gamesView.stackWidget.currentIndex(), 1)

    def test_capped_batches_advance_by_actual_length_and_keep_last_short_batch(self):
        page = self.search()
        page.searchLineEdit.setText('example')
        async def parse(rows): return rows
        async def run():
            with patch('app.view.search_interface.connector.getSummonerByName', AsyncMock(return_value={'puuid': 'target'})), \
                 patch('app.view.search_interface.connector.getSummonerGamesByPuuid', AsyncMock(return_value={'games': records(0, 7)})), \
                 patch('app.view.search_interface.connector.getSummonerGamesByPuuidSlowly', AsyncMock(side_effect=[{'games': records(7, 10)}, {'games': records(10, 15)}, {'games': []}])) as fetch, \
                 patch('app.view.search_interface.parseGamesDataConcurrently', side_effect=parse), \
                 patch.object(page, '_SearchInterface__addSearchHistroy'):
                self.assertTrue(await page.searchAndShowFirstPage())
                await page.gameLoadingTask
                self.assertEqual([c.args[1] for c in fetch.await_args_list], [7, 10, 15])
                self.assertEqual(ids(page.gamesView.gamesTab), list(range(10)))
                page.gamesView.gamesTab.nextButton.click()
                self.assertEqual(ids(page.gamesView.gamesTab), list(range(10, 15)))
                self.assertFalse(page._historyLoading)
        self.loop.run_until_complete(run())

    def test_background_failure_and_player_change_do_not_leave_spinner_or_stale_rows(self):
        page = self.search()
        async def run():
            page.puuid, page._historyLoading = 'old', True
            with patch('app.view.search_interface.connector.getSummonerGamesByPuuidSlowly', AsyncMock(side_effect=SummonerGamesNotFound())):
                await page._SearchInterface__loadGames('old')
                self.assertFalse(page._historyLoading)
                self.assertEqual(page.gamesView.stackWidget.currentIndex(), 1)
            async def changed(*args):
                page.puuid = 'new'
                return {'games': records(50, 60)}
            with patch('app.view.search_interface.connector.getSummonerGamesByPuuidSlowly', side_effect=changed):
                page.puuid = 'old'
                await page._SearchInterface__loadGames('old')
                self.assertEqual(page.gamesView.gamesTab.games, [])
        self.loop.run_until_complete(run())

    def test_clear_removes_stale_buttons_and_empty_selection_is_safe(self):
        tabs = self.tabs()
        tabs.updateQueueIdMap(records(0, 25))
        tabs.showTheFirstPage()
        tabs.nextButton.click()
        tabs.clear()
        self.assertFalse(tabs.nextButton.isEnabled())
        self.assertFalse(tabs.prevButton.isEnabled())
        self.assertFalse(tabs.showTheFirstPage())
        tabs.clickFirstTab()
        self.assertEqual(tabs.stackWidget.count(), 1)

    def test_tencent_search_uses_sgp_offsets_instead_of_repeated_lcu_page(self):
        page = self.search()
        page.searchLineEdit.setText('example')
        def sgp_rows(begin, end):
            return {'games': [{'json': {'gameId': i, 'queueId': 420,
                'participants': [{'puuid': 'other', 'kills': 999},
                                 {'puuid': 'target', 'kills': i}]}}
                for i in range(begin, min(end + 1, 55))]}
        async def fetch(puuid, begin, end): return sgp_rows(begin, end)
        async def parse(rows): return rows
        async def run():
            with patch('app.view.search_interface.connector.isInTencent', return_value=True), \
                 patch('app.view.search_interface.connector.sgpSess', object()), \
                 patch('app.view.search_interface.connector.getSummonerByName', AsyncMock(return_value={'puuid': 'target'})), \
                 patch('app.view.search_interface.connector.getSummonerGamesByPuuidViaSGP', side_effect=fetch) as sgp, \
                 patch('app.view.search_interface.connector.getSummonerGamesByPuuid', AsyncMock(return_value={'games': records(0, 10)})) as lcu, \
                 patch('app.view.search_interface.connector.getSummonerGamesByPuuidSlowly', AsyncMock(return_value={'games': records(0, 10)})) as slow, \
                 patch('app.view.search_interface.parseGamesDataConcurrently', side_effect=parse), \
                 patch.object(page, '_SearchInterface__addSearchHistroy'):
                self.assertTrue(await page.searchAndShowFirstPage())
                await page.gameLoadingTask
                tabs = page.gamesView.gamesTab
                for p in range(1, 6):
                    self.assertEqual(ids(tabs), list(range((p-1)*10, p*10)))
                    if p < 5: tabs.nextButton.click()
                self.assertEqual([c.args[1] for c in sgp.call_args_list], [0, 20, 30, 40, 50, 55])
                lcu.assert_not_awaited()
                slow.assert_not_awaited()
        self.loop.run_until_complete(run())

    def test_sgp_summary_selects_requested_player_and_preserves_kda_rune_and_lane(self):
        payload = {'games': [{'json': {'gameId': 123, 'participants': [
            {'puuid': 'other', 'kills': 99},
            {'puuid': 'target', 'kills': 7, 'deaths': 2, 'assists': 11,
             'lane': 'MIDDLE', 'role': 'SOLO',
             'perks': {'styles': [{'selections': [{'perk': 8112}]}]}}]}}]}
        row = sgp_history_rows(payload, 'target')[0]
        self.assertEqual(row['participants'][0]['stats']['kills'], 7)
        self.assertEqual(row['participants'][0]['stats']['perk0'], 8112)
        self.assertEqual(row['participants'][0]['timeline']['lane'], 'MIDDLE')
        self.assertEqual(len(payload['games'][0]['json']['participants']), 2)
        with self.assertRaises(ValueError): sgp_history_rows(payload, 'missing')
