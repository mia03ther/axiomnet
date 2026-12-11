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
2. **极低验证成本与零主观性**：Validator 不需要再调另一个昂贵大模型做“裁判”（规避 LLM-as-a-Judge 偏见与算力负担），只需要 CPU 运行 `lean --trust=0` 内核即可在 **1 秒内**得出非黑即白的绝对真伪结果；
3. **无 GPU 重硬件门槛**：无需 H100/4090 集群，普通笔记本与高校团队也能跑通完整协议与创新搜索算法。

---

## 3. 激励与反作弊机制设计（Incentive Mechanism Design — 30%）

详见 [MECHANISM_MATH.md](MECHANISM_MATH.md)，核心由五道防线构成：
1. **两阶段 Miner Commit-Reveal**：矿工 T0 先提交 `SHA256(alpha_normalized_AST + hotkey + salt)`，封盘后 T1 再揭晓完整代码，防止截胡抢跑；
2. **Alpha 归一化 AST 结构查重与 Sybil 罚没**：提取 `:= by` 后策略体做注释剥离与局部变量归一化（`x -> v0`），即便抄袭者重命名全部变量、调整换行空格，结构相似度仍为 `100%`，仅奖励最早 Commit 者，后来克隆者权重强制归零；
3. **`--trust=0` 内核公理白名单拦截**：自动屏蔽并罚没 `sorry`、`admit`、自定义 `axiom`、FFI 逃逸属性（`@[extern]` / `@[implemented_by]`）与 Meta 命令行指令；
4. **参数化同构定理变异（Parametric Isomorphic Mutation）**：Validator 每轮动态生成带新 Epoch 约束守卫与标识符标签的变体命题，彻底废掉“背开源题库直接吐答案”的静态过拟合行为；
5. **Proof Golf 简洁度加权 + Bittensor `drand` 时间锁权重**：对通过验证的独立证明，按最短 AST 节点数给予紧凑奖励 `0.70 + 0.30 * (L_min / L_i)`；Validator 侧调用 `subtensor.set_weights` 默认开启 `drand` 时间锁加密提交，杜绝验证者跟风抄权重（Weight Copying）。

---

## 4. 商业落地与经济可持续性（Scalability & Go-to-Market — 20%）

### dTAO 飞轮设计（超越纯粹代币通胀）
- **需求入口 1 · 免费生态标杆（引流获客）**：首批开源发布主流 DeFi 合约不变量（`ERC-4626`、`AMM`、`Lending LTV`）以及 **Bittensor 原生 `Yuma Consensus / dTAO` 边界定理证明集**，在开发者与评委圈快速树立权威口碑。
- **需求入口 2 · MCP 协议生态回调（对接 Coding Agents）**：内置 `axiomnet-mcp` 标准 MCP Server，让 Cursor / Antigravity / Claude / Bitts 等 AI 编程助手在生成合约或状态机逻辑后，直接通过 MCP 回调 AxiomNet 子网进行形式化验算并拿到带签名回执。
- **需求入口 3 · 企业私有悬赏 API**：Protocol/DeFi 团队上主网前支付服务费（USDC / TAO）下发定制命题池，**70% 净收入用于公开池回购并锁定/销毁 AxiomNet Alpha，30% 追加进入头名矿工激励池**，实现真实外部现金流驱动 dTAO 权重提升。
