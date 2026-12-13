"""Per-epoch challenge mutation."""

import pytest

from axiomnet.benchmarks import load_benchmarks
from axiomnet.verifier.anti_cheat import split_proof
from axiomnet.verifier.lean_kernel import verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem


def test_mutator_produces_distinct_epoch_variants() -> None:
    bench = load_benchmarks()[0]
    m1 = mutate_theorem(bench.id, bench.lean_statement, epoch=1)
    m2 = mutate_theorem(bench.id, bench.lean_statement, epoch=2)
    assert m1.mutated_name != m2.mutated_name
    assert m1.signature_hash != m2.signature_hash
    assert "sorry" in m1.lean_statement
    assert "h_epoch_guard" in m1.lean_statement
    assert m1.lean_statement.count("(") == m1.lean_statement.count(")")


def test_secret_salt_makes_challenges_unpredictable() -> None:
    bench = load_benchmarks()[0]
    a = mutate_theorem(bench.id, bench.lean_statement, epoch=7, hotkey_salt="secret-a")
    b = mutate_theorem(bench.id, bench.lean_statement, epoch=7, hotkey_salt="secret-b")
    again = mutate_theorem(bench.id, bench.lean_statement, epoch=7, hotkey_salt="secret-a")
    assert a.lean_statement != b.lean_statement
    assert a == again


@pytest.mark.parametrize("bench", load_benchmarks(), ids=lambda b: b.id)
def test_mutation_preserves_provability_and_docstring(bench) -> None:
    mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=3)
    # every theorem (including binder-less disproofs) gets the nonce guard; docs are untouched
    assert "(h_epoch_guard : epoch_nonce_" in mutated.lean_statement
    doc_end = bench.lean_statement.find("-/")
    if doc_end != -1:
        assert mutated.lean_statement[:doc_end] == bench.lean_statement[:doc_end]
    proof = f"{split_proof(mutated.lean_statement).header.strip()} := by{split_proof(bench.reference_proof).body}"
    res = verify_lean_submission(proof, mutated.lean_statement)
    assert res.valid, res.errors
