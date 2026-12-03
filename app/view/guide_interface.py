from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit,
                             QComboBox, QSpinBox, QTabWidget, QTextBrowser, QSplitter,
                             QCheckBox, QCompleter, QSizePolicy)
from app.common.qfluentwidgets import PushButton
from app.components.seraphine_interface import SeraphineInterface
from app.common.signals import signalBus
from app.ai.guide import GuideService, STYLES, tokens
from app.ai import guide_render as render


class GuideInterface(SeraphineInterface):
    """Keyless offline guide, kept separate from statistics and optional LLM chat."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("guideInterface")
        self.setFont(QFont("Microsoft YaHei", 10))
        self.service = GuideService()
        self.result = None
        self.last_error = None
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(22, 18, 22, 18)
        title = QLabel("本局攻略 · 对线、出装与海斗")
        title.setStyleSheet("font-size:23px;font-weight:600;")
        layout.addWidget(title)
        manifest = self.service.manifest
        self.snapshot = QLabel(f"离线公开资料  |  Riot {manifest['ddragonVersion']}  ·  海斗 {manifest['mayhemPatch']}  ·  {manifest['counts']['champions']} 英雄 / {manifest['counts']['augments']} 海克斯")
        self.snapshot.setWordWrap(True)
        layout.addWidget(self.snapshot)
        split = QSplitter(Qt.Horizontal)
        controls = QWidget()
        controls.setMinimumWidth(255)
        controls.setMaximumWidth(335)
        form = QVBoxLayout(controls)
        form.setContentsMargins(0, 0, 12, 0)
        form.setSpacing(9)
        self.mode = QComboBox()
        for name, key in (("召唤师峡谷", "sr"), ("海克斯大乱斗", "mayhem"), ("经典海斗", "mayhem_classic")):
            self.mode.addItem(name, key)
        self.champion = QComboBox()
        self.champion.setEditable(True)
        for champion in sorted(self.service.champions.values(), key=lambda c: c["id"]):
            self.champion.addItem(f"{champion['title']} / {champion['name']} (#{champion['key']})", champion["key"])
        completer = self.champion.completer()
        completer.setFilterMode(Qt.MatchContains)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.enemies = QLineEdit()
        self.enemies.setPlaceholderText("英雄名或 ID，逗号分隔，最多 5 位")
        self.role = QComboBox()
        self.role.addItems(["上单", "打野", "中单", "下路", "辅助"])
        self.role.setCurrentIndex(2)
        self.style = QComboBox()
        for key, name in STYLES.items():
            self.style.addItem(name, key)
        self.owned = QLineEdit()
        self.owned.setPlaceholderText("已有装备 ID，如 1058,1026；组件可重复")
        self.gold = QSpinBox()
        self.gold.setRange(0, 99999)
        self.gold.setValue(3000)
        self.level = QSpinBox()
        self.level.setRange(1, 18)
        self.level.setValue(11)
        self.offered = QLineEdit()
        self.offered.setPlaceholderText("实际给出的 3–4 个海克斯，逗号分隔")
        self.selected = QLineEdit()
        self.selected.setPlaceholderText("已选强化，如 珠光护手,踢踏舞")
        for text, field in (("模式", self.mode), ("自己的英雄（可搜索）", self.champion),
                            ("对线英雄 / 敌方阵容", self.enemies), ("分路", self.role),
                            ("出装路线（可手动调整）", self.style), ("已有装备 / 组件", self.owned)):
            form.addWidget(QLabel(text)); form.addWidget(field)
        row = QHBoxLayout()
        row.addWidget(QLabel("金币")); row.addWidget(self.gold)
        row.addWidget(QLabel("等级")); row.addWidget(self.level)
        form.addLayout(row)
        form.addWidget(QLabel("本轮待选海克斯")); form.addWidget(self.offered)
        form.addWidget(QLabel("已经选定的海克斯")); form.addWidget(self.selected)
        self.sync = QCheckBox("从客户端同步本人和敌方英雄")
        form.addWidget(self.sync)
        self.analyze_button = PushButton("生成本局建议")
        form.addWidget(self.analyze_button)
        row = QHBoxLayout()
        self.sr_example = PushButton("峡谷示例")
        self.mayhem_example = PushButton("海斗示例")
        row.addWidget(self.sr_example); row.addWidget(self.mayhem_example)
        form.addLayout(row)
        self.status = QLabel("全部核心分析在本机运行，无需 API key 或模型。")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#71809b;font-size:12px;")
        form.addWidget(self.status)
        form.addStretch()
        self.tabs = QTabWidget()
        self.views = {}
        for key, label in (("overview", "行动建议"), ("equipment", "装备候选"),
                           ("opponents", "克制与技能"), ("mayhem", "海斗海克斯")):
            view = QTextBrowser()
            view.document().setDefaultFont(QFont("Microsoft YaHei", 10))
            view.setOpenExternalLinks(True)
            view.setStyleSheet("QTextBrowser {background:#fff;border:1px solid #e4e9f2;border-radius:8px;padding:16px;}")
            self.views[key] = view
            self.tabs.addTab(view, label)
        catalog_page = QWidget()
        catalog_layout = QVBoxLayout(catalog_page)
        search_row = QHBoxLayout()
        self.search_kind = QComboBox()
        self.search_kind.addItem("海克斯", "augments")
        self.search_kind.addItem("海斗装备", "items")
        self.search_text = QLineEdit()
        self.search_text.setPlaceholderText("搜索名称、ID 或机制关键词")
        search_row.addWidget(self.search_kind); search_row.addWidget(self.search_text)
        catalog_layout.addLayout(search_row)
        self.catalog_view = QTextBrowser()
        self.catalog_view.document().setDefaultFont(QFont("Microsoft YaHei", 10))
        self.catalog_view.setOpenExternalLinks(True)
        self.catalog_view.setStyleSheet(self.views["overview"].styleSheet())
        catalog_layout.addWidget(self.catalog_view)
        self.tabs.addTab(catalog_page, "资料查询")
        split.addWidget(controls); split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        split.setSizes([290, 800])
        layout.addWidget(split, 1)
        self.setWidget(root)
        self.setWidgetResizable(True)
        self.analyze_button.clicked.connect(self.analyze)
        self.sr_example.clicked.connect(self.load_sr_example)
        self.mayhem_example.clicked.connect(self.load_mayhem_example)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.search_text.textChanged.connect(self.update_catalog)
        self.search_kind.currentIndexChanged.connect(self.update_catalog)
        signalBus.champSelectChanged.connect(self.on_session)
        self.load_sr_example()
        self.update_catalog()

    def mode_changed(self, *args):
        is_mayhem = self.mode.currentData() != "sr"
        self.offered.setEnabled(is_mayhem)
        self.selected.setEnabled(is_mayhem)
        self.role.setEnabled(not is_mayhem)
        self.update_catalog()
        if self.result:
            self.analyze()

    def champion_query(self):
        index = self.champion.currentIndex()
        if index >= 0 and self.champion.currentText() == self.champion.itemText(index):
            return self.champion.currentData()
        return self.champion.currentText().strip()

    def analyze(self, *args):
        try:
            is_mayhem = self.mode.currentData() != "sr"
            self.result = self.service.analyze(self.champion_query(), tokens(self.enemies.text()),
                role=self.role.currentIndex(), style=self.style.currentData(), mode=self.mode.currentData(),
                owned=tokens(self.owned.text()), gold=self.gold.value(), level=self.level.value(),
                offered=tokens(self.offered.text()) if is_mayhem else (),
                selected=tokens(self.selected.text()) if is_mayhem else ())
            self.last_error = None
            for key, view in self.views.items():
                view.setHtml(getattr(render, key)(self.result))
            self.status.setText("已用本地快照生成建议。公开登场率不是胜率；实际商店和卡片优先。")
        except Exception as exc:
            self.result = None
            self.last_error = str(exc)
            self.status.setText("输入需修正：" + str(exc))
            # Never leave a prior successful recommendation attached to new invalid input.
            for view in self.views.values():
                view.setPlainText("未生成建议：" + str(exc))

    def load_sr_example(self):
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(0)
        self.mode.blockSignals(False)
        self.champion.setCurrentIndex(self.champion.findData("103"))
        self.enemies.setText("劫,拉克丝")
        self.role.setCurrentIndex(2)
        self.style.setCurrentIndex(0)
        self.owned.setText("1058,1026")
        self.gold.setValue(1800)
        self.offered.clear(); self.selected.clear()
        self.mode_changed()
        self.analyze()
        self.tabs.setCurrentIndex(0)

    def load_mayhem_example(self):
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(1)
        self.mode.blockSignals(False)
        self.champion.setCurrentIndex(self.champion.findData("63"))
        self.enemies.setText("亚托克斯,索拉卡,金克丝")
        self.style.setCurrentIndex(0)
        self.owned.setText("1026,1052")
        self.gold.setValue(3000)
        self.offered.setText("炼狱导管,珠光护手,万用瞄准镜")
        self.selected.clear()
        self.mode_changed()
        self.analyze()
        self.tabs.setCurrentIndex(3)

    def update_catalog(self, *args):
        if not hasattr(self, "catalog_view"):
            return
        pool = "KIWI_JADE" if self.mode.currentData() == "mayhem_classic" else "KIWI"
        rows = self.service.search(self.search_text.text(), self.search_kind.currentData(), pool)
        self.catalog_view.setHtml(render.catalog(rows, self.search_kind.currentData()))

    def on_session(self, event):
        if not self.sync.isChecked() or event.get("eventType") == "Delete":
            return
        session = event.get("data", event)
        own = next((p for p in session.get("myTeam", [])
                    if p.get("cellId") == session.get("localPlayerCellId")), None)
        if own and own.get("championId"):
            index = self.champion.findData(str(own["championId"]))
            if index >= 0:
                self.champion.setCurrentIndex(index)
            else:
                self.result = None
                self.status.setText("当前英雄不在离线快照中，请更新资料；不会沿用上一位英雄的建议。")
                for view in self.views.values():
                    view.setPlainText(self.status.text())
                return
            from app.ai.service import ROLES
            if own.get("assignedPosition", "").lower() in ROLES:
                self.role.setCurrentIndex(ROLES[own["assignedPosition"].lower()])
        self.enemies.setText(",".join(str(p["championId"]) for p in session.get("theirTeam", []) if p.get("championId", 0) > 0))
        self.analyze()
