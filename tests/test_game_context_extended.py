"""Local client normalization: identity, live data and augment fields."""
import unittest

from app.ai.game_context import GameTracker, detect_mode, known_augment_ids, position
from app.ai.guide import bundled_data


def live_data():
    return {"activePlayer": {"riotId": "me#123", "currentGold": 1234.9, "level": 99,
                             "augmentChoices": [{"augmentId": 1045}, {"id": "0"}, "1047"],
                             "augments": [{"augmentId": 1045}]},
            "allPlayers": [
                {"riotId": "me#123", "championName": "Ahri", "team": "ORDER", "position": "MIDDLE",
                 "items": [{"itemID": 6655, "slot": 0}, {"itemID": 3340, "slot": 6}, {"itemID": 0, "slot": 1}]},
                {"riotId": "ally#1", "championName": "Aatrox", "team": "ORDER", "position": "TOP"},
                {"riotId": "foe#1", "championName": "Zed", "team": "CHAOS", "position": "MIDDLE"}],
            "gameData": {"gameMode": "CLASSIC", "gameTime": 543.7}}


class ContextExtendedTests(unittest.TestCase):
    def setUp(self):
        self.tracker = GameTracker(bundled_data()["champions"])

    def test_position_and_mode_fallbacks(self):
        self.assertEqual(position("adc"), 3)
        self.assertEqual(position("utility"), 4)
        self.assertIsNone(position(""))
        self.assertEqual(detect_mode({"map": {"id": 11}}), "sr")
        self.assertEqual(detect_mode({"map": {"id": 12}}), "aram")
        self.assertIsNone(detect_mode({}))

    def test_known_augment_ids_only_accepts_explicit_nonzero_fields(self):
        self.assertEqual(known_augment_ids([{"augmentId": 1045}, {"id": "1048"}, {"id": 0}, "1047", None]),
                         ["1045", "1048", "1047"])
        self.assertEqual(known_augment_ids("not-a-list"), [])

    def test_gameflow_identifies_own_team_by_summoner_id(self):
        self.tracker.set_summoner({"summonerId": 42})
        flow = {"phase": "InProgress", "gameData": {"gameId": 55, "queue": {"id": 420, "gameMode": "CLASSIC"},
            "teamOne": [{"puuid": "x", "championId": 103, "selectedPosition": "MIDDLE"}],
            "teamTwo": [{"summonerId": 42, "championId": 266, "selectedPosition": "TOP"}]}}
        ctx = self.tracker.from_gameflow(flow)
        self.assertEqual(ctx.champion, "266")
        self.assertEqual(ctx.role, 0)
        self.assertEqual(ctx.allies, ["266"])
        self.assertEqual(ctx.enemies, ["103"])

    def test_champion_key_normalizes_live_names_and_rejects_ambiguity(self):
        self.assertEqual(self.tracker.champion_key({"championId": 103}), "103")
        self.assertEqual(self.tracker.champion_key({"championName": "game_character_displayname_Ahri"}), "103")
        self.assertIsNone(self.tracker.champion_key({"championName": "not-a-champion"}))

    def test_live_context_clamps_numbers_and_reads_only_explicit_augments(self):
        self.assertTrue(self.tracker.from_live(live_data(), 100))
        ctx = self.tracker.context
        self.assertEqual((ctx.gold, ctx.level, ctx.game_time), (1234, 18, 543.7))
        self.assertEqual(ctx.owned, ["6655"])
        self.assertTrue(ctx.inventory_known)
        self.assertEqual(ctx.offered, ["1045", "1047"])
        self.assertEqual(ctx.selected, ["1045"])
        self.assertEqual(ctx.allies, ["103", "266"])
        self.assertEqual(ctx.enemies, ["238"])
        self.assertEqual(ctx.enemy_roles, {"238": 2})

    def test_live_without_unique_identity_returns_false(self):
        data = live_data()
        data["activePlayer"].pop("riotId")
        self.assertFalse(self.tracker.from_live(data, 100))

    def test_expire_live_clears_all_volatile_fields(self):
        self.tracker.from_live(live_data(), 100)
        self.tracker.expire_live(111)
        ctx = self.tracker.context
        self.assertFalse(ctx.live)
        self.assertIsNone(ctx.gold)
        self.assertIsNone(ctx.game_time)
        self.assertFalse(ctx.inventory_known)
        self.assertEqual((ctx.owned, ctx.offered, ctx.selected), ([], [], []))


if __name__ == "__main__":
    unittest.main()
