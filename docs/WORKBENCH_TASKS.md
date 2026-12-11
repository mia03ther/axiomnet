# 团队 Workbench 任务面板与冲刺 Timeline（至 2027 年 1 月 12 日）

> [!NOTE]
> 可直接将下表字段（`任务ID / 模块 / 负责人 / 优先级 / 交付标准 / 截止日期 / 状态`）通过飞书 CLI 同步为团队多维表格 Workbench，持续跟踪至 **Track 1: Build a Subnet** 正式截止日（**2027-01-12 23:59 UTC+8**）。

## 一、 团队角色与 Workbench 任务分解

| 任务 ID | 模块 | 建议负责人 | 优先级 | 交付物标准（Definition of Done） | 截止日期 | 当前状态 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **T1** | 仓库骨架与内核雏形 | 全员对齐 | **P0** | Push 初始工程至 `mia03ther/namespace`，CI 全绿（`pytest` + `lean4` 验证脚本就绪） | **12 月 11 日** | 已完成初版 |
| **T2** | Lean 4 真机环境与扩展题库 | `@purple sun` + `@打印打印` | **P0** | 安装 `elan / lean4`，在 `benchmarks/theorems/` 扩充至 15+ 道 DeFi（ERC-4626/AMM/Bridge）与 Subtensor 定理并全部 `--trust=0` 通过 | **12 月 18 日** | 待认领 |
| **T3** | Bittensor Testnet 部署与 `NetUID` | `@purple sun` | **P0** | 基于 `subtensor` 领水、创建 Testnet Subnet 获取真实 `NetUID`，在云服务器跑通 `neurons/validator.py` 与 `neurons/miner.py` 双向发包及 `set_weights` 上链 | **12 月 24 日** | 待认领 |
| **T4** | 矿工证明搜索算法升级 | `@MIA_Ether` | **P0** | 完善 `axiomnet/miner/prover.py`：接入免费/低价 LLM API + 多轮 Lean 报错自修复 + MCTS/BFS 多策略分支求解复杂命题 | **12 月 28 日** | 待认领 |
| **T5** | 交互式网页 Arena 升级 | `@雾海` | **P0** | 优化 `web/index.html`（或 React 独立前端）：接入实时 Testnet `NetUID` 数据展示、Epoch 动画对比、Proof Golf 排行与作弊拦截可视化 | **1 月 2 日** | 已有交互 MVP |
| **T6** | MCP Server 实战联调 | `@MIA_Ether` | **P1** | 实测 `axiomnet/mcp/server.py` 在 Cursor/Antigravity 中的本地工具调用流程，补齐配置示例与视频演示片段 | **1 月 5 日** | 已有可测代码 |
| **T7** | 压测、Muse 视频与最终提交 | 全员（`MIA_Ether` 主导视频） | **P0** | 录制 3 分钟 Demo Walkthrough 高清视频、补全 HackQuest 提交表单与 Testnet NetUID 证明截图，提前 48 小时完成最终提交 | **1 月 10 日** | 待启动 |

---

## 二、 阶段里程碑（Timeline Plan）

```mermaid
flowchart LR
    M1["12/11 - 12/13<br/>初始 Repo Push + 会议分工<br/>深圳场可选顺路收集反馈"] --> M2["12/14 - 12/24<br/>Testnet 注册 NetUID<br/>扩充 15+ Lean 4 题库"]
    M2 --> M3["12/25 - 1/03<br/>矿工搜索算法 + MCP 联调<br/>交互网页对接真实数据"]
    M3 --> M4["1/04 - 1/10<br/>全链路测试 + Muse 视频<br/>1/10 提前提交 Track 1"]
```

### 近期立刻执行动作（12 月 11 日 – 12 月 13 日）
1. **12 月 11 日晚（线上对齐会）**：确认全员邮箱绑定 GitHub Collaborator 权限，认领 **T2–T6**；用飞书 CLI 导入任务表。
2. **12 月 12 日 – 12 月 13 日**：
   - 本地跑通 `bash scripts/setup_lean4.sh` 验证所有 `.lean` 文件；
   - `雾海` 如果去 12 月 13 日深圳线下场，直接打开 `python -m axiomnet.api.server` 展示 **AxiomNet Live Proof Arena** 收集导师对机制与商业化的现场反馈；若不去线下，则直接推进 **T2 / T3**，稳稳抢占线上 **Track 1** 先手优势。
