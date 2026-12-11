"""Tests for AxiomNet anti-cheat sanitizer, Commit-Reveal, and alpha-normalized AST clone checks."""

from axiomnet.verifier.anti_cheat import (
    alpha_normalize_lean,
    compute_commitment,
    sanitize_lean_submission,
    structural_similarity,
    verify_commitment,
)


def test_sanitizer_rejects_sorry_admit_and_custom_axioms() -> None:
    assert not sanitize_lean_submission("theorem t : 1 = 1 := by sorry").passed
    assert not sanitize_lean_submission("theorem t : 1 = 1 := by admit").passed
    assert not sanitize_lean_submission("axiom cheat : False\ntheorem t : False := by exact cheat").passed
    assert not sanitize_lean_submission("@[extern \"c_evil\"] def f : Nat := 0").passed
    assert sanitize_lean_submission("-- comment with sorry\ntheorem t : 1 = 1 := by rfl").passed


def test_alpha_normalized_ast_catches_variable_renaming_clone() -> None:
    proof_a = """
    theorem vault_ok (assets bal amt : Nat) : bal <= assets := by
      intro h_init
      have step_a : bal <= assets := by omega
      exact step_a
    """
    proof_b = """
    -- totally original proof!!
    theorem vault_ok (x y z : Nat) : y <= x := by
      intro renamed_hyp
      have renamed_step : y <= x := by omega
      exact renamed_step
    """
    _, hash_a = alpha_normalize_lean(proof_a)
    _, hash_b = alpha_normalize_lean(proof_b)
    assert hash_a == hash_b
    assert structural_similarity(proof_a, proof_b) == 1.0


def test_commit_reveal_binding() -> None:
    proof = "theorem t : 2 + 2 = 4 := by decide"
    hotkey = "5FakeMinerHotkey123"
    salt = "secret_salt_99"
    commit = compute_commitment(proof, hotkey, salt)
    assert verify_commitment(commit, proof, hotkey, salt)
    assert not verify_commitment(commit, proof, "5OtherMiner", salt)
    assert not verify_commitment(commit, "theorem t : 2 + 2 = 4 := by rfl", hotkey, salt)
