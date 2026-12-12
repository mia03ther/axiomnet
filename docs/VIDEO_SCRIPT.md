# AxiomNet — Ultimate Hackathon Demo Video Script & Opus 5.5 Master Prompt (2:55)

> **Event**: 2026 Bittensor Global Hackathon · **Track 1: Build a Subnet** (`$11,000` Track Prize Pool + Bitstarter Fast-Track Incubation)  
> **Repo**: `https://github.com/mia03ther/axiomnet`  
> **Judges**: Paul Bernheim (Bitstarter) · Pap (General Tensor) · Lindsay Stone (Yuma Group) · Aleksander Muszyński (Dendrites SN114 / Bitts) · Max (Score SN44) · Cameron (OpenRoboto SN80)

---

## 6-Scene Storyboard Mapped 1-to-1 to the 6 Official Judging Criteria

| Time | Scene | Judging Criterion Covered | On-Screen Highlights |
| :--- | :--- | :--- | :--- |
| `0:00 – 0:22` | **1. The USD 100K Audit Bottleneck** | Market Relevance (15%) | `$2B+` DeFi logic hacks; `$50K–$200K` manual audits vs heuristic scanners (`Bitsec`) & finite unit tests (`Proven`) |
| `0:22 – 0:46` | **2. Why Bittensor? 1000:1 Asymmetry** | Suitability for Bittensor (10%) | Zero-GPU Neuro-Symbolic proof search vs `<1s` CPU `Lean 4 --trust=0`; 15 invariants including non-linear AMM, **Red-Team Bug Disproofs (`¬P`)**, and Bittensor's own **Yuma & dTAO** math |
| `0:46 – 1:24` | **3. Five-Layer Anti-Cheat Fortress** | Incentive Mechanism Design (30%) | Parametric Isomorphic Mutation · 2-Phase Commit-Reveal · `--trust=0` Axiom Gate · Alpha-Normalized AST Clone Slashing (`100% -> 0.0`) · Proof Golf + `drand` Weights |
| `1:24 – 2:18` | **4. Live 4-Tab Control Room + Real CI & MCP** | Technical Execution (25%) | Tab 1 (Proof Arena 4-miner race) · Tab 2 (**Solidity → Lean 4 CI Gate catching `BuggyFeeVault` as `VULNERABILITY_PROVEN`** + Certificate JSON) · Tab 3 (**20-Epoch Sybil Negative-EV & `drand` VTrust SVG Charts**) · Green GitHub Actions CI (`AXIOMNET_REQUIRE_LEAN_CLI=1`, 25/25 passing) + **`axiomnet-mcp`** IDE tool call + Testnet NetUID |
| `2:18 – 2:42` | **5. dTAO Flywheel & Go-To-Market** | Sustainability & GTM (20%) | Tab 4 dTAO Calculator (`70% Alpha Buyback & Lock / 30% Top-Miner Bounty`) · Open Leaderboard → MCP IDE Distribution → Paid B2B CI Gate |
| `2:42 – 2:55` | **6. Closing Hero Card** | Bitstarter Launch Readiness | `github.com/mia03ther/axiomnet` · `Testnet NetUID #[INSERT_BEFORE_RENDER]` · Zero-GPU · 100% Deterministic |

---

## English Voiceover Script (Exact 2:55 Timing, ~415 Words)

- **`0:00 – 0:22` [Scene 1]**  
  "DeFi protocols lose billions to math and logic exploits every year. Yet mathematical formal verification costs fifty to two hundred thousand dollars and takes weeks. Heuristic scanners only guess; unit tests only sample finite cases. Neither proves an invariant holds across *all* possible states. Meet **AxiomNet**—a decentralized AI and Lean 4 formal verification subnet on Bittensor."

- **`0:22 – 0:46` [Scene 2]**  
  "Formal proving is built for Bittensor's Proof of Intelligence. Searching a Lean 4 proof tree thrives on permissionless, zero-GPU competition across diverse neuro-symbolic miners—yet verifying the result takes under a second on CPU with `--trust=0`. Zero subjective LLM judges. AxiomNet proves fifteen core invariants—from non-linear AMMs and ERC-4626 vaults, to Bittensor's own Yuma clipping and dTAO bounds—and even includes a Red-Team Disproof track that catches broken smart contract math with formal counterexamples."

- **`0:46 – 1:24` [Scene 3]**  
  "To defend emissions against gaming, AxiomNet enforces five deterministic layers. First, our Parametric Isomorphic Mutator transforms every challenge per epoch so miners cannot memorize static benchmarks. Second, two-phase Commit-Reveal stops front-running. Third, `--trust=0` and our axiom whitelist block `sorry` stubs and fake axioms instantly. Fourth, if a Sybil copycat copies a proof and renames every variable, our alpha-normalized AST engine flags a one hundred percent structural clone and slashes their weight to zero. Fifth, Proof Golf rewards the cleanest proof, committed on-chain via Bittensor's native `drand` timelocked weights."

- **`1:24 – 2:18` [Scene 4]**  
  "Let's see AxiomNet live. In our Control Room Proof Arena, launching an epoch mutates the theorem and races four miners: AlphaProver wins top weight; AxiomCheater is blocked; AST-Copycat is slashed at one hundred percent clone similarity; and BloatedTactic takes a Proof-Golf discount. Switch to our Solidity CI Gate: paste an unchecked vault contract, and AxiomNet automatically extracts the Lean 4 spec, proves a counterexample, and outputs a signed **`VULNERABILITY_PROVEN`** certificate—no Lean expertise required. In our 20-Epoch Stress Lab, spawning ten Sybil clones yields strictly negative TAO ROI, while enabling `drand` Commit-Reveal collapses lazy weight-copiers' VTrust. Behind the UI, GitHub Actions executes all twenty-five tests directly against the real Lean 4 compiler kernel, alongside live Bittensor Testnet deployment and a six-tool MCP server (`axiomnet-mcp`) ready for AI coding agents and multi-subnet gateways."

- **`2:18 – 2:42` [Scene 5]**  
  "AxiomNet is designed for real cashflow beyond emissions. Protocols and AI coding agents pay per pull-request verification via API and MCP. Seventy percent of fees automatically buy back and lock AxiomNet Alpha—deepening our dTAO pool—while thirty percent funds direct top-miner bounties. We launch with an open DeFi and Bittensor invariant leaderboard, distribute through MCP plugins, and scale to paid enterprise CI gates."

- **`2:42 – 2:55` [Scene 6]**  
  "Mathematical certainty shouldn't be a two-hundred-thousand-dollar luxury—it should be an open Bittensor commodity. Explore our open-source codebase and Testnet deployment at `github.com/mia03ther/axiomnet`. Thank you."
