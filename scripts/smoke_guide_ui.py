"""Check the Fluent automatic dashboard, including light/dark themes and live updates."""
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication
from app.common.qfluentwidgets import setTheme, Theme
from app.view.guide_interface import GuideInterface, CorrectionDialog

app = QApplication([])
app.setFont(QFont("Microsoft YaHei", 10))
page = GuideInterface(auto_start=False)
page.resize(1080, 770)
page.show()
app.processEvents()
assert page.result is None  # Never show a fake match by default.
assert "等待" in page.hero_name.text()
page.load_sr_example()
assert page.result and page.result["champion"]["id"] == "Ahri", page.last_error
assert "中单" in page.match_info.text()
assert "1800" in page.live_info.text()
assert not page.match_plan.isHidden() and "打团" in page.fight_text.text() and "发育" in page.farm_text.text()
page.preview_context(dict(page.context, phase="ChampSelect", hover=True))
assert page.match_plan.isHidden()
page.preview_context(dict(page.context, hover=False, enemies=["238"]))
assert "选齐" in page.plan_heading.text() and not page.match_plan.isHidden()
assert page.equipment_card.rows[0][1].text()
page.load_mayhem_example()
assert page.result and page.result["champion"]["id"] == "Brand", page.last_error
assert page.match_plan.isHidden()
assert "炼狱导管" in page.extra_card.rows[0][1].text()
assert page.preview
incomplete = dict(page.context)
incomplete["offered"] = ["infernal_conduit", "jeweled_gauntlet", "unknown-new-augment"]
page.on_context(incomplete)
assert page.offers_incomplete
assert "暂缺资料" in page.extra_card.rows[0][2].text()
snapshot = dict(page.context)
snapshot.update({"mode": "aram", "champion": "222", "gold": 900, "offered": [], "role": None})
page.on_context(snapshot)
assert not page.preview
assert page.result["mode"] == "aram"
assert page.result["augments"] is None
assert "900" in page.live_info.text()
assert "中单" not in page.match_info.text()
dialog = CorrectionDialog(page)
assert dialog.mode.count() == 5
dialog.deleteLater()
for theme in (Theme.DARK, Theme.LIGHT):
    setTheme(theme)
    app.processEvents()
    assert page.result
page.load_mayhem_example()
app.processEvents()
if len(sys.argv) > 1:
    page.grab().save(sys.argv[1])
page.close()
print("Fluent dashboard: automatic context, four cards, preview isolation, correction dialog, light/dark: passed")
