# AxiomNet: Lean 4 Formal Verification Subnet on Bittensor

[![AxiomNet CI](https://github.com/mia03ther/axiomnet/actions/workflows/ci.yml/badge.svg)](https://github.com/mia03ther/axiomnet/actions/workflows/ci.yml)
![Track](https://img.shields.io/badge/Bittensor_Subnet_Hackathon-Build_a_Subnet-06b6d4)
![Verifier](https://img.shields.io/badge/Verifier-Lean_4_kernel_%2B_axiom_audit-10b981)
![Hardware](https://img.shields.io/badge/GPU_Required-none-8b5cf6)

> **Miners race to produce machine-checked Lean 4 proofs of smart-contract and protocol invariants. Validators re-check every proof with the Lean kernel against their own copy of the statement, then pay the shortest original proof.**

Formal verification of DeFi code is a slow, expensive specialist service. AxiomNet turns it into a Bittensor market: validators broadcast Lean 4 theorem challenges (vault solvency, AMM bounds, lending guards, Bittensor's own Yuma/dTAO arithmetic, and "red-team" bug disproofs), miners search for proofs with any method they like (tactic search, LLMs, MCTS), and validators score them with a deterministic, CPU-only kernel check instead of an LLM judge.

**The digital commodity:** a proof that the Lean kernel accepts, of exactly the statement the validator asked for, using only Lean's three standard axioms.

---

## Try it in two minutes (no GPU, no wallet, no chain)

**Windows (PowerShell)**
```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts\run_local_demo.py              # 15 tasks through the real scoring code
python -m axiomnet.api.server --open          # Control Room at http://127.0.0.1:8000
```

**macOS / Linux**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/run_local_demo.py
python -m axiomnet.api.server --open
```

`pytest` runs the test suite (no install step needed). The Control Room page is a single self-contained file (no CDN), so it also works offline. Port busy? `python -m axiomnet.api.server --port 8080`.

### Turn on real Lean verification (recommended for any demo or video)

Without Lean the project still runs, but in a clearly labelled **simulation** mode: every anti-cheat gate, statement check, duplicate check and payout runs for real, *except* the kernel proof check. The UI and every result say so (`kernel_checked=false`).

```bash
bash scripts/setup_lean4.sh                                        # macOS / Linux
powershell -ExecutionPolicy Bypass -File scripts\setup_lean4.ps1   # Windows
```

Both scripts install [elan](https://github.com/leanprover/elan) with the pinned toolchain in [`lean-toolchain`](lean-toolchain) (`leanprover/lean4:v4.36.0`) and then run `scripts/verify_benchmarks.py --require-lean`, which checks all 15 benchmarks, their mutated variants and an attack corpus with the real kernel. Restart the server afterwards: the header badge turns green and shows the Lean version.

Other entry points:

```bash
python scripts/run_local_demo.py --theorem buggy_vault_disproof --verbose  # one task, full audit trail
python neurons/miner.py --local-demo          # one commit -> reveal round from the miner's side
python neurons/validator.py --local-demo      # several tasks -> EMA -> the weight vector
python -m axiomnet.mcp.server                 # MCP stdio server for coding agents (6 tools)
docker build -t axiomnet . && docker run -p 8000:8000 axiomnet   # Lean preinstalled
```

---

## How one task works

```mermaid
sequenceDiagram
    participant V as Validator
    participant M as Miners
    participant L as Lean 4 kernel
    participant C as Subtensor
    V->>V: pick benchmark, mutate with a secret salt (unique, unpredictable statement)
    V->>M: Phase 1 FormalTheoremSynapse(phase="commit")
    M-->>V: SHA256("axiomnet-commit-v1" | task_id | SHA256(body) | hotkey | salt)
    V->>M: Phase 2 (phase="reveal"), only to miners that committed in time
    M-->>V: proof_code + salt
    V->>V: commitment check (registered hotkey), sanitizer, statement binding, duplicate collapse
    V->>L: validator's own statement + miner's tactic body, `lean --trust=0`, `#print axioms`
    L-->>V: accepted / rejected, axioms used
    V->>V: payout for this task -> EMA scoreboard (persisted)
    V->>C: set_weights (drand commit-reveal when the subnet enables it)
```

| Role | Code | What it does |
|---|---|---|
| Miner | [`neurons/miner.py`](neurons/miner.py), [`axiomnet/miner/prover.py`](axiomnet/miner/prover.py) | Answers the commit phase with a hash only and reveals the proof later. Reference prover: shortest-first tactic search checked by the same verifier validators use, plus optional LLM repair (`AXIOMNET_LLM_API_KEY`). Async Axon handler, LRU cache, blacklist (registered callers with a validator permit), stake-based priority. |
| Validator | [`neurons/validator.py`](neurons/validator.py), [`axiomnet/validator/`](axiomnet/validator) | One task per step, `deserialize=False` queries, per-miner commit latency, scoring, persisted EMA, weights submitted when the chain's rate limit allows. Refuses to run live without the real Lean kernel. |
| Verifier | [`axiomnet/verifier/`](axiomnet/verifier) | Sanitizer, statement binding, Lean CLI runner with fail-closed axiom audit, fingerprints, commitments, mutation. |

---

## Incentive mechanism (exactly what the code does)

Per task, every revealed submission goes through these steps in commit order. Spec with formulas: [docs/MECHANISM_MATH.md](docs/MECHANISM_MATH.md).

| # | Check | Fails as | Payout |
|---|---|---|---|
| 0 | Reveal is text of at most 20,000 characters (nothing larger is parsed) | `REJECTED_COMPILE` | 0 |
| 1 | Reveal matches the Phase-1 commitment (recomputed with the miner's **registered** hotkey) | `REJECTED_COMMIT` | 0 |
| 2 | Static sanitizer: `sorry`, `admit`, `stop`, custom `axiom`, `native_decide` / `decide +native`, `dbgTrace` / `panic!`, `#exit`/`#print`, `set_option`, macros/notation/instances, imports, any second declaration or command (`theorem`, `def`, `namespace`, ...) even when indented, unterminated comments | `REJECTED_AXIOM` | 0 |
| 3 | One `theorem ... := by` whose statement equals the challenge (local names may differ) | `REJECTED_STATEMENT` | 0 |
| 4 | Duplicate of an earlier eligible proof (same fingerprint after removing comments, renaming locals and dropping no-op tactics, or n-gram similarity >= 0.88), checked **before** compiling | `SLASHED_CLONE` | 0 |
| 5 | Lean kernel accepts the validator's statement + the miner's tactic body; `#print axioms` lists only `propext`, `Classical.choice`, `Quot.sound` | `REJECTED_COMPILE` / `REJECTED_AXIOM` | 0 |
| - | Eligible | `WINNER` / `PASSED` | see below |

**Payout for one task** (sums to 1 whenever someone is eligible):

* **Winner** = the shortest eligible proof (normalised tokens). Ties go to the earliest commit, then to a per-task hash of the hotkey. It receives **80 %**, or **100 %** if it is the only eligible proof.
* **Runner-up pool**: the other eligible proofs share **20 %** in proportion to the Proof-Golf factor `golf_i = 0.70 + 0.30 * L_min / L_i`.

**Across tasks**: `score <- (1 - alpha) * score + alpha * m_difficulty * payout` for every queried UID (alpha = 0.1; easy 1x, medium 1.5x, hard 2x). Miners that don't answer decay toward 0, a UID that changes hotkey restarts at 0, and the normalised scores are what `set_weights` submits. The scoreboard is saved under `~/.axiomnet/` so a restart doesn't wipe it.

### Attacks, defences and what is left

| Attack | Defence | Residual risk |
|---|---|---|
| `sorry`, custom axioms, `native_decide` / `decide +native`, `stop` | sanitizer + kernel axiom audit (fails closed if the audit line is missing); CI also attacks the kernel layer with the sanitizer switched off | none known for core Lean |
| Fake the axiom audit (print `'t' does not depend on any axioms` from code that runs during checking, or end the file early) | the audit is read from Lean's message stream (stdout) only and the last line wins; `dbgTrace`/`panic!`/native code are forbidden; a missing audit, any error, `sorry` warning or runtime `PANIC` rejects | - |
| Prove an easier statement under the same name | validator compiles **its own** statement; header check rejects it before Lean | statement must be written correctly by the subnet (see trust model) |
| Change the meaning of the statement (`instance`, `notation`, `macro`, `set_option debug.skipKernelTC`) | forbidden statically; tactic lines must be indented, and declaration/command keywords are rejected anywhere in the body (Lean commands may be indented, e.g. a `namespace` that redirects `#print axioms`) | - |
| Copy another miner's proof (renamed, commented, `skip`-padded) | commit-reveal (copies can only start after the reveal) + fingerprint duplicate collapse | none for exact/disguised copies |
| Sybil farm of *distinct* padded variants | padding makes proofs longer, so they can never win; together they can at most share the **20 %** pool | bounded at 20 % of a task |
| Memorise the public benchmark proofs | secret-salted mutation makes statements unique and unpredictable; the shortest proof (not the first) wins | the current 15 benchmarks are easy; generated obligations are on the roadmap |
| Validator weight copying | drand commit-reveal (chain feature) + cheap honest validation | depends on how fast weights change |
| Stall or crash the validator (huge reveals, thousands of unclosed `/-`, non-ASCII commitments, unencodable salts, proofs that never finish) | 20,000-character cap, linear-time parsing, malformed fields rejected per miner (never an exception that voids the task), Lean in its own process group with the whole tree killed on timeout | Lean memory use is bounded only by the time budget |
| Punish miners for the validator's own outage | a failed reveal query skips the task instead of scoring everyone 0; a failed scoreboard write never blocks `set_weights` | - |

The [Attack & Incentive Lab](web/index.html) tab and `axiomnet/analytics/stress_test.py` compute these numbers with the real scorer and the real EMA code under stated assumptions; they are not scripted curves.

---

## Lean 4 trust model

* **Checker owns the statement.** The Lean reference manual ("Validating Proofs") treats unreviewed AI proofs as potentially malicious and recommends checking them against a trusted challenge statement. AxiomNet never compiles the miner's statement: it re-attaches the miner's tactic body to the validator's challenge and audits axioms with `#print axioms`. The audit is read from Lean's message stream (stdout) only, the last line for the exact theorem name is used, and a missing line is a rejection. Code that runs while the proof is checked can only reach stderr, so it cannot forge the audit.
* **One toolchain for all validators.** Validators must agree, so the toolchain is pinned in `lean-toolchain` (v4.36.0, which includes the 4.34 kernel hardening against crafted untrusted input). `/api/health` reports the installed version and whether it matches the pin.
* **What is not covered yet.** Each validator trusts its local Lean binary. The next step is `lake comparator` with the external kernels shipped since Lean 4.35 (lean4lean, nanoda), which adds an independent-kernel replay. Statements are only as good as the challenge file: benchmarks are reviewed by hand and use core Lean only (no Mathlib, no custom definitions).

### What is real and what is simulated

| Component | Status |
|---|---|
| Sanitizer, statement binding, commit-reveal, duplicate collapse, payout, EMA | real code, same path locally and on testnet |
| Lean kernel check | real when `lean` is installed (CI enforces it); otherwise labelled `SIMULATION` everywhere |
| Miner/validator networking | Bittensor Axon/Dendrite (SDK 9.x/10.x); covered offline by tests with a fake dendrite/metagraph |
| Testnet deployment | scripts ready, **NetUID: TBD** (fill in after `scripts/deploy_testnet.sh`) |
| Solidity -> Lean | pattern-based prototype (5 shapes); other contracts are reported as unsupported |
| Stress Lab | computed by the scorer / EMA under stated assumptions |
| dTAO calculator | illustrative business model |

---

## Judging criteria alignment

Criteria as listed on the HackQuest "Bittensor Global Subnet Hackathon" page.

| Criterion | Where to look |
|---|---|
| Mechanism & Incentive Design | 80/20 rule, duplicate collapse before compile, EMA with difficulty: [reward.py](axiomnet/validator/reward.py), [scoreboard.py](axiomnet/validator/scoreboard.py), [MECHANISM_MATH.md](docs/MECHANISM_MATH.md) |
| Technical Implementation | Lean runner with fail-closed audit and process-tree timeouts ([lean_kernel.py](axiomnet/verifier/lean_kernel.py)), 140 tests (including regression tests for every attack above), CI with the real kernel on Linux and simulation on Windows |
| Miner-Validator Architecture | two-phase commit-reveal synapse ([protocol.py](axiomnet/protocol.py)), Axon handlers with blacklist/priority, validator loop that survives errors and respects rate limits |
| Evaluation & Scoring Quality | deterministic kernel check, statement binding, attack corpus in `scripts/verify_benchmarks.py` |
| Problem & Market Relevance | formal verification of DeFi invariants and bug disproofs; Solidity CI gate prototype; MCP for coding agents |
| Bittensor Ecosystem Value | proofs of Yuma/dTAO arithmetic; CPU-only validation; MCP access for other subnets and agents |
| Scalability & Long-Term Potential | roadmap below; external fees -> Alpha buyback model (illustrative) |

---

## Bittensor testnet

The live neurons use **bittensor 9.x/10.x**: bittensor 11 merged SDK and CLI and removed `Axon`/`Dendrite`/`Synapse`. The package detects that and tells you how to fix it instead of crashing.

```bash
pip install -e ".[bittensor]"           # bittensor>=9,<11, bittensor-cli>=9,<10 (Python 3.10-3.12)
bash scripts/setup_lean4.sh             # validators refuse to run without the real kernel
bash scripts/deploy_testnet.sh          # 1) create the subnet, note the netuid
NETUID=<id> bash scripts/deploy_testnet.sh   # 2) register, stake, start miner + validator
DRY_RUN=1 NETUID=<id> bash scripts/deploy_testnet.sh   # preview every command without calling btcli
btcli subnet metagraph --netuid <id> --network test   # incentive / weights on chain
```

AxiomNet never invents a NetUID: live neurons refuse to start without `--netuid`, and the script only accepts the id `btcli subnet create` printed. Set `AXIOMNET_NETUID=<id>` to show it in the Control Room.

Recommended subnet setting: `commit_reveal_weights_enabled = true` (the script prints the `btcli sudo set` command). Validator flags: `--neuron.sample_size`, `--neuron.timeout`, `--neuron.ema_alpha`, `--neuron.weights_interval`, `--neuron.state_dir`. Miner flags: `--axon.port`, `--axon.external_ip`, `--blacklist.no_force_validator_permit` (useful on a fresh subnet before permits are assigned).

**Testnet NetUID:** `TBD`

---

## MCP server for coding agents

```json
{"mcpServers": {"axiomnet": {"command": "python", "args": ["-m", "axiomnet.mcp.server"], "cwd": "/path/to/axiomnet"}}}
```

Tools: `list_invariants`, `verify_lean_proof` (optionally bound to a benchmark statement), `extract_and_verify_solidity`, `mutate_theorem`, `run_subnet_epoch_sim`, `run_stress_test`.

---

## Roadmap

1. Testnet NetUID with public miner/validator logs and on-chain weights.
2. `lake comparator` + an external kernel replay for every accepted proof.
3. Generated proof obligations (parameterised invariants, Solidity-derived specs) so memorisation stops helping.
4. Paid verification API / CI gate (external fees -> Alpha buyback + miner bounties) and signed certificates.

---

## Repository layout

```text
neurons/miner.py, neurons/validator.py   live neurons + --local-demo modes
axiomnet/protocol.py                     FormalTheoremSynapse (commit / reveal)
axiomnet/verifier/                       sanitizer, statement binding, Lean runner, mutation, Solidity gate
axiomnet/validator/                      reward.py (per task), scoreboard.py (EMA), forward.py (local epoch)
axiomnet/miner/prover.py                 reference prover
axiomnet/analytics/stress_test.py        Sybil / weight-copy stress tests, dTAO model
axiomnet/api/                            service.py (logic) + server.py (FastAPI)
axiomnet/mcp/server.py                   MCP stdio server
axiomnet/demo.py                         terminal demo (scripts/run_local_demo.py)
benchmarks/theorems/                     15 Lean 4 benchmarks (13 invariants + 2 disproofs)
scripts/                                 setup_lean4.sh/.ps1, verify_benchmarks.py, deploy_testnet.sh
web/index.html                           Control Room (single self-contained file)
tests/                                   pytest suite
lean-toolchain                           pinned Lean version
```

## Documentation

- [Mechanism specification](docs/MECHANISM_MATH.md)
- [Proposal (中文 / English)](docs/PROPOSAL.md)
- [Pitch deck & judge Q&A](docs/PITCH_DECK.md)
- [Demo video storyboard & voice-over script](docs/VIDEO_SCRIPT.md)
- [Team workbench](docs/WORKBENCH_TASKS.md)
