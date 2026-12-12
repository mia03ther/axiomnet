"""Tests for AxiomNet reward scoring, Proof Golf, AST clone slashing, and all 15 benchmark epochs."""

import pytest

from axiomnet.benchmarks import load_benchmarks
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.validator.reward import MinerSubmission, score_epoch_submissions
from axiomnet.verifier.anti_cheat import compute_commitment


@pytest.mark.parametrize("theorem_id", [b.id for b in load_benchmarks()])
def test_all_15_benchmarks_run_end_to_end(theorem_id: str) -> None:
    report = run_simulated_epoch(theorem_id=theorem_id, epoch=1, mutate=True)
    by_uid = {m.uid: m for m in report.miners}

    assert by_uid[0].status == "WINNER"
    assert by_uid[0].normalized_weight > by_uid[3].normalized_weight > 0.0
    assert by_uid[1].status == "REJECTED_AXIOM"
    assert by_uid[1].normalized_weight == 0.0
    assert by_uid[2].status == "SLASHED_CLONE"
    assert by_uid[2].normalized_weight == 0.0
    assert abs(sum(report.yuma_weights.values()) - 1.0) < 1e-3


def test_commit_timestamp_determines_clone_survivor() -> None:
    stmt = "theorem t (a b : Nat) : a <= b -> a <= b := by\n  sorry"
    proof_early = "theorem t (a b : Nat) : a <= b -> a <= b := by\n  intro x\n  have z := x\n  exact z"
    proof_clone = "theorem t (a b : Nat) : a <= b -> a <= b := by\n  intro y\n  have w := y\n  exact w"

    subs = [
        MinerSubmission(
            uid=1,
            miner_name="LateCopycat",
            miner_hotkey="hk1",
            commitment=compute_commitment(proof_clone, "hk1", "s1"),
            commit_timestamp=20.0,
            proof_code=proof_clone,
            salt="s1",
        ),
        MinerSubmission(
            uid=0,
            miner_name="EarlyHonest",
            miner_hotkey="hk0",
            commitment=compute_commitment(proof_early, "hk0", "s0"),
            commit_timestamp=10.0,
            proof_code=proof_early,
            salt="s0",
        ),
    ]
    res = {m.uid: m for m in score_epoch_submissions(subs, expected_statement=stmt)}
    assert res[0].status == "WINNER"
    assert res[0].normalized_weight == 1.0
    assert res[1].status == "SLASHED_CLONE"
    assert res[1].normalized_weight == 0.0
