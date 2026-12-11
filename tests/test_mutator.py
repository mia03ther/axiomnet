"""Tests for Parametric Isomorphic Theorem Mutator."""

from axiomnet.benchmarks import load_benchmarks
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
