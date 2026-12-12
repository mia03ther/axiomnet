# AxiomNet — AI x Lean 4 Formal Verification Subnet on Bittensor

[![AxiomNet CI](https://github.com/mia03ther/axiomnet/actions/workflows/ci.yml/badge.svg)](https://github.com/mia03ther/axiomnet/actions/workflows/ci.yml)
![Track](https://img.shields.io/badge/2026_Bittensor_Global_Hackathon-Track_1:_Build_a_Subnet-06b6d4)
![Verification](https://img.shields.io/badge/Verifier-Lean_4_kernel_or_deterministic_sim-10b981)
![Hardware](https://img.shields.io/badge/GPU_Required-Zero_(CPU_Only)-8b5cf6)

> **Decentralized, deterministic mathematical assurance for DeFi smart contracts, protocol invariants, and Bittensor consensus mechanisms.**

AxiomNet turns formal verification—traditionally a USD 50k–200k manual bottleneck—into an open Bittensor marketplace. Protocols and AI coding agents broadcast invariant specifications (`FormalTheoremSynapse`), global miners race via neuro-symbolic proof search (`LLM + tactic tree search`) to synthesize `sorry`-free **Lean 4** proofs, and Validators deterministically verify correctness in under a second using `--trust=0` kernel execution, **Two-Phase Commit-Reveal**, **Alpha-Normalized AST Clone Slashing**, and **Parametric Isomorphic Theorem Mutation**.

---

## Why AxiomNet Wins on Bittensor (Judging Criteria Alignment)

| Judging Criterion (Weight) | How AxiomNet Delivers |
| :--- | :--- |
| **Incentive Mechanism Design (30%)** | Zero-trust **1000:1 asymmetric verification**: miners spend minutes searching tactic trees; validators verify in <1s via Lean 4 `--trust=0`. Enforces **Two-Phase Miner Commit-Reveal**, **Alpha-Normalized AST Structural Clone Slashing**, **Proof-Golf compactness rewards**, **Parametric Isomorphic Mutation** (anti-memorization), and **Bittensor `drand` timelocked `set_weights`**. |
| **Technical Execution (25%)** | Complete `bittensor-subnet-template` layout (`neurons/miner.py`, `neurons/validator.py`, `protocol.py`, `forward.py`, `reward.py`), working Lean 4 kernel & deterministic fallback verifier, **Interactive Web Proof Arena (`FastAPI`)**, **MCP Server (`axiomnet-mcp`)**, Testnet NetUID deployment scripts, and automated `pytest` + Lean 4 CI. |
| **Market Relevance (15%)** | Replaces slow manual formal audits for DeFi vaults, AMMs, lending guards, and autonomous agents. Distinct from heuristic vulnerability scanners (`SN60 Bitsec`) and black-box unit testing (`Proven`): Lean 4 proofs cover *all* infinite input states mathematically. |
| **Suitability for Bittensor (10%)** | Proof search requires diverse, parallel neuro-symbolic strategies (MCTS, RL tactics, LLM repair) that benefit massively from permissionless global competition, while validation is cheap, fast, and mathematically objective—ideal for **Yuma Consensus**. |
| **Scalability & Sustainability (10%)** | Zero GPU hardware barrier allows wide miner participation. External audit fees & MCP API subscriptions (paid in USDC/TAO) fund a **70% Alpha Buyback / 30% Top-Miner Bounty** loop under **dTAO**. |
| **Go-to-Market Strategy (10%)** | Phase 1: Public formal benchmarks for top DeFi templates (ERC-4626, AMM, LTV) + Bittensor's own Yuma/dTAO invariants. Phase 2: One-click **MCP Server integration** for AI coding assistants (Cursor, Antigravity, Bitts/Claude) and paid private B2B verification bounties. |

---

## Architecture Overview

```mermaid
flowchart LR
    U["DeFi Protocols & AI Coding Agents<br/>(Web Arena / MCP Server)"] -->|Submit Invariant| V["AxiomNet Validator<br/>(Mutator + Lean 4 Kernel)"]
    V -->|Parametric Mutated Synapse| M1["Honest Neuro-Symbolic Miner"]
    V -->|Parametric Mutated Synapse| M2["Sorry / Custom-Axiom Cheater"]
    V -->|Parametric Mutated Synapse| M3["AST-Copycat Sybil"]
    M1 -->|1. Commit Hash -> 2. Reveal Proof| V
    M2 -->|1. Commit Hash -> 2. Reveal Proof| V
    M3 -->|1. Commit Hash -> 2. Reveal Proof| V
    V -->|1. Axiom Whitelist & --trust=0<br/>2. Alpha-AST Clone Detection<br/>3. Proof Golf Score| S["Subtensor Yuma Consensus<br/>(drand Commit-Reveal Weights)"]
```

---

## Quickstart (Runs Locally on Any Laptop — Zero GPU Needed)

### 1. Install Dependencies
```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
```

*(Optional)* Install real Lean 4 toolchain (`elan`) for native `--trust=0` compiler execution:
```bash
bash scripts/setup_lean4.sh
```
*(When `lean` is not installed, AxiomNet uses `deterministic_sim`. That mode is not a Lean 4 kernel check: it keeps anti-cheat sanitization, statement binding, AST clone detection, Commit-Reveal, and Proof Golf, but it does not run `lean --trust=0`. The control room badge says so.)*

### 2. Launch the Interactive 4-Tab Control Room (`AxiomNet Live Proof Arena`)
```bash
python -m axiomnet.api.server
```
Open **http://127.0.0.1:8000** in your browser to explore 4 live views:
- **Live Proof Arena (15 Benchmarks)**: Mutate DeFi, non-linear AMM, Bittensor Yuma/dTAO, and **Red-Team Bug Disproof (`¬P`)** theorems and race 4 miners (`AlphaProver-MCTS` vs `AxiomCheater` vs `AST-Copycat-Sybil` vs `BloatedTactic-Node`);
- **Solidity → Lean 4 CI Gate**: Paste Solidity contracts (including intentionally flawed contracts!), auto-extract Lean 4 invariants, and issue cryptographically hashed **Formal Verification Certificates**;
- **20-Epoch Anti-Cheat Stress Lab**: Interactive SVG simulations proving negative-EV Sybil cloning and `drand` Commit-Reveal weight-copying collapse;
- **dTAO Economics & Testnet Hub**: Live Alpha buyback & miner bounty calculator alongside Testnet readiness.

### 3. Run Terminal Simulation & Unit Tests
```bash
pytest -v
python scripts/run_local_demo.py
python neurons/miner.py --local-demo
python neurons/validator.py --local-demo
```

### 4. Connect as an MCP Server (For Cursor / Claude / Antigravity / Bitts)
Run stdio MCP server:
```bash
python -m axiomnet.mcp.server
```
Exposed MCP tools (6): `list_invariants`, `verify_lean_proof`, `extract_and_verify_solidity`, `mutate_theorem`, `run_subnet_epoch_sim`, `run_stress_test`.

---

## Bittensor Testnet Deployment (Track 1 NetUID Checklist)

1. Install optional Bittensor dependencies in Python 3.11 / 3.12:
   ```bash
   pip install -e ".[bittensor]"
   ```
2. Create / fund a testnet wallet via `btcli` (`--network test`) and run:
   ```bash
   bash scripts/deploy_testnet.sh
   # After NetUID creation:
   NETUID=<your_testnet_netuid> bash scripts/deploy_testnet.sh
   # Preview commands without calling btcli:
   DRY_RUN=1 NETUID=<your_testnet_netuid> bash scripts/deploy_testnet.sh
   ```
   The script does not fill in a NetUID. Use only the id `btcli subnet create` prints.
3. Record your deployed **Testnet NetUID** in the HackQuest submission form.

---

## Repository Layout

```text
├── neurons/
│   ├── miner.py                   # Axon server (Commit-Reveal Neuro-Symbolic prover)
│   └── validator.py               # Validator loop (Mutator + Lean 4 + drand set_weights)
├── axiomnet/
│   ├── protocol.py                # FormalTheoremSynapse wire schema
│   ├── benchmarks.py              # Built-in Lean 4 benchmark registry
│   ├── base/                      # Bittensor Wallet / Subtensor / Metagraph bridge
│   ├── miner/prover.py            # Symbolic tactic search + optional LLM repair loop
│   ├── validator/
│   │   ├── forward.py             # Epoch orchestration & simulated 4-miner race
│   │   └── reward.py              # Proof Golf + AST Clone Slashing + Yuma normalization
│   ├── verifier/
│   │   ├── lean_kernel.py         # Lean 4 `--trust=0` CLI executor + fallback verifier
│   │   ├── anti_cheat.py          # sorry/axiom blocker & alpha-normalized AST hash
│   │   └── mutator.py             # Parametric isomorphic theorem mutator
│   ├── api/server.py              # FastAPI backend for Live Proof Arena
│   └── mcp/server.py              # MCP stdio JSON-RPC server
├── web/index.html                 # Interactive Proof Arena frontend dashboard
├── benchmarks/theorems/           # 15 Lean 4 DeFi, Bittensor, and red-team invariants
├── docs/                          # Bilingual proposal, math spec, workbench & pitch
└── tests/                         # Automated pytest suite
```

## Documentation & Team Execution Plan
- [Full Bilingual Proposal & Ecosystem Deduplication](docs/PROPOSAL.md)
- [Formal Mechanism & Anti-Cheat Mathematics](docs/MECHANISM_MATH.md)
- [Team Workbench Tasks & Timeline to Jan 12, 2027](docs/WORKBENCH_TASKS.md)
- [Pitch Deck Script & Judge Q&A Prep](docs/PITCH_DECK.md)
