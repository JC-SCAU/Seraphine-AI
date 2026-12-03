"""Headless Qt navigation/page smoke test with a real Python-to-Node analysis."""
import asyncio
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("APPDATA", str(Path.cwd() / "work" / "smoke-profile"))
from PyQt5.QtWidgets import QApplication
from qasync import QEventLoop
from app.view.ai_interface import AiInterface

app = QApplication([])
loop = QEventLoop(app)
asyncio.set_event_loop(loop)
page = AiInterface()
page.resize(1050, 900)
page.show()

async def smoke():
    page.load_demo()
    for _ in range(100):
        await asyncio.sleep(.05)
        if page.context:
            break
    assert page.context and page.context["demo"]
    assert "合成演示" in page.output.toPlainText()
    assert page.context["suggestions"]
    if len(sys.argv) > 1:
        page.grab().save(sys.argv[1])
    page.on_phase("None")
    page.close()
    print("Qt AI page + demo + Python/Node bridge: passed")

with loop:
    loop.run_until_complete(smoke())
