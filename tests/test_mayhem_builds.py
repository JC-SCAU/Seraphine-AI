import unittest
from app.ai.guide import GuideService, item_family
from app.ai.mayhem_builds import affinity


class MayhemBuildTests(unittest.TestCase):
    def setUp(self):
        self.service = GuideService()

    def test_full_pool_rarity_groups_and_current_offers_are_independent(self):
        offers = ['infernal_conduit', 'jeweled_gauntlet', 'scoped_weapons']
        result = self.service.analyze('63', mode='mayhem', offered=offers)
        board = result['mayhemBoard']
        self.assertEqual(set(board['groups']), {'prismatic', 'gold', 'silver'})
        self.assertEqual({a['id'] for a in board['current']}, set(offers))
        for rarity, rows in board['groups'].items():
            self.assertEqual(len(rows), 10)
            self.assertTrue(all(a['rarity'] == rarity and not a['cautions'] for a in rows))
            for augment in rows:
                self.assertIn(augment['tier'], ('S', 'A', 'B'))
                self.assertEqual(len({item_family(i) for i in augment['items']}), len(augment['items']))
        self.assertIsNone(self.service.analyze('63', mode='aram')['mayhemBoard'])

    def test_burn_pairs_include_liandry_and_duration_alone_is_not_burn(self):
        result = self.service.analyze('63', mode='mayhem', offered=['infernal_conduit'])
        augment = result['mayhemBoard']['current'][0]
        self.assertIn('6653', [i['id'] for i in augment['items']])
        _, reasons = affinity(augment, self.service.items['2522'], 'mage')
        self.assertFalse(any('灼烧' in reason for reason in reasons))

    def test_spell_crit_keeps_mage_route_and_selected_augments_change_equipment(self):
        plain = self.service.analyze('63', mode='mayhem')
        selected = self.service.analyze('63', mode='mayhem', selected=['jeweled_gauntlet'])
        self.assertNotEqual([i['id'] for i in plain['items']['candidates']], [i['id'] for i in selected['items']['candidates']])
        self.assertTrue(any(any('已选强化适配' in reason for reason in i['reasons']) for i in selected['items']['candidates']))
        self.assertNotIn('jeweled_gauntlet', {a['id'] for rows in selected['mayhemBoard']['groups'].values() for a in rows})
        for item in selected['items']['candidates']:
            self.assertEqual(item['stats'].get('FlatPhysicalDamageMod', 0), 0)

    def test_owned_synergy_equipment_is_identified_without_recommending_repurchase(self):
        result = self.service.analyze('63', mode='mayhem', owned=['6653'], offered=['infernal_conduit'])
        pairs = result['mayhemBoard']['current'][0]['items']
        owned = next(i for i in pairs if i['id'] == '6653')
        self.assertTrue(owned['alreadyOwned'])
        self.assertNotIn('6653', [i['id'] for i in result['items']['candidates']])
