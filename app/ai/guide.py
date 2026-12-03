"""Small offline decision engine grounded in attributed public game reference data.

Scores are explainable rule weights, never claimed to be win rates or trained predictions.
"""
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re

DATA = Path(__file__).resolve().parents[1] / "resource" / "guide"
STYLES = {"auto": "自动识别", "crit": "AD 暴击", "onhit": "攻速特效", "mage": "AP 技能",
          "fighter": "AD 战士", "tank": "坦克", "support": "辅助", "assassin": "AD 刺客"}
WEIGHTS = {
    "crit": {"Damage": 8, "CriticalStrike": 8, "AttackSpeed": 6, "LifeSteal": 2, "ArmorPenetration": 2},
    "onhit": {"AttackSpeed": 10, "OnHit": 9, "Damage": 5, "LifeSteal": 3},
    "mage": {"SpellDamage": 10, "AbilityHaste": 6, "MagicPenetration": 4, "Mana": 2},
    "fighter": {"Damage": 8, "Health": 5, "AbilityHaste": 5, "LifeSteal": 3, "ArmorPenetration": 3},
    "tank": {"Health": 6, "Armor": 6, "SpellBlock": 6, "MagicResist": 2, "AbilityHaste": 2},
    "support": {"HealAndShieldPower": 14, "GoldPer": 6, "ManaRegen": 4, "AbilityHaste": 6, "Health": 3},
    "assassin": {"Damage": 9, "ArmorPenetration": 11, "AbilityHaste": 4, "NonbootsMovement": 3},
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def bundled_data():
    result = {name: read_json(DATA / f"{name}.json") for name in ("champions", "items", "mayhem", "manifest")}
    if (DATA / "inventory.json").exists():
        result["inventory"] = read_json(DATA / "inventory.json")
    return result


def tokens(text):
    return [part.strip() for part in re.split(r"[,，;；\n]+", text or "") if part.strip()]


def damage_type(champion):
    text = " ".join(s["description"] for s in champion["spells"])
    magic, physical = text.count("魔法伤害"), text.count("物理伤害")
    if "Marksman" in champion["tags"]:
        physical += 2
    if magic == physical:
        return "mixed"
    return "magic" if magic > physical else "physical"


def default_style(champion, role):
    tags = champion["tags"]
    if role == 4 and "Support" in tags and "Tank" not in tags:
        return "support"
    if tags[0] == "Tank":
        return "tank"
    if tags[0] == "Marksman":
        return "crit"
    if damage_type(champion) == "magic":
        return "mage"
    if tags[0] == "Assassin":
        return "assassin"
    return "fighter"


def component_credit(item_id, inventory, items):
    """Consume component counts once within this recipe, never double-credit a part."""
    available = Counter(inventory)
    used = []
    def walk(key, visiting):
        if key in visiting or key not in items:
            return 0
        if available[key]:
            available[key] -= 1
            used.append(key)
            return items[key]["cost"]
        return sum(walk(child, visiting | {key}) for child in items[key].get("from", []))
    credit = sum(walk(child, {item_id}) for child in items[item_id].get("from", []))
    return min(credit, items[item_id]["cost"]), used


def item_family(item):
    key = str(item.get("specialRecipe") or item["id"])
    if "Boots" in item["tags"]:
        return "boots"
    if key in ("3033", "3036", "6694"):
        return "percent-armor-penetration"
    if key in ("3135", "3137"):
        return "percent-magic-penetration"
    if key in ("3053", "3156", "6673"):
        return "lifeline"
    if key in ("3089", "228002", "773089"):
        return "deathcap"
    return "item-" + key


class GuideService:
    def __init__(self, data=None, statistics=None):
        self.data = data or bundled_data()
        self.champions = self.data["champions"]
        self.items = {**self.data.get("inventory", {}), **self.data["items"]}
        self.mayhem = self.data["mayhem"]
        self.manifest = self.data["manifest"]
        self.statistics = statistics if statistics is not None else {}

    def champion(self, query):
        query = str(query).strip().casefold()
        matches = [c for c in self.champions.values() if query in
                   {c["key"].casefold(), c["id"].casefold(), c["name"].casefold(), c["title"].casefold()}]
        if len(matches) != 1:
            raise ValueError(f"无法唯一识别英雄：{query}，请使用列表中的名字或英雄 ID")
        return matches[0]

    def resolve_items(self, values):
        result = []
        for value in values:
            value = str(value).strip()
            matches = [i for i in self.items.values() if value in (i["id"], i["name"])]
            if len(matches) != 1:
                raise ValueError(f"无法唯一识别已购装备：{value}，请使用标准装备 ID")
            result.append(matches[0]["id"])
        if len(result) > 6:
            raise ValueError("最多输入六个装备栏；重复组件可重复输入")
        return result

    def augments(self, values, pool):
        result = []
        for value in values:
            value = str(value).strip().casefold()
            found = [a for a in self.mayhem["augments"].values() if value in
                     (a["id"].casefold(), a["name"].casefold(), str(a["gameId"]))]
            if len(found) != 1:
                raise ValueError(f"无法唯一识别海克斯：{value}")
            augment = found[0]
            if pool not in augment["pools"] or augment.get("retiredPatch"):
                raise ValueError(f"{augment['name']} 不在所选模式的可用参考池中")
            if augment["id"] in [a["id"] for a in result]:
                raise ValueError("海克斯重复")
            result.append(augment)
        return result

    def threats(self, enemies):
        details = []
        for enemy in enemies:
            text = enemy["passive"]["description"] + " ".join(s.get("mechanics") or s["description"] for s in enemy["spells"])
            def controls_champions(spell):
                mechanics = spell.get("mechanics") or spell["description"]
                mechanics = re.sub(r"恐惧(?:附近的?|周围的?)?(?:敌方)?(?:小兵|野怪)", "", mechanics)
                return re.search("眩晕|禁锢|魅惑|恐惧|嘲讽|压制|击飞", mechanics)
            cc = [s for s in enemy["spells"] if controls_champions(s)]
            healing = bool(re.search(r"治疗|回复.{0,12}生命|生命偷取|吸血", text))
            shielding = "护盾" in text
            details.append({"champion": enemy, "damageType": damage_type(enemy), "cc": cc,
                            "healing": healing, "shielding": shielding})
        return details

    def rank_items(self, champion, style, threats, mode, owned, gold, level, selected_augments, limit=10):
        weights = dict(WEIGHTS[style])
        magic = sum(t["damageType"] == "magic" for t in threats)
        physical = sum(t["damageType"] == "physical" for t in threats)
        healing = any(t["healing"] for t in threats)
        cc = any(t["cc"] for t in threats)
        tank_count = sum("Tank" in t["champion"]["tags"] for t in threats)
        current_families = {item_family(self.items[key]) for key in owned}
        has_mana_item = any("Mana" in self.items[key]["tags"] and self.items[key]["cost"] >= 1800 for key in owned)
        mayhem_ids = {i["id"] for i in self.mayhem["items"]}
        aug_text = " ".join(a["description"] for a in selected_augments)
        if "攻击速度" in aug_text or "攻击特效" in aug_text:
            weights["AttackSpeed"] = weights.get("AttackSpeed", 0) + 3
        if "法术强度" in aug_text and style == "mage":
            weights["SpellDamage"] += 3
        if "治疗" in aug_text and style == "support":
            weights["HealAndShieldPower"] += 3
        results = []
        for item in self.items.values():
            if item.get("purchasable") is False:
                continue
            key, tags, stats = item["id"], set(item["tags"]), item["stats"]
            if key in owned or item_family(item) in current_families:
                continue
            if mode in ("sr", "aram") and int(key) >= 100000:
                continue  # Map 11 alone also includes non-standard mode variants.
            if item.get("requiredChampion") and item["requiredChampion"] != champion["id"]:
                continue
            if item.get("requiredAlly") or item["consumed"]:
                continue
            if mode.startswith("mayhem") and key not in mayhem_ids:
                continue
            if not item["maps"].get("11" if mode == "sr" else "12"):
                continue
            boots = "Boots" in tags
            if not boots and item["cost"] < 1800:
                continue
            if boots and (item["cost"] < 800 or champion["id"] == "Cassiopeia"):
                continue
            if boots and any("Boots" in self.items.get(child, {}).get("tags", [])
                             and self.items[child]["cost"] >= 800 for child in item["from"]):
                continue  # Upgraded boots have additional unlock conditions not present in this snapshot.
            # Compare completed, shop-eligible equipment rather than its components.
            if not boots and any(self.items.get(child, {}).get("purchasable") is not False and
                                 self.items.get(child, {}).get("cost", 0) > item["cost"] for child in item["into"]):
                continue
            if champion["stats"].get("mp", 0) == 0 and "Mana" in tags:
                continue
            if style in ("crit", "fighter", "assassin") and stats.get("FlatMagicDamageMod", 0) > 0:
                continue
            if style in ("mage", "support") and stats.get("FlatPhysicalDamageMod", 0) > 0:
                continue
            if style == "tank" and (stats.get("FlatMagicDamageMod", 0) or stats.get("FlatPhysicalDamageMod", 0)):
                continue
            score = sum(weights.get(tag, 0) for tag in tags)
            reasons = [f"符合{STYLES[style]}路线的属性标签"]
            if style == "mage" and champion["stats"].get("mp", 0) > 0 and not has_mana_item and "Mana" in tags:
                score += 6
                reasons.append("尚无成装法力来源，优先比较法力/AP候选")
            if style in ("crit", "fighter", "assassin", "onhit"):
                score += min(5, stats.get("FlatPhysicalDamageMod", 0) / 15)
            if style == "mage":
                score += min(5, stats.get("FlatMagicDamageMod", 0) / 25)
            text = item["description"]
            situational = []
            if healing and "重伤" in text:
                score += 12; situational.append("敌方技能资料含治疗/回复，可考虑重伤")
            if physical > magic and "Armor" in tags:
                score += 5; situational.append("敌方技能类型偏物理，护甲更有针对性")
            if magic > physical and ("SpellBlock" in tags or "MagicResist" in tags):
                score += 5; situational.append("敌方技能类型偏魔法，魔抗更有针对性")
            if cc and ("Tenacity" in tags or "移除所有控制" in text):
                score += 4; situational.append("敌方含控制技能；韧性/解控需核对适用范围")
            if tank_count and ("ArmorPenetration" in tags or "MagicPenetration" in tags or "穿透" in text):
                score += 5; situational.append("敌方含坦克标签；穿透收益仍取决于实战抗性")
            if style == "tank":
                score += min(5, stats.get("FlatHPPoolMod", 0) / 120)
            if selected_augments:
                from app.ai.mayhem_builds import affinity
                for augment in selected_augments:
                    bonus, why = affinity(augment, item, style)
                    score += bonus
                    if why:
                        reasons.append('已选强化适配：' + why[0])
            if score <= 2:
                continue
            credit, components = component_credit(key, owned, self.items)
            remaining = max(0, item["cost"] - credit)
            space_blocked = len(owned) >= 6 and not components
            reasons += situational
            if components:
                reasons.append("利用已有组件：" + "、".join(self.items[k]["name"] for k in components))
            results.append({**item, "score": round(score, 1), "reasons": reasons,
                            "situational": bool(situational), "remainingCost": remaining,
                            "affordable": remaining <= gold and not space_blocked, "spaceBlocked": space_blocked, "components": components,
                            "category": "boots" if boots else "completed"})
        results.sort(key=lambda item: (-item["score"], item["cost"], item["id"]))
        # Budget determines immediate purchase, not an unsupported increase in power score.
        return {"candidates": [i for i in results if i["category"] == "completed"][:limit],
                "boots": [i for i in results if i["category"] == "boots"][:3],
                "buyNow": [i for i in results if i["affordable"]][:4],
                "owned": [self.items[key] for key in owned],
                "method": "按路线属性、敌方技能标签、海克斯机制和已有组件计算适配分；非胜率最优解。"}

    def rank_augments(self, champion, style, offered, selected, pool, limit=10, level=1, ranking='pickrate'):
        selected_ids = {a["id"] for a in selected}
        combos = [c for c in self.mayhem["combos"] if c["championId"] == champion["id"]]
        pool_augments = [a for a in self.mayhem["augments"].values() if pool in a["pools"]
                         and not a.get("retiredPatch") and a["id"] not in selected_ids]
        if offered:
            pool_augments = [a for a in offered if a["id"] not in selected_ids]
            if len(pool_augments) != len(offered):
                raise ValueError("待选海克斯中包含已选海克斯")
        results = []
        for augment in pool_augments:
            key = augment["id"]
            score, reasons, cautions = 0.0, [], []
            relevant = [c for c in combos if key in c["augmentIds"]]
            for combo in relevant:
                if "trap" in combo["types"] or "bug" in combo["types"]:
                    score -= 30
                    cautions.append("公开组合目录标有陷阱/异常，不能据此推荐利用异常")
                    continue
                remaining = set(combo["augmentIds"]) - selected_ids - {key}
                if not remaining:
                    score += 22
                    reasons.append("公开目录记录了与该英雄的组合" + ("，与已选强化可组成完整组合" if selected_ids & set(combo["augmentIds"]) else ""))
                else:
                    score += 7
                    names = [self.mayhem["augments"].get(k, {}).get("name")
                             or combo.get("augmentNames", {}).get(k, "暂缺机制资料的配套强化") for k in sorted(remaining)]
                    reasons.append("目录组合还缺：" + "、".join(names))
            text = augment["description"]
            matches = []
            if style in ("crit", "onhit") and re.search("普攻|攻击速度|攻击特效", text):
                score += 6; matches.append("普攻/攻速机制")
            if style == "mage" and re.search("技能|法术强度", text):
                score += 6; matches.append("技能/AP机制")
            if style == "tank" and re.search("生命值|护甲|魔法抗性|承受伤害", text):
                score += 6; matches.append("承伤机制")
            if style == "support" and re.search("治疗|护盾|友军", text):
                score += 6; matches.append("保护队友机制")
            if matches:
                reasons.append("说明文本匹配" + "、".join(matches))
            from app.ai.mayhem_builds import route_fit
            fit = route_fit(augment, style)
            score -= fit['penalty']
            if fit['warning']:
                reasons.insert(0, fit['warning'])
            # Global popularity is not evidence for this champion. Do not add it
            # to the recommendation score, even as a tie-break.
            results.append({**augment, 'priority': fit['priority'], 'fitWarning': fit['warning'], "score": round(score, 2), "reasons": list(dict.fromkeys(reasons)) or ["缺少该英雄专属组合记录，仅展示静态机制"],
                            "cautions": list(dict.fromkeys(cautions)), "comboUrls": [c["url"] for c in relevant]})
        from app.ai.mayhem_statistics import apply_evidence
        data = self.statistics.get(champion['key']) if pool == 'KIWI' else None
        apply_evidence(results, data, champion['key'], self.manifest['ddragonVersion'], level, ranking)
        known = [c for c in combos if set(c["augmentIds"]) <= selected_ids]
        return {"suggestions": results if offered else results[:limit], "selected": selected,
                "completeCombos": known, "offeredOnly": bool(offered),
                "method": "对应英雄/轮次且样本足够的统计优先；不使用全英雄数据冒充该英雄统计。缺失时仅提供机制参考。"}

    def phase_plan(self, champion, style, role, threats, mode):
        ranged = champion["stats"]["attackrange"] >= 400
        if mode == "aram":
            return [
                {"phase": "前期 · 清线与血量", "actions": ["先保证清线与血量，队友能够跟上时再换血。", "轮流使用血包，避免全队同时进入对方控制范围。"]},
                {"phase": "中期 · 装备成形", "actions": ["围绕现有成装打团，处理兵线后再寻找开团机会。", "协调重伤与保护职责，输出优先选择安全目标。"]},
                {"phase": "后期 · 团战与推进", "actions": ["先确认队友人数与兵线，避免逐个进入战场。", "赢团后优先推进建筑，不为无目标追击错过复活窗口。"]},
            ]
        if mode.startswith("mayhem"):
            return [
                {"phase": "前期 · 首轮强化与第一件装备", "actions": [
                    "先确认已选海克斯的触发条件，再选相配的装备路线；不要为尚未拿到的海克斯提前买六神装。",
                    "兵线到来前避免无收益换血，保留关键技能保护清线；与队友轮流吃血包。",
                    "优先把现有组件合成能发挥作用的装备，购买条件以当前客户端为准。"]},
                {"phase": "中期 · 两至三件装备与组合成形", "actions": [
                    "优先补全已选海克斯的可触发组合；待选列表只比较本次实际给出的选项。",
                    "作为后排，在队友控制命中后输出，避免为了触发海克斯站到敌方控制链里。" if ranged else "作为近战，等队友能跟伤害再进入；把控制与承伤技能留给同一轮交战。",
                    "敌方有明显治疗时协调一人承担重伤；有控制不等于所有控制都能被韧性或解控处理。"]},
                {"phase": "后期 · 最后一轮强化与终局团战", "actions": [
                    "围绕已经成形的组合分工：谁开团、谁保护、谁收割，避免全队同时追残血。",
                    "根据实际阵亡原因调整防御/解控候选，不把早期适配分当成固定六件套。",
                    "复活与兵线窗口优先于无目标追击；获胜后优先推进建筑。"]},
            ]
        early = "保持射程优势，补刀与走位分开，敌方关键控制落空后再换血。" if ranged else "先判断近身路径；利用对手技能落空的窗口换血，不长时间站在远程消耗范围内。"
        if role == 1:
            early = "根据线权规划刷野与支援路线；没有队友能先动时，不为河道资源强行开战。"
        elif role == 4:
            early = "保护己方补刀与河道入口视野；游走前确认己方下路能安全接线。"
        mid = {"crit": "围绕两至三件套与队友控制输出，先打安全目标，再考虑追击。",
               "onhit": "寻找可持续普攻的站位；优先保证输出时间，不为第一下普攻交掉所有位移。",
               "mage": "清线后和队友一起做视野，先消耗或抓失位，不单独走进黑区。",
               "fighter": "评估边线压力与队友位置；能形成多打少时再转线参团。",
               "tank": "围绕下一处资源站位，让队友能够跟上后再开团。",
               "support": "先与队友一起建立资源区视野；保护关键输出并保留反开技能。",
               "assassin": "利用已知视野绕侧翼，等待关键保护技能交出后再进入。"}[style]
        return [
            {"phase": "前期 · 对线 / 发育", "actions": [early,
                "首次回城优先合成路线内的有效组件；预算不足时不要把可用金币机械地花光。",
                "参考下方对手技能与官方静态提示确定换血窗口；技能基础冷却不代表实际冷却。"]},
            {"phase": "中期 · 转线 / 资源", "actions": [mid,
                "提前处理兵线并和队友一起接近下一处资源；敌方多人消失时降低单人推进深度。",
                "核对敌方实际装备与抗性，再决定防御、重伤或穿透候选。"]},
            {"phase": "后期 · 决胜团 / 建筑", "actions": [
                "先确认双方存活人数、关键技能与兵线，再决定开团或推进；不凭阵容评分强行接团。",
                "保留一个能处理对方关键威胁的技能或站位距离，避免同时交掉全部保护手段。",
                "根据实战反馈调整六格装备；已购装备和互斥家族会从购买建议中排除。"]},
        ]

    def analyze(self, champion, enemies=(), role=2, style="auto", mode="sr", owned=(), gold=3000,
                level=11, offered=(), selected=(), ranking='pickrate'):
        if mode not in ("sr", "aram", "mayhem", "mayhem_classic") or (role is not None and role not in range(5)):
            raise ValueError("不支持的模式或分路")
        if not 1 <= level <= 18 or not 0 <= gold <= 99999:
            raise ValueError("等级或金币超出范围")
        own = self.champion(champion)
        foes = [self.champion(value) for value in enemies]
        if len(foes) > 5 or len({c["id"] for c in foes}) != len(foes):
            raise ValueError("最多五个不同的敌方英雄")
        if style == "auto":
            style = default_style(own, role)
        if style not in WEIGHTS:
            raise ValueError("未知出装路线")
        owned_ids = self.resolve_items(owned)
        pool = "KIWI_JADE" if mode == "mayhem_classic" else "KIWI"
        if not mode.startswith("mayhem") and (offered or selected):
            raise ValueError("召唤师峡谷不使用海斗海克斯")
        offers = self.augments(offered, pool) if mode.startswith("mayhem") else []
        chosen = self.augments(selected, pool) if mode.startswith("mayhem") else []
        if len(offers) > 4:
            raise ValueError("最多比较四个实际待选海克斯")
        if len(chosen) > 6:
            raise ValueError("已选海克斯数量异常")
        threats = self.threats(foes)
        board = None
        if mode.startswith('mayhem'):
            from app.ai.mayhem_builds import make_board
            board = make_board(self, own, style, threats, mode, owned_ids, gold, level, chosen, pool, {a['id'] for a in offers}, ranking)
        return {"mayhemBoard": board, "champion": own, "enemies": threats, "role": role, "style": style, "mode": mode,
                "level": level, "gold": gold, "manifest": self.manifest,
                "items": self.rank_items(own, style, threats, mode, owned_ids, gold, level, chosen),
                "phases": self.phase_plan(own, style, role, threats, mode),
                "augments": self.rank_augments(own, style, offers, chosen, pool, level=level, ranking=ranking) if mode.startswith("mayhem") else None,
                "limitations": ["这是公开资料与可解释规则建议，不是训练模型或经过胜率验证的最优解。",
                    "未读取游戏内实时抗性、经济和敌方出装；请按实际情况选择路线和预算。",
                    "官方静态对线提示可能滞后；当前客户端技能与商店优先。海克斯数值与资格以实际卡片为准。"]}

    def search(self, text, kind="augments", pool="KIWI"):
        query = text.strip().casefold()
        rows = self.mayhem["augments"].values() if kind == "augments" else self.mayhem["items"]
        results = []
        for row in rows:
            if kind == "augments" and pool not in row["pools"]:
                continue
            if query and query not in (row["name"] + " " + row["id"] + " " + row.get("description", "")).casefold():
                continue
            data = dict(row)
            if kind == "items":
                data["description"] = self.items.get(row["id"], {}).get("description", "公开目录未提供可匹配的当前属性；不推测数值。")
            results.append(data)
        return results
