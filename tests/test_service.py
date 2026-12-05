"""Service-layer contracts: public draft payloads, local-only coach and formatting."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.ai import service
from app.ai.review import demo_game
from app.ai.service import (DraftService, automatic_draft, draft_from_session,
                            format_draft, local_coach, review_match,
                            valid_draft_dataset)


class DraftPayloadTests(unittest.TestCase):
    def test_valid_draft_dataset_requires_v5_shape(self):
        row = {"games": 1, "wins": 1, "matchup": {}, "synergy": {},
               "damageProfile": {}, "statsByTime": {}}
        self.assertTrue(valid_draft_dataset({"date": "2026-12-01", "championData": {"266": {"statsByRole": {"2": row}}}}))
        self.assertFalse(valid_draft_dataset(None))
        self.assertFalse(valid_draft_dataset({"championData": {}}))
        incomplete = dict(row)
        incomplete.pop("matchup")
        self.assertFalse(valid_draft_dataset({"date": "x", "championData": {"266": {"statsByRole": {"2": incomplete}}}}))
        self.assertFalse(valid_draft_dataset({"date": "x", "championData": {"266": None}}))

    def test_draft_from_session_warns_on_hidden_roles_but_keeps_unavailable(self):
        session = {"myTeam": [
            {"championId": 103, "assignedPosition": "middle"},
            {"championId": 1, "assignedPosition": ""},
            {"championId": 0, "assignedPosition": "top"}],
            "theirTeam": [{"championId": 238, "assignedPosition": "MID"}],
            "actions": [[{"type": "ban", "completed": True, "championId": 99},
                         {"type": "ban", "completed": False, "championId": 50},
                         {"type": "pick", "completed": True, "championId": 12}]]}
        draft, warnings = draft_from_session(session)
        self.assertEqual(draft["ally"], [{"role": 2, "championKey": "103"}])
        self.assertEqual(draft["enemy"], [{"role": 2, "championKey": "238"}])
        self.assertEqual(draft["bans"], [99])
        self.assertEqual(draft["unavailable"], ["103", "1", "238"])
        self.assertTrue(any("1" in warning for warning in warnings))
        self.assertFalse(any("50" in warning for warning in warnings))

    def test_automatic_draft_uses_local_cell_and_omits_unknown_role(self):
        draft = automatic_draft({"localPlayerCellId": 7, "myTeam": [
            {"cellId": 7, "championId": 103, "assignedPosition": "support"},
            {"cellId": 8, "championId": 1, "assignedPosition": ""}],
            "theirTeam": [{"championId": 238, "assignedPosition": ""}]})
        self.assertEqual(draft["role"], 4)
        self.assertFalse(draft["replaceRole"])
        self.assertEqual(draft["unknownAlly"], ["1"])
        self.assertEqual(draft["unknownEnemy"], ["238"])
        no_local = automatic_draft({"myTeam": [{"cellId": 1, "championId": 103}]})
        self.assertNotIn("role", no_local)
        self.assertFalse(no_local["replaceRole"])


class FormatDraftTests(unittest.TestCase):
    def test_format_draft_reports_estimate_damage_timing_and_warnings(self):
        text = format_draft({"date": "2026-12-03", "estimate": .62,
            "suggestions": [{"name": "阿狸", "role": 2, "winrate": .55, "games": 1200}],
            "bans": [{"name": "劫"}], "damage": {"physical": 10, "magic": 80, "true": 10},
            "timing": [0, 0, 0, .8, 0], "warnings": ["样本有限"]})
        self.assertIn("62.0%", text)
        self.assertIn("阿狸 · 中单", text)
        self.assertIn("禁用建议：劫", text)
        self.assertIn("伤害类型较集中", text)
        self.assertIn("25–30 分钟", text)
        self.assertIn("样本有限", text)

    def test_format_draft_handles_empty_damage_and_no_suggestions(self):
        text = format_draft({"date": "x", "estimate": .5, "suggestions": [], "bans": [],
                             "damage": {"physical": 0, "magic": 0, "true": 0}, "timing": [0]*5})
        self.assertIn("暂无符合条件的候选", text)
        self.assertNotIn("伤害类型较集中", text)
        self.assertNotIn("相对强势期", text)


class DraftServiceTests(unittest.TestCase):
    def test_analyze_builds_request_and_returns_bridge_result(self):
        output = json.dumps({"suggestions": [], "date": "x", "bans": [], "damage": {}, "timing": []})
        result = MagicMock(returncode=0, stdout=output, stderr="")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "node.exe").write_text("fake", encoding="utf-8")
            bridge = root / "integration" / "dist" / "draftgap.cjs"
            bridge.parent.mkdir(parents=True)
            bridge.write_text("// fake", encoding="utf-8")
            with patch.object(service, "ROOT", root), patch("subprocess.run", return_value=result) as run:
                answer = DraftService().analyze({"ally": []}, "/tmp/patch.json", "/tmp/full.json", role=2)
            self.assertEqual(answer["suggestions"], [])
            payload = json.loads(run.call_args.kwargs["input"])
            self.assertEqual(payload["datasetPath"], str(Path("/tmp/patch.json").resolve()))
            self.assertEqual(payload["fullDatasetPath"], str(Path("/tmp/full.json").resolve()))
            self.assertEqual(payload["role"], 2)

    def test_analyze_reports_missing_runtime_and_bridge_failures(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(service, "ROOT", root), patch("app.ai.service.shutil.which", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "Node.js"):
                    DraftService().analyze({}, "/tmp/x.json")
            (root / "node.exe").write_text("fake", encoding="utf-8")
            with patch.object(service, "ROOT", root), patch("app.ai.service.shutil.which", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "桥接文件"):
                    DraftService().analyze({}, "/tmp/x.json")
            bridge = root / "integration" / "dist" / "draftgap.cjs"
            bridge.parent.mkdir(parents=True)
            bridge.write_text("// fake", encoding="utf-8")
            failed = MagicMock(returncode=1, stdout="", stderr="engine exploded")
            with patch.object(service, "ROOT", root), patch("subprocess.run", return_value=failed):
                with self.assertRaisesRegex(RuntimeError, "engine exploded"):
                    DraftService().analyze({}, "/tmp/x.json")


class LocalCoachTests(unittest.TestCase):
    def test_local_coach_requires_model_and_bypasses_system_proxy(self):
        with self.assertRaises(ValueError):
            local_coach({"k": "v"}, "  ")
        handler = MagicMock()
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({"message": {"content": "建议"}}).encode()
        handler.open.return_value = response
        with patch("urllib.request.build_opener", return_value=handler) as opener:
            self.assertEqual(local_coach({"k": "v"}, " llama "), "建议")
        opener.assert_called_once()
        self.assertEqual(opener.call_args.args[0].proxies, {})
        request = handler.open.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "llama")
        self.assertFalse(payload["stream"])
        self.assertEqual(request.get_header("Host"), None)

    def test_review_wrapper_delegates_without_changing_data(self):
        game = demo_game()
        game["participantIdentities"] = [{"participantId": 1, "player": {"puuid": "private"}}]
        self.assertEqual(review_match(game, 1)["metrics"]["kills"], 4)


if __name__ == "__main__":
    unittest.main()
