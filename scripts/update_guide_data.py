"""Fetch public reference data and emit a small, attributed offline snapshot.

Usage: python scripts/update_guide_data.py [--raw-dir path] [--refresh]
No player records, keys, or machine learning weights are downloaded.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import re
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def plain(value):
    text = re.sub(r"<br\s*/?>", "\n", value or "", flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def build(raw_dir, target, refresh=False):
    raw_dir.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    sources = []

    def get(name, url):
        path = raw_dir / f"{name}.json"
        if refresh or not path.exists():
            req = urllib.request.Request(url, headers={"User-Agent": "Seraphine-AI/0.2"})
            with urllib.request.urlopen(req, timeout=45) as response:
                raw = response.read(15 * 1024 * 1024 + 1)
            if len(raw) > 15 * 1024 * 1024:
                raise ValueError("Reference file too large")
            json.loads(raw)
            path.write_bytes(raw)
        raw = path.read_bytes()
        sources.append({"url": url, "sha256": hashlib.sha256(raw).hexdigest()})
        return json.loads(raw)

    version = get("versions", "https://ddragon.leagueoflegends.com/api/versions.json")[0]
    base = f"https://ddragon.leagueoflegends.com/cdn/{version}/data/zh_CN/"
    raw_champions = get("championFull", base + "championFull.json")
    raw_items = get("dd-items", base + "item.json")
    exports = {name: get(name, f"https://arammayhem.com/data/v1/latest/{name}.json")
               for name in ("champions", "augments", "combos", "items")}
    tencent = get("tencent-augments", "https://game.gtimg.cn/images/lol/act/img/js/kiwi/kiwi_augments.json")
    champions = {}
    for champion in raw_champions["data"].values():
        champions[champion["key"]] = {
            "id": champion["id"], "key": champion["key"], "name": champion["name"],
            "iconUrl": f"https://ddragon.leagueoflegends.com/cdn/{version}/img/champion/{champion['image']['full']}",
            "title": champion["title"], "tags": champion["tags"], "stats": champion["stats"],
            "allyTips": [plain(t).lstrip("- ") for t in champion["allytips"]],
            "enemyTips": [plain(t).lstrip("- ") for t in champion["enemytips"]],
            "passive": {"name": champion["passive"]["name"], "description": plain(champion["passive"]["description"])},
            "spells": [{"key": key, "name": spell["name"], "description": plain(spell["description"]),
                        "mechanics": re.sub(r"\{\{[^}]+\}\}", "[动态数值]", plain(spell.get("tooltip", ""))),
                        "cooldown": spell.get("cooldown", []), "range": spell.get("range", [])}
                       for key, spell in zip("QWER", champion["spells"])]}
    items = {}
    inventory = {}
    for key, item in raw_items["data"].items():
        inventory[key] = {"id": key, "iconUrl": f"https://ddragon.leagueoflegends.com/cdn/{version}/img/item/{item['image']['full']}", "name": item["name"], "cost": item.get("gold", {}).get("total", 0),
                          "tags": item.get("tags", []), "stats": item.get("stats", {}),
                          "from": item.get("from", []), "into": item.get("into", []),
                          "specialRecipe": item.get("specialRecipe"), "purchasable": False}
        if not item.get("gold", {}).get("purchasable") or item.get("inStore") is False:
            continue
        if not (item.get("maps", {}).get("11") or item.get("maps", {}).get("12")):
            continue
        items[key] = {"id": key, "iconUrl": f"https://ddragon.leagueoflegends.com/cdn/{version}/img/item/{item['image']['full']}", "name": item["name"], "description": plain(item["description"]),
                      "cost": item["gold"]["total"], "tags": item.get("tags", []), "stats": item.get("stats", {}),
                      "maps": item.get("maps", {}), "from": item.get("from", []), "into": item.get("into", []),
                      "requiredChampion": item.get("requiredChampion"), "requiredAlly": item.get("requiredAlly"),
                      "consumed": item.get("consumed", False)}
    popularity = {a["name"]["zh-CN"]: a for a in exports["augments"]["rows"]}
    augments = {}
    for row in tencent:
        pools = [m.strip() for m in row.get("mode", "").split(",")]
        if row.get("isPBE") or not {"KIWI", "KIWI_JADE"}.intersection(pools):
            continue
        stat = popularity.get(row["name_cn"], {})
        key = stat.get("augmentId", f"tencent-{row['augmentID']}")
        text = plain(row.get("desc") or row.get("tooltip", ""))
        text = re.sub(r"(?:已造成|已获得|已提供|已吸收|已治疗)[^\n]*@f\d+@", "", text).strip()
        augments[key] = {"id": key, "gameId": row["augmentID"], "name": row["name_cn"],
                         "iconUrl": row.get("small_Icon") or row.get("large_Icon"),
                         "rarity": row.get("level", "").removeprefix("k").lower(), "pools": pools,
                         "description": re.sub(r"@[^@]+@", "[客户端动态数值]", text),
                         "pickRate": stat.get("pickRate"), "retiredPatch": stat.get("retiredPatch"),
                         "url": stat.get("url", "https://lol.qq.com/")}
    combos = [{k: row[k] for k in ("comboId", "championId", "augmentIds", "types", "url")}
              for row in exports["combos"]["rows"]]
    for combo, raw in zip(combos, exports["combos"]["rows"]):
        combo["augmentNames"] = {key: name["zh-CN"] for key, name in zip(raw["augmentIds"], raw["augmentNames"])}
    mayhem = {"meta": exports["augments"]["meta"], "attribution": "Data: arammayhem.com",
              "licenseUrl": "https://creativecommons.org/licenses/by/4.0/",
              "source": "https://arammayhem.com/data/", "augments": augments, "combos": combos,
              "champions": [{"id": c["championId"], "pickRate": c["pickRate"]}
                            for c in exports["champions"]["rows"]],
              "items": [{"id": str(i["gameItemId"]), "name": i["name"]["zh-CN"],
                         "cost": i["cost"], "category": i["category"]} for i in exports["items"]["rows"]]}
    manifest = {"schemaVersion": 1, "contentVersion": 3, "generatedAt": datetime.now(timezone.utc).isoformat(),
                "ddragonVersion": version, "mayhemPatch": mayhem["meta"]["patch"],
                "statsDate": mayhem["meta"]["statsDate"], "sources": sources,
                "counts": {"champions": len(champions), "items": len(items),
                           "augments": len(augments), "combos": len(combos)},
                "method": "Local deterministic rules, not a trained model; popularity is not win rate.",
                "rights": "Riot/Tencent game reference assets; arammayhem.com exports CC BY 4.0. See THIRD_PARTY_NOTICES.md."}
    for name, data in (("champions", champions), ("items", items), ("inventory", inventory), ("mayhem", mayhem), ("manifest", manifest)):
        (target / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "work" / "guide-raw")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    manifest = build(args.raw_dir, ROOT / "app" / "resource" / "guide", args.refresh)
    print(json.dumps({"version": manifest["ddragonVersion"], **manifest["counts"]}))
