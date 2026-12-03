"""Rarity-separated Mayhem choices with concrete equipment pairings."""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout
from app.common.qfluentwidgets import StrongBodyLabel, CaptionLabel, TransparentPushButton, ComboBox
from app.components.animation_frame import CardWidget
from app.components.game_icon import GameIcon
from app.ai.mayhem_statistics import evidence_text


class AugmentBuildRow(QWidget):
    selected = pyqtSignal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 7, 0, 7)
        column.setSpacing(4)
        title = QHBoxLayout()
        self.icon = GameIcon(38, self)
        title.addWidget(self.icon)
        self.title = StrongBodyLabel('', self)
        self.title.setTextFormat(Qt.PlainText)
        self.title.setWordWrap(True)
        title.addWidget(self.title, 1)
        self.select = TransparentPushButton('标记已选', self)
        self.select.setToolTip('已经在游戏中拿到这个强化时，点此记录，出装建议会随之调整。')
        self.select.clicked.connect(lambda: self.selected.emit(self.augment_id))
        title.addWidget(self.select)
        column.addLayout(title)
        self.reason = CaptionLabel('', self)
        self.reason.setTextFormat(Qt.PlainText)
        self.reason.setWordWrap(True)
        self.reason.setMaximumHeight(38)
        column.addWidget(self.reason)
        self.evidence = CaptionLabel('', self)
        self.evidence.setWordWrap(True)
        self.evidence.setTextFormat(Qt.PlainText)
        column.addWidget(self.evidence)
        items = QHBoxLayout()
        items.setSpacing(5)
        items.addWidget(CaptionLabel('配装候选', self))
        self.items = [GameIcon(27, self), GameIcon(27, self)]
        for icon in self.items:
            items.addWidget(icon)
        items.addStretch()
        column.addLayout(items)

    def fill(self, augment, offered=False):
        self.augment_id = augment['id']
        self.icon.set_record('augments', augment)
        tier = augment.get('tier')
        badge = f'  {tier} · 热度' if tier else ' · 样本不足' if augment.get('statistics') else ' · 机制参考'
        self.title.setText(('本轮 · ' if offered else '') + augment['name'] + badge)
        self.evidence.setText(evidence_text(augment))
        self.evidence.setToolTip('统计仅使用对应英雄的数据；登场率沿用来源口径，不等于三选一卡片中的选择概率。')
        self.reason.setText(augment['pairReason'])
        self.reason.setToolTip(augment['pairReason'])
        self.setToolTip(augment['description'] + '\n\n' + '\n'.join(augment['reasons']))
        for i, icon in enumerate(self.items):
            item = augment['items'][i] if i < len(augment['items']) else None
            icon.set_record('items', item)
            if item:
                icon.setToolTip(item['name'] + (' · 已拥有' if item.get('alreadyOwned') else '') + '\n' + '\n'.join(item['pairReasons']))


class RarityColumn(CardWidget):
    selected = pyqtSignal(str)
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setBorderRadius(6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(3)
        layout.addWidget(StrongBodyLabel(title, self))
        self.rows = [AugmentBuildRow(self) for _ in range(10)]
        for row in self.rows:
            row.selected.connect(self.selected)
            layout.addWidget(row)
            row.hide()
        layout.addStretch()
        self.more = TransparentPushButton('更多选择', self)
        self.more.clicked.connect(self.toggle)
        layout.addWidget(self.more)
        self.expanded, self.data, self.offered = False, [], set()

    def toggle(self):
        self.expanded = not self.expanded
        self.fill(self.data, self.offered)

    def fill(self, data, offered):
        self.data, self.offered = data, offered
        count = min(len(data), 10 if self.expanded else 4)
        for i, row in enumerate(self.rows):
            row.setVisible(i < count)
            if i < count:
                row.fill(data[i], data[i]['id'] in offered)
        self.more.setText('收起' if self.expanded else f'更多选择（{len(data)}）')
        self.more.setVisible(len(data) > 4)


class MayhemBoard(QWidget):
    selected = pyqtSignal(str)
    undo = pyqtSignal()
    rankingChanged = pyqtSignal()
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        title = QHBoxLayout()
        title.addWidget(StrongBodyLabel('该英雄海克斯使用热度与配装', self))
        title.addStretch()
        self.ranking = ComboBox(self)
        self.ranking.addItem('按英雄内登场率', userData='pickrate')
        self.ranking.setEnabled(False)
        self.ranking.currentIndexChanged.connect(lambda _: self.rankingChanged.emit())
        title.addWidget(self.ranking)
        self.undo_button = TransparentPushButton('撤销已选标记', self)
        self.undo_button.clicked.connect(self.undo)
        self.undo_button.hide()
        title.addWidget(self.undo_button)
        layout.addLayout(title)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.columns = {}
        for i, (key, title) in enumerate((('prismatic', '彩色'), ('gold', '金色'), ('silver', '银色'))):
            column = RarityColumn(title, self)
            column.selected.connect(self.selected)
            self.columns[key] = column
            grid.addWidget(column, 0, i)
            grid.setColumnStretch(i, 1)
        layout.addLayout(grid)
        self.note = CaptionLabel('按英雄与已选强化匹配；先看本轮实际选项，再查完整强化池。', self)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)

    def fill(self, board, offered=()):
        for key, column in self.columns.items():
            column.fill(board['groups'][key], set(offered))
        self.note.setToolTip(board['method'])
        stat = board.get('statistics')
        if stat:
            self.note.setText(f"ARAMKit / Mayhem Cache · 版本 {stat['patch']} · {stat['date']} · 第 {board['stage']} 轮" + (' · 缓存数据' if stat['stale'] else '') + '；S/A/B 为使用热度，非强度。缺失统计仅机制参考。')
        else:
            self.note.setText('暂无当前英雄/模式的有效统计，以下仅为机制参考，不提供统计梯队。')
