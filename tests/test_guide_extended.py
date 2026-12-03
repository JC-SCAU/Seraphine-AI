"""Extended coverage for the offline reference engine's public contract."""
import copy
import unittest

from app.ai import guide
from app.ai.guide import GuideService, bundled_data, damage_type, default_style, item_family, tokens


def synthetic_champion(key="9001", tags=None, spells=None):
    return {"id": key, "key": key, "name": "测试英雄" + key, "title": "测试",
            "tags": tags or ["Mage"], "stats": {"attackrange": 300, "mp": 500},
            "allyTips": ["提示"], "enemyTips": ["对抗"],
            "passive": {"description": ""},
            "spells": spells or [{"key": "Q", "name": "技能", "description": "造成魔法伤害", "cooldown": [4]}]}


def synthetic_data():
    champion = synthetic_champion()
    return {"champions": {champion["key"]: champion}, "items": {}, "inventory": {},
            "mayhem": {"augments": {}, "combos": [], "items": []},
            "manifest": {"schemaVersion": 1, "contentVersion": 4, "ddragonVersion": "16.23.1",
                         "mayhemPatch": "26.23", "statsDate": "2026-12-01", "counts": {"champions": 1}}}


class HelperTests(unittest.TestCase):
    def test_tokens_split_all_supported_delimiters(self):
        self.assertEqual(tokens("a，b;c\nd， ,e"), ["a", "b", "c", "d", "e"])

    def test_damage_type_and_default_style_follow_tags_and_text(self):
        magic = synthetic_champion(spells=[{"key": "Q", "name": "q", "description": "造成魔法伤害"}])
        physical = synthetic_champion(spells=[{"key": "Q", "name": "q", "description": "造成物理伤害"}],
                                      tags=["Marksman"])
        self.assertEqual(damage_type(magic), "magic")
        self.assertEqual(damage_type(physical), "physical")
        mixed = synthetic_champion(spells=[{"key": "Q", "name": "q", "description": "造成魔法伤害"},
                                            {"key": "W", "name": "w", "description": "造成物理伤害"}])
        self.assertEqual(damage_type(mixed), "mixed")
        self.assertEqual(default_style(magic, 2), "mage")
        self.assertEqual(default_style(physical, 2), "crit")
        self.assertEqual(default_style(synthetic_champion(tags=["Support"]), 4), "support")
        self.assertEqual(default_style(synthetic_champion(tags=["Tank"]), 4), "tank")
        physical_assassin = synthetic_champion(tags=["Assassin"],
            spells=[{"key": "Q", "name": "q", "description": "造成物理伤害"}])
        self.assertEqual(default_style(physical_assassin, 2), "assassin")

    def test_item_family_collapses_upgrades_and_penetration_choices(self):
        self.assertEqual(item_family({"id": "1001", "tags": ["Boots"]}), "boots")
        self.assertEqual(item_family({"id": "3033", "tags": []}), "percent-armor-penetration")
        self.assertEqual(item_family({"id": "3135", "tags": []}), "percent-magic-penetration")
        self.assertEqual(item_family({"id": "3089", "tags": []}), "deathcap")
        self.assertEqual(item_family({"id": "3053", "tags": []}), "lifeline")
        self.assertEqual(item_family({"id": "9999", "tags": []}), "item-9999")
        self.assertEqual(item_family({"id": "228002", "specialRecipe": "3089", "tags": []}), "deathcap")


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.service = GuideService()

    def test_champion_lookup_is_unique_by_name_id_or_title(self):
        self.assertEqual(self.service.champion("63")["id"], "Brand")
        self.assertEqual(self.service.champion("brand")["key"], "63")
        with self.assertRaises(ValueError):
            self.service.champion("不存在的英雄")

    def test_resolve_items_rejects_ambiguous_and_too_many_slots(self):
        self.assertEqual(self.service.resolve_items(["6653"]), ["6653"])
        with self.assertRaises(ValueError):
            self.service.resolve_items(["not-an-item"])
        with self.assertRaises(ValueError):
            self.service.resolve_items(["6653"] * 7)

    def test_augments_reject_retired_wrong_pool_and_duplicates(self):
        data = copy.deepcopy(bundled_data())
        augments = data["mayhem"]["augments"]
        sample = augments["infernal_conduit"]
        augments["DUPLICATE_NAME"] = {**sample, "id": "duplicate_name", "name": sample["name"]}
        augments["RETIRED"] = {**sample, "id": "retired", "name": "退役强化", "retiredPatch": "26.01"}
        augments["WRONG_POOL"] = {**sample, "id": "wrong_pool", "name": "其他模式", "pools": ["OTHER"]}
        service = GuideService(data)
        with self.assertRaisesRegex(ValueError, "唯一"):
            service.augments([sample["name"]], "KIWI")
        with self.assertRaisesRegex(ValueError, "可用参考池"):
            service.augments(["退役强化"], "KIWI")
        with self.assertRaisesRegex(ValueError, "可用参考池"):
            service.augments(["其他模式"], "KIWI")
        with self.assertRaisesRegex(ValueError, "重复"):
            service.augments([sample["id"], sample["id"]], "KIWI")

    def test_search_filters_pool_and_attaches_item_descriptions(self):
        augments = self.service.search("炼狱", "augments", "KIWI")
        self.assertTrue(augments)
        self.assertTrue(all("KIWI" in row["pools"] for row in augments))
        self.assertFalse(self.service.search("炼狱", "augments", "NOT_A_POOL"))
        items = self.service.search("狂徒", "items")
        self.assertTrue(items)
        self.assertIn("description", items[0])


class PlanValidationTests(unittest.TestCase):
    def setUp(self):
        self.service = GuideService()

    def test_phase_plans_switch_by_mode_and_role(self):
        aram = self.service.phase_plan(self.service.champion("Ahri"), "mage", 2, [], "aram")
        self.assertIn("血包", " ".join(aram[0]["actions"]))
        mayhem = self.service.phase_plan(self.service.champion("Brand"), "mage", 2, [], "mayhem")
        self.assertIn("首轮强化", mayhem[0]["phase"])
        jungle = self.service.phase_plan(self.service.champion("Ahri"), "mage", 1, [], "sr")
        self.assertIn("刷野", jungle[0]["actions"][0])
        support = self.service.phase_plan(self.service.champion("Ahri"), "mage", 4, [], "sr")
        self.assertIn("河道入口视野", support[0]["actions"][0])

    def test_analyze_rejects_invalid_inputs_without_network(self):
        cases = [
            dict(mode="unknown"), dict(role=9), dict(level=0), dict(level=19),
            dict(gold=-1), dict(gold=100000),
            dict(enemies=["Ahri", "Ahri"]), dict(enemies=["Ahri"] * 6),
            dict(style="unknown"), dict(mode="sr", offered=["infernal_conduit"]),
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.service.analyze("Brand", **case)
        with self.assertRaises(ValueError):
            self.service.analyze("Brand", mode="mayhem", offered=["infernal_conduit"] * 5)
        with self.assertRaises(ValueError):
            self.service.analyze("Brand", mode="mayhem", selected=["infernal_conduit"] * 7)

    def test_mayhem_classic_uses_its_own_pool_and_stage_plan(self):
        result = self.service.analyze("Brand", mode="mayhem_classic", level=8,
                                      offered=["infernal_conduit"])
        self.assertEqual(result["augments"]["suggestions"][0]["id"], "infernal_conduit")
        self.assertEqual(result["mayhemBoard"]["stage"], 2)
        self.assertIn("强化", result["phases"][0]["phase"])

    def test_rank_items_excludes_owned_family_and_reports_budget(self):
        result = self.service.analyze("Jinx", owned=["3031"], gold=0)
        ids = [item["id"] for item in result["items"]["candidates"]]
        self.assertNotIn("3031", ids)
        self.assertFalse(any(item["affordable"] for item in result["items"]["buyNow"]))
        self.assertTrue(all(item["remainingCost"] >= 0 for item in result["items"]["candidates"]))


class RankAugmentTests(unittest.TestCase):
    def test_trap_and_bug_combos_are_cautioned_not_recommended(self):
        data = synthetic_data()
        data["mayhem"]["augments"]["combo_a"] = {
            "id": "combo_a", "gameId": 90001, "name": "组合A", "description": "造成技能伤害",
            "rarity": "silver", "pools": ["KIWI"], "retiredPatch": None, "comboUrls": []}
        data["mayhem"]["combos"] = [{"championId": "9001", "augmentIds": ["combo_a"],
                                     "types": ["trap"], "url": "https://example.invalid"}]
        service = GuideService(data)
        row = service.rank_augments(service.champion("9001"), "mage", [], [], "KIWI")["suggestions"][0]
        self.assertTrue(row["cautions"])
        self.assertLess(row["score"], 0)

    def test_selected_augments_are_excluded_from_candidates_and_listed(self):
        data = synthetic_data()
        for key in ("a", "b"):
            data["mayhem"]["augments"][key] = {
                "id": key, "gameId": 90010 + ord(key), "name": key.upper(), "description": "造成技能伤害",
                "rarity": "silver", "pools": ["KIWI"], "retiredPatch": None, "comboUrls": []}
        service = GuideService(data)
        result = service.rank_augments(service.champion("9001"), "mage", [],
                                       [service.augments(["a"], "KIWI")[0]], "KIWI")
        self.assertEqual([row["id"] for row in result["suggestions"]], ["b"])
        self.assertEqual(result["selected"][0]["id"], "a")
        with self.assertRaises(ValueError):
            service.rank_augments(service.champion("9001"), "mage",
                                  [service.augments(["a"], "KIWI")[0]],
                                  [service.augments(["a"], "KIWI")[0]], "KIWI")


if __name__ == "__main__":
    unittest.main()
