# AxiomNet Formal Mechanism & Anti-Cheat Specification

## 1. Two-Phase Protocol Flow (`FormalTheoremSynapse`)

1. **Challenge Generation (`Mutator`)**:
   Given benchmark invariant $T_0$ and epoch $e$, the Validator computes a deterministic salt tag and injects an epoch-unique guard parameter to form $T_e = \text{Mutate}(T_0, e, \text{hotkey})$. This invalidates memorized static proofs while preserving mathematical validity.
2. **Phase 1 — Miner Commit**:
   Miner solves $T_e$, constructs normalized tactic fingerprint $H_{\text{AST}}(p)$, samples secret `salt`, and returns:
   $$C_i = \text{SHA256}\big(H_{\text{AST}}(p_i) \parallel \text{hotkey}_i \parallel \text{salt}_i\big)$$
3. **Phase 2 — Miner Reveal**:
   After the commit window closes, miners reveal $(p_i, \text{salt}_i)$. Any mismatch against $C_i$ marks `REJECTED_COMMIT` (`score = 0`).

---

## 2. Deterministic Zero-Trust Audit Pipeline

For each revealed proof $p_i$, the Validator runs:

1. **Static Sanitizer**: Rejects comments-stripped submissions containing `sorry`, `admit`, `axiom`, `opaque`, `unsafe`, `partial`, `@[extern]`, `@[implemented_by]`, or `#eval/#print`.
2. **Isolated Lean 4 Kernel (`--trust=0`)**: Compiles $p_i$ with timeout $T_{\max} = 3000\,\text{ms}$ and checks `#print axioms` output against the strict standard core whitelist:
   $$\mathcal{A}_{\text{ok}} = \{\texttt{propext}, \texttt{Classical.choice}, \texttt{Quot.sound}\}$$
   Presence of `sorryAx` or any non-standard axiom sets $\text{Valid}_i = 0$.
3. **Alpha-Normalized AST Clone Detection**:
   Submissions passing Steps 1–2 are sorted ascending by `commit_timestamp`. The tactic body after `:= by` is tokenized, preserving Lean keywords/tactics/operators while canonically renaming all local identifiers (`v0, v1, ...`). Pairwise 3-gram Jaccard similarity $\text{Sim}(p_i, p_j)$ against earlier accepted proofs triggers `SLASHED_CLONE` (`uniqueness_factor = 0.0`) whenever $\text{Sim} \ge 0.88$.

---

## 3. Scoring & Yuma Weight Normalization

Let $L_i$ denote the normalized token count of submission $i$ and $L_{\min} = \min_{j : \text{Uniq}_j > 0} L_j$.

$$\text{Golf}_i = 0.70 + 0.30 \cdot \frac{L_{\min}}{L_i}$$

$$\text{RawScore}_i = \text{Valid}_i \cdot \text{CommitOK}_i \cdot \text{Uniq}_i \cdot \text{Golf}_i$$

$$w_i = \frac{\text{RawScore}_i}{\sum_{k=1}^{N} \text{RawScore}_k}$$

Finally, the Validator invokes `subtensor.set_weights(wallet, netuid, uids, weights)`, which on modern Bittensor SDKs automatically applies **`drand` timelock encryption (`commit_timelocked_weights`)** to neutralize Validator weight-copying.
