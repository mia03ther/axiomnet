# AxiomNet — Ultimate Hackathon Demo Video Script & Opus 5.5 Master Prompt (2:55)

> **Event**: 2026 Bittensor Global Hackathon · **Track 1: Build a Subnet** (`$11,000` Track Prize Pool + Bitstarter Fast-Track Incubation)  
> **Repo**: `https://github.com/mia03ther/axiomnet`  
> **Judges**: Paul Bernheim (Bitstarter) · Pap (General Tensor) · Lindsay Stone (Yuma Group) · Aleksander Muszyński (Dendrites SN114 / Bitts) · Max (Score SN44) · Cameron (OpenRoboto SN80)

---

## 6-Scene Storyboard Mapped 1-to-1 to the 6 Official Judging Criteria

| Time | Scene | Judging Criterion Covered | On-Screen Highlights |
| :--- | :--- | :--- | :--- |
| `0:00 – 0:22` | **1. The USD 100K Audit Bottleneck** | Market Relevance (15%) | `$2B+` DeFi logic hacks; `$50K–$200K` manual audits vs heuristic scanners (`Bitsec`) & finite unit tests (`Proven`) |
| `0:22 – 0:46` | **2. Why Bittensor? 1000:1 Asymmetry** | Suitability for Bittensor (10%) | Zero-GPU Neuro-Symbolic proof search vs a seconds-long CPU `Lean 4 --trust=0` check; 15 invariants including non-linear AMM, **Red-Team Bug Disproofs (`¬P`)**, and Bittensor's own **Yuma & dTAO** math |
| `0:46 – 1:24` | **3. Gates, 80/20 Payout, EMA Weights** | Incentive Mechanism Design (30%) | Parametric Mutation · 2-Phase Commit-Reveal · Validator-owned statement + `--trust=0` Axiom Gate · Clone collapse before compiling (`100% -> 0.0`) · **80/20 payout** (shortest proof 80 %, runner-ups share 20 % by Proof-Golf) · **EMA** (α = 0.1, difficulty 1x/1.5x/2x) → `set_weights` with `drand` commit-reveal |
| `1:24 – 2:18` | **4. Live 4-Tab Control Room + Real CI & MCP** | Technical Execution (25%) | Tab 1 (Proof Arena 4-miner race: WINNER 80 % / RUNNER-UP 20 % / CHEAT BLOCKED / DUPLICATE, EMA leaderboard) · Tab 2 (**Solidity → Lean 4 CI Gate catching `BuggyFeeVault` as `VULNERABILITY_PROVEN`** + hash-pinned certificate JSON, unsigned in the demo) · Tab 3 (**20-Epoch Sybil Negative-EV & `drand` VTrust SVG Charts**) · Green GitHub Actions CI (real Lean 4 kernel job with `AXIOMNET_REQUIRE_LEAN_CLI=1` + Ubuntu/Windows test jobs) + **`axiomnet-mcp`** IDE tool call + Testnet NetUID once assigned |
| `2:18 – 2:42` | **5. dTAO Flywheel & Go-To-Market** | Sustainability & GTM (20%) | Tab 4 dTAO Calculator (`70% Alpha Buyback & Lock / 30% Top-Miner Bounty`) · Open Leaderboard → MCP IDE Distribution → Paid B2B CI Gate |
| `2:42 – 2:55` | **6. Closing Hero Card** | Bitstarter Launch Readiness | `github.com/mia03ther/axiomnet` · `Testnet NetUID #[INSERT_BEFORE_RENDER]` · Zero-GPU · 100% Deterministic |

---

## English Voiceover Script (2:55 Timing, ~430 Words)

- **`0:00 – 0:22` [Scene 1]**  
  "DeFi protocols lose billions to math and logic exploits every year. Yet mathematical formal verification costs fifty to two hundred thousand dollars and takes weeks. Heuristic scanners only guess; unit tests only sample finite cases. Neither proves an invariant holds across *all* possible states. Meet **AxiomNet**—a decentralized AI and Lean 4 formal verification subnet on Bittensor."

- **`0:22 – 0:46` [Scene 2]**  
  "Formal proving is built for Bittensor's Proof of Intelligence. Searching a Lean 4 proof tree thrives on permissionless, zero-GPU competition across diverse neuro-symbolic miners—yet verifying the result takes seconds on a CPU with `--trust=0`. Zero subjective LLM judges. AxiomNet proves fifteen core invariants—from non-linear AMMs and ERC-4626 vaults, to Bittensor's own Yuma clipping and dTAO bounds—and even includes a Red-Team Disproof track that catches broken smart contract math with formal counterexamples."

- **`0:46 – 1:24` [Scene 3]**  
  "To defend emissions, every submission passes deterministic gates. A secret-salted mutator makes each challenge unpredictable, and two-phase Commit-Reveal stops front-running. The validator compiles its own statement with `--trust=0` and an axiom whitelist, so `sorry`, fake axioms and swapped statements fail. A copycat that renames every variable is still a one hundred percent clone and earns zero—before compiling. The shortest valid proof takes eighty percent, other original proofs share twenty percent by Proof Golf, and an exponential moving average turns payouts into weights submitted with `drand` commit-reveal."

- **`1:24 – 2:18` [Scene 4]**  
  "Let's see AxiomNet live. In our Control Room Proof Arena, launching an epoch mutates the theorem and races four miners: AlphaProver's shortest proof takes the eighty-percent winner share; AxiomCheater is blocked; AST-Copycat is collapsed as a clone; and BloatedTactic, valid but longer, gets the twenty-percent pool. Switch to our Solidity CI Gate: paste an unchecked vault contract, and AxiomNet extracts the Lean 4 spec, proves a counterexample, and outputs a hash-pinned **`VULNERABILITY_PROVEN`** certificate—no Lean expertise required. In our 20-Epoch Stress Lab, ten Sybil clones yield negative TAO ROI, while `drand` Commit-Reveal collapses lazy weight-copiers' VTrust. Behind the UI, GitHub Actions re-checks every benchmark and an attack corpus with the real Lean 4 kernel, next to a testnet deployment script and a six-tool MCP server for AI coding agents."

- **`2:18 – 2:42` [Scene 5]**  
  "AxiomNet is designed for real cashflow beyond emissions. Protocols and AI coding agents pay per pull-request verification via API and MCP. Seventy percent of fees automatically buy back and lock AxiomNet Alpha—deepening our dTAO pool—while thirty percent funds direct top-miner bounties. We launch with an open DeFi and Bittensor invariant leaderboard, distribute through MCP plugins, and scale to paid enterprise CI gates."

- **`2:42 – 2:55` [Scene 6]**  
  "Mathematical certainty shouldn't be a two-hundred-thousand-dollar luxury—it should be an open Bittensor commodity. Explore our open-source codebase and testnet tooling at `github.com/mia03ther/axiomnet`. Thank you."
