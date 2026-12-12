"""AxiomNet Validator forward pass: Epoch challenge generation, Commit-Reveal, and scoring."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from axiomnet.benchmarks import BenchmarkTheorem, get_benchmark, load_benchmarks
from axiomnet.miner.prover import NeuroSymbolicProver, build_adversarial_persona_proof
from axiomnet.validator.reward import EvaluatedMiner, MinerSubmission, score_epoch_submissions
from axiomnet.verifier.anti_cheat import compute_commitment
from axiomnet.verifier.mutator import MutatedTheorem, mutate_theorem


@dataclass
class EpochReport:
    """Complete record of one AxiomNet validation epoch."""

    epoch: int
    theorem_id: str
    theorem_title: str
    category: str
    mutated_name: str
    mutation_seed_offset: int
    lean_challenge: str
    miners: List[EvaluatedMiner]
    yuma_weights: Dict[int, float]
    drand_commit_status: str = "timelocked_committed"
    timestamp: float = field(default_factory=time.time)


def run_simulated_epoch(
    theorem_id: str = "erc4626_solvency",
    epoch: int = 1,
    mutate: bool = True,
    max_compile_ms: int = 10000,
    prefer_cli: bool = True,
) -> EpochReport:
    """
    Run a complete end-to-end two-phase Commit-Reveal evaluation round across 4 miner archetypes:
      - UID 0: AlphaProver-MCTS (honest compact Neuro-Symbolic solver)
      - UID 1: SorryCheater (attempts `sorry` / custom `axiom` bypass)
      - UID 2: AST-Copycat (clones UID 0 proof with renamed identifiers)
      - UID 3: BloatedProver (valid proof with redundant tactics, receives lower Proof Golf score)
    """
    bench: BenchmarkTheorem = get_benchmark(theorem_id)
    if mutate:
        mutated: MutatedTheorem = mutate_theorem(
            bench.id, bench.lean_statement, epoch=epoch, hotkey_salt="axiomnet-val-0"
        )
        challenge_stmt = mutated.lean_statement
        mutated_name = mutated.mutated_name
        seed_offset = mutated.seed_offset
    else:
        challenge_stmt = bench.lean_statement
        mutated_name = bench.id
        seed_offset = 0

    prover = NeuroSymbolicProver()
    honest_res = prover.solve(challenge_stmt, max_compile_ms=max_compile_ms)

    specs = [
        (0, "AlphaProver-MCTS", "5AlphaProverHotkey001", "alpha_prover", 100.1),
        (1, "AxiomCheater-Bot", "5CheaterHotkey002", "axiom_cheater", 100.2),
        (2, "AST-Copycat-Sybil", "5CopycatHotkey003", "ast_copycat", 100.9),
        (3, "BloatedTactic-Node", "5BloatedHotkey004", "bloated_prover", 101.4),
    ]

    submissions: List[MinerSubmission] = []
    for uid, name, hotkey, persona, commit_ts in specs:
        proof_code = build_adversarial_persona_proof(
            persona, challenge_stmt, honest_res.proof_code
        )
        salt = secrets.token_hex(8)
        commitment = compute_commitment(proof_code, hotkey, salt)
        submissions.append(
            MinerSubmission(
                uid=uid,
                miner_name=name,
                miner_hotkey=hotkey,
                commitment=commitment,
                commit_timestamp=commit_ts,
                proof_code=proof_code,
                salt=salt,
                strategy=persona,
            )
        )

    evaluated = score_epoch_submissions(
        submissions,
        expected_statement=challenge_stmt,
        max_compile_ms=max_compile_ms,
        prefer_cli=prefer_cli,
    )
    weights = {m.uid: m.normalized_weight for m in evaluated}

    return EpochReport(
        epoch=epoch,
        theorem_id=bench.id,
        theorem_title=bench.title,
        category=bench.category,
        mutated_name=mutated_name,
        mutation_seed_offset=seed_offset,
        lean_challenge=challenge_stmt,
        miners=evaluated,
        yuma_weights=weights,
    )
