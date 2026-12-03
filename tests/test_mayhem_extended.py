"""Mayhem-specific rules: route fit, mechanism affinity and observation hygiene."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app.ai.guide import GuideService
from app.ai.mayhem_builds import affinity, route_fit
from app.ai.mayhem_statistics import (MayhemStatistics, apply_evidence, evidence_text,
                                      observation, patch_key, public_observations,
                                      stage_for_level, validate)


def raw_statistics(champion=63):
    return {"patch": "16.23.1", "dataDate": "2026-12-01",
            "champion": {"id": champion, "winRate": .5},
            "pools": [{"rarity": "silver", "stage": 3, "augments": [
                {"id": 1045, "source": "stage", "winRate": .7, "sampleCount": 20000,
                 "pickRate": .4, "availableStages": [3], "tier": "S"}]}]}


class RouteAndAffinityTests(unittest.TestCase):
    def test_range_only_scope_penalizes_casters_but_not_marksmen(self):
        augment = {"id": "scoped_weapons", "description": "获得攻击距离"}
        self.assertEqual(route_fit(augment, "mage")["priority"], "low")
        self.assertEqual(route_fit(augment, "support")["priority"], "low")
        self.assertEqual(route_fit(augment, "crit")["priority"], "normal")
        self.assertEqual(route_fit({"id": "other", "description": ""}, "mage")["priority"], "normal")
        self.assertEqual(affinity(augment, {"id": "1", "tags": ["AttackSpeed"]}, "mage"), (0, []))

    def test_mechanism_affinity_scores_only_matching_tags(self):
        spell_crit = {"id": "spellcrit", "description": "技能可以暴击"}
        ap = {"id": "3089", "tags": ["SpellDamage"], "stats": {"FlatMagicDamageMod": 120}, "description": "魔法乐章"}
        self.assertGreater(affinity(spell_crit, ap, "mage")[0], 20)
        self.assertTrue(any("技能暴击路线" in reason for reason in affinity(spell_crit, ap, "mage")[1]))
        burn = {"id": "burn", "description": "灼烧敌人"}
        liandry = {"id": "6653", "tags": ["SpellDamage"], "stats": {}, "description": "每秒造成灼烧伤害"}
        score, reasons = affinity(burn, liandry, "mage")
        self.assertGreaterEqual(score, 32)
        self.assertTrue(any("兰德里" in reason for reason in reasons))
        support = {"id": "heal", "description": "治疗友军"}
        staff = {"id": "3504", "tags": ["HealAndShieldPower"], "stats": {}, "description": "治疗与护盾强度"}
        self.assertGreater(affinity(support, staff, "support")[0], 0)
        self.assertEqual(affinity(support, staff, "mage")[0], 0)


class ObservationTests(unittest.TestCase):
    def test_patch_and_stage_boundaries(self):
        self.assertEqual(patch_key("16.23.1"), "16.23")
        self.assertEqual(patch_key("garbage"), "garbage")
        self.assertEqual([stage_for_level(value) for value in (1, 6, 7, 10, 11, 14, 15, 18)],
                         [1, 1, 2, 2, 3, 3, 4, 4])

    def test_public_observations_strips_forbidden_statistics(self):
        clean = public_observations(raw_statistics())
        text = json.dumps(clean)
        self.assertNotIn("winRate", text)
        self.assertNotIn("tier", text)
        self.assertNotIn("build", text)
        self.assertEqual(clean["champion"], {"id": 63})
        self.assertEqual(clean["pools"][0]["augments"][0]["sampleCount"], 20000)

    def test_validate_rejects_mismatched_or_incomplete_payloads(self):
        with self.assertRaisesRegex(ValueError, "英雄"):
            validate(raw_statistics(), 103, "16.23.1")
        with self.assertRaisesRegex(ValueError, "版本"):
            validate(raw_statistics(), 63, "16.24.1")
        broken = raw_statistics()
        broken.pop("dataDate")
        with self.assertRaisesRegex(ValueError, "格式"):
            validate(broken, 63, "16.23")
        broken = raw_statistics()
        broken["pools"] = [None]
        with self.assertRaisesRegex(ValueError, "强化池"):
            validate(broken, 63, "16.23")

    def test_stale_cache_is_returned_with_flag_when_upstream_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "63.json"
            path.write_text(json.dumps(raw_statistics()), encoding="utf-8")
            old = time.time() - 9 * 3600
            os.utime(path, (old, old))
            with patch("urllib.request.urlopen", side_effect=OSError("offline")):
                data = MayhemStatistics(folder).load(63, "16.23.1")
            self.assertTrue(data["_stale"])
            self.assertEqual(data["pools"][0]["augments"][0]["pickRate"], .4)

    def test_observation_ignores_global_fallback_and_unavailable_stages(self):
        augment = {"id": "infernal_conduit", "rarity": "silver", "gameId": 1045}
        data = raw_statistics()
        self.assertIsNotNone(observation(data, 63, augment, "16.23.1", 11))
        data["pools"][0]["augments"][0]["source"] = "global"
        self.assertIsNone(observation(data, 63, augment, "16.23.1", 11))
        data["pools"][0]["augments"][0]["source"] = "stage"
        data["pools"][0]["augments"][0]["availableStages"] = [1]
        self.assertIsNone(observation(data, 63, augment, "16.23.1", 11))

    def test_apply_evidence_assigns_tiers_and_evidence_text(self):
        rows = [{"id": "a", "rarity": "silver", "gameId": 1045, "score": 5,
                 "reasons": ["reason"], "fitWarning": "warning", "priority": "low"}]
        apply_evidence(rows, raw_statistics(), 63, "16.23.1", 11)
        self.assertEqual(rows[0]["evidence"], "hero-statistics")
        self.assertEqual(rows[0]["statTier"], "S")
        self.assertEqual(rows[0]["priority"], "normal")
        self.assertIn("统计优先", rows[0]["fitWarning"])
        self.assertIn("登场 40.0%", evidence_text(rows[0]))
        self.assertIn("缺少该英雄统计", evidence_text({"statistics": None}))


if __name__ == "__main__":
    unittest.main()
