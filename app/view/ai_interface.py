import asyncio
import json
from pathlib import Path

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                             QTextEdit, QFileDialog, QCheckBox, QSpinBox)
from qasync import asyncSlot

from app.common.qfluentwidgets import PushButton, ComboBox, TitleLabel, BodyLabel, TextEdit
from app.components.seraphine_interface import SeraphineInterface
from app.common.signals import signalBus
from app.lol.connector import connector
from app.ai.service import (DraftService, ROOT, ROLE_NAMES, draft_from_session,
                            format_draft, review_match, local_coach)


class AiInterface(SeraphineInterface):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiInterface")
        self.service = DraftService()
        self.dataset = None
        self.full_dataset = None
        self.context = None
        self.generation = 0
        self.pending_session = None
        self.sync_warnings = []
        self.unavailable = []
        self.analysis_lock = asyncio.Lock()
        self.demo = False
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = QLabel("Seraphine AI · 选人 / 阵容 / 复盘")
        title.setStyleSheet("font-size: 22px; font-weight: 600")
        layout.addWidget(title)
        note = QLabel("DraftGap 统计引擎 + Ollama 本地教练。统计建议仅供参考；不自动操作选人。")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = QHBoxLayout()
        self.download_button = PushButton("下载 / 更新数据")
        self.import_button = PushButton("导入 v5 数据集")
        self.full_button = PushButton("导入 30 天数据")
        self.demo_button = PushButton("体验演示数据")
        for button in (self.download_button, self.import_button, self.full_button, self.demo_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.status = QLabel("尚未加载数据。可联网下载、导入本地数据，或体验明确标记的合成演示。")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.sync = QCheckBox("实时同步客户端选人（召唤师峡谷常规选人）")
        self.sync.setChecked(True)
        layout.addWidget(self.sync)
        self.ally = QLineEdit()
        self.enemy = QLineEdit()
        self.bans = QLineEdit()
        for label, field, placeholder in (
            ("己方", self.ally, "位置:英雄ID，例如 0:266,1:64（0上 1野 2中 3下 4辅）"),
            ("敌方", self.enemy, "例如 2:103,3:222"),
            ("已禁用", self.bans, "英雄ID，以逗号分隔")):
            line = QHBoxLayout()
            line.addWidget(QLabel(label))
            field.setPlaceholderText(placeholder)
            line.addWidget(field)
            layout.addLayout(line)
        row = QHBoxLayout()
        self.role = ComboBox()
        self.role.addItems(["所有空缺位置"] + ROLE_NAMES)
        self.analyze_button = PushButton("分析阵容与选人")
        row.addWidget(self.role)
        row.addWidget(self.analyze_button)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.latest_button = PushButton("复盘我最近一局")
        self.review_button = PushButton("导入对局 JSON 复盘")
        self.participant = QSpinBox()
        self.participant.setRange(1, 20)
        row.addWidget(self.latest_button)
        row.addWidget(self.review_button)
        row.addWidget(QLabel("导入时 participantId"))
        row.addWidget(self.participant)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.model = QLineEdit()
        self.model.setPlaceholderText("Ollama 已安装的模型名，例如 qwen2.5:7b")
        self.coach_button = PushButton("本地 AI 教练")
        row.addWidget(self.model)
        row.addWidget(self.coach_button)
        layout.addLayout(row)
        self.output = TextEdit()
        self.output.setReadOnly(True)
        self.output.setMinimumHeight(340)
        layout.addWidget(self.output)
        self.setWidget(content)
        self.setWidgetResizable(True)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(900)
        self.timer.timeout.connect(self.apply_session)
        signalBus.champSelectChanged.connect(self.on_session)
        signalBus.gameStatusChanged.connect(self.on_phase)
        signalBus.lolClientEnded.connect(lambda: self.on_phase("Disconnected"))
        self.download_button.clicked.connect(self.download)
        self.import_button.clicked.connect(lambda: self.import_dataset(False))
        self.full_button.clicked.connect(lambda: self.import_dataset(True))
        self.demo_button.clicked.connect(self.load_demo)
        self.analyze_button.clicked.connect(self.analyze)
        self.review_button.clicked.connect(self.import_review)
        self.latest_button.clicked.connect(self.review_latest)
        self.coach_button.clicked.connect(self.coach)
        for field in (self.ally, self.enemy, self.bans):
            field.textEdited.connect(self.manual_edit)
        self.role.currentIndexChanged.connect(self.invalidate)

        # Player-facing review first. Import/debug controls live behind an optional expander.
        self.takeWidget()
        layout.removeWidget(self.output)
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(24, 24, 24, 24)
        outer_layout.setSpacing(14)
        outer_layout.addWidget(TitleLabel("统计与复盘", outer))
        outer_layout.addWidget(BodyLabel("对局结束后查看最近一局的表现与改进建议。", outer))
        outer_layout.addWidget(self.latest_button)
        advanced_button = PushButton("高级选人分析", outer)
        outer_layout.addWidget(advanced_button)
        content.hide()
        outer_layout.addWidget(content)
        outer_layout.addWidget(self.output, 1)
        advanced_button.clicked.connect(lambda: content.setVisible(content.isHidden()))
        self.setWidget(outer)
        current = self.service.cache / "current-patch.json"
        full = self.service.cache / "30-days.json"
        if current.exists() and full.exists():
            self.set_statistics_paths([str(current), str(full)])

    def set_statistics_paths(self, paths):
        self.dataset, self.full_dataset = paths
        self.demo = False
        self.invalidate()
        self.status.setText("统计资料已自动载入。")
        if self.pending_session:
            self.timer.start()

    def invalidate(self, *args):
        self.generation += 1
        self.context = None

    def manual_edit(self, *args):
        self.unavailable = []
        self.sync_warnings = []
        self.invalidate()

    def on_phase(self, phase):
        if phase != "ChampSelect":
            self.timer.stop()
            self.pending_session = None
            if self.sync.isChecked():
                self.ally.clear(); self.enemy.clear(); self.bans.clear()
                self.sync_warnings = []
                self.unavailable = []
                self.invalidate()
                self.output.setPlainText("选人阶段已结束或客户端已断开；等待新的选人数据。")

    def on_session(self, event):
        if self.sync.isChecked():
            self.invalidate()
            if event.get("eventType") == "Delete":
                self.on_phase("None")
                return
            self.pending_session = event.get("data", event)
            # Throttle continuous updates; do not reset the timer on every event.
            if not self.timer.isActive():
                self.timer.start()

    @asyncSlot()
    async def apply_session(self):
        if not self.pending_session or not self.sync.isChecked():
            return
        draft, self.sync_warnings = draft_from_session(self.pending_session)
        self.unavailable = draft["unavailable"]
        self.pending_session = None
        for field, key in ((self.ally, "ally"), (self.enemy, "enemy")):
            field.setText(",".join(f"{p['role']}:{p['championKey']}" for p in draft[key]))
        self.bans.setText(",".join(map(str, draft["bans"])))
        self.invalidate()
        if self.dataset:
            await self.analyze()

    @asyncSlot()
    async def download(self):
        self.download_button.setEnabled(False)
        self.status.setText("正在下载当前版本和 30 天统计，首次加载可能较慢……")
        try:
            paths = await asyncio.to_thread(self.service.download)
            self.dataset, self.full_dataset = paths
            self.demo = False
            self.invalidate()
            self.status.setText("已加载在线统计；分析结果将显示数据日期。")
        except Exception as exc:
            self.status.setText(str(exc))
        finally:
            self.download_button.setEnabled(True)

    def import_dataset(self, full):
        path, _ = QFileDialog.getOpenFileName(self, "选择 DraftGap v5 JSON", "", "JSON (*.json)")
        if path:
            if full:
                self.full_dataset = path
            else:
                self.dataset, self.full_dataset = path, None
            self.demo = False
            self.invalidate()
            self.status.setText(f"已选择：{Path(path).name}；非演示数据由用户提供，分析时校验版本。")

    def load_demo(self):
        self.sync.setChecked(False)
        self.timer.stop()
        self.dataset = str(ROOT / "integration" / "demo-dataset.json")
        self.full_dataset = None
        self.demo = True
        self.unavailable = []
        self.sync_warnings = []
        self.invalidate()
        self.ally.setText("0:266,1:64")
        self.enemy.setText("2:103,3:222")
        self.bans.clear()
        self.role.setCurrentIndex(3)
        self.status.setText("演示模式：全部统计为合成数据，只用于功能验证，不可用于实战决策。")
        self.analyze_button.click()

    @staticmethod
    def parse_team(text):
        result = []
        for part in text.split(","):
            if part.strip():
                role, champion = part.strip().split(":")
                result.append({"role": int(role), "championKey": str(int(champion))})
        return result

    @asyncSlot()
    async def analyze(self):
        if not self.dataset:
            self.status.setText("请先加载数据集。")
            return
        generation = self.generation
        try:
            draft = {"ally": self.parse_team(self.ally.text()), "enemy": self.parse_team(self.enemy.text()),
                     "bans": [int(s.strip()) for s in self.bans.text().split(",") if s.strip()],
                     "unavailable": self.unavailable}
            role = self.role.currentIndex() - 1
            async with self.analysis_lock:
                if generation != self.generation:
                    return
                result = await asyncio.to_thread(self.service.analyze, draft, self.dataset,
                                                self.full_dataset, None if role < 0 else role)
            if generation != self.generation:
                return
            result["warnings"].extend(self.sync_warnings)
            if not self.full_dataset:
                result["warnings"].append("使用单个数据集估计搭配与克制；可导入独立 30 天数据改善估计。")
            result["demo"] = self.demo
            self.context = result
            prefix = "【合成演示数据，禁止用于实战】\n\n" if self.demo else ""
            self.output.setPlainText(prefix + format_draft(result))
        except Exception as exc:
            if generation == self.generation:
                self.context = None
                self.output.setPlainText(f"分析失败：{exc}")

    def show_review(self, game, participant_id):
        self.invalidate()
        self.context = review_match(game, participant_id)
        self.output.setPlainText(json.dumps(self.context, ensure_ascii=False, indent=2))

    def import_review(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入 LCU 对局详情 JSON", "", "JSON (*.json)")
        if path:
            try:
                self.show_review(json.loads(Path(path).read_text(encoding="utf-8")), self.participant.value())
            except Exception as exc:
                self.output.setPlainText(f"复盘失败：{exc}")

    @asyncSlot()
    async def review_latest(self):
        self.latest_button.setEnabled(False)
        try:
            if connector.lcuSess is None:
                raise RuntimeError("请先连接英雄联盟客户端")
            summoner = await connector.getCurrentSummoner()
            history = await connector.getSummonerGamesByPuuid(summoner["puuid"], 0, 0)
            games = history.get("games", [])
            if not games:
                raise ValueError("没有可用的最近对局")
            game = await connector.getGameDetailByGameId(games[0]["gameId"])
            identity = next((i for i in game.get("participantIdentities", [])
                             if i.get("player", {}).get("puuid") == summoner["puuid"]
                             or i.get("player", {}).get("summonerId") == summoner.get("summonerId")), None)
            if not identity:
                raise ValueError("无法在最近对局确认本人身份；请导入 JSON 并指定 participantId")
            self.show_review(game, identity["participantId"])
        except Exception as exc:
            self.output.setPlainText(f"复盘失败：{exc}")
        finally:
            self.latest_button.setEnabled(True)

    @asyncSlot()
    async def coach(self):
        if not self.context:
            self.output.setPlainText("请先完成阵容分析或赛后复盘。")
            return
        generation = self.generation
        context = self.context
        self.coach_button.setEnabled(False)
        try:
            answer = await asyncio.to_thread(local_coach, context, self.model.text())
            if generation == self.generation and context is self.context:
                self.output.append("\nAI 教练（模型生成建议）\n" + answer)
        except Exception as exc:
            self.output.append(f"\n本地模型不可用：{exc}。请先启动 Ollama 并安装所填模型。")
        finally:
            self.coach_button.setEnabled(True)
