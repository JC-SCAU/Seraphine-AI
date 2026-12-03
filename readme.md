# Seraphine AI

基于 [Seraphine v1.1.4](https://github.com/ljszx/Seraphine/releases/tag/v1.1.4) 的 Windows 英雄联盟助手，整合 [DraftGap](https://github.com/vigovlugt/draftgap) 的真实统计引擎，并新增本地 AI 教练与赛后复盘。独立社区分支，当前为源码预览版。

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
```

测试覆盖候选过滤、位置冲突、输入不变性、LCU 数据适配、隐私字段剔除、复盘指标、Python/Node 集成和 Qt 页面演示。GitHub Actions 在 Windows + Python 3.12 + Node 20 执行这些检查。

尚未在真实选人 / 完整对局中端到端验证，也未在本机运行真实 Ollama 模型。原版其他功能仍受上游接口和客户端版本影响。

## 架构与开源

```text
Seraphine Qt 界面 / LCU 事件
    → app/view/ai_interface.py
    → app/ai/service.py（缓存、复盘、Ollama）
    → integration/dist/draftgap.cjs（Node 子进程 JSON 协议）
    → third_party/draftgap/packages/core（原始统计算法）
```

保留 Seraphine Git 历史，DraftGap 完整源码固定于提交 `a4c7cf7cb12bf6e4a6786c3ff896f4c8696e0ef0`。组合应用为 **GPLv3**，DraftGap 保留 MIT 署名。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 和 [LICENSE](LICENSE)。与 Riot Games 及上游项目无官方关联。
