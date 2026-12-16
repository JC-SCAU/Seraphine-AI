import unittest
from app.ai.match_plan import timing_request, phase_edges, plan


class MatchPlanTests(unittest.TestCase):
    def test_full_roster_and_role_correction(self):
        ctx = dict(champion='3', role=2, allies=list('12345'), enemies=list('67890'),
                   ally_roles={'1': 2, '2': 1}, enemy_roles={'6': 3})
        result = timing_request(ctx)
        self.assertIn({'championKey': '3', 'role': 2}, result['ally'])
        self.assertIn('1', result['unknownAlly'])
        self.assertEqual(len(result['unknownEnemy']), 4)
        self.assertIsNone(timing_request(dict(ctx, enemies=['6'])))

    def test_two_sided_trend_and_phase_boundary(self):
        scaling = {'ally': [10, 4, 5, -10, -30], 'enemy': [-10, 4, 5, 20, 10]}
        edges = phase_edges(scaling)
        self.assertEqual(edges, (1, 0, -1))
        self.assertEqual(phase_edges(dict(ally=scaling['enemy'], enemy=scaling['ally'])), (-1, 0, 1))
        ctx = dict(champion='1', role=3, enemies=['2'])
        champs = {'1': {'tags': ['Marksman']}, '2': {'tags': ['Assassin']}}
        self.assertIn('主动争资源', plan(ctx, champs, edges)[0])
        self.assertIn('防突进', plan(ctx, champs, edges)[0])
        self.assertNotIn('主动争资源', plan(dict(ctx, game_time=1200), champs, edges)[0])
        self.assertIn('少接正面团', plan(dict(ctx, game_time=1800), champs, edges)[0])
        self.assertIn('视野', plan(dict(ctx, role=4), champs, None)[1])
