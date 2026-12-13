# AxiomNet Mechanism Specification

This document describes exactly what the code in `axiomnet/` does. Constants live in
`axiomnet/validator/reward.py` and `axiomnet/validator/scoreboard.py`.

## 1. Task generation (validator)

For step $t$ the validator picks a benchmark $T_0$ and draws a fresh secret salt $s_t$
(`secrets.token_hex(16)`). The challenge is

$$T_t = \text{Mutate}(T_0, t, s_t)$$

* the theorem is renamed `<name>_ep<t>_<tag>`, `tag = SHA256(id:t:s_t)[:6]`;
* two binders are inserted after the name: `(epoch_nonce_<tag> : Nat)` and
  `(h_epoch_guard : epoch_nonce_<tag> >= k)`, `k = 3 + (SHA256(...) mod 97)`.

An unused extra hypothesis can only make a theorem easier, so mutation is
truth-preserving (CI re-proves every mutated benchmark with the real kernel). Because
$s_t$ is secret, miners cannot predict the statement, the theorem name or the task id
($\text{task\_id} = \text{hotkey}_V[:8] \,\|\, t \,\|\, \text{SHA256}(T_t)[:16]$).

Mutation does **not** change the proof obligation. It defeats statement-keyed caches and
pre-commitment, not memorisation of tactic bodies for the small public benchmark set.

## 2. Two-phase commit-reveal (`FormalTheoremSynapse`)

1. **Commit** (`phase="commit"`): miner $i$ solves $T_t$ and returns only
   $$C_i = \text{SHA256}\big(\texttt{"axiomnet-commit-v1"} \,|\, \text{task\_id} \,|\, \text{SHA256}(b_i) \,|\, \text{hotkey}_i \,|\, \text{salt}_i\big)$$
   where $b_i$ is the canonical tactic body (comments removed, line endings and trailing
   whitespace normalised, indentation kept). The validator records the per-response
   latency $\tau_i$ measured by its dendrite.
2. **Reveal** (`phase="reveal"`), sent only to miners that committed in time: miner returns
   $(p_i, \text{salt}_i)$. The validator recomputes $C_i$ with the miner's **registered**
   hotkey from the metagraph. Mismatch $\Rightarrow$ `REJECTED_COMMIT`.

Commitments bind the exact text that will be compiled, the hotkey (a commitment can't be
re-used by someone else) and the task. Since reveals happen only after the commit window
closes, nobody can copy a proof in time to commit it.

## 3. Verification pipeline (fail-closed)

For each revealed proof, in order of $(\tau_i, \text{SHA256}(\text{task\_id}|\text{hotkey}_i))$:

0. **Input bound**: the reveal must be UTF-8 text of at most 20,000 characters; anything
   else is rejected unparsed $\Rightarrow$ `REJECTED_COMPILE`. Malformed commitments or
   salts make only that miner's commit check fail (they never raise), so one hostile
   reveal cannot void a task for everyone.
1. **Sanitizer** (static, comment-stripped, linear time): rejects `sorry`, `sorryAx`,
   `admit`, `stop`, `axiom`, `opaque`, `unsafe`, `partial`, `extern`/`implemented_by`,
   native evaluation (`native_decide`, `decide +native`, compiler-trust constants),
   runtime side effects (`dbgTrace`, `panic!`, `unsafe*`), any `#command`, `set_option`,
   `run_tac`/`run_cmd`/..., `macro`/`syntax`/`notation`/`elab`, `instance`/`attribute`,
   `import`, a second `theorem` or any declaration/command keyword (`def`, `namespace`,
   `private`, `example`, ...) anywhere in the body (Lean commands may be indented, so
   indentation alone does not end a proof), and unterminated block comments
   $\Rightarrow$ `REJECTED_AXIOM`.
2. **Structure & statement binding**: exactly one `theorem ... := by` with nothing before
   it; every tactic line after the first is indented (no command can follow the proof);
   the alpha-normalised header must equal the challenge header
   $\Rightarrow$ `REJECTED_STATEMENT` (or `REJECTED_COMPILE` for structure errors).
3. **Duplicate collapse** (before compiling): fingerprint
   $F(p) = \text{SHA256}(\alpha(\text{body}(p) \setminus \text{no-ops}))$ where $\alpha$
   renames local identifiers to $v_0, v_1, \dots$ (keywords, tactics and qualified
   constants such as `Nat.mul_le_mul` are kept) and no-op lines (`skip`, `done`,
   `try skip`, ...) are dropped. If $F(p_i) = F(p_j)$ or the 3-gram Jaccard similarity of
   the normalised token streams is $\ge 0.88$ for an earlier eligible $p_j$
   $\Rightarrow$ `SLASHED_CLONE`. A Sybil flood of copies therefore costs one kernel run.
4. **Kernel check**: the validator compiles
   `challenge_header := by <b_i>` followed by `#print axioms <challenge_name>` with
   `lean --trust=0` in an isolated temp directory, in its own process group with a
   wall-clock timeout (the whole process tree is killed when it expires). Accepted iff
   Lean exits cleanly, reports no error, no `declaration uses 'sorry'` and no runtime
   `PANIC`, and the **last** audit line for the exact theorem name **on Lean's message
   stream (stdout)** lists only

   $$\mathcal{A}_{ok} = \{\texttt{propext}, \texttt{Classical.choice}, \texttt{Quot.sound}\}$$

   A missing audit line, `sorryAx`, `Lean.ofReduceBool`, native-evaluation axioms or any
   custom axiom $\Rightarrow$ rejection. Text written to stderr (the only stream that
   code running during elaboration can reach) is never accepted as the audit. Results are
   cached by the hash of the exact source.

Without a `lean` binary a *simulation* backend replaces step 4 with structural checks and
marks results `kernel_checked=false`; live validators refuse to start in that mode.

## 4. Payout for one task

Let $E$ be the eligible set, $L_i$ the normalised token count of $p_i$, and
$L_{\min} = \min_{j \in E} L_j$. Rank $E$ by $(L_i, \tau_i, \text{tiebreak}_i)$; the first
element is the winner $w$.

$$\text{golf}_i = 0.70 + 0.30 \cdot \frac{L_{\min}}{L_i}$$

$$
\text{payout}_i =
\begin{cases}
1 & i = w,\ |E| = 1 \\
0.80 & i = w,\ |E| > 1 \\
0.20 \cdot \dfrac{\text{golf}_i}{\sum_{j \in E \setminus \{w\}} \text{golf}_j} & i \in E \setminus \{w\} \\
0 & i \notin E
\end{cases}
$$

$\sum_i \text{payout}_i = 1$ whenever $E \neq \emptyset$.

**Sybil bound.** An operator with $k$ hotkeys can be the winner at most once per task, and
all of its other eligible submissions together receive at most the 20 % pool, for any $k$.
Exact or disguised copies receive 0. Padding increases $L_i$, which can only lower rank
and golf.

## 5. Aggregation across tasks and weights

For every UID $u$ queried in task $t$ (non-responders count as payout 0; payouts are
clamped to $[0, 1]$ and non-finite values count as 0):

$$S_u \leftarrow (1-\alpha)\, S_u + \alpha \cdot m_{d(t)} \cdot \text{payout}_u, \qquad \alpha = 0.1,\quad m = \{\text{easy}: 1,\ \text{medium}: 1.5,\ \text{hard}: 2\}$$

A UID whose registered hotkey changes is reset to 0. If the validator's own reveal query
fails, the task is skipped rather than scored 0 for every miner. The weight vector is
$w_u = S_u / \sum_v S_v$, submitted with `subtensor.set_weights` when the chain's
`weights_rate_limit` allows (local timer fallback). With the subnet hyperparameter
`commit_reveal_weights_enabled`, the chain timelock-encrypts weights with drand, so
copiers only see them after the reveal period. The scoreboard is persisted to
`~/.axiomnet/scoreboard-netuid<id>-<hotkey>.json`.

## 6. Stress tests (computed, assumptions explicit)

* **Copycat Sybil farm** (`run_sybil_stress_test`): every epoch the real scorer receives an
  honest proof, a verbose proof and $N$ disguised copies committed after the original.
  Defaults (20 epochs, $N=10$, 0.25 TAO burn per UID, re-registration every 10 epochs):
  honest +15.75 TAO, verbose +3.75 TAO, farm $-7.5$ TAO (all 200 copies `SLASHED_CLONE`).
* **Weight copying** (`run_weight_copy_stress_test`): 3 honest validators with the real
  EMA scoreboard on their own tasks, 8 miners with 15 % churn; VTrust proxy
  $\sum_j \min(w_j, c_j)$ against the per-miner median consensus $c$. Defaults: without
  commit-reveal the copier averages 1.00 vs. 0.76 for honest validators; with a 3-epoch
  drand delay it averages 0.55 vs. 0.76.

These are models of the mechanism, not forecasts of real TAO income.
