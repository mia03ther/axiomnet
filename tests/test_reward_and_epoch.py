"""Per-task scoring (gates, duplicates, 80/20 payout), EMA scoreboard and epoch simulation."""

import json
from pathlib import Path
from typing import List

import pytest

from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.miner.prover import NeuroSymbolicProver, build_adversarial_persona_proof
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.validator.reward import RUNNER_UP_POOL, WINNER_SHARE, MinerSubmission, score_epoch_submissions
from axiomnet.validator.scoreboard import DIFFICULTY_MULTIPLIER, ScoreBoard
from axiomnet.verifier.anti_cheat import compute_commitment
from axiomnet.verifier.mutator import mutate_theorem

TASK = "task-test"


def _sub(uid: int, proof: str, ts: float, hotkey: str = "", salt: str = "s", task_id: str = TASK) -> MinerSubmission:
    hotkey = hotkey or f"hk{uid}"
    return MinerSubmission(
        uid=uid,
        miner_name=f"miner{uid}",
        miner_hotkey=hotkey,
        commitment=compute_commitment(proof, hotkey, salt, task_id),
        commit_timestamp=ts,
        proof_code=proof,
        salt=salt,
    )


def _challenge(theorem_id: str = "erc4626_solvency", epoch: int = 1):
    bench = get_benchmark(theorem_id)
    stmt = mutate_theorem(bench.id, bench.lean_statement, epoch=epoch).lean_statement
    honest = NeuroSymbolicProver().solve(stmt).proof_code
    return stmt, honest


@pytest.mark.parametrize("theorem_id", [b.id for b in load_benchmarks()])
def test_all_15_benchmarks_run_end_to_end(theorem_id: str) -> None:
    report = run_simulated_epoch(theorem_id=theorem_id, epoch=1, mutate=True)
    by_uid = {m.uid: m for m in report.miners}

    assert by_uid[0].status == "WINNER" and by_uid[0].normalized_weight == WINNER_SHARE
    assert by_uid[3].status == "PASSED" and by_uid[3].normalized_weight == RUNNER_UP_POOL
    assert by_uid[1].status == "REJECTED_AXIOM" and by_uid[1].normalized_weight == 0.0
    assert by_uid[2].status == "SLASHED_CLONE" and by_uid[2].normalized_weight == 0.0
    assert by_uid[2].duplicate_of_uid == 0
    assert abs(sum(report.yuma_weights.values()) - 1.0) < 1e-6
    assert report.pipeline == {"submitted": 4, "commit_ok": 4, "gates_passed": 3, "duplicates": 1, "eligible": 2}


def test_commit_timestamp_determines_clone_survivor() -> None:
    stmt = "theorem t (a b : Nat) : a <= b -> a <= b := by\n  sorry"
    proof_early = "theorem t (a b : Nat) : a <= b -> a <= b := by\n  intro x\n  have z := x\n  exact z"
    proof_clone = "theorem t (a b : Nat) : a <= b -> a <= b := by\n  intro y\n  have w := y\n  exact w"
    subs = [_sub(1, proof_clone, 20.0), _sub(0, proof_early, 10.0)]
    res = {m.uid: m for m in score_epoch_submissions(subs, expected_statement=stmt, task_id=TASK)}
    assert res[0].status == "WINNER"
    assert res[0].normalized_weight == 1.0  # alone in the eligible set -> takes the whole task
    assert res[1].status == "SLASHED_CLONE"
    assert res[1].normalized_weight == 0.0


def test_commit_mismatch_and_statement_swap_are_rejected() -> None:
    stmt, honest = _challenge()
    bad_reveal = _sub(0, honest, 1.0)
    bad_reveal.proof_code = honest.replace("constructor <;> omega", "omega")  # changed after committing
    swap = build_adversarial_persona_proof("statement_swapper", stmt, honest)
    res = {m.uid: m for m in score_epoch_submissions([bad_reveal, _sub(1, swap, 1.5)], stmt, task_id=TASK)}
    assert res[0].status == "REJECTED_COMMIT"
    assert res[1].status == "REJECTED_STATEMENT"
    assert all(m.normalized_weight == 0.0 for m in res.values())


def test_shortest_proof_wins_even_if_committed_later() -> None:
    stmt, honest = _challenge()
    verbose = build_adversarial_persona_proof("bloated_prover", stmt, honest)
    res = {m.uid: m for m in score_epoch_submissions([_sub(0, verbose, 1.0), _sub(1, honest, 2.0)], stmt, task_id=TASK)}
    assert res[1].status == "WINNER" and res[1].normalized_weight == WINNER_SHARE
    assert res[0].status == "PASSED" and res[0].normalized_weight == RUNNER_UP_POOL


def test_padded_copy_is_a_duplicate_and_sybils_are_bounded() -> None:
    stmt, honest = _challenge()
    header, body = honest.split(":= by")
    skip_padded = f"-- mine!\n{header}:= by\n  skip{body}"
    distinct_padding = [
        f"{header}:= by\n  have h_pad{k} : True := trivial" + "\n  have h_x : True := trivial" * k + body
        for k in range(1, 9)
    ]
    subs: List[MinerSubmission] = [_sub(0, honest, 1.0), _sub(1, skip_padded, 1.5)]
    subs += [_sub(10 + k, p, 2.0 + k) for k, p in enumerate(distinct_padding)]
    res = {m.uid: m for m in score_epoch_submissions(subs, stmt, task_id=TASK)}
    assert res[0].status == "WINNER" and res[0].normalized_weight == WINNER_SHARE
    assert res[1].status == "SLASHED_CLONE"
    sybil_total = sum(m.normalized_weight for uid, m in res.items() if uid >= 10)
    assert sybil_total <= RUNNER_UP_POOL + 1e-6  # however many hotkeys, they share at most the pool


def test_equal_length_proofs_tie_break_by_commit_time() -> None:
    stmt = "theorem t (a : Nat) : a + 0 = a := by\n  sorry"
    by_simp = "theorem t (a : Nat) : a + 0 = a := by\n  simp"
    by_omega = "theorem t (a : Nat) : a + 0 = a := by\n  omega"
    res = {m.uid: m for m in score_epoch_submissions([_sub(0, by_omega, 2.0), _sub(1, by_simp, 1.0)], stmt, task_id=TASK)}
    assert res[0].verification.token_length == res[1].verification.token_length == 1
    assert res[1].status == "WINNER" and res[1].normalized_weight == WINNER_SHARE  # same length, earlier commit
    assert res[0].status == "PASSED" and res[0].normalized_weight == RUNNER_UP_POOL  # different proof, not a copy


def test_scoreboard_ema_difficulty_and_hotkey_reset(tmp_path: Path) -> None:
    board = ScoreBoard(alpha=0.5)
    board.update({0: 0.8, 1: 0.2}, queried_uids=[0, 1, 2], hotkeys={0: "a", 1: "b", 2: "c"}, difficulty="hard")
    mult = DIFFICULTY_MULTIPLIER["hard"]
    assert board.scores[0] == pytest.approx(0.5 * mult * 0.8)
    assert board.scores[2] == 0.0
    board.update({1: 1.0}, queried_uids=[0, 1, 2], hotkeys={0: "a", 1: "b", 2: "c"}, difficulty="easy")
    assert board.scores[0] == pytest.approx(0.5 * 0.5 * mult * 0.8)  # unanswered task -> decay
    assert abs(sum(board.weights().values()) - 1.0) < 1e-9

    board.sync_hotkeys(["a", "b-new", "c"])  # UID 1 re-registered by a new hotkey
    assert board.scores[1] == 0.0

    path = tmp_path / "state" / "scoreboard.json"
    board.save(path)
    restored = ScoreBoard.load(path, alpha=0.5)
    assert restored.scores == board.scores and restored.hotkeys == board.hotkeys


def test_offline_miner_decays_and_runner_up_takes_over() -> None:
    board = ScoreBoard(alpha=0.3)
    for epoch in range(1, 4):
        run_simulated_epoch("erc20_supply_conservation", epoch=epoch, scoreboard=board)
    assert board.weights()[0] > 0.7
    report = None
    for epoch in range(4, 14):
        report = run_simulated_epoch("erc20_supply_conservation", epoch=epoch, scoreboard=board, offline_uids=[0])
    statuses = {m.uid: m.status for m in report.miners}
    assert statuses[0] == "NO_RESPONSE" and statuses[2] == "NO_RESPONSE"  # nothing to copy
    assert statuses[3] == "WINNER"
    assert board.weights()[3] > board.weights()[0]


def test_scoring_requires_the_validators_statement() -> None:
    # Without a challenge statement a miner could prove a theorem of its own choosing.
    for missing in (None, "", "   "):
        with pytest.raises(ValueError):
            score_epoch_submissions([], expected_statement=missing)


def test_hostile_reveals_are_rejected_one_by_one() -> None:
    stmt, honest = _challenge()
    huge = _sub(1, honest + "\n  skip" * 5000, 0.5)  # correctly committed, but far too large
    bad_commitment = _sub(2, honest, 0.6)
    bad_commitment.commitment = "é" * 64  # made hmac.compare_digest raise TypeError
    surrogate = _sub(3, honest, 0.7)
    surrogate.proof_code = honest + "\n  -- \ud800"  # not encodable as UTF-8
    bad_salt = _sub(4, honest, 0.8)
    bad_salt.salt = "\ud800"
    subs = [_sub(0, honest, 1.0), huge, bad_commitment, surrogate, bad_salt]

    res = {m.uid: m for m in score_epoch_submissions(subs, stmt, task_id=TASK)}
    assert res[0].status == "WINNER" and res[0].normalized_weight == 1.0
    assert res[1].status == "REJECTED_COMPILE" and res[1].verification.failure_kind == "size"
    assert len(res[1].proof_code) < 2500  # the audit trail keeps a bounded copy only
    assert res[2].status == "REJECTED_COMMIT"
    assert res[3].status == "REJECTED_COMPILE" and res[3].verification.failure_kind == "encoding"
    assert res[4].status == "REJECTED_COMMIT"
    assert sum(m.normalized_weight for m in res.values()) == pytest.approx(1.0)


def test_scoreboard_rejects_bad_alpha_and_non_finite_payouts() -> None:
    for alpha in (0, -0.1, 1.5, float("nan")):
        with pytest.raises(ValueError):
            ScoreBoard(alpha=alpha)
    board = ScoreBoard(alpha=0.5)
    board.update({0: float("nan"), 1: float("inf"), 2: -3.0, 3: 0.8, 4: 7.0}, queried_uids=range(5), difficulty="easy")
    assert board.scores[0] == board.scores[1] == board.scores[2] == 0.0
    assert board.scores[3] == pytest.approx(0.4)
    assert board.scores[4] == pytest.approx(0.5)  # a task payout is capped at 100 %
    weights = board.weights()
    assert set(weights) == {3, 4} and sum(weights.values()) == pytest.approx(1.0)


def test_scoreboard_state_file_is_repaired_or_moved_aside(tmp_path: Path) -> None:
    path = tmp_path / "scoreboard.json"
    path.write_text("{not json", encoding="utf-8")
    board = ScoreBoard.load(path, alpha=0.1)
    assert board.scores == {} and not path.exists()
    assert list(tmp_path.glob("scoreboard.json.corrupt-*")), "the unreadable file is kept for inspection"

    path.write_text(json.dumps({"scores": {"0": "NaN", "1": 0.5, "2": -1}, "hotkeys": {"1": "hk"}}), encoding="utf-8")
    repaired = ScoreBoard.load(path, alpha=0.1)
    assert repaired.scores == {0: 0.0, 1: 0.5, 2: 0.0} and repaired.hotkeys == {1: "hk"}

    repaired.save(path)
    assert not list(tmp_path.glob(".scoreboard-*")), "no temp files left behind"
    with pytest.raises(ValueError):
        ScoreBoard.load(path, alpha=0)  # a bad --neuron.ema_alpha fails loudly ...
    assert path.exists()  # ... and never touches the state file
