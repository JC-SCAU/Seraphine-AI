"""Normalize documented local client responses; unknown data stays unknown."""
from dataclasses import dataclass, field, asdict
import re

POSITIONS = {"TOP": 0, "JUNGLE": 1, "MIDDLE": 2, "MID": 2,
             "BOTTOM": 3, "BOT": 3, "ADC": 3, "UTILITY": 4, "SUPPORT": 4}
MODE_NAMES = {"sr": "召唤师峡谷", "aram": "大乱斗", "mayhem": "海克斯大乱斗", "mayhem_classic": "经典海斗"}
PHASE_NAMES = {"None": "等待对局", "Lobby": "房间中", "Matchmaking": "匹配中", "ReadyCheck": "等待确认",
               "ChampSelect": "选人中", "GameStart": "游戏加载中", "InProgress": "对局进行中",
               "Reconnect": "等待重连", "EndOfGame": "本局结束", "PreEndOfGame": "结算中"}


def position(value):
    return POSITIONS.get(str(value or "").upper())


def detect_mode(flow):
    game = flow.get("gameData", {})
    queue = game.get("queue", {})
    map_data = flow.get("map", {})
    values = [flow.get("gameMode"), game.get("gameMode"), queue.get("gameMode"),
              map_data.get("gameMode"), game.get("gameModeVariant"), queue.get("gameModeVariant")]
    names = {str(v).upper().replace("-", "_") for v in values if v}
    if "KIWI_JADE" in names:
        return "mayhem_classic"
    if "KIWI" in names or queue.get("id") == 2400:
        return "mayhem"
    if names & {"CHERRY", "TFT", "BRAWL"}:
        return None
    if "ARAM" in names or queue.get("id") in (450, 100):
        return "aram"
    if names & {"CLASSIC", "PRACTICETOOL", "TUTORIAL"} or queue.get("id") in (400, 420, 430, 440, 490, 700, 830, 840, 850):
        return "sr"
    if not names and map_data.get("id") in (11, 12):
        return "sr" if map_data["id"] == 11 else "aram"
    return None


def known_augment_ids(value):
    """Only explicit API fields; never interpret arbitrary perk IDs as augments."""
    if not isinstance(value, list):
        return []
    result = []
    for entry in value:
        key = entry.get("augmentId", entry.get("id")) if isinstance(entry, dict) else entry
        if isinstance(key, (int, str)) and str(key) not in ("0", ""):
            result.append(str(key))
    return result


@dataclass
class GameContext:
    connected: bool = False
    phase: str = "None"
    mode: str | None = None
    champion: str | None = None
    role: int | None = None
    enemies: list = field(default_factory=list)
    enemy_roles: dict = field(default_factory=dict)
    allies: list = field(default_factory=list)
    ally_roles: dict = field(default_factory=dict)
    gold: int | None = None
    level: int | None = None
    owned: list = field(default_factory=list)
    inventory_known: bool = False
    game_time: float | None = None
    offered: list = field(default_factory=list)
    selected: list = field(default_factory=list)
    hover: bool = False
    live: bool = False
    session_key: str | None = None
    source: str = "waiting"
    unsupported_mode: bool = False


class GameTracker:
    def __init__(self, champions):
        self.champions = champions
        self.context = GameContext()
        self.summoner = {}
        self.last_live = 0.0

    def clear(self, phase="None", connected=None):
        online = self.context.connected if connected is None else connected
        self.context = GameContext(phase=phase, connected=online)
        self.last_live = 0.0

    def on_phase(self, phase):
        if phase in ("None", "Lobby", "Matchmaking", "EndOfGame", "PreEndOfGame"):
            self.clear(phase)
        elif phase == "ChampSelect" and self.context.phase != "ChampSelect":
            self.clear(phase)
        else:
            self.context.phase = phase
        return self.context

    def set_summoner(self, data):
        self.summoner = data or {}

    def own_player(self, player):
        return bool((self.summoner.get("puuid") and player.get("puuid") == self.summoner["puuid"])
                    or (self.summoner.get("summonerId") and player.get("summonerId") == self.summoner["summonerId"]))

    def from_gameflow(self, flow):
        ctx = self.context
        game = flow.get("gameData", {})
        key = str(game.get("gameId") or "") or None
        if key and ctx.session_key and key != ctx.session_key:
            self.clear(flow.get("phase", ctx.phase))
            ctx = self.context
        if key:
            ctx.session_key = key
        ctx.connected = True
        mode = detect_mode(flow)
        if mode or game.get("queue", {}).get("id") or flow.get("gameMode") or flow.get("map", {}).get("gameMode"):
            ctx.mode = mode
            ctx.unsupported_mode = mode is None
        phase = flow.get("phase")
        if phase:
            ctx.phase = phase
        teams = [game.get("teamOne", []), game.get("teamTwo", [])]
        own_team = next((i for i, team in enumerate(teams) if any(self.own_player(p) for p in team)), None)
        if own_team is not None:
            player = next(p for p in teams[own_team] if self.own_player(p))
            if player.get("championId", 0) > 0:
                ctx.champion = str(player["championId"])
                ctx.hover = False
            assigned = position(player.get("selectedPosition") or player.get("position"))
            if assigned is not None:
                ctx.role = assigned
            ctx.allies = [str(p["championId"]) for p in teams[own_team] if p.get("championId", 0) > 0]
            ctx.ally_roles = {str(p["championId"]): position(p.get("selectedPosition") or p.get("position"))
                              for p in teams[own_team] if p.get("championId", 0) > 0}
            ctx.enemies = [str(p["championId"]) for p in teams[1-own_team] if p.get("championId", 0) > 0]
            ctx.enemy_roles = {str(p["championId"]): position(p.get("selectedPosition") or p.get("position"))
                               for p in teams[1-own_team] if p.get("championId", 0) > 0}
        ctx.source = "client"
        return ctx

    def from_champ_select(self, session):
        ctx = self.context
        if ctx.phase != "ChampSelect":
            self.on_phase("ChampSelect")
            ctx = self.context
        ctx.connected = True
        local = session.get("localPlayerCellId")
        # A missing local cell is not player zero.
        player = next((p for p in session.get("myTeam", []) if local is not None and p.get("cellId") == local), None)
        ctx.champion = None
        ctx.role = None
        if player:
            key = player.get("championId") or player.get("championPickIntent")
            ctx.champion = str(key) if key and key > 0 else None
            ctx.hover = not bool(player.get("championId"))
            ctx.role = position(player.get("assignedPosition"))
        ctx.allies = [str(p["championId"]) for p in session.get("myTeam", []) if p.get("championId", 0) > 0]
        ctx.ally_roles = {str(p["championId"]): position(p.get("assignedPosition"))
                          for p in session.get("myTeam", []) if p.get("championId", 0) > 0}
        ctx.enemies = [str(p["championId"]) for p in session.get("theirTeam", []) if p.get("championId", 0) > 0]
        ctx.enemy_roles = {str(p["championId"]): position(p.get("assignedPosition"))
                           for p in session.get("theirTeam", []) if p.get("championId", 0) > 0}
        ctx.source = "client"
        return ctx

    def champion_key(self, player):
        numeric = player.get("championId")
        if numeric and str(numeric) in self.champions:
            return str(numeric)
        candidates = [player.get("championName"), player.get("rawChampionName")]
        for text in candidates:
            normalized = str(text or "").replace("game_character_displayname_", "").casefold()
            found = [c["key"] for c in self.champions.values() if normalized in
                     (c["id"].casefold(), c["title"].casefold(), c["name"].casefold())]
            if len(found) == 1:
                return found[0]
        return None

    def from_live(self, data, now):
        active = data.get("activePlayer", {})
        players = data.get("allPlayers", [])
        own = None
        for field_name in ("riotId", "summonerName"):
            if not active.get(field_name):
                continue
            matches = [p for p in players if p.get(field_name) == active[field_name]]
            if len(matches) == 1:
                own = matches[0]; break
        if own is None:
            return False
        ctx = self.context
        key = self.champion_key(own)
        if not key:
            return False
        ctx.champion = key
        ctx.connected = True
        ctx.phase = "InProgress"
        ctx.live = True
        ctx.hover = False
        # LCU queue metadata is more precise than Live API's generic ARAM map mode.
        if ctx.mode is None and not ctx.unsupported_mode:
            ctx.mode = detect_mode(data)
        assigned = position(own.get("position"))
        if assigned is not None:
            ctx.role = assigned
        raw_gold = active.get("currentGold")
        ctx.gold = max(0, int(raw_gold)) if isinstance(raw_gold, (int, float)) else None
        raw_level = active.get("level", own.get("level"))
        ctx.level = min(18, max(1, int(raw_level))) if isinstance(raw_level, (int, float)) else None
        ctx.owned = [str(item["itemID"]) for i, item in enumerate(own.get("items", []))
                     if item.get("itemID", 0) > 0 and item.get("slot", i) < 6]
        ctx.inventory_known = isinstance(own.get("items"), list)
        ctx.enemies, ctx.enemy_roles, ctx.allies, ctx.ally_roles = [], {}, [], {}
        for player in players:
            champion = self.champion_key(player)
            if not champion:
                continue
            if player.get("team") == own.get("team"):
                ctx.allies.append(champion)
                ctx.ally_roles[champion] = position(player.get("position"))
            else:
                ctx.enemies.append(champion)
                ctx.enemy_roles[champion] = position(player.get("position"))
        game_time = data.get("gameData", {}).get("gameTime")
        ctx.game_time = max(0, float(game_time)) if isinstance(game_time, (int, float)) else None
        offered = active.get("augmentChoices", active.get("offeredAugments"))
        selected = own.get("augments", active.get("augments"))
        if offered is not None:
            ctx.offered = known_augment_ids(offered)
        if selected is not None:
            ctx.selected = known_augment_ids(selected)
        ctx.source = "live"
        self.last_live = now
        return True

    def expire_live(self, now, timeout=10):
        if self.context.live and now - self.last_live >= timeout:
            self.context.live = False
            self.context.gold = None
            self.context.inventory_known = False
            self.context.owned = []
            self.context.game_time = None
            self.context.offered = []
            self.context.selected = []

    def snapshot(self):
        return asdict(self.context)
