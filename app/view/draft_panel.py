"""Visible DraftGap pick analysis using Seraphine's native Fluent components."""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy
from app.common.qfluentwidgets import StrongBodyLabel, BodyLabel, CaptionLabel, SubtitleLabel, ProgressBar, ComboBox, TransparentPushButton
from app.components.animation_frame import CardWidget
from app.components.game_icon import GameIcon

ROLES = ['上单', '打野', '中单', '下路', '辅助']


def text(value='', strong=False):
    label = StrongBodyLabel(value) if strong else BodyLabel(value)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


class DraftRow(QWidget):
    clicked = pyqtSignal()
    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 5, 0, 5)
        self.icon = GameIcon(42, self)
        row.addWidget(self.icon)
        column = QVBoxLayout()
        column.setSpacing(3)
        self.title, self.detail = text(strong=True), text()
        column.addWidget(self.title)
        column.addWidget(self.detail)
        row.addLayout(column, 1)
        relations = QVBoxLayout()
        relations.setSpacing(3)
        self.relations = []
        for _ in range(2):
            relation = QWidget(self)
            line = QHBoxLayout(relation)
            line.setContentsMargins(0, 0, 0, 0)
            caption, icon = CaptionLabel('', relation), GameIcon(24, relation)
            line.addWidget(caption)
            line.addWidget(icon)
            relations.addWidget(relation)
            self.relations.append((relation, caption, icon))
            relation.hide()
        row.addLayout(relations)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def fill(self, champion, title, detail, tooltip=''):
        self.icon.set_record('champions', champion)
        self.title.setText(title)
        self.detail.setText(detail)
        self.setToolTip((champion.get('title') or champion.get('name', '')) + '\n' + tooltip)
        for widget, _, _ in self.relations:
            widget.hide()

    def show_relations(self, relations):
        for (widget, caption, icon), (prefix, champion) in zip(self.relations, relations):
            caption.setText(prefix)
            icon.set_record('champions', champion)
            widget.show()


class DraftPanel(CardWidget):
    roleChanged = pyqtSignal(object)
    championClicked = pyqtSignal(dict)
    def __init__(self, champions, parent=None):
        super().__init__(parent)
        self.champions = champions
        self.result = None
        self.phase = None
        self.setBorderRadius(6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(9)
        top = QHBoxLayout()
        top.addWidget(StrongBodyLabel('DraftGap · 选人推荐与胜率', self))
        self.role = ComboBox(self)
        self.role.addItem('自动分路', userData=None)
        for i, role in enumerate(ROLES):
            self.role.addItem(role, userData=i)
        self.role.currentIndexChanged.connect(lambda _: self.roleChanged.emit(self.role.currentData()))
        top.addWidget(self.role)
        top.addStretch()
        self.status = CaptionLabel('进入峡谷选人后自动分析，无需导入数据', self)
        top.addWidget(self.status)
        self.expand = TransparentPushButton('展开分析', self)
        self.expand.clicked.connect(lambda: self.body.setVisible(not self.body.isVisible()))
        self.expand.hide()
        top.addWidget(self.expand)
        layout.addLayout(top)
        self.body = QWidget(self)
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        self.summary = SubtitleLabel('', self)
        body.addWidget(self.summary)
        self.bar = ProgressBar(self)
        self.bar.setRange(0, 1000)
        body.addWidget(self.bar)
        teams = QHBoxLayout()
        self.team_icons = []
        for side in ('我方', '敌方'):
            teams.addWidget(CaptionLabel(side, self))
            slots = []
            for role in range(5):
                icon = GameIcon(44, self, reserve=True)
                teams.addWidget(icon)
                slots.append(icon)
            self.team_icons.append(slots)
            teams.addStretch()
        body.addLayout(teams)
        grid = QGridLayout()
        grid.setHorizontalSpacing(26)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        self.pick_heading = text('推荐英雄', True)
        grid.addWidget(self.pick_heading, 0, 0)
        self.ban_heading = text('优先禁用', True)
        grid.addWidget(self.ban_heading, 0, 1)
        # The pick phase means banning is already over; never show ban advice.
        self.ban_heading.hide()
        self.picks, self.bans = [], []
        for i in range(5):
            row = DraftRow(self)
            row.setCursor(Qt.PointingHandCursor)
            row.clicked.connect(lambda i=i: self.championClicked.emit(self.result['suggestions'][i]) if self.result and i < len(self.result['suggestions']) else None)
            self.picks.append(row)
            grid.addWidget(row, i+1, 0)
            if i < 3:
                ban = DraftRow(self)
                self.bans.append(ban)
                ban.hide()
                grid.addWidget(ban, i+1, 1)
        self.team_advice = text()
        grid.addWidget(self.team_advice, 4, 1, 2, 1)
        body.addLayout(grid)
        self.notes = text()
        body.addWidget(self.notes)
        layout.addWidget(self.body)
        self.body.hide()

    def reset(self):
        self.result = None
        self._result_signature = None
        self._picked = None
        self.pick_heading.setVisible(True)
        self.team_advice.show()
        self.notes.show()
        self.body.hide()
        self.status.setText('进入峡谷选人后自动分析，无需导入数据')
        self.expand.hide()

    def set_phase(self, phase):
        if phase != self.phase:
            self.phase = phase
            self.body.setVisible(self.result is not None and phase == 'ChampSelect')
        self.expand.setVisible(self.result is not None and phase != 'ChampSelect')

    def set_picked(self, picked):
        """Hide pick suggestions once the player has locked a champion.

        Ban advice is never shown during the pick phase (see _apply_row_visibility).
        """
        if getattr(self, '_picked', None) == picked:
            return
        self._picked = picked
        self.pick_heading.setVisible(not picked)
        self.team_advice.setVisible(not picked)
        self.notes.setVisible(not picked)
        # Rows already compute their own visibility from result length; reapply
        # that decision so empty placeholder rows stay hidden when unhiding.
        self._apply_row_visibility()

    def _apply_row_visibility(self):
        picked = getattr(self, '_picked', False)
        suggestions = len(self.result['suggestions']) if self.result else 0
        for i, row in enumerate(self.picks):
            row.setVisible(not picked and i < suggestions)
        # Ban advice belongs to the ban phase, which is over once picks start.
        for row in self.bans:
            row.setVisible(False)

    def show_result(self, result):
        # Champ-select updates arrive repeatedly. Repaint only when the public
        # recommendation actually changed, keeping scroll and hover stable.
        signature = (
            id(self.champions), result.get('patch'), result.get('date'),
            round(result.get('estimate', 0), 6), result.get('role'),
            result.get('replaceRole'),
            tuple((p.get('side'), p.get('role'), p.get('championKey'))
                  for p in result.get('teams', {}).get('ally', []) + result.get('teams', {}).get('enemy', [])),
            tuple((s.get('championKey'), s.get('role'), round(s.get('winrate', 0), 6))
                  for s in result.get('suggestions', [])),
            tuple(b.get('championKey') for b in result.get('bans', [])),
        )
        if getattr(self, '_result_signature', None) == signature:
            return
        self._result_signature = signature
        self.result = result
        self.body.setVisible(self.phase == 'ChampSelect')
        self.expand.setVisible(self.phase != 'ChampSelect')
        self.status.setText(f"版本 {result.get('patch', '—')} · 数据 {result['date'][:10]}")
        self.summary.setText(f"阵容估计胜率   我方 {result['estimate']:.1%}  /  敌方 {1-result['estimate']:.1%}")
        self.bar.setValue(round(result['estimate']*1000))
        inferred = {(p['side'], p['championKey']) for p in result.get('inferred', [])}
        for side_index, side in enumerate(('ally', 'enemy')):
            roster = {p['role']: p['championKey'] for p in result.get('teams', {}).get(side, [])}
            for role in range(5):
                key = roster.get(role)
                champion = self.champions.get(key)
                self.team_icons[side_index][role].set_record('champions', champion)
                name = champion['title'] if champion else '待选'
                suffix = '（推测）' if (side, key) in inferred else ''
                self.team_icons[side_index][role].setToolTip(f'{ROLES[role]} · {name}{suffix}')
        role = result.get('role')
        self.pick_heading.setText(('换选参考' if result.get('replaceRole') else '推荐英雄') + (' · ' + ROLES[role] if role is not None else ' · 各可用分路'))
        for row, item in zip(self.picks, result['suggestions']):
            champion = self.champions.get(item['championKey'], {})
            reasons = item['reasons']
            # Ratings are log-odds contributions, not additive percentage points.
            relations = []
            for key, prefix in (('counters', '应对'), ('pairings', '搭配')):
                entries = item.get(key, [])
                if entries and entries[0]['rating'] > .005:
                    entry = entries[0]
                    other = entry['championKeyB'] if entry['championKeyA'] == item['championKey'] else entry['championKeyA']
                    relations.append((prefix, self.champions.get(other, {})))
            row.fill(champion, f"{ROLES[item['role']]}   选入后 {item['winrate']:.1%}",
                f"位置胜率 {item.get('championWinrate', 0):.1%} · {item['games']:,} 场",
                '位置胜率来自当前版本统计；选入后为 DraftGap 的阵容模型估计。\n贡献分（对数胜算）：' +
                f"英雄 {reasons['champions']:+.3f} / 搭配 {reasons['synergy']:+.3f} / 对位 {reasons['matchup']:+.3f}")
            row.show_relations(relations)
        for row, item in zip(self.bans, result['bans']):
            champion = self.champions.get(item['championKey'], {})
            threats = item.get('threats', [])
            roles = '、'.join(ROLES[t['role']] for t in threats)
            row.fill(champion, f'敌方{roles}', '优先限制潜在收益')
        self._apply_row_visibility()
        damage = result['damage']
        total = sum(damage.values())
        parts = [f"{name} {damage.get(key, 0)/total:.0%}" for key, name in (('physical', '物理'), ('magic', '魔法'), ('true', '真实'))] if total else []
        timing = result.get('timing', [])
        timings = ['0–20 分钟', '20–25 分钟', '25–30 分钟', '30–35 分钟', '35 分钟后']
        advantage = timings[max(range(len(timing)), key=lambda i: timing[i])] if timing else ''
        self.team_advice.setText('伤害构成\n' + ' · '.join(parts) + ('\n\n我方统计强势期：' + advantage if advantage else ''))
        notes = ['仅统计已公开的英雄；阵容未选齐时，估计会随选人变化。']
        if inferred:
            notes.append('标注“推测”的分路由该英雄的位置登场分布推定，可在校正中调整本人分路。')
        coverage = result.get('coverage', {})
        if not coverage.get('matchup') or not coverage.get('synergy'):
            notes.append('当前数据缺少部分对位或搭配统计，对应贡献按原引擎回退处理。')
        if not result['suggestions']:
            notes.append('暂无符合分路、可用英雄及样本要求的候选。')
        self.notes.setText(' '.join(notes))
