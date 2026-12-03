from copy import deepcopy
import json
import unittest
from app.ai.review import review_match, identify_participant, history_rows, recent_summary, markdown, demo_game


class ReviewTests(unittest.TestCase):
    def test_rich_report_is_grounded_and_does_not_export_identity(self):
        game = demo_game()
        game['participantIdentities'] = [{'participantId': 1, 'player': {'puuid': 'private-id', 'summonerName': 'private-name'}}]
        result = review_match(game, 1)
        self.assertEqual(result['mode'], 'sr')
        self.assertEqual(result['role'], 'middle')
        self.assertEqual(result['metrics']['killParticipation'], round(16/26, 3))
        self.assertEqual(len(result['team']), 5)
        self.assertEqual(len(result['phases']), 2)
        self.assertTrue(result['improvements'])
        self.assertTrue(result['strengths'])
        self.assertTrue(result['goals'])
        self.assertNotIn('private', json.dumps(result))
        self.assertNotIn('private', markdown(result))

    def test_missing_fields_stay_unknown_and_do_not_accuse_player(self):
        game = {'gameDuration': 1200, 'participants': [{'participantId': 1, 'teamId': 100, 'stats': {}}]}
        result = review_match(game, 1)
        self.assertIsNone(result['metrics']['csPerMinute'])
        self.assertIsNone(result['metrics']['killParticipation'])
        self.assertIsNone(result['metrics']['deaths'])
        self.assertFalse(result['improvements'])
        self.assertFalse(result['phases'])

    def test_support_and_aram_do_not_receive_solo_lane_cs_or_vision_targets(self):
        game = demo_game()
        game['participants'][0]['teamPosition'] = 'UTILITY'
        result = review_match(game, 1)
        self.assertFalse(any('资源获取' in tip['title'] for tip in result['improvements']))
        game.update(gameMode='ARAM', queueId=450)
        game['participants'][0]['stats']['visionScore'] = 0
        result = review_match(game, 1)
        self.assertFalse(any('视野' in tip['title'] or '资源获取' in tip['title'] for tip in result['improvements']))

    def test_identity_matching_never_matches_two_missing_ids(self):
        game = {'participantIdentities': [{'participantId': 1, 'player': {}}, {'participantId': 2, 'player': {'puuid': 'actual'}}]}
        self.assertEqual(identify_participant(game, {'puuid': 'actual'}), 2)
        self.assertIsNone(identify_participant(game, {}))

    def test_champion_fallback_requires_a_unique_positive_id(self):
        game = {'participants': [{'participantId': 1, 'championId': 103},
                                 {'participantId': 2, 'championId': 266}]}
        self.assertEqual(identify_participant(game, {'puuid': 'unknown'}, champion_id=266), 2)
        self.assertIsNone(identify_participant(game, {'puuid': 'unknown'}, champion_id=0))
        self.assertIsNone(identify_participant(game, {'puuid': 'unknown'}, champion_id=999))
        game['participants'][1]['championId'] = 103
        self.assertIsNone(identify_participant(game, {'puuid': 'unknown'}, champion_id=103))

    def test_history_shapes_and_same_mode_trend_do_not_mix_modes_or_full_rosters(self):
        summary = demo_game()
        summary['participants'] = summary['participants'][:1]
        aram = deepcopy(summary)
        aram.update(gameMode='ARAM', queueId=450)
        self.assertEqual(history_rows({'games': {'games': [summary]}}), [summary])
        trend = recent_summary([summary, aram, demo_game()], 'sr')
        self.assertEqual(trend['games'], 1)
        self.assertEqual(trend['wins'], 0)

    def test_short_games_and_invalid_durations(self):
        game = demo_game()
        game['gameDuration'] = 200
        self.assertTrue(review_match(game, 1)['incomplete'])
        self.assertFalse(review_match(game, 1)['improvements'])
        game['gameDuration'] = 0
        with self.assertRaises(ValueError): review_match(game, 1)
