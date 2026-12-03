"""Offline-first game artwork; missing/new patch icons load without blocking Qt."""
import hashlib
import os
from pathlib import Path
from urllib.parse import urlparse
from PyQt5.QtCore import Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QPixmap
from PyQt5.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PyQt5.QtWidgets import QLabel, QApplication
from app.ai.guide import DATA


class IconLoader(QNetworkAccessManager):
    ready = pyqtSignal(str)

    def __init__(self):
        super().__init__(QApplication.instance())
        self.pending = set()
        self.cache = Path(os.getenv('APPDATA', str(Path.home()))) / 'Seraphine-AI' / 'icons'

    def path(self, url):
        return self.cache / (hashlib.sha256(url.encode()).hexdigest() + '.png')

    def request(self, url):
        if url in self.pending or urlparse(url).hostname not in ('ddragon.leagueoflegends.com', 'game.gtimg.cn'):
            return
        self.pending.add(url)
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(15000)
        reply = self.get(request)
        reply.downloadProgress.connect(lambda received, total: reply.abort() if received > 512*1024 else None)
        def finished():
            if not reply.error():
                raw = bytes(reply.readAll())
                pixmap = QPixmap()
                if len(raw) <= 512*1024 and pixmap.loadFromData(raw):
                    try:
                        self.cache.mkdir(parents=True, exist_ok=True)
                        self.path(url).write_bytes(raw)
                        self.ready.emit(url)
                    except OSError:
                        pass
            self.pending.discard(url)
            reply.deleteLater()
        reply.finished.connect(finished)


_loader = None


class GameIcon(QLabel):
    def __init__(self, size=44, parent=None, reserve=False):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.size = size
        self.url = ''
        self.reserve = reserve
        global _loader
        if _loader is None:
            _loader = IconLoader()
        _loader.ready.connect(self.reload)
        self.setVisible(self.reserve)

    def set_record(self, kind=None, record=None):
        self.clear()
        self.local = None
        self.setToolTip('')
        self.setVisible(self.reserve)
        self.url = (record or {}).get('iconUrl', '')
        self.kind = kind
        self.setStyleSheet('')
        if not record:
            return
        if kind == 'augments':
            # Tencent rune art is a white transparent glyph. A rarity-coloured
            # tile preserves its contrast in both Seraphine themes.
            color = {'silver': '#526176', 'gold': '#806326', 'prismatic': '#73529a'}.get(record.get('rarity'), '#526176')
            self.setStyleSheet(f'background-color: {color}; border-radius: 6px;')
        self.setToolTip(record.get('title') or record.get('name', ''))
        key = str(record.get('key') if kind == 'champions' else record.get('id'))
        self.local = DATA / 'images' / str(kind) / (key + '.png')
        self.reload()
        if self.url and not _loader.path(self.url).exists():
            # Bundled assets are pinned to the bundled patch; only fetch newly
            # introduced assets here. Reference refresh preserves instant icons.
            if not self.local.exists():
                _loader.request(self.url)

    def reload(self, url=None):
        if url is not None and url != self.url:
            return
        path = _loader.path(self.url) if self.url and _loader.path(self.url).exists() else getattr(self, 'local', None)
        if path:
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                size = self.size - 10 if getattr(self, 'kind', None) == 'augments' else self.size
                self.setPixmap(pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.show()
