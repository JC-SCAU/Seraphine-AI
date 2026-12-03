from copy import deepcopy
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy
from app.common.qfluentwidgets import (TitleLabel, SubtitleLabel, BodyLabel, CaptionLabel,
    StrongBodyLabel, TransparentPushButton, PushButton, ComboBox, LineEdit,
    MessageBoxBase, TextEdit, RoundMenu, Action)
from app.components.seraphine_interface import SeraphineInterface
from app.components.animation_frame import CardWidget
from app.common.signals import signalBus
from app.common.style_sheet import StyleSheet
from app.lol.connector import connector
from app.ai.guide import GuideService, STYLES, tokens
from app.ai.game_context import GameContext, MODE_NAMES, PHASE_NAMES
from app.ai.guide_runtime import GuideRuntime, LocalGameTransport
from app.ai.reference_store import ReferenceStore

ROLE_NAMES = ["上单", "打野", "中单", "下路", "辅助"]


def label(text="", parent=None, strong=False):
    widget = StrongBodyLabel(text, parent) if strong else BodyLabel(text, parent)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return widget


class AdviceCard(CardWidget):
    """Seraphine animated cards with theme-aware Fluent typography."""
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setBorderRadius(6)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(18, 15, 18, 15)
        self.layout.setSpacing(9)
        self.heading = StrongBodyLabel(title, self)
        self.layout.addWidget(self.heading)
        self.rows = []
        for _ in range(3):
            row = QWidget(self)
            column = QVBoxLayout(row)
            column.setContentsMargins(0, 2, 0, 2)
            column.setSpacing(3)
            title_label, text_label = label(parent=row, strong=True), label(parent=row)
            column.addWidget(title_label)
            column.addWidget(text_label)
            self.layout.addWidget(row)
            self.rows.append((row, title_label, text_label))
        self.layout.addStretch(1)

    def show_rows(self, rows):
        for index, (widget, title, text) in enumerate(self.rows):
            widget.setVisible(index < len(rows))
            if index < len(rows):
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
            self.hero.addItem(f"{c['title']} · {c['name']}", userData=c["key"])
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
        self.service = GuideService(self.store.load())
        self.result, self.last_error = None, None
        self.context = GameContext().__dict__.copy()
        self.preview, self.overrides, self.last_session = False, {}, None
        self.runtime = GuideRuntime(self.service.champions, transport or LocalGameTransport(connector), self, self.store)
        self.runtime.contextChanged.connect(self.on_context)
        self.runtime.referencesChanged.connect(self.on_references)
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
        names = QVBoxLayout()
        names.setSpacing(4)
        self.hero_name = SubtitleLabel("等待英雄联盟客户端", self.context_card)
        self.match_info = label("连接后会自动识别模式、英雄与分路。", self.context_card)
        names.addWidget(self.hero_name)
        names.addWidget(self.match_info)
        context_layout.addLayout(names, 1)
        self.live_info = label(parent=self.context_card)
        self.live_info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        context_layout.addWidget(self.live_info)
        self.correction_button = TransparentPushButton("校正", self.context_card)
        self.correction_button.clicked.connect(self.correct)
        context_layout.addWidget(self.correction_button)
        self.layout.addWidget(self.context_card)
        preferences = QHBoxLayout()
        self.focus_text = label("进入选人后自动生成本局建议。", root)
        preferences.addWidget(self.focus_text, 1)
        preferences.addWidget(CaptionLabel("出装偏好", root))
        self.style = ComboBox(root)
        for key, name in STYLES.items():
            self.style.addItem(name, userData=key)
        self.style.setMinimumWidth(125)
        self.style.currentIndexChanged.connect(self.render_context)
        preferences.addWidget(self.style)
        self.layout.addLayout(preferences)
        grid = QGridLayout()
        grid.setSpacing(14)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.equipment_card = AdviceCard("下一步出装", root)
        self.opponent_card = AdviceCard("对手重点", root)
        self.phase_card = AdviceCard("现在怎么打", root)
        self.extra_card = AdviceCard("阵容与协作", root)
        for card, row, column in ((self.equipment_card, 0, 0), (self.opponent_card, 0, 1), (self.phase_card, 1, 0), (self.extra_card, 1, 1)):
            grid.addWidget(card, row, column)
        self.layout.addLayout(grid, 1)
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

    def client_changed(self):
        self.runtime.tracker.summoner = {}
        self.runtime.on_disconnect()
        self.runtime.request_refresh()

    def on_context(self, snapshot):
        if self.preview and snapshot.get("champion") and snapshot.get("connected"):
            self.preview = False
            self.resume_button.hide()
        if self.preview:
            return
        session = snapshot.get("session_key")
        if (session and self.last_session and session != self.last_session) or snapshot.get("phase") in ("None", "Lobby", "EndOfGame"):
            self.overrides = {}
        if session:
            self.last_session = session
        self.context = snapshot
        self.render_context()

    def on_references(self, data):
        self.service = GuideService(data)
        self.data_status.setText("资料已自动更新")
        self.render_context()

    def effective_context(self):
        ctx = deepcopy(self.context)
        for key, value in self.overrides.items():
            if value is not None and value != []:
                ctx[key] = value
        return ctx

    def waiting(self, message):
        self.result = None
        self.equipment_card.heading.setText("下一步出装")
        self.equipment_card.show_rows([("自动准备中", message)])
        self.opponent_card.show_rows([("等待对手信息", "选人时只使用已经公开的英雄；进入游戏后自动补全。")])
        self.phase_card.show_rows([("无需填写表单", "模式、分路、英雄会自动识别；对局中继续同步金币与装备。")])
        self.extra_card.heading.setText("阵容与协作")
        self.extra_card.show_rows([("资料已就绪", "无需导入数据，检测到本局英雄后即可提供建议。")])
        self.details_button.setEnabled(False)

    def render_context(self, *args):
        if not hasattr(self, "equipment_card"):
            return
        ctx = self.effective_context()
        self.last_error = None
        self.sync_status.setText("示例预览 · 模拟对局" if self.preview else "实时同步中" if ctx.get("live") else "自动同步已开启")
        self.hero_name.setText("等待英雄联盟客户端" if not ctx.get("connected") else "等待选择英雄")
        role, mode = ctx.get("role"), ctx.get("mode")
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
            self.focus_text.setText("进入选人后自动生成建议；游戏中自动刷新购买与打法。")
            self.waiting("检测到本人英雄后，自动准备本局出装。")
            return
        try:
            own = self.service.champion(ctx["champion"])
            self.hero_name.setText(own["title"] + (" · 预选" if ctx.get("hover") else ""))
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
            self.result = self.service.analyze(own["key"], enemies, role=role, style=self.style.currentData(), mode=mode,
                owned=owned, gold=ctx.get("gold") or 0, level=ctx.get("level") or 1,
                offered=offers if not self.offers_incomplete else (),
                selected=valid_augments(ctx.get("selected", [])) if mode.startswith("mayhem") else ())
            self.details_button.setEnabled(True)
            self.fill_cards(ctx)
        except Exception as exc:
            self.last_error = str(exc)
            self.waiting("本局资料暂未齐全，正在自动同步。")
            self.data_status.setToolTip(str(exc))

    def fill_cards(self, ctx):
        result = self.result
        self.equipment_card.heading.setText("下一步出装" if ctx.get("inventory_known") else "本局出装方向")
        rows = []
        for item in result["items"]["candidates"][:3]:
            cost = f"还需 {item['remainingCost']} 金币"
            if ctx.get("gold") is not None:
                cost = "装备栏已满，需先考虑替换" if item.get("spaceBlocked") else "现在可合成" if item["affordable"] else f"再攒 {max(0, item['remainingCost'] - ctx['gold'])} 金币"
            reason = next((t for t in item["reasons"][1:] if not t.startswith("利用已有组件")), item["reasons"][0])
            rows.append((item["name"] + "  ·  " + cost, reason, item["description"]))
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
            rows.append((enemy["title"], tip, "\n".join(tips)))
        self.opponent_card.show_rows(rows or [("对手尚未公开", "进入游戏后自动补全，不根据未公开信息推测。")])
        seconds = ctx.get("game_time")
        if seconds is None:
            index, focus = 0, "选人阶段 · 确认阵容，准备开局路线"
        else:
            boundaries = (480, 900) if ctx["mode"] != "sr" else (900, 1800)
            index = 0 if seconds < boundaries[0] else 1 if seconds < boundaries[1] else 2
            focus = ["前期 · 发育与换血", "中期 · 转线与资源", "后期 · 团战与推进"][index]
        phase = result["phases"][index]
        self.focus_text.setText(phase["phase"] if seconds is not None else focus)
        self.phase_card.show_rows([(f"{i+1}. {text.split('；')[0]}", "；".join(text.split('；')[1:])) for i, text in enumerate(phase["actions"][:3])])
        if result["augments"]:
            self.extra_card.heading.setText("本轮海克斯建议")
            augments = result["augments"]
            if augments["offeredOnly"]:
                rows = []
                for index, a in enumerate(augments["suggestions"][:3]):
                    reason = next((r for r in a["reasons"] if not r.startswith("公开登场率")), "结合英雄与已选强化比较。")
                    rows.append((("优先考虑 · " if index == 0 else "备选 · ") + a["name"], reason, a["description"]))
                self.extra_card.show_rows(rows)
            else:
                hint = "卡片出现时会在本机自动识别并比较，无需输入名称。"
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
            self.render_context()

    def show_preview_menu(self):
        menu = RoundMenu(parent=self)
        menu.addAction(Action("峡谷对局预览", triggered=self.load_sr_example))
        menu.addAction(Action("海斗对局预览", triggered=self.load_mayhem_example))
        menu.exec(self.preview_button.mapToGlobal(self.preview_button.rect().bottomLeft()))

    def preview_context(self, snapshot):
        self.preview, self.overrides = True, {}
        self.context = {**GameContext().__dict__, **snapshot}
        self.resume_button.show()
        self.render_context()

    def load_sr_example(self):
        self.preview_context({"connected": True, "phase": "InProgress", "mode": "sr", "champion": "103", "role": 2,
            "enemies": ["238", "99", "266"], "enemy_roles": {"238": 2}, "gold": 1800, "level": 11,
            "owned": ["1058", "1026"], "inventory_known": True, "game_time": 1104, "live": True})

    def load_mayhem_example(self):
        self.preview_context({"connected": True, "phase": "InProgress", "mode": "mayhem", "champion": "63",
            "enemies": ["266", "16", "222"], "gold": 3000, "level": 11, "owned": ["1026", "1052"],
            "inventory_known": True, "game_time": 714, "live": True, "offered": ["infernal_conduit", "jeweled_gauntlet", "scoped_weapons"]})

    def resume_auto(self):
        self.preview, self.overrides = False, {}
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
        text = TextEdit(dialog)
        text.setReadOnly(True)
        lines = ["以下是可替代的出装候选，不是应同时购买的六件套。", ""]
        for item in result["items"]["candidates"][:6]:
            lines += [item["name"], "；".join(item["reasons"]), item["description"], ""]
        for threat in result["enemies"]:
            lines += ["应对 " + threat["champion"]["title"], *[tip for tip in threat["champion"]["enemyTips"] if not (threat["champion"]["id"] == "Aatrox" and "复活" in tip)], ""]
        manifest = result["manifest"]
        lines += [f"资料版本：Riot {manifest['ddragonVersion']} / 海斗 {manifest['mayhemPatch']}", "Data: arammayhem.com (CC BY 4.0) · https://arammayhem.com/data/", *result["limitations"]]
        text.setPlainText("\n".join(lines))
        text.setMinimumSize(620, 440)
        dialog.viewLayout.addWidget(text)
        dialog.yesButton.setText("知道了")
        dialog.cancelButton.hide()
        dialog.exec()
