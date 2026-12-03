"""Rebuild the explicitly synthetic integration fixture; never use as live statistics."""
import json
from pathlib import Path

CHAMPIONS = [("266", "Aatrox", "亚托克斯"), ("64", "LeeSin", "李青"),
             ("103", "Ahri", "阿狸"), ("222", "Jinx", "金克丝"),
             ("99", "Lux", "拉克丝"), ("12", "Alistar", "阿利斯塔"),
             ("81", "Ezreal", "伊泽瑞尔"), ("54", "Malphite", "墨菲特")]
data = {"version": "5", "date": "SYNTHETIC-DEMO-NOT-LIVE", "championData": {},
        "itemData": {}, "runeData": {}, "runePathData": {}, "statShardData": {}, "summonerSpellData": {}}
for i, (key, name, chinese) in enumerate(CHAMPIONS):
    roles = {}
    for role in range(5):
        wins = 470 + ((i * 17 + role * 11) % 61)
        roles[str(role)] = {
            "games": 1000, "wins": wins,
            "damageProfile": {"magic": 300 if i % 2 else 50, "physical": 100 if i % 2 else 350, "true": 20},
            "matchup": {str(r): {} for r in range(5)}, "synergy": {str(r): {} for r in range(5)},
            "statsByTime": [{"games": 100, "wins": 45 + ((i + t) % 11)} for t in range(7)]}
    data["championData"][key] = {"id": name, "key": key, "name": name,
                                "i18n": {"zh_CN": {"name": chinese}}, "statsByRole": roles}
path = Path(__file__).resolve().parents[1] / "integration" / "demo-dataset.json"
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
