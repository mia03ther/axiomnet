# AxiomNet Pitch Deck & Judge Q&A Guide (Track 1: Build a Subnet)

## 10-Slide Pitch Deck Blueprint (3-Minute Demo Video + Written Pitch)

1. **Slide 1 — Title**: **AxiomNet**: Zero-Trust Mathematical Formal Verification Subnet on Bittensor (`Track 1: Build a Subnet`, Testnet NetUID `#TBD`).
2. **Slide 2 — The USD 100K Bottleneck**: Smart contract exploits cost billions, yet manual formal verification costs USD 50K–200K per protocol and takes weeks. Heuristic AI scanners (`Bitsec`) catch bugs heuristically; unit testing (`Proven`) tests finite samples. Nobody proves mathematical invariants across *all* infinite states.
3. **Slide 3 — Why Bittensor?**: Finding a `Lean 4` proof requires creative, diverse neuro-symbolic search (`LLM + MCTS`); checking it takes <1s on CPU with `--trust=0`. **1000:1 asymmetric verification** with zero subjective "LLM-as-a-judge".
4. **Slide 4 — Architecture & Wire Protocol**: `FormalTheoremSynapse` + Two-Phase Miner Commit-Reveal + `Yuma Consensus` + `drand` timelocked weights.
5. **Slide 5 — Live Benchmark Invariants**: Real Lean 4 theorems covering `ERC-4626 Solvency`, `AMM Reserve Floor`, `Lending LTV`, plus **Bittensor's own Yuma Weight Conservation & dTAO Revenue Split**.
6. **Slide 6 — Anti-Cheat Fortress (30% Weight Focus)**:
   - `sorry` / custom `axiom` rejection via `--trust=0` + `#print axioms` whitelist
   - Alpha-Normalized AST Structural Clone detection (catches variable renaming & whitespace edits)
   - Parametric Isomorphic Theorem Mutation (kills memorized benchmark leakage)
   - Proof-Golf compactness curve (`0.70 + 0.30 * L_min / L_i`)
7. **Slide 7 — Live Walkthrough**: Screen recording of `AxiomNet Live Proof Arena` + Testnet Miner/Validator logs + `axiomnet-mcp` invoked directly inside an AI coding IDE.
8. **Slide 8 — dTAO Economics & Sustainability**: Audit fees & MCP API subscriptions route 70% to Alpha buyback/lock and 30% to top-prover bounties—creating genuine external demand beyond TAO emissions.
9. **Slide 9 — Go-To-Market**: Open-source DeFi invariant leaderboard -> MCP plugin distribution (`Cursor / Antigravity / Bitts`) -> Paid B2B private audit bounties -> Bitstarter Mainnet Launch.
10. **Slide 10 — Team & Execution**: Full open-source repo, CI-verified Lean 4 + Python tests, and clear post-hackathon roadmap.

---

## Judge-Specific Q&A Preparation

### Q1 (Lindsay Stone / Pap — Yuma & Validator Security): *What stops miners from submitting trivial proofs or copying each other?*
> **Answer**: Every epoch uses **Parametric Isomorphic Mutation** so memorized proofs fail immediately. Miners submit a salted Phase-1 commitment hash of their alpha-normalized AST before revealing. On reveal, our validator strips comments, canonicalizes variable identifiers (`x -> v0`), and computes structural n-gram similarity against earlier valid commits—collapsing copycats and Sybil clones to `0.0` weight while `drand` timelocked weights stop validator weight-copying.

### Q2 (Paul Bernheim — Bitstarter): *Why would protocols pay for this vs. hiring Certora, and how does Alpha capture value?*
> **Answer**: Certora takes weeks and tens of thousands of dollars per upgrade. AxiomNet gives protocols continuous formal verification per PR at API pricing—and for common DeFi primitives (vaults, AMMs, lending guards) plus AI-written Solidity, instant verification via MCP makes formal proofs a standard CI gate. 70% of external fees buy back/lock Subnet Alpha, aligning token demand directly with verified proof volume.

### Q3 (Aleksander Muszyński — Dendrites SN114 / Bitts): *How does AxiomNet integrate with modern AI agent stacks?*
> **Answer**: Out of the box, AxiomNet ships `axiomnet-mcp` (`axiomnet/mcp/server.py`), an MCP stdio tool server allowing any coding agent or multi-subnet orchestrator (such as Bitts) to verify invariants programmatically right inside an agent loop.
