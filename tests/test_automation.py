import copy
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import patch, MagicMock
import os
from app.ai.game_context import GameTracker, detect_mode
from app.ai.guide import bundled_data, GuideService
from app.ai.augment_ocr import extract_offers, OfferStabilizer, capture_game_png
from app.ai.reference_store import ReferenceStore
from app.ai.guide_runtime import GuideRuntime


def flow(mode="CLASSIC", queue=420, game_id=10):
    return {"phase": "ChampSelect", "gameData": {"gameId": game_id, "queue": {"id": queue, "gameMode": mode}}}


def select(role="middle"):
    return {"localPlayerCellId": 4,
            "myTeam": [{"cellId": 0, "championId": 266, "assignedPosition": "top"},
                       {"cellId": 4, "championId": 103, "assignedPosition": role}],
            "theirTeam": [{"cellId": 1, "championId": 238, "assignedPosition": "middle"}]}


def live(champion="Ahri", gold=2100):
    return {"activePlayer": {"riotId": "private#test", "currentGold": gold, "level": 11},
            "allPlayers": [{"riotId": "other#test", "championName": "Aatrox", "team": "ORDER", "position": "TOP", "items": []},
                           {"riotId": "private#test", "championName": champion, "team": "ORDER", "position": "MIDDLE",
                            "items": [{"itemID": 3040, "slot": 0}, {"itemID": 1052, "slot": 1}, {"itemID": 3340, "slot": 6}]},
                           {"riotId": "enemy#test", "championName": "Zed", "team": "CHAOS", "position": "MIDDLE"}],
            "gameData": {"gameMode": "CLASSIC", "gameTime": 1000}}


class ContextTests(unittest.TestCase):
    def tracker(self):
        return GameTracker(bundled_data()["champions"])

    def test_mode_distinguishes_sr_aram_mayhem_and_classic(self):
        self.assertEqual(detect_mode(flow()), "sr")
        self.assertEqual(detect_mode(flow("ARAM", 450)), "aram")
        self.assertEqual(detect_mode(flow("ARAM", 2400)), "mayhem")
        self.assertEqual(detect_mode(flow("KIWI_JADE", 2400)), "mayhem_classic")
        self.assertIsNone(detect_mode(flow("CHERRY", 1700)))

    def test_local_cell_not_first_player_and_unknown_role_not_guessed(self):
        tracker = self.tracker()
        ctx = tracker.from_champ_select(select())
        self.assertEqual((ctx.champion, ctx.role), ("103", 2))
        self.assertEqual(tracker.from_champ_select(select("")).role, None)
        missing = select(); missing.pop("localPlayerCellId")
        self.assertIsNone(tracker.from_champ_select(missing).champion)

    def test_live_identity_inventory_gold_and_time_are_automatic(self):
        tracker = self.tracker()
        self.assertTrue(tracker.from_live(live(), 100))
        ctx = tracker.context
        self.assertEqual((ctx.champion, ctx.role, ctx.gold, ctx.level), ("103", 2, 2100, 11))
        self.assertEqual(ctx.owned, ["3040", "1052"])
        self.assertEqual(ctx.enemies, ["238"])
        self.assertEqual(ctx.game_time, 1000)
        self.assertNotIn("private#test", json.dumps(tracker.snapshot()))
        result = GuideService().analyze(ctx.champion, ctx.enemies, owned=ctx.owned)
        self.assertTrue(result["items"]["candidates"])
        self.assertNotIn("3003", [i["id"] for i in result["items"]["candidates"]])

    def test_precise_lcu_mode_wins_over_generic_live_mode(self):
        tracker = self.tracker()
        tracker.from_gameflow(flow("KIWI_JADE", 2400))
        tracker.from_live(live(), 100)
        self.assertEqual(tracker.context.mode, "mayhem_classic")
        tracker.from_gameflow(flow("CHERRY", 1700, 11))
        tracker.from_live(live(), 105)
        self.assertIsNone(tracker.context.mode)

    def test_stale_connection_and_new_match_clear_live_numbers(self):
        tracker = self.tracker()
        tracker.from_live(live(), 100)
        tracker.expire_live(111)
        self.assertIsNone(tracker.context.gold)
        self.assertFalse(tracker.context.inventory_known)
        tracker.on_phase("Lobby")
        self.assertIsNone(tracker.context.champion)
        self.assertIsNone(tracker.context.mode)
        tracker.from_gameflow(flow(game_id=1))
        tracker.from_live(live(), 120)
        tracker.from_gameflow(flow(game_id=2))
        self.assertIsNone(tracker.context.gold)


class OcrTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows game capture guards")
    def test_capture_stops_when_background_covered_or_focus_changes(self):
        with ExitStack() as stack:
            stack.enter_context(patch("win32gui.EnumWindows", side_effect=lambda callback, argument: callback(100, argument)))
            stack.enter_context(patch("win32gui.IsWindowVisible", return_value=True))
            stack.enter_context(patch("win32gui.IsIconic", return_value=False))
            stack.enter_context(patch("win32gui.GetClientRect", return_value=(0, 0, 1200, 720)))
            stack.enter_context(patch("win32gui.ClientToScreen", return_value=(0, 0)))
            stack.enter_context(patch("win32process.GetWindowThreadProcessId", return_value=(1, 2)))
            process = MagicMock(); process.name.return_value = "League of Legends.exe"
            stack.enter_context(patch("psutil.Process", return_value=process))
            foreground = stack.enter_context(patch("win32gui.GetForegroundWindow", return_value=999))
            self.assertIsNone(capture_game_png())
            foreground.return_value = 100
            stack.enter_context(patch("win32gui.WindowFromPoint", return_value=999))
            ancestor = stack.enter_context(patch("win32gui.GetAncestor", return_value=999))
            self.assertIsNone(capture_game_png())
            ancestor.return_value = 100
            screen = MagicMock(); screen.grabWindow.return_value.isNull.return_value = False
            stack.enter_context(patch("PyQt5.QtWidgets.QApplication.screenAt", return_value=screen))
            foreground.side_effect = [100, 999]
            self.assertIsNone(capture_game_png())

    def lines(self, names, horizontal=True):
        return [{"text": name, "rect": {"x": 150 + index * 350 if horizontal else 150,
                "y": 300 if horizontal else 150 + index * 120, "width": 120, "height": 30}}
                for index, name in enumerate(names)]

    def test_only_full_aligned_rows_and_unique_names_are_accepted(self):
        augments = bundled_data()["mayhem"]["augments"]
        names = ["炼 狱 导 管", "珠光护手", "万用瞄隹镜"]
        self.assertEqual(extract_offers(self.lines(names), 1200, 720, augments),
                         ["infernal_conduit", "jeweled_gauntlet", "scoped_weapons"])
        self.assertEqual(extract_offers(self.lines(names, False), 1200, 720, augments), [])
        self.assertEqual(extract_offers(self.lines(names[:2]), 1200, 720, augments), [])
        self.assertEqual(extract_offers(self.lines([names[0]] * 3), 1200, 720, augments), [])

    def test_two_frame_confirmation_and_three_miss_expiry(self):
        detector = OfferStabilizer()
        offers = ["a", "b", "c"]
        self.assertEqual(detector.feed(offers), [])
        self.assertEqual(detector.feed(offers), offers)
        self.assertEqual(detector.feed([]), offers)
        self.assertEqual(detector.feed([]), offers)
        self.assertEqual(detector.feed([]), [])


class ReferenceTests(unittest.TestCase):
    def test_bundled_first_atomic_refresh_and_bad_cache_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            store = ReferenceStore(folder)
            self.assertEqual(len(store.load()["champions"]), 173)
            data = bundled_data()
            def builder(raw, destination, refresh):
                destination.mkdir(parents=True)
                for name, value in data.items():
                    (destination / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")
            refreshed = store.refresh(force=True, builder=builder)
            self.assertIsNotNone(refreshed)
            original = (store.root / "current.json").read_text()
            def broken(*args, **kwargs):
                raise OSError("offline")
            with self.assertRaises(OSError):
                store.refresh(force=True, builder=broken)
            self.assertEqual((store.root / "current.json").read_text(), original)
            self.assertEqual(len(store.load()["champions"]), 173)
            (store.root / "current.json").write_text('{"folder":"../../outside"}')
            self.assertEqual(len(store.load()["champions"]), 173)


class FakeTransport:
    def __init__(self):
        self.flow = flow()
        self.live_data = None
        self.select = select()
        self.closed = False
    async def lcu(self, path):
        return {"/lol-summoner/v1/current-summoner": {"summonerId": 42},
                "/lol-gameflow/v1/session": self.flow, "/lol-champ-select/v1/session": self.select}.get(path)
    async def live(self):
        return self.live_data
    async def close(self):
        self.closed = True


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_mid_select_enter_game_purchase_and_change_modes(self):
        transport = FakeTransport()
        runtime = GuideRuntime(bundled_data()["champions"], transport)
        runtime.ocr_enabled = False
        updates = []
        runtime.contextChanged.connect(updates.append)
        await runtime.poll()
        self.assertEqual((updates[-1]["mode"], updates[-1]["role"], updates[-1]["champion"]), ("sr", 2, "103"))
        transport.flow = {**flow(), "phase": "InProgress"}
        transport.live_data = live(gold=2000)
        await runtime.poll()
        self.assertEqual(updates[-1]["gold"], 2000)
        transport.live_data = live(gold=500)
        await runtime.poll()
        self.assertEqual(updates[-1]["gold"], 500)
        transport.flow = {**flow("KIWI_JADE", 2400, 11), "phase": "InProgress"}
        transport.live_data = live("Brand", 3000)
        await runtime.poll()
        self.assertEqual((updates[-1]["mode"], updates[-1]["champion"]), ("mayhem_classic", "63"))
        # The game process can briefly serve the old response after the LCU has ended the game.
        transport.flow = {**transport.flow, "phase": "EndOfGame"}
        await runtime.poll()
        self.assertIsNone(updates[-1]["champion"])
        self.assertIsNone(updates[-1]["gold"])
        await runtime.close()
        self.assertTrue(transport.closed)
