"""Compact Rift plan built from DraftGap's five duration buckets."""


def timing_request(ctx):
    request = {'timingOnly': True}
    for side, field in [('ally', 'allies'), ('enemy', 'enemies')]:
        keys = sorted(set(map(str, ctx.get(field, []))))
        if len(keys) != 5 or (side == 'ally' and str(ctx.get('champion')) not in keys):
            return None
        roles = dict(ctx.get(side + '_roles', {}))
        if side == 'ally' and ctx.get('role') is not None:
            roles[str(ctx['champion'])] = ctx['role']
        known, unknown, used = [], [], set()
        for key in sorted(keys, key=lambda k: k != str(ctx.get('champion'))):
            role = roles.get(key)
            if role in range(5) and role not in used:
                known.append({'championKey': key, 'role': role})
                used.add(role)
            else:
                unknown.append(key)
        request[side] = known
        request['unknown' + side.title()] = unknown
    return request


def phase_edges(scaling):
    # Compare deviations from each side's own baseline, not game win probabilities.
    diff = [a - b for a, b in zip(scaling['ally'], scaling['enemy'])]
    bands = [diff[0], sum(diff[1:3]) / 2, sum(diff[3:5]) / 2]
    return tuple(1 if d > 7 else -1 if d < -7 else 0 for d in bands)


def plan(ctx, champions, edges):
    role = ctx.get('role')
    def tags(key):
        return champions.get(str(key), {}).get('tags') or ['']
    kind = tags(ctx['champion'])[0]
    dive = sum('Assassin' in tags(k) for k in ctx.get('enemies', []))
    frontline = any('Tank' in tags(k) for k in ctx.get('allies', []))
    if kind == 'Tank':
        fight = '守在后排身边，先控突进再反打' if dive else '占住河道入口，队友跟得上再开团'
    elif kind == 'Support' or (role == 4 and kind == 'Mage'):
        fight = '跟紧主力输出，留控制和保护技能挡第一波突进'
    elif kind == 'Assassin':
        fight = '侧翼等开团，等对方交出控制再切后排'
    elif kind in ('Marksman', 'Mage'):
        fight = ('站在前排身后' if frontline else '和队友拉开角度，边退边打') + ('，留技能防突进' if dive else '，先打最近的安全目标')
    else:
        fight = '从侧面跟进，等第一轮控制交完再压后排'
    farm = {0: '先带边线，资源团前留好传送或提前靠中',
            1: '沿下一处资源刷野，优先帮有线权的一侧',
            2: '清完中线再支援，没机会就回线接兵',
            3: '优先吃安全线，推完转中，别独自深入边线',
            4: '陪核心接线，趁兵线推出去和打野一起布视野'}.get(role, '先收安全兵线，推完再与队友汇合')
    if edges is not None:
        seconds = ctx.get('game_time') or 0
        index = 0 if seconds < 1200 else 1 if seconds < 1800 else 2
        if edges[index] > 0:
            fight = '主动争资源。' + fight
        elif edges[index] < 0:
            fight = '少接正面团。' + fight
            if role != 4:
                farm = '优先换资源，避开无视野区域。' + farm
    return fight, farm
