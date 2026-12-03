"""Mechanic-based augment/equipment compatibility, never measured pair win rates."""
import re

ATTACK_RANGE_ONLY = {'scoped_weapons', 'scopier_weapons', 'scopiest_weapons'}


def route_fit(augment, style):
    """Range-only scopes extend attacks, not spell ranges. Don't infer an AA build."""
    if augment['id'] in ATTACK_RANGE_ONLY and style in ('mage', 'support'):
        return {'penalty': 12, 'priority': 'low',
                'warning': '仅增加普攻射程，不延长技能射程；当前技能/保护路线不优先'}
    return {'penalty': 0, 'priority': 'normal', 'warning': ''}


def affinity(augment, item, style):
    if route_fit(augment, style)['priority'] == 'low':
        return 0, []  # A range-only augment must not turn an AP caster into an AS build.
    text = augment['description']
    tags = set(item.get('tags', []))
    description = item.get('description', '')
    score, reasons = 0, []
    def match(condition, value, reason):
        nonlocal score
        if condition:
            score += value
            reasons.append(reason)
    spell_crit = '技能' in text and '暴击' in text
    match(spell_crit and style == 'mage' and 'SpellDamage' in tags, 10, '技能暴击路线：法强提高技能基础伤害')
    match(spell_crit and style == 'mage' and 'MagicPenetration' in tags, 8, '技能暴击路线：法穿应对魔抗')
    match(spell_crit and style == 'mage' and '魔法乐章' in description, 12, '技能暴击路线：提高总法强，放大技能基础伤害')
    if spell_crit and style == 'mage':
        score += min(15, item.get('stats', {}).get('FlatMagicDamageMod', 0) / 10)
    match(spell_crit and style in ('crit', 'onhit') and 'CriticalStrike' in tags, 12, '技能可暴击，装备同时补充本路线的暴击率')
    burn = bool(re.search('灼烧|持续伤害', text)) and 'SpellDamage' in tags and bool(re.search('灼烧|折磨|持续造成|每秒造成', description))
    match(burn, 18, '持续输出路线：补充装备的独立灼烧伤害，仍需满足装备触发条件')
    match(burn and item['id'] in ('6653', '773151'), 14, '伤害型技能可触发兰德里的灼烧，适合持续施法路线')
    match(bool(re.search('普攻|攻击特效', text)) and 'OnHit' in tags, 10, '强化涉及攻击特效，按实际效能与装备触发条件选择')
    match(bool(re.search('普攻|攻击速度|攻击距离', text)) and 'AttackSpeed' in tags, 8, '普攻路线：攻速增加安全输出机会')
    match(bool(re.search('冷却时间|技能急速', text)) and '召唤师技能' not in text and 'AbilityHaste' in tags,
          7, '技能循环路线：装备提供技能急速')
    match(bool(re.search('造成技能伤害|技能.{0,12}(?:命中|发射)', text)) and 'AbilityHaste' in tags,
          6, '技能触发路线：提高施法频率；强化有内置冷却时收益会受限')
    match('魔法伤害' in text and 'MagicPenetration' in tags, 8, '强化含魔法伤害，法穿可应对魔抗；真实伤害不受此加成')
    match(bool(re.search('获得|增加|提升|提高|额外', text)) and '生命值' in text and 'Health' in tags,
          8, '生命值路线：生命装备配合承伤或生命相关收益')
    match('治疗' in text and style == 'support' and 'HealAndShieldPower' in tags, 10, '治疗路线：装备提供治疗与护盾强度')
    match('护盾' in text and style == 'support' and 'HealAndShieldPower' in tags, 8, '保护路线：装备提高治疗与护盾强度')
    match('法力值' in text and 'Mana' in tags, 8, '法力路线：装备提供法力储备')
    match('法术强度' in text and 'SpellDamage' in tags, 6, '强化涉及法强，装备补充同路线属性')
    match('攻击力' in text and style in ('fighter', 'assassin', 'crit', 'onhit') and 'Damage' in tags,
          6, '强化涉及攻击力，装备补充同路线属性')
    return score, list(dict.fromkeys(reasons))


def make_board(service, champion, style, threats, mode, owned, gold, level, selected, pool, offered=(), ranking='pickrate'):
    catalog = service.rank_augments(champion, style, [], selected, pool, limit=None, level=level, ranking=ranking)['suggestions']
    equipment = service.rank_items(champion, style, threats, mode, owned, gold, level, selected, limit=None)['candidates']
    from app.ai.guide import WEIGHTS
    for key in dict.fromkeys(owned):
        item = service.items[key]
        if item.get('cost', 0) >= 1800 and 'Boots' not in item.get('tags', []):
            equipment.append({**item, 'alreadyOwned': True,
                'score': sum(WEIGHTS[style].get(tag, 0) for tag in item.get('tags', [])) + 5})
    groups = {key: [] for key in ('prismatic', 'gold', 'silver')}
    current = []
    chosen = []
    selected_ids = {a['id'] for a in selected}
    selected_rows = [{**a, 'score': 0, 'cautions': [], 'reasons': ['已获得：优先按此强化调整出装']} for a in selected]
    from app.ai.mayhem_statistics import apply_evidence, validate
    source = service.statistics.get(champion['key']) if mode == 'mayhem' else None
    apply_evidence(selected_rows, source, champion['key'], service.manifest['ddragonVersion'], level, ranking)
    for augment in catalog + selected_rows:
        if augment['cautions'] or augment['rarity'] not in groups:
            continue
        fit = route_fit(augment, style)
        pairings = []
        for item in equipment:
            bonus, reasons = affinity(augment, item, style)
            pairings.append({**item, 'pairScore': round(item['score'] + bonus, 2),
                             'pairReasons': reasons or ['未发现直接机制联动，按英雄原有路线选装'],
                             'directSynergy': bool(reasons)})
        pairings.sort(key=lambda i: (-i['pairScore'], i['cost'], i['id']))
        direct = [i for i in pairings if i['directSynergy']]
        # A pair is an alternative, not a prescribed complete inventory.
        from app.ai.guide import item_family
        best, families = [], set()
        for item in direct or pairings:
            family = item_family(item)
            if family not in families:
                best.append(item)
                families.add(family)
            if len(best) == 2:
                break
        score = augment['score']
        tier = augment.get('statTier')  # No invented S/A/B for heuristic fallback.
        entry = {**augment, 'tier': tier, 'items': best,
            'pairReason': best[0]['pairReasons'][0] if best else '当前装备栏或商店条件下暂无可购买候选'}
        if fit['priority'] == 'low' and augment.get('evidence') != 'hero-statistics':
            entry.update(priority='low', pairReason=fit['warning'] + '；继续原有出装，不为它转攻速')
            if augment['id'] not in selected_ids:
                entry['items'] = []
        if augment['id'] in selected_ids:
            chosen.append(entry)
            continue
        if fit['priority'] != 'low' or augment.get('evidence') == 'hero-statistics':
            groups[augment['rarity']].append(entry)
        if augment['id'] in offered:
            current.append(entry)
    statistics = service.statistics.get(champion['key']) if mode == 'mayhem' else None
    try:
        if statistics:
            validate(statistics, champion['key'], service.manifest['ddragonVersion'])
    except ValueError:
        statistics = None
    from app.ai.mayhem_statistics import stage_for_level
    return {'groups': {key: rows[:10] for key, rows in groups.items()}, 'current': current, 'selected': chosen,
            'statistics': {'patch': statistics.get('patch'), 'date': statistics.get('dataDate'), 'stale': statistics.get('_stale', False)} if statistics else None,
            'stage': stage_for_level(level), 'ranking': ranking,
            'method': '按当前英雄和轮次的登场率排序，至少 1,000 样本。S/A/B 为同稀有度使用热度，不代表强度或胜率。登场率不等于给出时的选择概率。缺少统计时仅机制参考。装备搭配仍为机制规则。'}
