"""Runs inside the frozen executable before a public release is published."""
import json
import gc
from pathlib import Path
import sys


def check(destination):
    result = {'passed': False}
    try:
        from PyQt5.QtWidgets import QApplication
        from PyQt5.QtCore import QCoreApplication, QEvent
        from PyQt5.QtGui import QImage
        from app.ai.guide import bundled_data, DATA
        from app.ai.service import ROOT, DraftService
        from app.view.guide_interface import GuideInterface
        from app.view.ai_interface import AiInterface
        app = QApplication.instance() or QApplication([])
        references = bundled_data()
        assert len(references['champions']) >= 173
        count = 0
        for kind, records in (('champions', references['champions']), ('items', references['inventory']), ('augments', references['mayhem']['augments'])):
            for key, record in records.items():
                if record.get('iconUrl'):
                    assert not QImage(str(DATA / 'images' / kind / (key + '.png'))).isNull()
                    count += 1
        assert (ROOT / 'node.exe').is_file(), 'Missing bundled Node runtime'
        draft = DraftService().analyze({'ally': [], 'enemy': []}, ROOT / 'integration/demo-dataset.json', role=2)
        assert draft['suggestions']
        guide = GuideInterface(auto_start=False)
        guide.load_mayhem_example()
        assert guide.result and guide.extra_card.rows[0][0].icon.pixmap() is not None
        review = AiInterface()
        review.load_demo()
        assert review.context and review.context['metrics']['kills'] == 4
        assert not hasattr(review, 'analyze_button')
        review.close()
        guide.close()
        review.deleteLater()
        guide.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        gc.collect()
        result.update(passed=True, icons=count, bundledNode=True, draftgap=True, guide=True, review=True,
                      frozen=bool(getattr(sys, 'frozen', False)))
    except Exception as exc:
        import traceback
        result['error'] = str(exc)
        result['traceback'] = traceback.format_exc()
    Path(destination).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if result['passed'] else 1
