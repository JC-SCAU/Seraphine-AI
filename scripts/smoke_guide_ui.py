"""Exercise the offline guide UI with real bundled data and actual user controls."""
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication
from app.view.guide_interface import GuideInterface

app = QApplication([])
page = GuideInterface()
page.resize(1250, 980)
page.show()
app.processEvents()
assert page.result and page.result["champion"]["id"] == "Ahri"
assert "本局行动建议" in page.views["overview"].toPlainText()
page.mayhem_example.click()
app.processEvents()
assert page.result and page.result["champion"]["id"] == "Brand", page.last_error
assert page.tabs.currentIndex() == 3
assert "炼狱导管" in page.views["mayhem"].toPlainText()
assert len(page.result["augments"]["suggestions"]) == 3
page.search_text.setText("珠光")
assert "珠光" in page.catalog_view.toPlainText()
page.search_kind.setCurrentIndex(1)
page.search_text.setText("无尽")
assert "无尽之刃" in page.catalog_view.toPlainText()
page.offered.setText("不存在的强化")
page.analyze_button.click()
assert page.result is None
assert "未生成建议" in page.views["mayhem"].toPlainText()
page.load_mayhem_example()
if len(sys.argv) > 1:
    page.grab().save(sys.argv[1])
page.close()
print("Guide UI: SR, Mayhem offers, catalog search, validation, stale result clearing: passed")
