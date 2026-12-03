from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from app.ai.guide import GuideService, bundled_data
from app.ai.mayhem_statistics import MayhemStatistics, observation, validate


def fixture(champion=63):
    # Explicit synthetic observations solely for ranking regression tests.
    return {'patch': '16.23', 'dataDate': 'SYNTHETIC-TEST', 'champion': {'id': champion, 'winRate': .5},
        'pools': [{'rarity': 'prismatic', 'stage': 3, 'augments': [
            {'id': 1045, 'source': 'stage', 'winRate': .54, 'sampleCount': 10000, 'pickRate': .1},
            {'id': 1048, 'source': 'stage', 'winRate': .99, 'sampleCount': 10, 'pickRate': .01}]},
            {'rarity': 'silver', 'stage': 3, 'augments': [
            {'id': 1170, 'source': 'global', 'winRate': .99, 'sampleCount': 1000000, 'pickRate': .8}]}]}


class StatisticsTests(unittest.TestCase):
    def test_actual_hero_stats_outrank_small_samples_and_never_use_global_fallback(self):
        service = GuideService(statistics={'63': fixture()})
        result = service.analyze('63', mode='mayhem', level=11,
            offered=['infernal_conduit', 'jeweled_gauntlet', 'scoped_weapons'])
        rows = result['augments']['suggestions']
        self.assertEqual([a['evidence'] for a in rows], ['hero-statistics', 'low-sample', 'mechanics'])
        self.assertEqual(rows[0]['id'], 'infernal_conduit')
        self.assertIsNone(rows[-1]['statistics'])
        self.assertEqual(rows[0]['statistics']['games'], 10000)
        self.assertEqual(rows[0]['statistics']['stage'], 3)

    def test_two_mages_receive_different_recommendations_from_their_own_data(self):
        brand, ahri = fixture(63), fixture(103)
        ahri['pools'][0]['augments'][0]['pickRate'] = .001
        ahri['pools'][0]['augments'][1].update(winRate=.6, sampleCount=20000, pickRate=.3)
        service = GuideService(statistics={'63': brand, '103': ahri})
        args = dict(mode='mayhem', level=11, offered=['infernal_conduit', 'jeweled_gauntlet'])
        self.assertEqual(service.analyze('63', **args)['augments']['suggestions'][0]['id'], 'infernal_conduit')
        self.assertEqual(service.analyze('103', **args)['augments']['suggestions'][0]['id'], 'jeweled_gauntlet')

    def test_sufficient_hero_statistics_override_the_generic_mage_scope_penalty(self):
        data = fixture()
        data['pools'][1]['augments'][0].update(source='stage', winRate=.6, sampleCount=10000)
        service = GuideService(statistics={'63': data})
        result = service.analyze('63', mode='mayhem', level=11, offered=['scoped_weapons'])
        scope = result['augments']['suggestions'][0]
        self.assertEqual(scope['priority'], 'normal')
        self.assertEqual(scope['evidence'], 'hero-statistics')
        self.assertIn('scoped_weapons', {a['id'] for a in result['mayhemBoard']['groups']['silver']})

    def test_only_hero_usage_drives_ranking_not_winrates_or_global_popularity(self):
        data = fixture()
        data['pools'][0]['augments'][1].update(winRate=.01, sampleCount=10000, pickRate=.3)
        service = GuideService(statistics={'63': data})
        args = dict(mode='mayhem', offered=['infernal_conduit', 'jeweled_gauntlet'])
        result = service.analyze('63', **args)
        self.assertEqual(result['augments']['suggestions'][0]['id'], 'jeweled_gauntlet')
        self.assertNotIn('winRate', result['augments']['suggestions'][0]['statistics'])
        data['pools'][0]['augments'][1]['winRate'] = .99
        self.assertEqual(service.analyze('63', **args)['augments']['suggestions'][0]['id'], 'jeweled_gauntlet')
        references = deepcopy(bundled_data())
        references['mayhem']['augments']['infernal_conduit']['pickRate'] = 0
        references['mayhem']['augments']['jeweled_gauntlet']['pickRate'] = 100
        changed = GuideService(references).analyze('63', **args)
        original = GuideService().analyze('63', **args)
        self.assertEqual([a['score'] for a in changed['augments']['suggestions']], [a['score'] for a in original['augments']['suggestions']])

    def test_wrong_hero_patch_stage_and_classic_mode_do_not_leak_statistics(self):
        data = fixture()
        augment = bundled_data()['mayhem']['augments']['infernal_conduit']
        self.assertIsNone(observation(data, '103', augment, '16.23.1', 11))
        self.assertIsNone(observation(data, '63', augment, '16.24.1', 11))
        self.assertIsNone(observation(data, '63', augment, '16.23.1', 1))
        with self.assertRaises(ValueError): validate(data, '103', '16.23')
        result = GuideService(statistics={'63': data}).analyze('63', mode='mayhem_classic', offered=['infernal_conduit'])
        self.assertIsNone(result['augments']['suggestions'][0]['statistics'])
        data['pools'][0]['augments'][0]['pickRate'] = float('nan')
        self.assertIsNone(observation(data, '63', augment, '16.23.1', 11))

    def test_local_cache_is_reused_and_wrong_hero_response_is_rejected(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, limit): return json.dumps(fixture()).encode()
        with tempfile.TemporaryDirectory() as folder, patch('urllib.request.urlopen', return_value=Response()) as fetch:
            service = MayhemStatistics(folder)
            self.assertEqual(service.load('63', '16.23.1')['champion']['id'], 63)
            service.load('63', '16.23.1')
            self.assertEqual(fetch.call_count, 1)
            cached = (Path(folder) / '63.json').read_text()
            self.assertNotIn('winRate', cached)
            self.assertNotIn('tier', cached)
            with self.assertRaises(ValueError): service.load('103', '16.23.1')
            self.assertFalse((Path(folder) / '103.json').exists())
