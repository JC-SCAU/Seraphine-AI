"""Local post-game review; draft analysis lives exclusively in the main guide."""
from pathlib import Path
from datetime import datetime
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFileDialog
from qasync import asyncSlot
from app.common.qfluentwidgets import TitleLabel, SubtitleLabel, BodyLabel, StrongBodyLabel, PushButton, TransparentPushButton, ComboBox, ProgressBar
from app.components.seraphine_interface import SeraphineInterface
from app.components.animation_frame import CardWidget
from app.components.game_icon import GameIcon
from app.common.signals import signalBus
from app.ai.guide import bundled_data, DATA
from app.ai.guide_runtime import LocalGameTransport
from app.ai.review import (review_match, history_rows, identify_participant, recent_summary,
                           markdown, demo_game, mode_of, ranked_games, role_of,
                           ROLE_NAMES, QUEUE_NAMES)
from app.lol.connector import connector

MODES = {'sr': '召唤师峡谷', 'aram': '大乱斗', 'mayhem': '海克斯大乱斗', 'mayhem_classic': '经典海斗', 'unknown': '其他模式'}
ROLES = {'top': '上单', 'jungle': '打野', 'middle': '中单', 'bottom': '下路', 'support': '辅助'}


def body(text='', parent=None):
    widget = BodyLabel(text, parent)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    return widget


def value(number, percent=False):
    if number is None:
        return '暂无数据'
    return f'{number:.0%}' if percent else f'{number:g}'


class ReviewCard(CardWidget):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setBorderRadius(6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.addWidget(StrongBodyLabel(title, self))
        self.text = body(parent=self)
        layout.addWidget(self.text)
        layout.addStretch()

    def fill(self, text):
        self.text.setText(text)


class AiInterface(SeraphineInterface):
    def __init__(self, parent=None, transport=None):
        super().__init__(parent)
        self.setObjectName('aiInterface')
        self.transport = transport or LocalGameTransport(connector)
        self.references = bundled_data()
        self.context, self.games, self.summoner = None, [], {}
        self.demo, self.busy, self.generation = False, False, 0
        self.last_game_id, self.pending_end, self.end_retries = None, False, 0
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        heading = QHBoxLayout()
        heading.addWidget(TitleLabel('统计与复盘', content))
        heading.addStretch()
        self.demo_button = TransparentPushButton('查看复盘示例', content)
        self.demo_button.clicked.connect(self.load_demo)
        heading.addWidget(self.demo_button)
        self.latest_button = PushButton('刷新最近对局', content)
        self.latest_button.clicked.connect(self.review_latest)
        heading.addWidget(self.latest_button)
        layout.addLayout(heading)
        controls = QHBoxLayout()
        self.matches = ComboBox(content)
        self.matches.setMinimumWidth(330)
        self.matches.setPlaceholderText('连接客户端后自动读取最近对局')
        self.matches.currentIndexChanged.connect(self.select_match)
        controls.addWidget(self.matches, 1)
        self.export_button = TransparentPushButton('导出本局复盘', content)
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_review)
        controls.addWidget(self.export_button)
        layout.addLayout(controls)
        self.status = body('客户端连接后自动加载；对局结束后自动刷新，无需导入数据。', content)
        layout.addWidget(self.status)
        summary = CardWidget(content)
        summary_layout = QHBoxLayout(summary)
        summary_layout.setContentsMargins(18, 14, 18, 14)
        self.hero = GameIcon(60, summary)
        summary_layout.addWidget(self.hero)
        titles = QVBoxLayout()
        self.heading = SubtitleLabel('等待最近对局', summary)
        self.match_info = body('选择一局后显示个人指标、队内贡献和下局目标。', summary)
        titles.addWidget(self.heading)
        titles.addWidget(self.match_info)
        summary_layout.addLayout(titles, 1)
        self.item_icons = [GameIcon(34, summary) for _ in range(7)]
        for icon in self.item_icons:
            summary_layout.addWidget(icon)
        layout.addWidget(summary)
        grid = QGridLayout()
        self.metrics = {}
        for index, (key, title) in enumerate((('kda', 'K / D / A'), ('killParticipation', '参团率'), ('damageShare', '队伍伤害占比'), ('goldPerMinute', '金币 / 分钟'), ('csPerMinute', '补刀 / 分钟'), ('deathsPer10Minutes', '阵亡 / 十分钟'))):
            card = ReviewCard(title, content)
            self.metrics[key] = card
            card.fill('暂无数据')
            grid.addWidget(card, index//3, index%3)
            grid.setColumnStretch(index%3, 1)
        layout.addLayout(grid)
        advice = QGridLayout()
        self.improvement = ReviewCard('优先改进', content)
        self.strengths = ReviewCard('做得较好', content)
        self.goals = ReviewCard('下一局目标', content)
        self.timeline = ReviewCard('阶段资源观察', content)
        for card, row, column in ((self.improvement, 0, 0), (self.strengths, 0, 1), (self.goals, 1, 0), (self.timeline, 1, 1)):
            advice.addWidget(card, row, column)
            card.fill('等待对局数据')
        advice.setColumnStretch(0, 1)
        advice.setColumnStretch(1, 1)
        layout.addLayout(advice)
        team = CardWidget(content)
        column = QVBoxLayout(team)
        column.setContentsMargins(16, 14, 16, 14)
        column.addWidget(StrongBodyLabel('队内贡献 · 按对英雄伤害排列', team))
        self.team_rows = []
        for _ in range(5):
            row = QWidget(team)
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 3, 0, 3)
            icon, text = GameIcon(34, row), body(parent=row)
            bar = ProgressBar(row)
            bar.setRange(0, 1000)
            bar.setFixedWidth(130)
            line.addWidget(icon)
            line.addWidget(text, 1)
            line.addWidget(bar)
            column.addWidget(row)
            row.hide()
            self.team_rows.append((row, icon, text, bar))
        layout.addWidget(team)
        self.trend = body('近期趋势将在客户端提供历史记录后显示。', content)
        layout.addWidget(self.trend)
        self.limitations = body('队内五个位置职责不同，贡献名次不等于个人评分。', content)
        layout.addWidget(self.limitations)
        layout.addStretch()
        self.setWidget(content)
        self.setWidgetResizable(True)
        self.end_timer = QTimer(self)
        self.end_timer.setSingleShot(True)
        self.end_timer.timeout.connect(self.review_latest)
        signalBus.gameStatusChanged.connect(self.on_phase)
        signalBus.lolClientStarted.connect(lambda _: self.end_timer.start(1200) if not self.demo else None)
        signalBus.lolClientEnded.connect(self.client_ended)

    def on_phase(self, phase):
        if phase == 'EndOfGame':
            self.pending_end, self.end_retries = True, 0
            self.end_timer.start(2500)

    def client_ended(self):
        self.end_timer.stop()
        self.pending_end = False
        self.status.setText('客户端已断开，已加载的复盘仍可查看和导出。')

    @staticmethod
    def date_label(game):
        raw = game.get('gameCreationDate') or game.get('gameCreation')
        if isinstance(raw, (int, float)):
            return datetime.fromtimestamp(raw/1000).strftime('%m-%d %H:%M')
        return str(raw or '时间未知').replace('T', ' ')[:16]

    @asyncSlot()
    async def review_latest(self):
        if self.busy:
            if self.pending_end:
                self.end_timer.start(2000)
            return
        self.busy = True
        self.latest_button.setEnabled(False)
        self.generation += 1
        generation = self.generation
        try:
            summoner = await self.transport.lcu('/lol-summoner/v1/current-summoner')
            if not summoner or not summoner.get('puuid'):
                raise ValueError('请先连接英雄联盟客户端。')
            payload = await self.transport.lcu(f"/lol-match-history/v1/products/lol/{summoner['puuid']}/matches?begIndex=0&endIndex=9")
            games = ranked_games(history_rows(payload))
            if not games:
                raise ValueError('最近没有排位或灵活排位对局，稍后可刷新。')
            if generation != self.generation:
                return
            self.summoner, self.games = summoner, games
            self.matches.blockSignals(True)
            self.matches.clear()
            for game in games:
                participant = (game.get('participants') or [{}])[0]
                stats = participant.get('stats') or {}
                result = '胜利' if stats.get('win') is True else '失败' if stats.get('win') is False else '结果未知'
                icon = QIcon(str(DATA / 'images/champions' / (str(participant.get('championId', '')) + '.png')))
                role_name = ROLE_NAMES.get(role_of(participant), '分路未知')
                queue_name = QUEUE_NAMES.get(game.get('queueId'), '排位')
                self.matches.addItem(f"{self.date_label(game)} · {queue_name} · {role_name} · {result}", icon=icon, userData=str(game.get('gameId')))
            self.matches.setCurrentIndex(0)
            self.matches.blockSignals(False)
            await self.load_match(str(games[0]['gameId']), generation)
        except Exception as exc:
            self.status.setText(str(exc))
        finally:
            self.busy = False
            self.latest_button.setEnabled(True)
            if self.pending_end and self.end_retries < 3:
                self.end_retries += 1
                self.end_timer.start(5000)

    @asyncSlot(int)
    async def select_match(self, index):
        game_id = self.matches.itemData(index) if index >= 0 else None
        if not game_id:
            return
        self.generation += 1
        self.export_button.setEnabled(False)
        self.status.setText('正在读取所选对局…')
        try:
            await self.load_match(game_id, self.generation)
        except Exception as exc:
            self.status.setText('本局暂不可用：' + str(exc))
        finally:
            # show_review() enables export on success; restore it on failure so
            # the previously displayed report remains exportable.
            self.export_button.setEnabled(True)

    async def load_match(self, game_id, generation):
        game = await self.transport.lcu(f'/lol-match-history/v1/games/{game_id}')
        if generation != self.generation:
            return
        if not game:
            raise ValueError('客户端尚未提供本局详情。')
        summary = next((row for row in self.games if str(row.get('gameId')) == str(game_id)), None)
        rows = (summary.get('participants') or []) if summary else []
        champion_id = rows[0].get('championId') if len(rows) == 1 else None
        participant = identify_participant(game, self.summoner, champion_id=champion_id)
        if participant is None:
            raise ValueError('无法确认本局本人身份，未猜测玩家。')
        previous = self.last_game_id
        self.show_review(game, participant)
        self.last_game_id = game_id
        if game_id != previous:
            self.pending_end = False

    def show_review(self, game, participant_id, demo=False):
        report = review_match(game, participant_id)
        self.context, self.demo = report, demo
        self.export_button.setEnabled(True)
        self.hero.set_record('champions', self.references['champions'].get(report['champion']))
        result = '胜利' if report['win'] is True else '失败' if report['win'] is False else '结果未知'
        role_name = report.get('roleName', '未公开分路')
        self.heading.setText(('示例复盘 · ' if demo else '本局复盘 · ') + role_name + ' · ' + result)
        self.match_info.setText(' · '.join(filter(None, (
            report.get('queueName', '排位'), f'分路：{role_name}',
            f"{report['metrics']['minutes']:.1f} 分钟", self.date_label(game)))))
        items = {**self.references.get('inventory', {}), **self.references['items']}
        for index, icon in enumerate(self.item_icons):
            icon.set_record('items', items.get(report['items'][index]) if index < len(report['items']) else None)
        m = report['metrics']
        self.metrics['kda'].fill(' / '.join(value(m[k]) for k in ('kills', 'deaths', 'assists')) + '\nKDA ' + value(m['kda']))
        for key in self.metrics:
            if key != 'kda':
                self.metrics[key].fill(value(m[key], percent=key in ('killParticipation', 'damageShare')))
        self.improvement.fill('\n\n'.join(f"{t['title']} · {t['evidence']}\n{t['action']}" for t in report['improvements']) or '未触发基础检查项；不代表没有改进空间，请结合职责复查关键选择。')
        self.strengths.fill('\n\n'.join(report['strengths']) or '本局暂未识别出稳定的优势指标；避免仅凭一局下结论。')
        self.goals.fill('\n\n'.join(f'{i+1}. {goal}' for i, goal in enumerate(report['goals'])))
        phases = ['{}：{}'.format(p['period'], ' · '.join(f'{k} {v:g}' for k, v in p['values'].items())) for p in report['phases']]
        self.timeline.fill('\n\n'.join(phases) if phases else '客户端未提供分阶段数据，不能从汇总数字重建具体事件。')
        for index, (widget, icon, text, bar) in enumerate(self.team_rows):
            widget.setVisible(index < len(report['team']))
            if index < len(report['team']):
                row = report['team'][index]
                icon.set_record('champions', self.references['champions'].get(row['champion']))
                text.setText(('本人 · ' if row['own'] else '') + ' / '.join(value(row[k]) for k in ('kills', 'deaths', 'assists')) + ' · 伤害 ' + value(row['damage']) + ' · 占比 ' + value(row['damageShare'], percent=True))
                bar.setValue(round((row['damageShare'] or 0)*1000))
        trend = recent_summary(self.games, report['mode'], report['role']) if not demo else None
        self.trend.setText(f"最近 {trend['games']} 局同模式：{trend['wins']} 胜 {trend['games']-trend['wins']} 负 · 平均阵亡 {value(trend['averageDeaths'])}" if trend else '近期趋势：暂无足够的同模式历史记录。')
        self.limitations.setText(('短局 / 提前结束：不做常规节奏判断。\n' if report['incomplete'] else '') + report['limitations'])
        self.status.setText('示例数据 · 非真实战绩' if demo else '复盘已更新 · 只在本机分析，导出不包含玩家身份。')

    def load_demo(self):
        self.generation += 1
        self.show_review(demo_game(), 1, demo=True)

    def export_review(self):
        if not self.context:
            return
        path, _ = QFileDialog.getSaveFileName(self, '导出本局复盘', '我的对局复盘.md', 'Markdown (*.md)')
        if path:
            Path(path).write_text(('示例数据 · 非真实对局\n\n' if self.demo else '') + markdown(self.context), encoding='utf-8')
            self.status.setText('复盘已保存到所选文件。')
