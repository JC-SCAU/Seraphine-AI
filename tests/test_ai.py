import json
from pathlib import Path
import unittest
from app.ai.service import draft_from_session, review_match, DraftService, format_draft


class AiTests(unittest.TestCase):
    def test_lcu_adapter_does_not_guess_enemy_roles_or_include_hovers(self):
        draft, warnings = draft_from_session({
            "myTeam": [{"championId": 266, "assignedPosition": "top", "summonerId": "private"},
                       {"championId": 0, "championPickIntent": 99}],
            "theirTeam": [{"championId": 103, "assignedPosition": ""}],
            "actions": [[{"type": "ban", "completed": True, "championId": 12},
                         {"type": "ban", "completed": False, "championId": 99}]]})
        self.assertEqual(draft, {"ally": [{"role": 0, "championKey": "266"}], "enemy": [], "bans": [12],
                                 "unavailable": ["266", "103"]})
        self.assertTrue(warnings)
        self.assertNotIn("private", json.dumps(draft))

    def test_review_metrics_and_privacy(self):
        game = {"gameDuration": 1200, "participants": [
            {"participantId": 1, "teamId": 100, "stats": {"kills": 2, "deaths": 8, "assists": 3,
             "totalMinionsKilled": 80, "neutralMinionsKilled": 20, "visionScore": 8,
             "totalDamageDealtToChampions": 1000}},
            {"participantId": 2, "teamId": 100, "stats": {"kills": 8, "totalDamageDealtToChampions": 3000}}],
            "participantIdentities": [{"private": "never-send"}]}
        result = review_match(game, 1)
        self.assertEqual(result["metrics"]["csPerMinute"], 5)
        self.assertEqual(result["metrics"]["killParticipation"], .5)
        self.assertEqual(result["metrics"]["damageShare"], .25)
        self.assertNotIn("never-send", json.dumps(result))
        game["gameDuration"] = 0
        with self.assertRaises(ValueError):
            review_match(game, 1)

    def test_python_node_end_to_end(self):
        fixture = Path(__file__).resolve().parents[1] / "integration" / "demo-dataset.json"
        result = DraftService().analyze({"ally": [{"role": 0, "championKey": "266"}], "enemy": [], "bans": [99]}, fixture, role=2)
        self.assertTrue(result["suggestions"])
        self.assertIn("SYNTHETIC", format_draft(result))
        self.assertNotIn("99", [s["championKey"] for s in result["suggestions"]])


if __name__ == "__main__":
    unittest.main()
