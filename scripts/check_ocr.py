"""Verify the real Windows OCR engine on generated card-title fixtures, not player screenshots."""
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["QT_QPA_PLATFORM"] = "windows"
from PyQt5.QtCore import QBuffer, QIODevice, Qt
from PyQt5.QtGui import QImage, QPainter, QFont, QFontDatabase
from PyQt5.QtWidgets import QApplication
from app.ai.augment_ocr import read_game_cards, extract_offers
from app.ai.guide import bundled_data

app = QApplication([])
if not {"Microsoft YaHei", "Microsoft YaHei UI", "微软雅黑"}.intersection(QFontDatabase().families()):
    print(json.dumps({"windowsOcr": "unavailable", "reason": "Chinese test font not installed"}))
    raise SystemExit(2)
bitmap = QImage(1200, 720, QImage.Format_ARGB32)
bitmap.fill(Qt.white)
painter = QPainter(bitmap)
painter.setPen(Qt.black)
painter.setFont(QFont("Microsoft YaHei", 25))
for x, name in ((120, "炼狱导管"), (500, "珠光护手"), (860, "万用瞄准镜")):
    painter.drawText(x, 330, name)
painter.end()
buffer = QBuffer()
buffer.open(QIODevice.WriteOnly)
bitmap.save(buffer, "PNG")
try:
    result = read_game_cards(bytes(buffer.data()))
    offers = extract_offers(result["lines"], result["width"], result["height"], bundled_data()["mayhem"]["augments"])
    assert offers == ["infernal_conduit", "jeweled_gauntlet", "scoped_weapons"], result
    print(json.dumps({"windowsOcr": "passed", "cards": len(offers)}))
except RuntimeError as exc:
    print(json.dumps({"windowsOcr": "unavailable", "reason": str(exc)}))
    raise SystemExit(2)
