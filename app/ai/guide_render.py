"""Safe HTML views for the local reference engine (all data is escaped)."""
from html import escape
from app.ai.guide import STYLES


def e(value):
    return escape(str(value))


CSS = """<style>
body {font-family:'Microsoft YaHei','Segoe UI';font-size:14px;color:#213047;background:#fff;}
h1 {font-size:25px;color:#17243b;} h2 {font-size:19px;color:#245bc4;}
h3 {font-size:16px;color:#1d3557;} p {line-height:1.5;}
.meta {color:#62718b;font-size:12px;} .notice {color:#965c12;background:#fff7df;}
td {padding:9px;border-bottom:1px solid #e2e9f3;} th {text-align:left;color:#5c6f8a;}
a {color:#245bc4;} li {margin-bottom:7px;}
</style>"""


def page(body):
    return CSS + body


def ul(rows):
    return "<ul>" + "".join(f"<li>{e(row)}</li>" for row in rows) + "</ul>"


def overview(result):
    champion = result["champion"]
    mode = {"sr": "召唤师峡谷", "mayhem": "海克斯大乱斗", "mayhem_classic": "经典海克斯大乱斗"}[result["mode"]]
    body = f"<h1>{e(champion['title'])} · 本局行动建议</h1><p>{e(mode)} / {e(STYLES[result['style']])} / 等级 {result['level']} / 可用金币 {result['gold']}</p>"
    body += '<p class="notice">本地可解释规则 · 无需模型下载。适配分不是胜率，“建议出装”不代表全局最优。</p>'
    body += "<h2>现在优先做什么</h2>"
    buys = result["items"]["buyNow"]
    if buys:
        body += ul([f"比较 {item['name']}：还需 {item['remainingCost']} 金币，适配分 {item['score']}。{'; '.join(item['reasons'][1:3])}" for item in buys[:3]])
    else:
        body += "<p>当前金币不足以完成候选装备。保留金币或沿目标装备补组件，避免为凑预算偏离路线。</p>"
    body += "<h2>英雄操作提示</h2>" + ul(champion["allyTips"][:3])
    body += '<p class="meta">上方为 Riot 静态提示，可能滞后；下方为按路线和模式推导的行动清单。</p>'
    for phase in result["phases"]:
        body += f"<h2>{e(phase['phase'])}</h2>" + ul(phase["actions"])
    body += "<h2>数据与限制</h2>" + ul(result["limitations"])
    manifest = result["manifest"]
    body += f"<p class='meta'>Riot Data Dragon {e(manifest['ddragonVersion'])}；海斗 {e(manifest['mayhemPatch'])}；统计日期 {e(manifest['statsDate'])}。<br>"
    body += '<a href="https://developer.riotgames.com/docs/lol#data-dragon">Riot 资料</a> · <a href="https://arammayhem.com/data/">Data: arammayhem.com (CC BY 4.0)</a> · <a href="https://game.gtimg.cn/images/lol/act/img/js/kiwi/kiwi_augments.json">腾讯海斗资料</a></p>'
    return page(body)


def equipment(result):
    items = result["items"]
    body = "<h1>出装候选与购买条件</h1><p>" + e(items["method"]) + "</p>"
    body += '<p class="notice">下表是可替代候选，不是一套同时购买的六件套。分数只在当前路线下比较；游戏商店决定实际购买资格。</p>'
    if items["owned"]:
        body += "<p>已购：" + e("、".join(item["name"] for item in items["owned"])) + "</p>"
    for title, candidates in (("主要装备候选", items["candidates"]), ("鞋子候选", items["boots"])):
        body += f"<h2>{title}</h2>"
        if not candidates:
            body += "<p>没有满足当前筛选条件的候选。</p>"
        for item in candidates[:7]:
            budget = "当前可合成" if item["affordable"] else f"还差 {item['remainingCost'] - result['gold']} 金币"
            body += f"<h3>{e(item['name'])} <span class='meta'>#{item['id']} · 适配 {item['score']} · {budget}</span></h3>"
            body += f"<p class='meta'>总价 {item['cost']} / 抵扣组件后 {item['remainingCost']}</p>" + ul(item["reasons"])
            body += "<p>" + e(item["description"]).replace("\n", "<br>") + "</p>"
    body += '<p class="meta">未建模的条件包括：敌方真实抗性、完整伤害公式、技能命中率、团队经济和购买资格热修。鞋子额外升级解锁未纳入建议。</p>'
    return page(body)


def opponents(result):
    body = "<h1>如何应对本局对手</h1><p>技能说明来自当前静态版本；控制/伤害/治疗标签来自本地文本识别。</p>"
    if not result["enemies"]:
        body += "<p>输入对线英雄或最多五个敌方英雄，可查看针对性提示。</p>"
    for threat in result["enemies"]:
        enemy = threat["champion"]
        damage = {"magic": "技能描述偏魔法", "physical": "技能描述偏物理", "mixed": "混合 / 暂不确定"}[threat["damageType"]]
        body += f"<h2>{e(enemy['title'])} · {e(enemy['name'])}</h2><p>{damage}；这是技能文本分类，不是实际伤害占比。</p>"
        tips = list(enemy["enemyTips"])
        # Known legacy advice contradicting the current kit must not be promoted.
        if enemy["id"] == "Aatrox":
            tips = [tip for tip in tips if "复活" not in tip]
        body += "<h3>Riot 静态对抗提示（可能滞后）</h3>" + ul(tips)
        if threat["cc"]:
            body += "<h3>重点核对的控制技能</h3>" + ul([f"{s['key']} · {s['name']}：{s['description']}" for s in threat["cc"]])
            body += "<p>观察关键控制是否已交出，再决定是否换血或进场；不要根据基础冷却自动推算敌方实战计时。</p>"
        if threat["healing"]:
            body += "<p>治疗/回复标签：查看装备候选中的重伤选项，并和队友协调覆盖。</p>"
        if threat["shielding"]:
            body += "<p>护盾标签：避免把整套爆发全部打在护盾窗口内；是否购买破盾装备需结合自己的伤害路线。</p>"
        body += "<h3>技能参考</h3>"
        for spell in enemy["spells"]:
            body += f"<p><b>{spell['key']} · {e(spell['name'])}</b>：{e(spell['description'])}<br><span class='meta'>基础冷却等级数组：{e('/'.join(str(x) for x in spell['cooldown']))} 秒；未计技能急速和模式修改。</span></p>"
    return page(body)


def mayhem(result):
    body = "<h1>海斗 · 海克斯选择与装备联动</h1>"
    analysis = result["augments"]
    if analysis is None:
        return page(body + "<p>左侧切换到海克斯大乱斗或经典海斗，即可比较实际待选强化、已选强化和装备候选。</p>")
    body += "<p>" + e(analysis["method"]) + "</p>"
    body += '<p class="notice">公开数据不包含海克斯胜率。每个选项是建议与证据，不保证最优；动态数值及实际可选资格以游戏卡片为准。</p>'
    if analysis["selected"]:
        body += "<h2>已选强化</h2>" + ul([f"{a['name']}：{a['description']}" for a in analysis["selected"]])
    body += "<h2>" + ("本轮实际选项比较" if analysis["offeredOnly"] else "可寻找的候选（尚未输入实际选项）") + "</h2>"
    rarities = {"silver": "银色", "gold": "金色", "prismatic": "棱彩"}
    for augment in analysis["suggestions"]:
        body += f"<h3>{e(augment['name'])} <span class='meta'>{e(rarities.get(augment['rarity'], augment['rarity']))} · 适配 {augment['score']}</span></h3>"
        body += "<p>" + e(augment["description"]).replace("\n", "<br>") + "</p>" + ul(augment["reasons"])
        if augment["cautions"]:
            body += '<p class="notice">' + e("；".join(augment["cautions"])) + "</p>"
        if augment["comboUrls"]:
            body += "<p>" + " · ".join(f'<a href="{e(url)}">组合来源 {i+1}</a>' for i, url in enumerate(augment["comboUrls"][:3])) + "</p>"
    body += '<p class="meta">Data: <a href="https://arammayhem.com/data/">arammayhem.com (CC BY 4.0)</a>；机制文本来自腾讯 KIWI / KIWI_JADE 资料。装备适配见“装备候选”页。</p>'
    return page(body)


def catalog(rows, kind):
    body = f"<h1>{'海克斯' if kind == 'augments' else '海斗装备'}资料库</h1><p>匹配 {len(rows)} 项，最多显示 80 项。支持中文名、ID、机制关键词。</p>"
    for row in rows[:80]:
        body += f"<h3>{e(row['name'])} <span class='meta'>#{e(row['id'])}</span></h3>"
        body += "<p>" + e(row.get("description", "")).replace("\n", "<br>") + "</p>"
        if row.get("cost") is not None:
            body += f"<p class='meta'>目录总价 {row['cost']}；以实际商店为准。</p>"
    return page(body)
