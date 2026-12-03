import copy
import unittest
from app.ai.guide import GuideService, bundled_data, component_credit
from app.ai import guide_render


class GuideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = GuideService()

    def test_snapshot_has_real_attributed_data_not_synthetic_examples(self):
        manifest = self.service.manifest
        self.assertGreaterEqual(manifest["counts"]["champions"], 173)
        self.assertGreaterEqual(manifest["counts"]["augments"], 227)
        self.assertEqual(self.service.mayhem["attribution"], "Data: arammayhem.com")
        self.assertTrue(all(len(s["sha256"]) == 64 and s["url"].startswith("https://") for s in manifest["sources"]))
        self.assertNotIn("SYNTHETIC", str(manifest))

    def test_counter_and_phases_follow_selected_champions_and_mode(self):
        sr = self.service.analyze("Ahri", ["Aatrox", "Soraka"])
        self.assertTrue(any(t["healing"] for t in sr["enemies"]))
        self.assertEqual(len(sr["phases"]), 3)
        self.assertEqual(sr["style"], "mage")
        self.assertIsNone(sr["augments"])
        rendered = guide_render.opponents(sr)
        self.assertIn("亚托克斯", rendered)
        self.assertNotIn("以防止他复活", rendered)
        sea = self.service.analyze("Brand", ["Soraka"], mode="mayhem")
        self.assertIn("首轮强化", sea["phases"][0]["phase"])

    def test_duplicate_components_are_not_credited_more_than_recipe_requires(self):
        items = {"a": {"cost": 100, "from": []}, "b": {"cost": 350, "from": ["a", "a"]},
                 "c": {"cost": 500, "from": ["b", "a"]}}
        credit, used = component_credit("b", ["a", "a", "a"], items)
        self.assertEqual((credit, used), (200, ["a", "a"]))
        self.assertEqual(component_credit("c", ["b", "a"], items)[0], 450)
        self.assertEqual(component_credit("c", ["a"], items)[0], 100)

    def test_shop_constraints_no_mana_on_manless_no_boots_on_cassiopeia(self):
        r = self.service.analyze("Aatrox", ["Soraka"], owned=["3033"], style="fighter", gold=0)
        self.assertFalse(r["items"]["buyNow"])
        for item in r["items"]["candidates"]:
            self.assertNotIn("Mana", item["tags"])
            self.assertNotIn(item["id"], ["3033", "3036", "6694"])
            self.assertLess(int(item["id"]), 100000)
        cass = self.service.analyze("Cassiopeia")
        self.assertEqual(cass["items"]["boots"], [])
        adc = self.service.analyze("Jinx")
        self.assertFalse(any("FlatMagicDamageMod" in item["stats"] for item in adc["items"]["candidates"]))
        self.assertTrue(all(item["maps"]["11"] for item in adc["items"]["candidates"]))

    def test_full_inventory_not_claimed_immediately_purchasable(self):
        r = self.service.analyze("Jinx", owned=["3006", "3031", "3046", "3072", "3036", "6672"], gold=20000)
        self.assertFalse(r["items"]["buyNow"])
        self.assertTrue(all(item["spaceBlocked"] for item in r["items"]["candidates"]))

    def test_minion_fear_not_presented_as_champion_control(self):
        r = self.service.analyze("Brand", ["Aatrox"])
        keys = [s["key"] for s in r["enemies"][0]["cc"]]
        self.assertIn("Q", keys)
        self.assertNotIn("R", keys)

    def test_real_augment_offers_only_and_champion_combo_beats_popularity(self):
        offered = ["infernal_conduit", "jeweled_gauntlet", "scoped_weapons"]
        r = self.service.analyze("Brand", mode="mayhem", offered=offered)
        suggestions = r["augments"]["suggestions"]
        self.assertEqual({a["id"] for a in suggestions}, set(offered))
        self.assertEqual(suggestions[0]["id"], "infernal_conduit")
        self.assertTrue(suggestions[0]["comboUrls"])
        self.assertTrue(all("KIWI" in a["pools"] for a in suggestions))
        self.assertNotIn("winrate", str(suggestions).lower())
        whitelist = {i["id"] for i in self.service.mayhem["items"]}
        self.assertTrue(all(item["id"] in whitelist for item in r["items"]["candidates"]))

    def test_invalid_input_and_mode_mixing_are_reported(self):
        with self.assertRaises(ValueError):
            self.service.analyze("not-a-champion")
        with self.assertRaises(ValueError):
            self.service.analyze("Brand", offered=["infernal_conduit"])
        with self.assertRaises(ValueError):
            self.service.analyze("Brand", mode="mayhem", offered=["不存在的强化"])
        with self.assertRaises(ValueError):
            self.service.analyze("Brand", mode="mayhem", offered=["infernal_conduit"], selected=["infernal_conduit"])

    def test_render_escapes_data_and_does_not_change_snapshot(self):
        before = str(self.service.data)
        r = self.service.analyze("Ahri", ["Zed"])
        r["champion"] = copy.deepcopy(r["champion"])
        r["champion"]["allyTips"] = ['<img src="https://untrusted.invalid/tracker">']
        rendered = guide_render.overview(r)
        self.assertNotIn('<img src="https://untrusted.invalid/tracker">', rendered)
        self.assertIn("&lt;img", rendered)
        self.assertEqual(str(self.service.data), before)


if __name__ == "__main__":
    unittest.main()
