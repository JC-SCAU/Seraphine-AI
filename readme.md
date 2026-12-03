# Seraphine AI

基于 [Seraphine v1.1.4](https://github.com/ljszx/Seraphine/releases/tag/v1.1.4) 的 Windows 英雄联盟助手，整合 [DraftGap](https://github.com/vigovlugt/draftgap) 的真实统计引擎，并新增本地 AI 教练与赛后复盘。独立社区分支，当前为源码预览版。

## v0.2：离线本局攻略与海斗

侧栏打开 **本局攻略 / 海斗**，或启动：

```powershell
.venv\Scripts\python.exe main.py --guide
```

已有虚拟环境时也可双击 `start-guide.cmd`。`--guide` 直接显示攻略页，不自动启动游戏客户端。页面自带“峡谷示例”和“海斗示例”，使用真实公开静态快照，无需下载模型、联网或登录游戏。

- **对线与克制**：选择自己的英雄、最多五位对手，查看 Riot 对抗提示、技能、基础冷却，以及根据治疗、护盾和控制标签生成的建议。基础冷却不是实战计时，静态提示可能有历史遗留错误；已过滤亚托克斯旧版复活提示。
- **出装候选**：自动或手动选择 AP、暴击、攻速特效、战士、坦克、辅助、刺客路线。根据敌方技能标签、已有组件、金币和已选海克斯排序；显示理由、组件抵扣、合成费用与是否买得起。过滤地图、专属装备、无蓝英雄的法力装备、同类互斥装备、蛇女鞋子及有额外解锁条件的升级鞋。候选是相互替代的选项，不是一套应同时购买的六件套。
- **前中后期打法**：按分路、路线、射程和模式提供行动清单，与英雄操作提示、对手技能参考分开标识。海斗有独立的强化选择、组合成形与终局团战清单。
- **海斗与经典海斗**：分别校验 `KIWI` 和 `KIWI_JADE` 强化池。输入本轮 3–4 个实际选项及已选强化后，仅比较这些选项；优先匹配该英雄的公开组合记录，其次匹配机制，登场率只作弱排序。不使用竞技场强化池充当海斗数据。
- **资料库**：支持按中文名、ID、机制关键词搜索海克斯和海斗装备。
- **本地同步**：可勾选同步本人及敌方已选英雄，不按楼层猜位置，不读取隐藏玩家身份。海克斯选项、金币和已购装备目前需要手动填写。

### 为什么使用本地规则，而不是训练小模型？

公开资料有可靠的技能、装备、组合与登场率，但没有足以验证“最优出装”的完整带标签对局训练集。当前采用**真实资料快照 + 可解释规则排序**，不伪造训练效果或胜率。快照约 **0.85 MiB**，无需模型权重；本机对全部 173 位英雄、3 个模式共 519 个案例的检查中，单次分析中位数约 1 ms。该数值仅是本机运算延迟，不代表对局效果或所有硬件表现。

**限制：这是出装与决策候选，不是数学证明或胜率验证的全局最优解。** 未读取实战敌方出装、抗性、经济与命中率；实际商店资格、热修和动态数值以客户端为准。Ollama 仍是可选的独立中文教练服务，核心攻略不依赖它。

### 离线快照来源

| 数据 | 本次版本 / 范围 | 来源与使用范围 |
| --- | --- | --- |
| 英雄、技能、装备 | Riot Data Dragon 16.23.1；173 英雄、408 件可购买静态装备记录（含模式变体） | [Riot Data Dragon](https://developer.riotgames.com/docs/lol#data-dragon)，游戏资料归 Riot 所有；常规峡谷过滤非标准变体 |
| 海克斯机制与模式池 | 腾讯当前公开 KIWI / KIWI_JADE 列表；240 条非 PBE 记录 | [腾讯海斗静态资料](https://game.gtimg.cn/images/lol/act/img/js/kiwi/kiwi_augments.json)，动态占位值不会被猜成具体数字 |
| 海斗组合、登场率与装备目录 | 公开版本 26.23；统计日期 2026-12-01；645 条组合、227 条强化登场率、200 件装备目录 | [Data: arammayhem.com](https://arammayhem.com/data/)，CC BY 4.0；仅登场率，**不含胜率** |

16.23.1 和 26.23 是数据源采用的两种版本记法。快照位于 `app/resource/guide/`，`manifest.json` 保存来源 URL、原文件 SHA-256、版本和生成时间。所有数据权利与代码 GPLv3 分别记录。没有打包其他站点的未授权攻略或胜率。

更新数据（需要网络）：

```powershell
.venv\Scripts\python.exe scripts/update_guide_data.py --refresh
```

更新脚本下载到忽略提交的 `work/guide-raw/` 再生成规范化快照；没有后台自动下载或上报玩家数据。

## 新功能

- **DraftGap 选人**：版本强度、队友搭配、对手克制共同评分；按位置筛选，排除已选和已禁英雄。
- **禁用建议**：直接调用 DraftGap 的概率加权威胁算法。
- **阵容分析**：物理 / 魔法 / 真实伤害结构、相对强势时间段。
- **实时 BP 同步**：复用 Seraphine 的 LCU 事件，节流并丢弃过期分析。敌方位置未公开时提示手动补充，不按楼层猜位置。不读取悬停英雄作为锁定英雄。
- **赛后复盘**：读取本人最近一局，或导入 LCU 对局详情 JSON。计算 KDA、每分钟补刀、参团率、伤害占比、视野效率，给出基础规则建议。
- **Ollama 本地 AI 教练**：对阵容统计或复盘指标生成中文行动建议。填写自己安装的模型名并点击运行，只连接 `127.0.0.1:11434`。不发送昵称、PUUID、LCU token 或完整对局。
- **离线演示**：合成数据可验证完整 UI → Python → DraftGap 调用流程，所有输出均有演示标记。

原 Seraphine 的战绩、OP.GG 与辅助功能保留；上游自动更新与远程公告关闭，避免覆盖本分支。原版说明见 [document/upstream-readme.md](document/upstream-readme.md)。

## 启动（Windows）

需要 **Python 3.12**、**Node.js 20+** 和 Git。原版依赖中的 PyQt5 与 PyQt5-sip 已调整为兼容 Python 3.12 的版本，并补全 pywin32 依赖。

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

桥接引擎的 JS 构建产物已附带，启动无需 npm 安装。修改桥接代码后重新构建：

```powershell
npm ci
npm run build
```

侧栏打开 **AI 教练** → 点击 **体验演示数据**，不启动游戏即可体验。真实使用时关闭演示，下载或导入统计，并启用实时同步。

## 真实统计数据

使用 DraftGap v5 数据集：

- 当前版本：`https://bucket.draftgap.com/datasets/v5/current-patch.json`
- 搭配与克制：`https://bucket.draftgap.com/datasets/v5/30-days.json`

可点击下载，数据缓存于 `%APPDATA%/Seraphine-AI/datasets`，6 小时刷新；也可分别导入两个 JSON 文件。单文件分析会显示限制。数据日期会出现在结果中，不保证与游戏补丁一致。

**已知限制：本次环境访问数据服务返回 HTTP 403。** 下载失败会展示错误；不会把演示数据替换成真实统计。需从有权访问的来源取得兼容数据并手动导入。数据来源和服务授权独立于源码许可证。

实时模式只处理召唤师峡谷常规阵容，每队同一位置只能有一个英雄。LCU 未公开位置的英雄须手动补充。手动输入格式为 `0:266,1:64`（0 上、1 野、2 中、3 下、4 辅）；编辑阵容时建议关闭实时同步。

统计估计属于群体趋势，不是个人胜率。赛后建议使用基础阈值，尚未做段位、位置和游戏模式校准；无法仅凭汇总数据识别具体失误。

## 本地模型

另行安装开源 [Ollama](https://github.com/ollama/ollama)，启动服务并安装自己选择的模型。例如使用支持中文的 Qwen 模型：

```powershell
ollama pull qwen2.5:7b
ollama serve
```

若 Ollama 已在托盘运行，无需再次 serve。页面填写 `qwen2.5:7b`，先完成阵容分析或复盘，再点击 **本地 AI 教练**。本仓库不附带模型权重；硬件需求及模型许可证请查所选模型。模型不可用不影响统计分析。生成内容可能有误。

## 验证

```powershell
npm ci
npm run build
npm test
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/smoke_ui.py
.venv\Scripts\python.exe scripts/smoke_guide_ui.py
.venv\Scripts\python.exe scripts/check_guide_corpus.py
```

测试覆盖候选过滤、位置冲突、输入不变性、LCU 数据适配、隐私字段剔除、复盘指标、Python/Node 集成和 Qt 页面演示。GitHub Actions 在 Windows + Python 3.12 + Node 20 执行这些检查。

尚未在真实选人 / 完整对局中端到端验证，也未在本机运行真实 Ollama 模型。原版其他功能仍受上游接口和客户端版本影响。

v0.2 已在本机实际启动完整桌面应用，检查了峡谷、海斗页面与中文字体；自动检查包含 10 项 Python 测试、3 项 Node 测试、两个 Qt 页面检查和 519 个英雄/模式案例。真实对局推荐效果仍未验证。

## 架构与开源

```text
Seraphine Qt 界面 / LCU 事件
    → app/view/ai_interface.py
    → app/ai/service.py（缓存、复盘、Ollama）
    → integration/dist/draftgap.cjs（Node 子进程 JSON 协议）
    → third_party/draftgap/packages/core（原始统计算法）
```

保留 Seraphine Git 历史，DraftGap 完整源码固定于提交 `a4c7cf7cb12bf6e4a6786c3ff896f4c8696e0ef0`。组合应用为 **GPLv3**，DraftGap 保留 MIT 署名。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 和 [LICENSE](LICENSE)。与 Riot Games 及上游项目无官方关联。
