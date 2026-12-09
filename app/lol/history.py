"""Adapt SGP history summaries to the LCU summary shape used by the search UI."""


def sgp_history_rows(payload, puuid):
    rows = []
    for entry in payload.get('games', []):
        game = entry['json']
        player = next((p for p in game['participants'] if p.get('puuid') == puuid), None)
        if player is None:
            raise ValueError('History summary does not contain the requested player')
        stats = dict(player)
        styles = player.get('perks', {}).get('styles', [])
        selections = styles[0].get('selections', []) if styles else []
        stats['perk0'] = selections[0].get('perk', 0) if selections else 0
        participant = dict(player, stats=stats,
                           timeline={'lane': player.get('lane', ''), 'role': player.get('role', '')})
        rows.append(dict(game, participants=[participant]))
    return rows
