"""Local refresh: unchanged rows are not repainted, locked picks stay picked."""
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication  # noqa: E402
from app.ai.guide import bundled_data  # noqa: E402
from app.view.draft_panel import DraftPanel  # noqa: E402
from app.view.guide_interface import AdviceCard, GuideInterface  # noqa: E402


def draft_result(replace_role=False):
    return {"date": "2026-12-03", "patch": "16.23.1", "estimate": .55,
            "teams": {"ally": [{"role": 2, "championKey": "103"}], "enemy": []},
            "suggestions": [{"championKey": "12", "role": 2, "winrate": .54,
                             "championWinrate": .51, "games": 1000,
                             "reasons": {"champions": 0, "synergy": 0, "matchup": 0},
                             "counters": [], "pairings": []}],
            "bans": [], "damage": {"physical": 1, "magic": 1, "true": 0},
            "timing": [0, 0, 0, 0, 0], "inferred": [], "coverage": {},
            "role": 2, "replaceRole": replace_role}


class RefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_advice_card_skips_identical_rows(self):
        card = AdviceCard("测试", row_count=1)
        card.show_rows([("标题", "内容", "提示")])
        card.rows[0][2].setText("手动改动")
        card.show_rows([("标题", "内容", "提示")])
        self.assertEqual(card.rows[0][2].text(), "手动改动")
        card.show_rows([("标题", "新内容", "提示")])
        self.assertEqual(card.rows[0][2].text(), "新内容")

    def test_locked_pick_is_not_labelled_as_replacement(self):
        panel = DraftPanel(bundled_data()["champions"])
        panel.show_result(draft_result(replace_role=False))
        self.assertIn("推荐英雄", panel.pick_heading.text())
        self.assertNotIn("换选", panel.pick_heading.text())
        panel.show_result(draft_result(replace_role=True))
        self.assertIn("换选参考", panel.pick_heading.text())

    def test_draft_panel_skips_identical_result(self):
        panel = DraftPanel(bundled_data()["champions"])
        result = draft_result()
        panel.show_result(result)
        panel.pick_heading.setText("保持不动")
        panel.show_result(draft_result())
        self.assertEqual(panel.pick_heading.text(), "保持不动")

    def test_bans_hidden_but_picks_toggle_on_lock(self):
        panel = DraftPanel(bundled_data()["champions"])
        result = draft_result()
        result["bans"] = [{"championKey": "12", "threats": [{"role": 2}]}]
        panel.show_result(result)
        panel.set_phase("ChampSelect")
        panel.body.show()  # isVisible() needs the parent shown; isHidden() checks the explicit flag
        panel.set_picked(False)
        self.assertFalse(panel.pick_heading.isHidden())
        self.assertTrue(any(not row.isHidden() for row in panel.picks))
        # Ban phase is over once picks start: never show ban advice.
        self.assertTrue(panel.ban_heading.isHidden())
        self.assertTrue(all(row.isHidden() for row in panel.bans))
        panel.set_picked(True)
        self.assertTrue(panel.pick_heading.isHidden())
        self.assertTrue(all(row.isHidden() for row in panel.picks))
        self.assertTrue(panel.ban_heading.isHidden())
        panel.reset()
        self.assertFalse(panel.pick_heading.isHidden())
        self.assertTrue(panel.ban_heading.isHidden())

    def test_recompute_status_does_not_hide_panel(self):
        page = GuideInterface(auto_start=False)
        page.preview = False
        page.draft_panel.show_result(draft_result())
        page.draft_panel.set_phase("ChampSelect")
        page.draft_panel.body.show()
        before = page.draft_panel.status.text()
        page.on_draft_status('正在根据双方选人计算推荐…')
        self.assertFalse(page.draft_panel.body.isHidden())
        self.assertIsNotNone(page.draft_panel.result)
        # Recompute leaves both panel and status untouched (no flicker).
        self.assertEqual(page.draft_panel.status.text(), before)
        page.close()

    def test_hover_does_not_toggle_pick_panel(self):
        panel = DraftPanel(bundled_data()["champions"])
        panel.show_result(draft_result())
        panel.set_phase("ChampSelect")
        panel.body.show()
        # Hovering a pre-pick keeps champion set but hover=True; the guide
        # interface must not call set_picked(True) in that case.
        panel.set_picked(False)
        self.assertFalse(panel.pick_heading.isHidden())
        panel.set_picked(False)  # repeated hover keeps the same state
        self.assertFalse(panel.pick_heading.isHidden())

    def test_champion_only_context_change_uses_partial_refresh(self):
        page = GuideInterface(auto_start=False)
        calls = []
        original = page.render_context

        def spy(*args, **kwargs):
            calls.append(kwargs.get("partial", False))
            return original(*args, **kwargs)

        page.render_context = spy
        base = {"connected": True, "phase": "ChampSelect", "mode": "sr",
                "champion": "103", "role": 2, "enemies": [], "session_key": "s1"}
        page.on_context(dict(base))
        changed = dict(base, champion="222", gold=900)
        page.on_context(changed)
        self.assertEqual(calls, [False, True])
        page.close()


if __name__ == "__main__":
    unittest.main()
