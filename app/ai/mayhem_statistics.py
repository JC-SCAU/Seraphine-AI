"""Champion-specific public observations, kept separate from heuristic advice."""
import json
import math
import os
from pathlib import Path
import time
import urllib.request

BASE = 'https://mayhemcache.drawyoursword.lol'
MIN_GAMES = 1000
POLICY_URL = "https://developer.riotgames.com/docs/lol#game-policy"


def patch_key(value):
    parts = str(value).split('.')
    return '.'.join(parts[:2])


def stage_for_level(level):
    return 1 if level < 7 else 2 if level < 11 else 3 if level < 15 else 4


def validate(data, champion, patch):
    if not isinstance(data, dict) or not isinstance(data.get('champion'), dict) or str(data['champion'].get('id')) != str(champion):
        raise ValueError('统计英雄不匹配')
    if patch_key(data.get('patch')) != patch_key(patch):
        raise ValueError('统计版本不匹配')
    if not data.get('dataDate') or not isinstance(data.get('pools'), list):
        raise ValueError('统计格式不完整')
    if not all(isinstance(p, dict) and isinstance(p.get('augments'), list) for p in data['pools']):
        raise ValueError('统计强化池格式不完整')
    return data


def public_observations(data):
    # Riot's public product policy disallows displaying augment win rates.
    # Retain only champion-specific usage observations, never win-rate fields,
    # win-rate-derived deltas, source tiers, or build payloads in the local cache.
    return {'patch': data['patch'], 'dataDate': data['dataDate'],
            'champion': {'id': data['champion']['id']},
            'pools': [{'rarity': p.get('rarity'), 'stage': p.get('stage'),
                'augments': [{k: row[k] for k in ('id', 'source', 'sampleCount', 'pickRate', 'availableStages') if k in row}
                             for row in p.get('augments', []) if isinstance(row, dict)]}
                      for p in data['pools']]}


class MayhemStatistics:
    def __init__(self, cache=None):
        self.cache = Path(cache or Path(os.getenv('APPDATA', str(Path.home()))) / 'Seraphine-AI/mayhem-statistics')

    def load(self, champion, patch):
        path = self.cache / (str(int(champion)) + '.json')
        held = None
        try:
            held = public_observations(validate(json.loads(path.read_text(encoding='utf-8')), champion, patch))
            if time.time() - path.stat().st_mtime < 21600:
                return {**held, '_stale': False}
        except (OSError, ValueError, TypeError):
            pass
        try:
            request = urllib.request.Request(f'{BASE}/v1/champion?champion={int(champion)}', headers={
                'User-Agent': 'Seraphine-AI (+https://github.com/JC-SCAU/Seraphine-AI)'})
            with urllib.request.urlopen(request, timeout=12) as response:
                raw = response.read(4*1024*1024+1)
            if len(raw) > 4*1024*1024:
                raise ValueError('逐英雄统计文件过大')
            data = public_observations(validate(json.loads(raw), champion, patch))
            self.cache.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
            temporary.replace(path)
            return {**data, '_stale': False}
        except Exception:
            if held:
                return {**held, '_stale': True}
            raise


def observation(data, champion, augment, patch, level):
    """Never promote a service's global fallback into champion-specific evidence."""
    if data is None:
        return None
    try:
        validate(data, champion, patch)
    except (ValueError, TypeError):
        return None
    stage = stage_for_level(level)
    pool = next((p for p in data['pools'] if p.get('stage') == stage and p.get('rarity') == augment['rarity']), None)
    row = next((r for r in (pool or {}).get('augments', []) if isinstance(r, dict) and str(r.get('id')) == str(augment['gameId'])), None)
    if not row or row.get('source') not in ('stage', 'champion'):
        return None
    if row.get('availableStages') and stage not in row['availableStages']:
        return None
    picks, games = row.get('pickRate'), row.get('sampleCount')
    if (not isinstance(picks, (int, float)) or not math.isfinite(picks) or not 0 <= picks <= 1
            or not isinstance(games, int) or games <= 0):
        return None
    return {'pickRate': picks, 'games': games,
            'source': row['source'], 'stage': stage if row['source'] == 'stage' else None,
            'sufficient': games >= MIN_GAMES, 'patch': data['patch'], 'date': data['dataDate'],
            'stale': data.get('_stale', False), 'provider': 'ARAMKit / Mayhem Cache'}


def apply_evidence(rows, data, champion, patch, level, ranking='pickrate'):
    for row in rows:
        stat = observation(data, champion, row, patch, level)
        row['statistics'] = stat
        row['evidence'] = 'hero-statistics' if stat and stat['sufficient'] else 'low-sample' if stat else 'mechanics'
        if stat and stat['sufficient']:
            # An actual champion's statistics override the broad class heuristic.
            row['priority'] = 'normal'
            if row.get('fitWarning'):
                previous = row['fitWarning']
                row['fitWarning'] = '仅增加普攻射程，不延长技能射程；对应英雄的统计优先于职业标签'
                row['reasons'] = [row['fitWarning'] if reason == previous else reason for reason in row['reasons']]

    def key(row):
        stat = row['statistics']
        if stat and stat['sufficient']:
            metric = stat['pickRate']
            return (3 if stat['source'] == 'stage' else 2, metric, stat['games'], row['score'])
        if stat:
            return (1, stat['games'], stat['pickRate'], row['score'])
        return (0, row['score'], 0, 0)
    rows.sort(key=key, reverse=True)
    for rarity in ('silver', 'gold', 'prismatic'):
        measured = [r for r in rows if r.get('rarity') == rarity and r['evidence'] == 'hero-statistics']
        maximum = max((r['statistics']['pickRate'] for r in measured), default=0)
        for row in measured:
            ratio = row['statistics']['pickRate'] / maximum if maximum else 0
            row['statTier'] = 'S' if ratio >= .5 else 'A' if ratio >= .15 else 'B'
    return rows


def evidence_text(row):
    stat = row.get('statistics')
    if stat:
        scope = f"该英雄第 {stat['stage']} 轮" if stat['stage'] else '该英雄全阶段'
        return f"{scope} · 登场 {stat['pickRate']:.1%} · {stat['games']:,} 样本" + (' · 样本不足' if not stat['sufficient'] else '')
    return '缺少该英雄统计 · 仅机制参考'
