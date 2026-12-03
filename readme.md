# Seraphine AI

基于 [Seraphine v1.1.4](https://github.com/ljszx/Seraphine/releases/tag/v1.1.4) 的 Windows 英雄联盟助手，整合 [DraftGap](https://github.com/vigovlugt/draftgap) 并增加自动对局建议、海斗强化分析和赛后复盘。独立社区开源分支，当前为源码预览版。

## v0.4：恢复主界面选人分析，补齐游戏图片

主界面沿用 Seraphine 的 Fluent 控件、动画卡片、字体与明暗主题。峡谷选人阶段直接显示 DraftGap：

- **推荐英雄**：自动读取双方公开选人、禁用和客户端可选英雄，按本人分路排序，可临时切换分路；本人已锁定时提供换选参考。
- **胜率**：区分当前版本的英雄位置胜率、样本数和选入后的阵容模型估计；不会把规则适配分当胜率。
- **禁用与依据**：优先禁用、具体搭配/克制对象、阵容伤害构成和我方统计强势期。未公开分路依据位置登场分布匹配，并明确标注“推测”。
- **头像阵容**：双方各保留上单、打野、中单、下路、辅助五个固定头像位，未选的位置留空；英雄名称仅在悬停提示中显示。推荐与克制/搭配关系同样使用头像。
- **英雄查阅**：点击推荐英雄，直接查看带图片的出装方向与前中后期打法；不会替玩家在客户端锁定英雄。

进入游戏后自动收起选人详情，保留展开入口，优先同屏展示：

- **下一步出装**：适合本局的三个候选，组件抵扣、还差多少金币、当前能否合成和选择理由。
- **对手重点**：优先显示已识别的同分路对手，再补充敌方主要控制与治疗威胁。
- **现在怎么打**：根据实际游戏时间、英雄路线与模式显示当前阶段的行动清单。
- **阵容协作 / 本轮海克斯**：普通对局显示协作重点；海斗自动比较本轮出现的强化选项。

不需要填写英雄 ID、金币、装备或导入 JSON。主界面仅保留出装偏好和必要时的“校正”，详细机制、来源与限制放在“查看详细建议”。赛后“统计与复盘”默认显示复盘入口，旧版手动导入工具仍保留在高级选项中，主选人分析直接自动加载。

## 自动识别什么

| 信息 | 自动获取方式 |
| --- | --- |
| 模式 | LCU 对局/队列元数据；区分峡谷、普通大乱斗、海斗、经典海斗 |
| 本人英雄 | 本地玩家 cell、召唤师身份或 Live Client 返回的完整 Riot ID；不按第一个队员猜本人 |
| 分路 | LCU assignedPosition / selectedPosition 或 Live Client position；未公开的位置保留未知 |
| 敌方阵容 | 已公开选人；游戏开始后自动补全实际阵容 |
| 等级、金币、已有装备、游戏时间 | Riot 本地 Live Client Data API，约每两秒刷新一次 |
| 海克斯实际选项 | 客户端明确返回选项时直接读取；否则使用 Windows 本机中文 OCR 读取游戏卡片标题 |
| 静态数据 | 启动自动加载内置/最近有效快照，后台每天检查更新；失败时自动保留可用资料 |
| DraftGap 数据 | 自动发现本地缓存并后台更新，成功后直接驱动主界面选人分析；失败保留缓存并后台重试 |

新对局、结算和断连会清理过期数据，防止把上一局的金币、装备或强化继续显示。本轮若有未知强化，不会只比较其余两个后声称优先选它们。

### 海克斯自动识别

使用系统自带的 Windows 中文 OCR，无需模型下载。只在 `League of Legends.exe` 游戏位于前台且卡片区域未被其他窗口遮挡时采集，切换到浏览器或聊天软件后暂停采集。识别标题需构成完整的三/四张横向卡片，并连续两次一致才采用；连续三次未检出后清除旧选项。图片仅在本机临时处理，处理完成即删除，不上传、不保存玩家画面或 OCR 全文。

建议游戏使用无边框或窗口模式，系统需具备简体中文 OCR。独占全屏、窗口最小化、动效或字体变化可能影响识别；不可用时可通过“校正”临时补充。已选强化仅在客户端明确提供时采用，不通过卡片消失猜玩家选择。真实对局 OCR 效果仍需进一步验证。

## 启动

需要 Windows、Python 3.12 和 Node.js 20+。创建环境并安装依赖：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

已有环境时可双击 `start-guide.cmd`。打开后无需配置数据源，进入选人和游戏会自动跟随。没有启动游戏时显示等待状态；右上角“预览效果”可以查看 DraftGap 选人、峡谷或海斗示例，示例有明确标记，真实对局到来会自动接管。

## 数据与本地分析

核心使用**公开参考资料快照 + 本地可解释规则**，不训练或下载小模型。没有足够的完整对局训练标签来验证“最优出装”，因此只给候选与理由，不把适配分当胜率，也不宣称实战全局最优。当前文字参考快照约 1.4 MiB，另外内置约 10.4 MiB 的 1,276 张 Riot/腾讯图标（173 英雄、863 装备、240 海克斯），离线即可展示；新资料中的缺失图片会后台下载并缓存。覆盖 173 位英雄、240 个非 PBE 海克斯、645 条公开组合和 200 件海斗装备目录。完整物品索引还用于识别已购买的升级/转化装备。

- [Riot Data Dragon](https://developer.riotgames.com/docs/lol#data-dragon)：当前内置 16.23.1 的英雄、技能、静态提示与装备资料，资产归 Riot 所有。
- [腾讯 KIWI / KIWI_JADE](https://game.gtimg.cn/images/lol/act/img/js/kiwi/kiwi_augments.json)：海克斯名称、机制、稀有度和模式池；动态数值不猜测，以实际卡片为准。
- [Data: arammayhem.com](https://arammayhem.com/data/)：CC BY 4.0 的海斗组合、登场率与装备目录；内置公开版本 26.23，统计日期 2026-12-01，**不包含海克斯胜率**。
- [DraftGap](https://github.com/vigovlugt/draftgap)：MIT 统计选人、禁用、阵容伤害与强势期引擎，保留完整源码。当前版本与近 30 天数据自动下载到本机缓存；已修复把接口 v5 与数据内游戏版本混淆的校验问题。发布数据已由上游移除段位偏差，本地不重复校正；不打包或重新分发原始对局统计。

内置快照位于 `app/resource/guide/`。自动更新缓存在 `%APPDATA%/Seraphine-AI/references`，通过完整校验后原子切换；`manifest.json` 记录来源 URL、版本和原文件 SHA-256。数据归属和授权独立于代码 GPLv3，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

原 Seraphine 功能保留，原说明位于 [document/upstream-readme.md](document/upstream-readme.md)。上游自动安装更新关闭，避免覆盖本分支。Ollama 仍可在高级分析中选用，主助手完全不依赖它。

## 验证

```powershell
npm ci
npm run build
npm test
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/smoke_ui.py
.venv\Scripts\python.exe scripts/smoke_guide_ui.py
.venv\Scripts\python.exe scripts/smoke_draft_ui.py
.venv\Scripts\python.exe scripts/check_guide_corpus.py
.venv\Scripts\python.exe scripts/check_ocr.py
```

包含模式/本人/分路自动识别、选人到游戏、金币变化、跨局/断连清理、普通大乱斗与海斗池隔离、满装备栏、升级装备、重复组件、缓存损坏与网络失败回退、OCR 卡片布局与连续确认、明暗主题、无默认假对局和预览自动接管等检查。全英雄四模式共 692 个案例；新增实际游戏版本格式、避免重复段位校正、选人变化丢弃过期结果、分路推测、锁定后换选、弹窗图片和全部 1,276 张图片解码检查。

本机已运行完整桌面应用并检查 Fluent 卡片布局；系统 OCR 已在生成的中文卡片标题上通过。接口流程使用模拟 LCU/Live Client 响应验证；尚未完成真实客户端对局和海斗画面的端到端实测，不保证不同客户端版本、服务器和热修的一致性。

## 开源

组合代码为 GPLv3；Seraphine Git 历史和 DraftGap MIT 署名保留。Seraphine AI 与 Riot Games、腾讯及上游项目无官方关联。游戏资产归各自权利人所有，详情见 [LICENSE](LICENSE) 和 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
