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
                self.assertIsNone(augment['tier'])  # No statistical grade without hero observations.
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

    def test_brand_scope_is_visible_only_as_a_low_priority_actual_offer(self):
        result = self.service.analyze('63', mode='mayhem', offered=['scoped_weapons', 'infernal_conduit', 'jeweled_gauntlet'])
        offers = result['augments']['suggestions']
        scope = next(a for a in offers if a['id'] == 'scoped_weapons')
        self.assertEqual(scope['priority'], 'low')
        self.assertLess(scope['score'], 0)
        self.assertEqual(offers[-1]['id'], 'scoped_weapons')
        self.assertIn('不延长技能射程', scope['reasons'][0])
        current = next(a for a in result['mayhemBoard']['current'] if a['id'] == 'scoped_weapons')
        self.assertEqual(current['items'], [])
        self.assertNotIn('scoped_weapons', {a['id'] for rows in result['mayhemBoard']['groups'].values() for a in rows})
        self.assertEqual(affinity(scope, self.service.items['3115'], 'mage'), (0, []))
        # A player's explicit attack-based route remains eligible; caster labels
        # must not globally blacklist a useful attack-range augment for marksmen.
        attack = self.service.analyze('222', mode='mayhem', offered=['scoped_weapons'], style='crit')
        self.assertEqual(attack['augments']['suggestions'][0]['priority'], 'normal')

    def test_selected_scope_does_not_reorder_brand_into_attack_speed_items(self):
        plain = self.service.analyze('63', mode='mayhem')
        selected = self.service.analyze('63', mode='mayhem', selected=['scoped_weapons'])
        self.assertEqual([i['id'] for i in plain['items']['candidates']], [i['id'] for i in selected['items']['candidates']])
        self.assertIn('不为它转攻速', selected['mayhemBoard']['selected'][0]['pairReason'])
