import asyncio
import subprocess
from copy import deepcopy
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy
from app.common.qfluentwidgets import (TitleLabel, SubtitleLabel, BodyLabel, CaptionLabel,
    StrongBodyLabel, TransparentPushButton, PushButton, ComboBox, LineEdit,
    MessageBoxBase, TextEdit, RoundMenu, Action, ScrollArea)
from app.components.seraphine_interface import SeraphineInterface
from app.components.animation_frame import CardWidget
from app.common.signals import signalBus
from app.common.style_sheet import StyleSheet
from app.lol.connector import connector
from app.ai.match_plan import timing_request, phase_edges, plan
from app.ai.guide import GuideService, STYLES, tokens, DATA
from app.ai.game_context import GameContext, MODE_NAMES, PHASE_NAMES
from app.ai.guide_runtime import GuideRuntime, LocalGameTransport
from app.ai.reference_store import ReferenceStore
from app.components.game_icon import GameIcon
from app.view.draft_panel import DraftPanel
from app.view.mayhem_board import MayhemBoard
from app.ai.mayhem_statistics import evidence_text

ROLE_NAMES = ["上单", "打野", "中单", "下路", "辅助"]


def label(text="", parent=None, strong=False):
    widget = StrongBodyLabel(text, parent) if strong else BodyLabel(text, parent)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return widget


class AdviceCard(CardWidget):
    """Seraphine animated cards with theme-aware Fluent typography."""
    def __init__(self, title, parent=None, row_count=3):
        super().__init__(parent)
        self.setBorderRadius(6)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(18, 15, 18, 15)
        self.layout.setSpacing(9)
        self.heading = StrongBodyLabel(title, self)
        self.layout.addWidget(self.heading)
        self.rows = []
        for _ in range(row_count):
            row = QWidget(self)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            icon = GameIcon(44, row)
            row_layout.addWidget(icon)
            row.icon = icon
            column = QVBoxLayout()
            row_layout.addLayout(column, 1)
            column.setContentsMargins(0, 2, 0, 2)
            column.setSpacing(3)
            title_label, text_label = label(parent=row, strong=True), label(parent=row)
            column.addWidget(title_label)
            column.addWidget(text_label)
            pairs = QHBoxLayout()
            pairs.setSpacing(5)
            row.pair_label = CaptionLabel('配装候选', row)
            row.pair_label.hide()
            pairs.addWidget(row.pair_label)
            row.pair_icons = [GameIcon(25, row), GameIcon(25, row)]
            for pair_icon in row.pair_icons:
                pairs.addWidget(pair_icon)
            pairs.addStretch()
            column.addLayout(pairs)
            self.layout.addWidget(row)
            self.rows.append((row, title_label, text_label))
        self.layout.addStretch(1)

    def show_rows(self, rows):
        # Skip identical repaints: the dashboard refreshes on every live tick,
        # and rewriting unchanged labels makes the whole page flicker.
        def key(record):
            return record.get('id') if isinstance(record, dict) else None

        signature = []
        for row in rows:
            icon = row[3] if len(row) > 3 else None
            icon_key = (icon[0], key(icon[1])) if isinstance(icon, (tuple, list)) and len(icon) == 2 else None
            pairs = tuple(key(item) for item in (row[4] if len(row) > 4 else []))
            signature.append((row[0], row[1], row[2] if len(row) > 2 else '', icon_key, pairs))
        signature = tuple(signature)
        if getattr(self, '_row_signature', None) == signature:
            return
        self._row_signature = signature
        for index, (widget, title, text) in enumerate(self.rows):
            widget.setVisible(index < len(rows))
            if index < len(rows):
                icon = rows[index][3] if len(rows[index]) > 3 else (None, None)
                widget.icon.set_record(*icon)
                pairs = rows[index][4] if len(rows[index]) > 4 else []
                widget.pair_label.setVisible(bool(pairs))
                for i, pair_icon in enumerate(widget.pair_icons):
                    pair_icon.set_record('items', pairs[i] if i < len(pairs) else None)
                title.setText(rows[index][0])
                text.setText(rows[index][1])
                text.setToolTip(rows[index][2] if len(rows[index]) > 2 else "")


class CorrectionDialog(MessageBoxBase):
    def __init__(self, page):
        super().__init__(page.window())
        self.viewLayout.addWidget(SubtitleLabel("校正自动识别", self))
        self.viewLayout.addWidget(label("通常无需调整。换线或客户端未提供信息时，可在这里临时校正。", self))
        self.mode, self.role, self.hero = ComboBox(self), ComboBox(self), ComboBox(self)
        self.mode.addItem("自动识别", userData=None)
        for key, name in MODE_NAMES.items():
            self.mode.addItem(name, userData=key)
        self.role.addItem("自动识别", userData=None)
        for index, name in enumerate(ROLE_NAMES):
            self.role.addItem(name, userData=index)
        self.hero.addItem("自动识别本人英雄", userData=None)
        for c in sorted(page.service.champions.values(), key=lambda c: c["id"]):
            self.hero.addItem(f"{c['title']} · {c['name']}", icon=QIcon(str(DATA / "images/champions" / (c["key"] + ".png"))), userData=c["key"])
        self.offers = LineEdit(self)
        self.offers.setPlaceholderText("留空自动识别；必要时填写本轮强化名称")
        for title, field in (("模式", self.mode), ("分路", self.role), ("英雄 / 离线查询", self.hero), ("海克斯选项", self.offers)):
            self.viewLayout.addWidget(label(title, self, strong=True))
            self.viewLayout.addWidget(field)
        for key, field in (("mode", self.mode), ("role", self.role), ("champion", self.hero)):
            field.setCurrentIndex(max(0, field.findData(page.overrides.get(key))))
        self.offers.setText(",".join(page.overrides.get("offered", [])))
        self.yesButton.setText("应用")
        self.cancelButton.setText("取消")
        self.widget.setMinimumWidth(440)


class GuideInterface(SeraphineInterface):
    def __init__(self, parent=None, auto_start=True, transport=None, store=None):
        super().__init__(parent)
        self.setObjectName("guideInterface")
        self.store = store or ReferenceStore()
        self.mayhem_statistics = {}
        self.service = GuideService(self.store.load(), self.mayhem_statistics)
        self.result, self.last_error = None, None
        self.context = GameContext().__dict__.copy()
        self.preview, self.overrides, self.last_session = False, {}, None
        self.runtime = GuideRuntime(self.service.champions, transport or LocalGameTransport(connector), self, self.store)
        self.runtime.contextChanged.connect(self.on_context)
        self.runtime.referencesChanged.connect(self.on_references)
        self.runtime.mayhemStatisticsReady.connect(self.on_mayhem_statistics)
        signalBus.champSelectChanged.connect(self.runtime.on_champ_select)
        signalBus.gameStatusChanged.connect(self.runtime.on_phase)
        signalBus.lolClientEnded.connect(self.runtime.on_disconnect)
        signalBus.lolClientStarted.connect(lambda _: self.runtime.request_refresh())
        signalBus.lolClientChanged.connect(lambda _: self.client_changed())
        root = QWidget()
        root.setObjectName("guideContent")
        self.layout = QVBoxLayout(root)
        self.layout.setContentsMargins(24, 20, 24, 20)
        self.layout.setSpacing(14)
        heading = QHBoxLayout()
        heading.addWidget(TitleLabel("对局助手", root))
        heading.addStretch()
        self.sync_status = CaptionLabel("自动同步已开启", root)
        heading.addWidget(self.sync_status)
        self.preview_button = TransparentPushButton("预览效果", root)
        self.preview_button.clicked.connect(self.show_preview_menu)
        heading.addWidget(self.preview_button)
        self.layout.addLayout(heading)
        self.context_card = CardWidget(root)
        self.context_card.setBorderRadius(6)
        context_layout = QHBoxLayout(self.context_card)
        context_layout.setContentsMargins(18, 14, 18, 14)
        self.hero_icon = GameIcon(64, self.context_card)
        context_layout.addWidget(self.hero_icon)
        names = QVBoxLayout()
        names.setSpacing(4)
        self.hero_name = SubtitleLabel("等待英雄联盟客户端", self.context_card)
        self.match_info = label("连接后会自动识别模式、英雄与分路。", self.context_card)
        names.addWidget(self.hero_name)
        names.addWidget(self.match_info)
        owned_strip = QHBoxLayout()
        owned_strip.setSpacing(4)
        self.owned_icons = [GameIcon(26, self.context_card) for _ in range(6)]
        self.selected_icons = [GameIcon(26, self.context_card) for _ in range(6)]
        for icon in self.owned_icons + self.selected_icons:
            owned_strip.addWidget(icon)
        owned_strip.addStretch()
        names.addLayout(owned_strip)
        context_layout.addLayout(names, 1)
        self.live_info = label(parent=self.context_card)
        self.live_info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        context_layout.addWidget(self.live_info)
        self.correction_button = TransparentPushButton("校正", self.context_card)
        self.correction_button.clicked.connect(self.correct)
        context_layout.addWidget(self.correction_button)
        self.layout.addWidget(self.context_card)
        self.draft_panel = DraftPanel(self.service.champions, root)
        self.draft_panel.roleChanged.connect(self.draft_role_changed)
        self.draft_panel.championClicked.connect(self.show_candidate)
        self.runtime.draftReady.connect(self.on_draft_result)
        self.runtime.draftStatus.connect(self.on_draft_status)
        self.layout.addWidget(self.draft_panel)
        self.match_plan = CardWidget(root)
        plan_layout = QVBoxLayout(self.match_plan)
        plan_layout.setContentsMargins(18, 12, 18, 12)
        self.plan_heading = label(parent=self.match_plan, strong=True)
        self.fight_text = label(parent=self.match_plan)
        self.farm_text = label(parent=self.match_plan)
        for line in (self.plan_heading, self.fight_text, self.farm_text):
            plan_layout.addWidget(line)
        self.layout.addWidget(self.match_plan)
        self.match_plan.hide()
        self._plan_key = self._plan_task = self._edges = None
        self.runtime.statisticsReady.connect(self._statistics_changed)
        preferences = QHBoxLayout()
        self.focus_text = label("进入选人后自动生成本局建议。", root)
        preferences.addWidget(self.focus_text, 1)
        preferences.addWidget(CaptionLabel("出装偏好", root))
        self.style = ComboBox(root)
        for key, name in STYLES.items():
            self.style.addItem(name, userData=key)
        self.style.setMinimumWidth(125)
        self.style.setMaximumWidth(160)
        self.style.currentIndexChanged.connect(self.render_context)
        preferences.addWidget(self.style)
        self.layout.addLayout(preferences)
        grid = QGridLayout()
        self.advice_grid = grid
        grid.setSpacing(14)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.equipment_card = AdviceCard("下一步出装", root, row_count=4)
        self.opponent_card = AdviceCard("对手重点", root)
        self.phase_card = AdviceCard("现在怎么打", root)
        self.extra_card = AdviceCard("阵容与协作", root, row_count=6)
        for card, row, column in ((self.equipment_card, 0, 0), (self.opponent_card, 0, 1), (self.phase_card, 1, 0), (self.extra_card, 1, 1)):
            grid.addWidget(card, row, column)
        self.layout.addLayout(grid, 1)
        self.mayhem_board = MayhemBoard(root)
        self.mayhem_board.selected.connect(self.mark_augment_selected)
        self.mayhem_board.undo.connect(self.undo_augment_selected)
        self.mayhem_board.rankingChanged.connect(self.render_context)
        self.layout.addWidget(self.mayhem_board)
        self.mayhem_board.hide()
        footer = QHBoxLayout()
        self.data_status = CaptionLabel("资料已自动加载", root)
        self.data_status.setToolTip("内置公开资料即时可用，后台每天检查更新；联网失败自动保留可用资料。")
        footer.addWidget(self.data_status)
        footer.addStretch()
        self.details_button = TransparentPushButton("查看详细建议", root)
        self.details_button.clicked.connect(self.show_details)
        footer.addWidget(self.details_button)
        self.resume_button = PushButton("恢复自动同步", root)
        self.resume_button.clicked.connect(self.resume_auto)
        self.resume_button.hide()
        footer.addWidget(self.resume_button)
        self.layout.addLayout(footer)
        self.setWidget(root)
        self.setWidgetResizable(True)
        StyleSheet.GUIDE_INTERFACE.apply(self)
        self.render_context()
        if auto_start:
            QTimer.singleShot(0, self.runtime.start)

    def draft_role_changed(self, role):
        self.runtime.draft_role = role
        self.runtime.request_draft()
        if self.preview and self.context.get('phase') == 'ChampSelect':
            self.runtime.schedule(self.preview_draft())

    def mark_augment_selected(self, key):
        ctx = self.effective_context()
        if not (ctx.get('mode') or '').startswith('mayhem'):
            return
        pool = 'KIWI_JADE' if ctx['mode'] == 'mayhem_classic' else 'KIWI'
        selected = self.service.augments(ctx.get('selected', []), pool)
        ids = [a['id'] for a in selected]
        if key not in ids and len(ids) < 6:
            self.overrides['selected'] = ids + [key]
            self.render_context()

    def undo_augment_selected(self):
        selected = self.overrides.get('selected', [])[:-1]
        if len(selected) <= len(self.context.get('selected', [])):
            self.overrides.pop('selected', None)
        else:
            self.overrides['selected'] = selected
        self.render_context()

    def show_candidate(self, item):
        ctx = self.effective_context()
        result = self.service.analyze(item['championKey'], ctx.get('enemies', []), role=item['role'], mode='sr')
        champion = result['champion']
        dialog = MessageBoxBase(self.window())
        title_row = QHBoxLayout()
        icon = GameIcon(56, dialog)
        icon.set_record('champions', champion)
        title_row.addWidget(icon)
        title_row.addWidget(SubtitleLabel(ROLE_NAMES[item['role']] + ' · 英雄建议', dialog))
        dialog.viewLayout.addLayout(title_row)
        dialog.viewLayout.addWidget(label(f"位置胜率 {item['championWinrate']:.1%} · 选入后阵容估计 {item['winrate']:.1%} · 样本 {item['games']:,} 场", dialog))
        card = AdviceCard('推荐出装方向', dialog)
        card.show_rows([(i['name'], '；'.join(i['reasons'][:2]), i['description'], ('items', i)) for i in result['items']['candidates'][:3]])
        dialog.viewLayout.addWidget(card)
        for phase in result['phases']:
            dialog.viewLayout.addWidget(label(phase['phase'] + '：' + '；'.join(phase['actions'][:2]), dialog))
        dialog.widget.setMinimumWidth(680)
        dialog.yesButton.setText('返回选人')
        dialog.cancelButton.hide()
        dialog.exec()

    def on_draft_result(self, result):
        if not self.preview:
            self.draft_panel.show_result(result)

    def on_draft_status(self, status):
        if not self.preview:
            # Recomputation must not reset() the panel: hiding and re-showing the
            # whole body on every pick made the selection UI jump. Keep the last
            # result visible and only update the small status line.
            if self.draft_panel.result and status == '选人变化后自动重新计算':
                return
            if status.startswith('正在根据') and self.draft_panel.result:
                return
            self.draft_panel.status.setText(status)

    def client_changed(self):
        self.runtime.tracker.summoner = {}
        self.runtime.on_disconnect()
        self.runtime.request_refresh()

    def on_context(self, snapshot):
        force_full = False
        if self.preview and snapshot.get("connected") and (snapshot.get("champion") or snapshot.get('phase') == 'ChampSelect'):
            self.preview = False
            self.draft_panel.reset()
            self.runtime.draft_signature = None
            self.runtime.request_draft()
            self.resume_button.hide()
            force_full = True
        if self.preview:
            return
        session = snapshot.get("session_key")
        if (session and self.last_session and session != self.last_session) or snapshot.get("phase") in ("None", "Lobby", "EndOfGame"):
            self.overrides = {}
        if session:
            self.last_session = session
        previous = self.context
        # Champion picks and live numbers change often; only mode/phase/connection
        # changes require the full card layout to be rebuilt.
        partial = not force_full and all(
            previous.get(key) == snapshot.get(key)
            for key in ('mode', 'phase', 'connected', 'unsupported_mode'))
        self.context = snapshot
        self.render_context(partial=partial)

    def on_references(self, data):
        self.service = GuideService(data, self.mayhem_statistics)
        self.draft_panel.champions = self.service.champions
        self.data_status.setText("资料已自动更新")
        self.render_context()

    def on_mayhem_statistics(self, payload):
        self.mayhem_statistics[payload['champion']] = payload['data']
        if str(self.effective_context().get('champion')) == payload['champion']:
            self.render_context()

    def effective_context(self):
        ctx = deepcopy(self.context)
        for key, value in self.overrides.items():
            if value is not None and value != []:
                if key == 'selected':
                    # Client-provided new choices continue to merge with manual
                    # fallback records instead of being hidden by an old override.
                    pool = 'KIWI_JADE' if ctx.get('mode') == 'mayhem_classic' else 'KIWI'
                    ids = []
                    for entry in list(ctx.get('selected', [])) + value:
                        try:
                            ids.append(self.service.augments([entry], pool)[0]['id'])
                        except (ValueError, IndexError):
                            continue
                    ctx[key] = list(dict.fromkeys(ids))[:6]
                else:
                    ctx[key] = value
        return ctx

    def waiting(self, message):
        self.result = None
        self.mayhem_board.hide()
        self.equipment_card.heading.setText("下一步出装")
        self.equipment_card.show_rows([("自动准备中", message)])
        self.opponent_card.show_rows([("等待对手信息", "选人时只使用已经公开的英雄；进入游戏后自动补全。")])
        self.phase_card.show_rows([("无需填写表单", "模式、分路、英雄会自动识别；对局中继续同步金币与装备。")])
        self.extra_card.heading.setText("阵容与协作")
        self.extra_card.show_rows([("资料已就绪", "无需导入数据，检测到本局英雄后即可提供建议。")])
        self.details_button.setEnabled(False)

    def _statistics_changed(self, paths):
        self._plan_key = None
        self.render_context(partial=True)

    async def _load_scaling(self, key):
        from app.ai.service import DraftService
        request, path = key
        try:
            result = await asyncio.to_thread(DraftService().analyze, request, path)
            edges = phase_edges(result['scaling']) if result.get('scaling') else None
        except (ValueError, RuntimeError, OSError, KeyError, TypeError, IndexError, subprocess.TimeoutExpired):
            edges = None
        if self._plan_key == key and not self.runtime.stopped:
            self._edges = edges
            self._plan_task = None
            self._show_plan(self.effective_context())

    def _show_plan(self, ctx):
        locked = (ctx.get('mode') == 'sr' and ctx.get('champion') and not ctx.get('hover')
                  and ctx.get('phase') in ('ChampSelect', 'GameStart', 'InProgress', 'Reconnect'))
        self.match_plan.setVisible(bool(locked))
        if not locked:
            self._plan_key = self._edges = None
            return
        request = timing_request(ctx)
        paths = self.runtime.draft_paths
        key = (request, paths[-1]) if request and paths else None
        if key != self._plan_key:
            self._plan_key, self._edges = key, None
            self._plan_task = self.runtime.schedule(self._load_scaling(key)) if key else None
        if self._edges is not None:
            levels = {-1: '偏弱', 0: '均衡', 1: '偏强'}
            periods = ('前期', '中期', '后期')
            title = '    ·    '.join(f'{period} {levels[edge]}' for period, edge in zip(periods, self._edges))
            self.plan_heading.setText('阵容强度    ' + title)
        else:
            hint = '双方选齐后显示阵容强度' if not request else '正在分析阵容' if self._plan_task else '阵容统计暂缺'
            self.plan_heading.setText('本局节奏    ·    ' + hint)
        self.plan_heading.setToolTip('DraftGap 双方相对强势期，分路缺失时按登场分布推测。前期 0–20 分钟，中期 20–30 分钟，后期 30 分钟后。')
        fight, farm = plan(ctx, self.service.champions, self._edges)
        self.fight_text.setText('打团    ' + fight)
        self.farm_text.setText('发育    ' + farm)

    def render_context(self, *args, partial=False):
        if not hasattr(self, "equipment_card"):
            return
        ctx = self.effective_context()
        role, mode = ctx.get("role"), ctx.get("mode")
        sea = (mode or '').startswith('mayhem')
        # Layout changes are rare; avoid removing/re-adding cards on every
        # champion pick or live gold tick, which made the page jump.
        if not partial or getattr(self, '_sea_rows', None) != sea:
            self._sea_rows = sea
            self.opponent_card.setVisible(not sea)
            self.phase_card.setVisible(not sea)
            self.advice_grid.removeWidget(self.extra_card)
            self.advice_grid.addWidget(self.extra_card, 0 if sea else 1, 1)
            self.details_button.setText('出装与强化详情' if sea else '查看详细建议')
        self._show_plan(ctx)
        self.draft_panel.setVisible(mode in (None, 'sr') and (
            self.match_plan.isHidden() or ctx.get('phase') == 'ChampSelect' or bool(self.draft_panel.result)))
        self.draft_panel.set_phase(ctx.get('phase'))
        # Only a locked champion hides suggestions. Hovering a champion is a
        # pre-pick (ctx['hover']) and must not toggle the panel, which made the
        # selection UI jump as the mouse moved.
        self.draft_panel.set_picked(bool(ctx.get('champion')) and not ctx.get('hover'))
        if ctx.get('phase') in ('None', 'Lobby', 'Matchmaking', 'EndOfGame') and self.draft_panel.result:
            self.draft_panel.reset()
        self.hero_icon.set_record('champions', self.service.champions.get(str(ctx.get('champion'))))
        for i, icon in enumerate(self.owned_icons):
            owned = ctx.get('owned', [])
            icon.set_record('items', self.service.items.get(str(owned[i])) if i < len(owned) else None)
        for i, icon in enumerate(self.selected_icons):
            selected = ctx.get('selected', [])
            record = None
            if i < len(selected):
                try:
                    record = self.service.augments([selected[i]], 'KIWI_JADE' if ctx.get('mode') == 'mayhem_classic' else 'KIWI')[0]
                except (ValueError, IndexError):
                    pass
            icon.set_record('augments', record)
        self.last_error = None
        self.sync_status.setText("示例预览 · 模拟对局" if self.preview else "实时同步中" if ctx.get("live") else "自动同步已开启")
        self.hero_name.setText("等待英雄联盟客户端" if not ctx.get("connected") else "等待选择英雄")
        self.mayhem_board.setVisible(sea and bool(ctx.get('champion')))
        self.focus_text.setVisible(True)
        self.match_info.setText(" · ".join(filter(None, [MODE_NAMES.get(mode, "模式识别中"), ROLE_NAMES[role] if role is not None and mode == "sr" else None, PHASE_NAMES.get(ctx.get("phase"), "等待对局")])))
        values = []
        if ctx.get("level") is not None:
            values.append(f"{ctx['level']} 级")
        if ctx.get("gold") is not None:
            values.append(f"{ctx['gold']} 金币")
        if ctx.get("game_time") is not None:
            seconds = int(ctx["game_time"])
            values.append(f"{seconds//60:02}:{seconds%60:02}")
        self.live_info.setText(" · ".join(values))
        if not ctx.get("champion"):
            self.focus_text.setText("点击推荐英雄查看出装与打法。" if ctx.get("phase") == "ChampSelect" and mode == "sr" else "进入选人后自动生成建议；游戏中自动刷新购买与打法。")
            self.waiting("检测到本人英雄后，自动准备本局出装。")
            return
        try:
            own = self.service.champion(ctx["champion"])
            if mode == 'mayhem':
                self.runtime.request_mayhem_statistics(own['key'], self.service.manifest['ddragonVersion'])
            self.hero_name.setText("预选英雄建议" if ctx.get("hover") else "本局对局建议")
            if mode not in MODE_NAMES:
                self.waiting("当前模式暂不提供出装建议。" if ctx.get("unsupported_mode") else "正在确认本局模式，避免使用不适用的装备与海克斯。")
                return
            enemies = [key for key in ctx.get("enemies", []) if str(key) in self.service.champions]
            owned = [key for key in ctx.get("owned", []) if str(key) in self.service.items]
            pool = "KIWI_JADE" if mode == "mayhem_classic" else "KIWI"
            def valid_augments(values):
                valid = []
                for value in values:
                    try:
                        valid.extend(a["id"] for a in self.service.augments([value], pool))
                    except ValueError:
                        pass
                return list(dict.fromkeys(valid))
            offers = valid_augments(ctx.get("offered", [])) if mode.startswith("mayhem") else []
            self.offers_incomplete = len(offers) != len(ctx.get("offered", [])) if mode.startswith("mayhem") else False
            chosen_ids = valid_augments(ctx.get('selected', [])) if mode.startswith('mayhem') else []
            if set(offers).intersection(chosen_ids):
                offers = []  # The player has recorded a choice from this round.
            self.result = self.service.analyze(own["key"], enemies, role=role, style=self.style.currentData(), mode=mode,
                owned=owned, gold=ctx.get("gold") or 0, level=ctx.get("level") or 1,
                offered=offers if not self.offers_incomplete else (),
                selected=chosen_ids, ranking=self.mayhem_board.ranking.currentData())
            self.details_button.setEnabled(True)
            self.fill_cards(ctx)
        except Exception as exc:
            self.last_error = str(exc)
            self.waiting("本局资料暂未齐全，正在自动同步。")
            self.data_status.setToolTip(str(exc))

    def fill_cards(self, ctx):
        result = self.result
        if result.get('mayhemBoard'):
            self.mayhem_board.undo_button.setVisible('selected' in self.overrides)
            actual = [a['id'] for a in result['augments']['suggestions']] if result['augments']['offeredOnly'] else []
            self.mayhem_board.fill(result['mayhemBoard'], actual)
        self.equipment_card.heading.setText("下一步出装" if ctx.get("inventory_known") else "本局出装方向")
        rows = []
        equipment = result['items']['candidates'][:3] + result['items']['boots'][:1]
        for item in equipment:
            cost = f"还需 {item['remainingCost']} 金币"
            if ctx.get("gold") is not None:
                cost = "装备栏已满，需先考虑替换" if item.get("spaceBlocked") else "现在可合成" if item["affordable"] else f"再攒 {max(0, item['remainingCost'] - ctx['gold'])} 金币"
            reason = next((t for t in item['reasons'] if t.startswith('已选强化适配')), next((t for t in item["reasons"][1:] if not t.startswith("利用已有组件")), item["reasons"][0]))
            rows.append((item["name"] + "  ·  " + cost, reason, item["description"], ("items", item)))
        self.equipment_card.show_rows(rows or [("当前装备已成形", "结合实际交战情况，考虑替换防御或穿透装备。")])
        threats = list(result["enemies"])
        enemy_roles = ctx.get("enemy_roles", {})
        threats.sort(key=lambda t: (-(enemy_roles.get(t["champion"]["key"]) == ctx.get("role") and ctx.get("role") is not None), -len(t["cc"]) - int(t["healing"])))
        rows = []
        for threat in threats[:2]:
            enemy = threat["champion"]
            tips = [tip for tip in enemy["enemyTips"] if not (enemy["id"] == "Aatrox" and "复活" in tip)]
            if threat["cc"]:
                spell = threat["cc"][0]
                tip = f"注意 {spell['key']} · {spell['name']}；关键控制交出后再换血或进场。"
            else:
                tip = tips[0] if tips else "先确认对方关键技能与队友位置，再决定交战。"
            rows.append(("对线重点" if enemy_roles.get(enemy["key"]) == ctx.get("role") and ctx.get("role") is not None else "敌方威胁", tip, "\n".join(tips), ("champions", enemy)))
        self.opponent_card.show_rows(rows or [("对手尚未公开", "进入游戏后自动补全，不根据未公开信息推测。")])
        seconds = ctx.get("game_time")
        if seconds is None:
            index, focus = 0, "选人阶段 · 确认阵容，准备开局路线"
        else:
            boundaries = (480, 900) if ctx["mode"] != "sr" else (1200, 1800)
            index = 0 if seconds < boundaries[0] else 1 if seconds < boundaries[1] else 2
            focus = ["前期 · 发育与换血", "中期 · 转线与资源", "后期 · 团战与推进"][index]
        phase = result["phases"][index]
        self.focus_text.setText('出装随已选强化调整；下方按彩、金、银查看搭配。' if ctx['mode'].startswith('mayhem') else phase["phase"] if seconds is not None else focus)
        if not self.match_plan.isHidden():
            self.focus_text.setText(focus if seconds is not None else "开局准备")
        self.phase_card.show_rows([(f"{i+1}. {text.split('；')[0]}", "；".join(text.split('；')[1:])) for i, text in enumerate(phase["actions"][:3])])
        if result["augments"]:
            self.extra_card.heading.setText("本轮海克斯建议")
            augments = result["augments"]
            if augments["offeredOnly"]:
                rows = []
                for index, a in enumerate(augments["suggestions"][:4]):
                    reason = evidence_text(a)
                    if a.get('fitWarning') and a.get('evidence') != 'hero-statistics':
                        reason += '\n' + a['fitWarning']
                    pairing = next((p for p in result['mayhemBoard']['current'] if p['id'] == a['id']), {})
                    prefix = '不优先 · ' if a.get('priority') == 'low' else '谨慎考虑 · ' if a['cautions'] else '统计优先 · ' if index == 0 and a.get('evidence') == 'hero-statistics' else '统计候选 · ' if a.get('evidence') == 'hero-statistics' else '样本不足 · ' if a.get('evidence') == 'low-sample' else '机制参考 · '
                    rows.append((prefix + a["name"], reason, a["description"], ("augments", a), pairing.get('items', [])))
                self.extra_card.show_rows(rows)
            elif result['mayhemBoard']['selected']:
                self.extra_card.heading.setText('已选海克斯与配装')
                self.extra_card.show_rows([(a['name'], a['pairReason'], a['description'], ('augments', a), a['items']) for a in result['mayhemBoard']['selected']])
            else:
                hint = "卡片出现时自动比较本轮选项；下方可提前查看彩、金、银强化与装备搭配。"
                if self.offers_incomplete:
                    hint = "本轮部分强化暂缺资料，自动更新资料后再比较；出装与打法仍可使用。"
                elif ctx.get("ocr_status") == "unavailable":
                    hint = "文字识别暂不可用；可在“校正”中临时补充，其他建议仍自动更新。"
                self.extra_card.show_rows([("等待本轮强化卡片", hint)])
        else:
            self.extra_card.heading.setText("阵容与协作")
            rows = []
            if any(t["healing"] for t in threats):
                rows.append(("协调重伤覆盖", "敌方含治疗或回复技能，避免多人重复承担同一职责。"))
            if any(len(t["cc"]) >= 2 for t in threats):
                rows.append(("保留应对控制的手段", "先处理视野和站位，再考虑解控或防御装备。"))
            self.extra_card.show_rows(rows[:2] or [("围绕队友能跟上的机会行动", "进场前确认队友位置；获得人数优势后优先推进或争取资源。")])

    def correct(self):
        dialog = CorrectionDialog(self)
        if dialog.exec():
            self.overrides = {"mode": dialog.mode.currentData(), "role": dialog.role.currentData(), "champion": dialog.hero.currentData(), "offered": tokens(dialog.offers.text())}
            if dialog.role.currentData() is not None:
                self.draft_panel.role.setCurrentIndex(dialog.role.currentData() + 1)
            self.render_context()

    def show_preview_menu(self):
        menu = RoundMenu(parent=self)
        menu.addAction(Action("DraftGap 选人预览", triggered=self.load_draft_example))
        menu.addAction(Action("峡谷对局预览", triggered=self.load_sr_example))
        menu.addAction(Action("海斗对局预览", triggered=self.load_mayhem_example))
        menu.exec(self.preview_button.mapToGlobal(self.preview_button.rect().bottomLeft()))

    def preview_context(self, snapshot):
        self.preview, self.overrides = True, {}
        self.draft_panel.reset()
        self.context = {**GameContext().__dict__, **snapshot}
        self.resume_button.show()
        self.render_context()

    def load_draft_example(self):
        self.preview_context({"connected": True, "phase": "ChampSelect", "mode": "sr", "role": 2,
            "allies": ["266", "64", "222", "412"], "enemies": ["238", "99", "104"], "champion": None})
        self.draft_panel.reset()
        self.draft_panel.status.setText("示例阵容 · 正在加载真实公开统计…")
        self.runtime.schedule(self.preview_draft())

    async def preview_draft(self):
        from app.ai.service import DraftService
        role = self.draft_panel.role.currentData() if self.draft_panel.role.currentData() is not None else 2
        try:
            service = DraftService()
            paths = await asyncio.to_thread(service.download)
            result = await asyncio.to_thread(service.analyze, {
                "ally": [{"role": role, "championKey": key} for role, key in ((0, "266"), (1, "64"), (3, "222"), (4, "412"))],
                "unknownEnemy": ["238", "99", "104"], "bans": ["157", "350"], "role": role, "replaceRole": True}, *paths)
            result['role'] = role
            current_role = self.draft_panel.role.currentData() if self.draft_panel.role.currentData() is not None else 2
            if self.preview and self.context.get('phase') == 'ChampSelect' and role == current_role:
                self.draft_panel.show_result(result)
                self.draft_panel.status.setText("示例阵容 · 真实统计 " + result['date'][:10])
        except Exception as exc:
            self.draft_panel.status.setText("公开统计暂不可用：" + str(exc)[:100])

    def load_sr_example(self):
        self.preview_context({"connected": True, "phase": "InProgress", "mode": "sr", "champion": "103", "role": 2,
            "allies": ["54", "64", "103", "222", "412"], "enemies": ["238", "99", "266", "104", "81"], "enemy_roles": {"238": 2}, "gold": 1800, "level": 11,
            "owned": ["1058", "1026"], "inventory_known": True, "game_time": 1104, "live": True})

    def load_mayhem_example(self):
        self.preview_context({"connected": True, "phase": "InProgress", "mode": "mayhem", "champion": "63",
            "enemies": ["266", "16", "222"], "gold": 3000, "level": 11, "owned": ["1026", "1052"],
            "inventory_known": True, "game_time": 714, "live": True, "offered": ["infernal_conduit", "jeweled_gauntlet", "scoped_weapons"]})

    def resume_auto(self):
        self.preview, self.overrides = False, {}
        self.draft_panel.reset()
        self.runtime.draft_signature = None
        self.runtime.request_draft()
        self.resume_button.hide()
        self.context = self.runtime.tracker.snapshot()
        self.render_context()
        self.runtime.request_refresh()

    def show_details(self):
        if not self.result:
            return
        result = self.result
        dialog = MessageBoxBase(self.window())
        dialog.viewLayout.addWidget(SubtitleLabel("本局详细建议", dialog))
        scroll = ScrollArea(dialog)
        scroll.setWidgetResizable(True)
        scroll.setMinimumSize(680, 470)
        content = QWidget(scroll)
        column = QVBoxLayout(content)
        column.setSpacing(12)
        column.addWidget(label('以下是可替代的候选，结合本局选择出装。', content))
        candidates = result['items']['candidates'][:6]
        for index in range(0, len(candidates), 3):
            card = AdviceCard('装备候选', content)
            card.show_rows([(i['name'], '；'.join(i['reasons']), i['description'], ('items', i)) for i in candidates[index:index+3]])
            column.addWidget(card)
        threats = result['enemies'] if not result['mode'].startswith('mayhem') else []
        for index in range(0, len(threats), 3):
            card = AdviceCard('对手与克制', content)
            card.show_rows([('应对要点', '；'.join(t['champion']['enemyTips']), '', ('champions', t['champion'])) for t in threats[index:index+3]])
            column.addWidget(card)
        if result['augments'] and result['augments']['offeredOnly']:
            card = AdviceCard('本轮海克斯', content)
            card.show_rows([(a['name'], '；'.join(a['reasons']), a['description'], ('augments', a)) for a in result['augments']['suggestions'][:3]])
            column.addWidget(card)
        for phase in result['phases'] if not result['mode'].startswith('mayhem') else []:
            column.addWidget(label(phase['phase'] + '：' + '；'.join(phase['actions']), content))
        manifest = result['manifest']
        column.addWidget(label(f"资料：Riot {manifest['ddragonVersion']} / 海斗 {manifest['mayhemPatch']}\nData: arammayhem.com (CC BY 4.0) · https://arammayhem.com/data/\n" + '\n'.join(result['limitations']), content))
        scroll.setWidget(content)
        dialog.viewLayout.addWidget(scroll)
        dialog.yesButton.setText("知道了")
        dialog.cancelButton.hide()
        dialog.exec()
