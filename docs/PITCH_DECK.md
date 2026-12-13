# AxiomNet Pitch Deck & Judge Q&A Guide (Track 1: Build a Subnet)

## 10-Slide Pitch Deck Blueprint (3-Minute Demo Video + Written Pitch)

1. **Slide 1 — Title**: **AxiomNet**: Zero-Trust Mathematical Formal Verification Subnet on Bittensor (`Track 1: Build a Subnet`, Testnet NetUID `#TBD`).
2. **Slide 2 — The USD 100K Bottleneck**: Smart contract exploits cost billions, yet manual formal verification costs USD 50K–200K per protocol and takes weeks. Heuristic AI scanners (`Bitsec`) catch bugs heuristically; unit testing (`Proven`) tests finite samples. Nobody proves mathematical invariants across *all* infinite states.
3. **Slide 3 — Why Bittensor?**: Finding a `Lean 4` proof requires creative, diverse neuro-symbolic search (`LLM + MCTS`); checking it takes seconds on a CPU with `--trust=0`. **1000:1 asymmetric verification** with zero subjective "LLM-as-a-judge".
4. **Slide 4 — Architecture & Wire Protocol**: `FormalTheoremSynapse` two-phase commit-reveal → validator compiles **its own** statement + the miner's tactic body with `lean --trust=0` → per-task 80/20 payout → EMA scoreboard → `set_weights` (drand commit-reveal when the subnet enables it) → `Yuma Consensus`.
5. **Slide 5 — Live Benchmark Invariants**: Real Lean 4 theorems covering `ERC-4626 Solvency`, `AMM Reserve Floor`, `Lending LTV`, plus **Bittensor's own Yuma Weight Conservation & dTAO Revenue Split**.
6. **Slide 6 — Incentive Mechanism & Anti-Cheat (30% Weight Focus)**:
   - Gates, in commit order: commitment check → sanitizer (`sorry`, custom `axiom`, `native_decide` / `decide +native`, hidden extra declarations) → statement binding (validator's own statement) → duplicate collapse **before** compiling → `lean --trust=0` + `#print axioms` whitelist (read from stdout only, fails closed)
   - Alpha-normalized clone detection: renamed variables, comments and `skip` padding still collide → payout 0
   - **80/20 payout per task**: the shortest valid proof takes 80 % (100 % if alone); the other original proofs share 20 % by Proof-Golf `golf_i = 0.70 + 0.30 * L_min / L_i`; Sybil hotkeys can win a task once and share at most the 20 % pool
   - **EMA across tasks**: `score <- 0.9 * score + 0.1 * m_difficulty * payout` (easy 1x / medium 1.5x / hard 2x), persisted; non-responders decay, a new hotkey on a UID restarts at 0; normalised scores = `set_weights`
   - Parametric mutation with a secret salt: statements, names and task ids are unpredictable
7. **Slide 7 — Live Walkthrough**: Screen recording of `AxiomNet Live Proof Arena` + Testnet Miner/Validator logs + `axiomnet-mcp` invoked directly inside an AI coding IDE.
8. **Slide 8 — dTAO Economics & Sustainability**: Audit fees & MCP API subscriptions route 70% to Alpha buyback/lock and 30% to top-prover bounties—creating genuine external demand beyond TAO emissions.
9. **Slide 9 — Go-To-Market**: Open-source DeFi invariant leaderboard -> MCP plugin distribution (`Cursor / Antigravity / Bitts`) -> Paid B2B private audit bounties -> Bitstarter Mainnet Launch.
10. **Slide 10 — Team & Execution**: Full open-source repo, CI-verified Lean 4 + Python tests, and clear post-hackathon roadmap.

---

## Judge-Specific Q&A Preparation

### Q1 (Lindsay Stone / Pap — Yuma & Validator Security): *What stops miners from submitting trivial proofs or copying each other?*
> **Answer**: Trivial proofs can't target the real goal: the validator re-attaches the miner's tactic body to **its own** copy of the (secretly mutated) statement and checks it with `lean --trust=0` plus a `#print axioms` whitelist, so swapping in an easier statement, `sorry`, custom axioms or native evaluation are all rejected. Copying is closed twice: miners first commit to `SHA256(task_id | SHA256(tactic body) | hotkey | salt)` and reveal only after the commit window closes, and on reveal the validator strips comments, renames locals (`x -> v0`) and drops no-op tactics before comparing fingerprints and n-grams with earlier eligible proofs, so copies get `0.0` before they are even compiled. Payout is 80 % for the shortest valid proof and a shared 20 % pool for the rest, so a Sybil farm of distinct variants is capped at 20 % of a task; an EMA across tasks turns payouts into weights, and `drand` commit-reveal on weights stops validator weight-copying.

### Q2 (Paul Bernheim — Bitstarter): *Why would protocols pay for this vs. hiring Certora, and how does Alpha capture value?*
> **Answer**: Certora takes weeks and tens of thousands of dollars per upgrade. AxiomNet gives protocols continuous formal verification per PR at API pricing—and for common DeFi primitives (vaults, AMMs, lending guards) plus AI-written Solidity, instant verification via MCP makes formal proofs a standard CI gate. 70% of external fees buy back/lock Subnet Alpha, aligning token demand directly with verified proof volume.

### Q2b (Max / Cameron — scoring): *How exactly does a miner earn weight?*
> **Answer**: Per task: winner = shortest kernel-checked proof (ties → earliest commit) gets 80 %, or 100 % if alone; the other eligible, non-duplicate proofs split 20 % in proportion to `0.70 + 0.30 * L_min / L_i`. Across tasks: `score <- (1 - 0.1) * score + 0.1 * m_difficulty * payout` for every queried UID, with difficulty multipliers 1 / 1.5 / 2. The normalised scores are what the validator submits with `set_weights`. Miners that stop answering decay, and a re-registered UID starts from zero.

### Q3 (Aleksander Muszyński — Dendrites SN114 / Bitts): *How does AxiomNet integrate with modern AI agent stacks?*
> **Answer**: Out of the box, AxiomNet ships `axiomnet-mcp` (`axiomnet/mcp/server.py`), an MCP stdio tool server allowing any coding agent or multi-subnet orchestrator (such as Bitts) to verify invariants programmatically right inside an agent loop.
