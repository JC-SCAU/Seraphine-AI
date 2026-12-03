"""Grounded post-game review: modes, roles, identity, history and exports."""
import json
import unittest

from app.ai.review import (demo_game, history_rows, identify_participant, markdown,
                           mode_of, ranked_games, recent_summary, review_match, role_of)


class ClassificationTests(unittest.TestCase):
    def test_mode_of_covers_queue_ids_and_unknown_modes(self):
        self.assertEqual(mode_of({"queueId": 2400}), "mayhem")
        self.assertEqual(mode_of({"gameMode": "KIWI_JADE"}), "mayhem_classic")
        self.assertEqual(mode_of({"queueId": 450}), "aram")
        self.assertEqual(mode_of({"queueId": 420}), "sr")
        self.assertEqual(mode_of({"gameMode": "PRACTICETOOL"}), "sr")
        self.assertEqual(mode_of({"gameMode": "CHERRY"}), "unknown")

    def test_role_of_prefers_explicit_position_then_timeline_lane(self):
        self.assertEqual(role_of({"teamPosition": "UTILITY"}), "support")
        self.assertEqual(role_of({"individualPosition": "JUNGLE"}), "jungle")
        self.assertEqual(role_of({"timeline": {"lane": "MIDDLE"}}), "middle")
        self.assertEqual(role_of({"timeline": {"role": "DUO_CARRY", "lane": "BOTTOM"}}), "bottom")
        self.assertIsNone(role_of({}))

    def test_history_rows_accepts_all_client_wrappers(self):
        row = {"gameId": 1}
        self.assertEqual(history_rows([row, None, "x"]), [row])
        self.assertEqual(history_rows({"games": [row]}), [row])
        self.assertEqual(history_rows({"games": {"games": [row]}}), [row])
        self.assertEqual(history_rows(None), [])

    def test_ranked_games_only_keeps_solo_duo_and_flex(self):
        solo, flex = {"gameId": 1, "queueId": 420}, {"gameId": 2, "queueId": 440}
        others = [{"gameId": 3, "queueId": 450}, {"gameId": 4, "queueId": 2400},
                  {"gameId": 5, "queueId": 3100}, {"gameId": 6}]
        self.assertEqual(ranked_games([solo, *others, flex]), [solo, flex])


class ReviewCalculationTests(unittest.TestCase):
    def game(self):
        game = demo_game()
        game.pop("gameCreationDate", None)
        game["participantIdentities"] = [{"participantId": 1, "player": {"summonerId": "abc"}}]
        game["gameCreation"] = 1796285546195
        return game

    def test_identity_can_use_summoner_id_and_never_falls_back_to_index(self):
        game = self.game()
        self.assertEqual(identify_participant(game, {"summonerId": "abc"}), 1)
        self.assertIsNone(identify_participant(game, {"puuid": "someone-else"}, champion_id=999))

    def test_review_reports_grounded_metrics_items_and_timestamp(self):
        report = review_match(self.game(), 1)
        self.assertEqual(report["metrics"]["kills"], 4)
        self.assertEqual(report["metrics"]["kda"], 1.778)
        self.assertEqual(report["metrics"]["items"] if "items" in report["metrics"] else report["items"],
                         ["6655", "3020", "3089", "1058"])
        self.assertEqual(report["duration"], 1800)
        self.assertFalse(report["incomplete"])
        self.assertEqual(report["date"], "1796285546195")
        self.assertEqual(len(report["team"]), 5)
        self.assertTrue(any(row["own"] for row in report["team"]))

    def test_deaths_zero_and_missing_stats_stay_finite_or_unknown(self):
        game = self.game()
        game["participants"][0]["stats"]["deaths"] = 0
        self.assertEqual(review_match(game, 1)["metrics"]["kda"], 16)
        game = {"gameDuration": 300, "participants": [{"participantId": 1, "teamId": 100, "stats": {}}]}
        report = review_match(game, 1)
        self.assertTrue(report["incomplete"])
        self.assertIsNone(report["metrics"]["kda"])
        self.assertIsNone(report["metrics"]["damageShare"])
        self.assertEqual(report["tips"], ["未触发基础检查项，结合职责与时间线复盘。"])

    def test_role_specific_resource_and_vision_advice(self):
        jungle = self.game()
        jungle["participants"][0]["teamPosition"] = "JUNGLE"
        jungle["participants"][0]["stats"]["totalMinionsKilled"] = 60
        titles = [tip["title"] for tip in review_match(jungle, 1)["improvements"]]
        self.assertIn("提高野区与兵线资源获取", titles)
        self.assertTrue(any("打野" in tip["evidence"] for tip in review_match(jungle, 1)["improvements"]))

        support = self.game()
        support["participants"][0]["teamPosition"] = "UTILITY"
        support["participants"][0]["stats"]["totalMinionsKilled"] = 0
        support["participants"][0]["stats"]["neutralMinionsKilled"] = 0
        report = review_match(support, 1)
        self.assertFalse(any("资源获取" in tip["title"] for tip in report["improvements"]))
        self.assertTrue(any("辅助" in tip["evidence"] for tip in report["improvements"]))

    def test_missing_participant_or_duration_is_rejected(self):
        game = self.game()
        with self.assertRaises(ValueError):
            review_match(game, 99)
        game["gameDuration"] = None
        with self.assertRaises(ValueError):
            review_match(game, 1)

    def test_markdown_export_has_no_identity_and_states_limitations(self):
        report = review_match(self.game(), 1)
        text = markdown(report)
        self.assertIn("# 我的对局复盘", text)
        self.assertIn("队列：单/双排", text)
        self.assertIn("分路：中单", text)
        self.assertIn("## 优先改进", text)
        self.assertIn("## 下一局目标", text)
        self.assertIn(report["limitations"], text)
        self.assertNotIn("abc", text)
        self.assertNotIn("1796285546195", text)


class TrendTests(unittest.TestCase):
    def test_recent_summary_counts_only_valid_same_mode_player_summaries(self):
        game = demo_game()
        scoped = {**game, "participants": [game["participants"][0]]}
        aram = {**scoped, "gameMode": "ARAM", "queueId": 450}
        short = {**scoped, "gameDuration": 200}
        missing_win = {**scoped, "participants": [{"participantId": 1, "stats": {}}]}
        trend = recent_summary([scoped, aram, short, missing_win], "sr")
        self.assertEqual(trend["games"], 1)
        self.assertEqual(trend["wins"], 0)
        self.assertEqual(trend["averageDeaths"], 9)
        self.assertIsNone(recent_summary([aram], "sr"))
        no_deaths = {**scoped, "participants": [{"participantId": 1, "stats": {"win": True}}]}
        self.assertIsNone(recent_summary([no_deaths], "sr")["averageDeaths"])
        self.assertIsNone(recent_summary([], "sr"))

    def test_recent_summary_can_scope_to_one_role(self):
        mid = {**scoped_summary(), "participants": [{"participantId": 1, "teamPosition": "MIDDLE",
                                                     "stats": {"win": True, "deaths": 3}}]}
        support = {**scoped_summary(), "participants": [{"participantId": 1, "teamPosition": "UTILITY",
                                                         "stats": {"win": False, "deaths": 7}}]}
        trend = recent_summary([mid, support], "sr", "middle")
        self.assertEqual(trend["games"], 1)
        self.assertEqual(trend["wins"], 1)
        self.assertEqual(trend["averageDeaths"], 3)
        unknown = {**scoped_summary(), "participants": [{"participantId": 1, "stats": {"win": True}}]}
        self.assertEqual(recent_summary([mid, unknown], "sr", "middle")["games"], 1)


def scoped_summary():
    game = demo_game()
    return {**game, "participants": [game["participants"][0]]}


if __name__ == "__main__":
    unittest.main()
