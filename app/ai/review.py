"""Local post-game observations. Missing fields stay unknown; no invented events."""
import math
import statistics

RANKED_QUEUES = {420, 440}
QUEUE_NAMES = {420: '单/双排', 440: '灵活排位'}
ROLE_NAMES = {'top': '上单', 'jungle': '打野', 'middle': '中单',
              'bottom': '下路', 'support': '辅助'}


def ranked_games(games):
    """Only ranked solo/duo and flex queues; custom and other modes stay out."""
    return [game for game in games if isinstance(game, dict)
            and game.get('queueId') in RANKED_QUEUES]


def number(mapping, key):
    value = mapping.get(key)
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0 else None


def ratio(a, b):
    return a / b if a is not None and b is not None and b > 0 else None


def identify_participant(game, summoner, champion_id=None):
    """Locate the local player without guessing when identity data is incomplete."""
    for entry in game.get('participantIdentities', []):
        player = entry.get('player', {})
        if any(summoner.get(key) and player.get(key) == summoner[key] for key in ('puuid', 'summonerId')):
            return entry.get('participantId')
    # Some custom/older games omit participantIdentities. A match-history summary
    # carries exactly one participant, and champion ids are unique inside a game,
    # so use it only when it resolves to one unambiguous participant.
    if isinstance(champion_id, int) and champion_id > 0:
        candidates = [p.get('participantId') for p in game.get('participants', [])
                      if p.get('championId') == champion_id]
        if len(candidates) == 1:
            return candidates[0]
    return None


def history_rows(payload):
    data = payload.get('games', []) if isinstance(payload, dict) else payload
    if isinstance(data, dict):
        data = data.get('games', [])
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def mode_of(game):
    queue = game.get('queueId')
    mode = str(game.get('gameMode', '')).upper()
    if mode == 'KIWI_JADE':
        return 'mayhem_classic'
    if queue == 2400 or mode == 'KIWI':
        return 'mayhem'
    if queue in (450, 100) or mode == 'ARAM':
        return 'aram'
    if mode in ('CLASSIC', 'PRACTICETOOL') or queue in (400, 420, 430, 440, 490, 700):
        return 'sr'
    return 'unknown'


def role_of(player):
    timeline = player.get('timeline') or {}
    role = str(player.get('teamPosition') or player.get('individualPosition') or timeline.get('role') or '').upper()
    lane = str(timeline.get('lane', '')).upper()
    if role in ('UTILITY', 'SUPPORT', 'DUO_SUPPORT'):
        return 'support'
    if role in ('JUNGLE', 'TOP', 'MIDDLE', 'BOTTOM'):
        return role.lower()
    if lane in ('JUNGLE', 'TOP', 'MIDDLE'):
        return lane.lower()
    if lane in ('BOTTOM', 'BOT') and role == 'DUO_CARRY':
        return 'bottom'
    return None


def review_match(game, participant_id):
    participants = game.get('participants', [])
    player = next((p for p in participants if p.get('participantId') == participant_id), None)
    if not player:
        raise ValueError('该对局中找不到指定 participantId')
    seconds = number(game, 'gameDuration')
    if not seconds:
        raise ValueError('缺少有效 gameDuration（秒）')
    minutes = seconds / 60
    stats = player.get('stats') or {}
    peers = [p for p in participants if player.get('teamId') is not None and p.get('teamId') == player.get('teamId')]
    def total(key):
        values = [number(p.get('stats') or {}, key) for p in peers]
        return sum(values) if values and all(v is not None for v in values) else None
    kills, deaths, assists = (number(stats, key) for key in ('kills', 'deaths', 'assists'))
    cs_parts = [number(stats, key) for key in ('totalMinionsKilled', 'neutralMinionsKilled')]
    cs = sum(cs_parts) if all(v is not None for v in cs_parts) else None
    damage, gold, vision = (number(stats, key) for key in ('totalDamageDealtToChampions', 'goldEarned', 'visionScore'))
    mode, role = mode_of(game), role_of(player)
    participation = kills + assists if kills is not None and assists is not None else None
    metrics = {'minutes': round(minutes, 1), 'kills': kills, 'deaths': deaths, 'assists': assists,
        'kda': ratio(participation, max(1, deaths)) if deaths is not None else None,
        'csPerMinute': ratio(cs, minutes), 'cs': cs, 'visionPerMinute': ratio(vision, minutes),
        'killParticipation': ratio(participation, total('kills')), 'damageShare': ratio(damage, total('totalDamageDealtToChampions')),
        'goldShare': ratio(gold, total('goldEarned')), 'goldPerMinute': ratio(gold, minutes),
        'damagePerMinute': ratio(damage, minutes), 'damagePer1000Gold': ratio(damage, gold / 1000) if gold is not None else None,
        'deathsPer10Minutes': ratio(deaths * 10, minutes) if deaths is not None else None,
        'damageTakenPerMinute': ratio(number(stats, 'totalDamageTaken'), minutes),
        'towerDamage': number(stats, 'damageDealtToTurrets'), 'wardsPlaced': number(stats, 'wardsPlaced'),
        'controlWards': number(stats, 'visionWardsBoughtInGame')}
    for key, value in metrics.items():
        if isinstance(value, float):
            metrics[key] = round(value, 3)
    improvements, strengths, goals = [], [], []
    role_name = ROLE_NAMES.get(role, '未公开分路')
    if deaths is not None and minutes >= 10 and deaths / minutes > .3:
        improvements.append({'title': '先降低无收益阵亡', 'evidence': f'{deaths:g} 次阵亡 / {minutes:.1f} 分钟',
            'action': f'以{role_name}视角回看每次阵亡前的人数、视野和撤退路线，区分必要换命与可避免阵亡。'})
        goals.append('下一局记录三次最可避免的阵亡，各写一个可执行的撤退信号。')
    cs_floor = 4 if role == 'jungle' else 5 if role in ('top', 'middle', 'bottom') else None
    if (mode == 'sr' and cs_floor is not None and metrics['csPerMinute'] is not None
            and metrics['csPerMinute'] < cs_floor and minutes >= 10):
        resource = '野区与兵线' if role == 'jungle' else '兵线'
        improvements.append({'title': f'提高{resource}资源获取', 'evidence': f"{role_name} · 补刀 {metrics['csPerMinute']:.1f}/分钟",
            'action': '检查回城亏线与无目标游走；用同英雄、同分路的后续对局比较进步。'})
        goals.append('记录前十分钟漏掉的资源与回城亏线，优先减少其中一种损失。')
    vision_floor = .8 if role == 'support' else .5
    if mode == 'sr' and metrics['visionPerMinute'] is not None and metrics['visionPerMinute'] < vision_floor and minutes >= 10:
        improvements.append({'title': '围绕资源准备视野', 'evidence': f"{role_name} · 视野分 {metrics['visionPerMinute']:.2f}/分钟",
            'action': '下个资源刷新前与队友一起布置和排除视野，避免独自进入未知区域。'})
        goals.append('下一局选一个关键资源，提前回城补给并和队友一起进入河道。')
    if metrics['killParticipation'] is not None and metrics['killParticipation'] < .35 and minutes >= 10:
        improvements.append({'title': '核对转线与参团时机', 'evidence': f"参团率 {metrics['killParticipation']:.0%}",
            'action': f'以{role_name}职责检查边线或野区收益是否足以交换队伍的交战损失；低参团本身不能证明决策错误。'})
    if metrics['killParticipation'] is not None and metrics['killParticipation'] >= .6:
        strengths.append(f"参与队伍 {metrics['killParticipation']:.0%} 的击杀，能够持续参与交战。")
    if deaths is not None and minutes >= 10 and deaths / minutes <= .15:
        strengths.append(f'每十分钟阵亡 {deaths / minutes * 10:.1f} 次，保持了较多在场时间。')
    if metrics['damageShare'] is not None and metrics['damageShare'] >= .3 and role != 'support':
        strengths.append(f"承担队伍 {metrics['damageShare']:.0%} 的对英雄伤害；伤害量仍需结合职责和目标判断。")
    if metrics['visionPerMinute'] is not None and metrics['visionPerMinute'] >= vision_floor and role == 'support' and minutes >= 10:
        strengths.append(f"辅助视野分 {metrics['visionPerMinute']:.2f}/分钟，持续提供地图信息。")
    if not goals:
        goals.append(f'以{role_name}身份选择一次关键资源或团战，记录开打前人数、技能与兵线，复查自己的选择。')
    team_rows = []
    for p in peers:
        ps = p.get('stats') or {}
        team_rows.append({'champion': str(p.get('championId', '')), 'own': p is player,
            'kills': number(ps, 'kills'), 'deaths': number(ps, 'deaths'), 'assists': number(ps, 'assists'),
            'damage': number(ps, 'totalDamageDealtToChampions'),
            'damageShare': ratio(number(ps, 'totalDamageDealtToChampions'), total('totalDamageDealtToChampions')),
            'gold': number(ps, 'goldEarned'), 'vision': number(ps, 'visionScore')})
    team_rows.sort(key=lambda row: -(row['damage'] if row['damage'] is not None else -1))
    phases = []
    timeline = player.get('timeline') or {}
    for period, label in (('0-10', '前 10 分钟'), ('10-20', '10–20 分钟'), ('20-30', '20–30 分钟'), ('30-end', '30 分钟后')):
        values = {}
        for key, name in (('creepsPerMinDeltas', '补刀/分钟'), ('goldPerMinDeltas', '金币/分钟'), ('xpPerMinDeltas', '经验/分钟')):
            value = number(timeline.get(key) or {}, period)
            if value is not None:
                values[name] = round(value, 1)
        if values:
            phases.append({'period': label, 'values': values})
    return {'metrics': metrics, 'tips': [t['action'] for t in improvements] or ['未触发基础检查项，结合职责与时间线复盘。'],
        'improvements': improvements[:3], 'strengths': strengths[:3], 'goals': goals[:3],
        'team': team_rows, 'phases': phases, 'mode': mode, 'role': role, 'roleName': role_name,
        'queueName': QUEUE_NAMES.get(game.get('queueId'), '其他队列'),
        'champion': str(player.get('championId', '')), 'items': [str(int(value)) for i in range(7) if (value := number(stats, f'item{i}'))],
        'win': stats.get('win') if isinstance(stats.get('win'), bool) else None,
        'duration': seconds, 'date': str(game.get('gameCreationDate') or game.get('gameCreation') or ''),
        'queue': game.get('queueId'), 'incomplete': seconds < 600,
        'limitations': '本地赛后汇总观察，不是段位评分。队内位置职责不同；缺少事件时间线时，不推断具体团战、死亡原因或最优决策。'}


def recent_summary(games, mode, role=None):
    observed = []
    for game in games:
        if mode_of(game) != mode or not game.get('participants') or len(game['participants']) != 1:
            continue  # History entries must be the scoped player's summary.
        participant = game['participants'][0]
        # A lane-specific trend must not mix games where the position is unknown.
        if role is not None and role_of(participant) != role:
            continue
        stats = participant.get('stats') or {}
        if not isinstance(stats.get('win'), bool) or not number(game, 'gameDuration') or game['gameDuration'] < 600:
            continue
        observed.append(stats)
    if not observed:
        return None
    return {'games': len(observed), 'wins': sum(p['win'] for p in observed),
        'averageDeaths': round(statistics.mean(v for p in observed if (v := number(p, 'deaths')) is not None), 1)
        if any(number(p, 'deaths') is not None for p in observed) else None}


def markdown(report):
    m = report['metrics']
    lines = ['# 我的对局复盘', '',
             f"队列：{report.get('queueName', '其他队列')}；分路：{report.get('roleName', '未公开分路')}；时长：{m['minutes']:.1f} 分钟",
             '', '## 优先改进', '']
    lines += [f"- {t['title']}：{t['evidence']}。{t['action']}" for t in report['improvements']] or ['- 未触发基础检查项。']
    lines += ['', '## 做得较好', ''] + ['- ' + t for t in report['strengths']]
    lines += ['', '## 下一局目标', ''] + ['- ' + t for t in report['goals']]
    lines += ['', '## 指标', ''] + [f'- {key}: {value}' for key, value in m.items() if value is not None]
    return '\n'.join(lines + ['', report['limitations'], ''])


def demo_game():
    players = []
    for index, champion in enumerate((103, 266, 64, 222, 412)):
        players.append({'participantId': index+1, 'championId': champion, 'teamId': 100,
            'teamPosition': ('MIDDLE', 'TOP', 'JUNGLE', 'BOTTOM', 'UTILITY')[index],
            'stats': {'kills': (4, 5, 7, 9, 1)[index], 'deaths': (9, 6, 5, 4, 7)[index],
                'assists': (12, 8, 14, 11, 22)[index], 'win': False, 'goldEarned': 11000+index*800,
                'totalDamageDealtToChampions': (26000, 20000, 16000, 34000, 9000)[index],
                'totalMinionsKilled': 120+index*10, 'neutralMinionsKilled': 0, 'visionScore': 11+index*9,
                'item0': 6655, 'item1': 3020, 'item2': 3089, 'item3': 1058},
            'timeline': {'creepsPerMinDeltas': {'0-10': 5.2, '10-20': 4.1}, 'goldPerMinDeltas': {'0-10': 295, '10-20': 380}}})
    return {'gameId': 'SYNTHETIC-REVIEW-DEMO', 'gameDuration': 1800, 'gameMode': 'CLASSIC', 'queueId': 420,
            'gameCreationDate': '示例数据 · 非真实对局', 'participants': players}
