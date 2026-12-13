# AxiomNet 完整提案文档（中英双语 · 按 Track 1 官方评分标准对齐）

> **Track Selection**: **Track 1 — Build a Subnet** (2026 Bittensor Global Hackathon, Total Prize Pool USD 17,000 / Track 1 USD 11,000 + Bitstarter Incubation Fast-Track)

---

## 1. 项目概览与差异化查重（Market Relevance & Differentiation — 15%）

### 一句话定义
**AxiomNet 是 Bittensor 上基于 Lean 4 的 AI 智能合约与协议不变量“形式化证明”去中心化矿场。**

### 为什么不直接用传统审计或现有子网？
- **传统形式化验证（Formal Verification）痛点**：Certora / 人工形式化专家单次 DeFi 审计费用高达 **USD 50,000 – 200,000**，交付周期动辄 3–6 周，中小协议和频繁迭代的 Agent/DeFi 代码根本用不起。
- **与已有 Bittensor 子网及往届获奖项目严格查重，零重叠**：
  - **SN60 · Bitsec**：偏静态源码与启发式安全漏洞查找，无法在数学上证明“所有无限输入状态都满足核心资产守恒”。
  - **Proven**（HackQuest Ideathon 第一名）：专注传统软件黑盒单元测试突变（Mutation Testing），依赖有限测试样本。
  - **Proof of Assurance**（SF Hackathon 第一名）：专注企业工作流事后合规存证。
  - **网安蜜罐路线**：聚焦运行时入侵诱导与流量捕获。
  - **AxiomNet（本项目）**：通过 **Neuro-Symbolic AI（大模型 + 符号策略搜索）** 生成可被 **`Lean 4` 编译器内核 (`--trust=0`) 100% 确定性验真** 的数理证明，填补 Bittensor 生态“确定性数学验证商品”空白。

---

## 2. 为什么适合 Bittensor？（Suitability for Bittensor — 10%）

形式化定理证明是天选的 **Proof of Intelligence** 赛道：
1. **极度算解不对称（~1000:1）**：搜索一条复杂 Lean 4 Tactic 证明路径需要多策略并行探索（MCTS、大模型纠错、特化领域引理库），非常适合全球不同算法背景的矿工在 Bittensor 上无许可内卷；
2. **极低验证成本与零主观性**：Validator 不需要再调另一个昂贵大模型做“裁判”（规避 LLM-as-a-Judge 偏见与算力负担），只需要 CPU 运行 `lean --trust=0` 内核，通常**几秒内**就能得出非黑即白的确定结果；
3. **无 GPU 重硬件门槛**：无需 H100/4090 集群，普通笔记本与高校团队也能跑通完整协议与创新搜索算法。

---

## 3. 激励与反作弊机制设计（Incentive Mechanism Design — 30%）

以下内容与代码逐条对应（公式见 [MECHANISM_MATH.md](MECHANISM_MATH.md)，常量在 `axiomnet/validator/reward.py` 与 `scoreboard.py`）。

### 3.1 每个任务的检查闸门（按 commit 先后逐个检查，任一关失败本任务得 0）
0. **输入上限**：揭晓的证明必须是不超过 20,000 字符的 UTF-8 文本，否则不解析直接拒绝；畸形的 commitment / salt 只让该矿工自己失败，不会让整个任务报错。
1. **两阶段 Commit-Reveal**：矿工先只提交 `SHA256("axiomnet-commit-v1" | task_id | SHA256(规范化策略体) | hotkey | salt)`，提交窗口关闭后才揭晓证明与 salt；验证者用矿工**在链上注册的 hotkey** 重新计算，不符即 `REJECTED_COMMIT`。承诺绑定将被编译的原文、矿工身份和任务，别人既无法复用，也来不及抄。
2. **静态清洗器**：拦截 `sorry` / `admit` / `stop`、自定义 `axiom`、`native_decide` / `decide +native`、`dbgTrace` / `panic!`、`#exit` 等命令、`set_option`、宏 / 记号 / 实例、`import`，以及证明体里的第二条声明或命令（即使缩进，如 `namespace`、`def`）和未闭合注释 → `REJECTED_AXIOM`。
3. **命题绑定**：验证者只取矿工的策略体，拼到**自己持有**的挑战命题上再编译；换命题、改定理名 → `REJECTED_STATEMENT`。
4. **编译前查重**：去注释、局部变量 α 归一化（`x -> v0`）、删掉 `skip` 等空操作后比较指纹，或 3-gram 相似度 ≥ 0.88，即判为更早合格证明的副本 → `SLASHED_CLONE`，奖励 0；Sybil 刷副本只花验证者一次内核检查。
5. **Lean 内核 + 公理审计**：`lean --trust=0` 编译后追加 `#print axioms`，只读取 Lean 消息流（stdout）中该定理的最后一行审计，只允许 `propext`、`Classical.choice`、`Quot.sound`；审计缺失、编译报错、`sorry` 警告、运行时 PANIC 一律拒绝；超时会杀掉整棵 Lean 进程树。

### 3.2 单任务分配（80/20）
- **赢家** = 最短的合格证明（归一化 token 数）；并列时先 commit 者胜，再按每任务的 hotkey 哈希。赢家拿 **80%**，若只有它一个合格则拿 **100%**。
- **亚军池 20%**：其余合格证明按 Proof-Golf 系数 `golf_i = 0.70 + 0.30 · L_min / L_i` 按比例分配。
- 结果：一个运营者开再多 hotkey，每个任务最多赢一次，其余小号合计最多分到 20% 的池子；副本为 0；为了"不像副本"而加填充只会让证明更长、排名和 golf 系数更低。

### 3.3 跨任务聚合（EMA → 链上权重）
- 每个被查询的 UID：`score ← (1 − α) · score + α · m_难度 · payout`，α = 0.1，难度系数 easy 1 / medium 1.5 / hard 2。
- 不响应的矿工按 0 计、逐步衰减；UID 换了 hotkey 从 0 重新开始；分数保存在 `~/.axiomnet/`，验证者重启不丢；验证者自己的网络故障（reveal 查询失败）会跳过该任务，而不是让所有矿工记 0。
- 归一化后的分数就是 `subtensor.set_weights` 提交的权重；子网开启 `commit_reveal_weights_enabled` 后，链上用 drand 时间锁加密权重，抄权重的验证者只能看到过期结果。

### 3.4 参数化同构变异
每个任务用秘密 salt 重命名定理，并插入一个无用的 epoch 守卫假设，所以命题、定理名和 task_id 都不可预测，答案缓存和提前提交全部失效。它不改变证明难度：公开题库的"背答案"问题靠"最短者得 80%"压缩收益，路线图中的生成式题目会进一步解决。

---

## 4. 商业落地与经济可持续性（Scalability & Go-to-Market — 20%）

### dTAO 飞轮设计（超越纯粹代币通胀）
- **需求入口 1 · 免费生态标杆（引流获客）**：首批开源发布主流 DeFi 合约不变量（`ERC-4626`、`AMM`、`Lending LTV`）以及 **Bittensor 原生 `Yuma Consensus / dTAO` 边界定理证明集**，在开发者与评委圈快速树立权威口碑。
- **需求入口 2 · MCP 协议生态回调（对接 Coding Agents）**：内置 `axiomnet-mcp` 标准 MCP Server，让 Cursor / Antigravity / Claude / Bitts 等 AI 编程助手在生成合约或状态机逻辑后，直接通过 MCP 回调 AxiomNet 子网进行形式化验算并拿到带签名回执。
- **需求入口 3 · 企业私有悬赏 API**：Protocol/DeFi 团队上主网前支付服务费（USDC / TAO）下发定制命题池，**70% 净收入用于公开池回购并锁定/销毁 AxiomNet Alpha，30% 追加进入头名矿工激励池**，实现真实外部现金流驱动 dTAO 权重提升。
