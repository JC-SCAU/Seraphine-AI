# coding:utf-8
import os
import sys
if "--self-test" in sys.argv:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtGui import QFont
from PyQt5.QtCore import Qt, QTranslator, QTimer
from app.common.qfluentwidgets import FluentTranslator
from qasync import QApplication, QEventLoop
import asyncio
import sys
from app.common.config import cfg, VERSION, BETA
from app.view.main_window import MainWindow


def main():
    args = sys.argv
    if '--self-test' in args:
        from scripts.check_package import check
        return check(args[args.index('--self-test') + 1])
    if len(args) == 2 and args[1] in ['--version', '-v']:
        print(BETA or VERSION)
        return

    if cfg.get(cfg.dpiScale) == "Auto":
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    else:
        os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
        os.environ["QT_SCALE_FACTOR"] = str(cfg.get(cfg.dpiScale))
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)

    font = QFont("Microsoft YaHei", 10)
    font.setStyleStrategy(QFont.PreferAntialias)
    font.setHintingPreference(QFont.PreferFullHinting)
    QApplication.setFont(font)

    app = QApplication(sys.argv)
    app.setFont(font)
    app.setAttribute(Qt.AA_DontCreateNativeWidgetSiblings)

    eventLoop = QEventLoop(app)
    asyncio.set_event_loop(eventLoop)

    appCloseEvent = asyncio.Event()
    app.aboutToQuit.connect(appCloseEvent.set)

    locale = cfg.get(cfg.language).value
    fluentTranslator = FluentTranslator(locale)
    seraphineTranslator = QTranslator()
    seraphineTranslator.load(locale, "Seraphine", ".", "./app/resource/i18n")

    app.installTranslator(fluentTranslator)
    app.installTranslator(seraphineTranslator)

    w = MainWindow()
    w.show()
    QTimer.singleShot(400, lambda: w.checkAndSwitchTo(w.aiInterface if '--review' in args or '--review-demo' in args else w.guideInterface))
    if '--review-demo' in args:
        QTimer.singleShot(450, w.aiInterface.load_demo)
    if '--draft' in args:
        QTimer.singleShot(450, w.guideInterface.load_draft_example)
    if '--mayhem' in args:
        QTimer.singleShot(450, w.guideInterface.load_mayhem_example)
    if '--snapshot' in args and args.index('--snapshot') + 1 < len(args):
        destination = args[args.index('--snapshot') + 1]
        QTimer.singleShot(1800, lambda: w.grab().save(destination))

    eventLoop.run_until_complete(appCloseEvent.wait())
    eventLoop.close()


if __name__ == '__main__':
    sys.exit(main())
