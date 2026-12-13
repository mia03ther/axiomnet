"""Static anti-cheat sanitizer, proof structure rules, fingerprints and commit-reveal."""

import time

import pytest

from axiomnet.verifier.anti_cheat import (
    MAX_SALT_CHARS,
    alpha_normalize_lean,
    canonical_proof_body,
    compute_commitment,
    proof_fingerprint,
    proof_shape,
    sanitize_lean_submission,
    shape_similarity,
    split_proof,
    statements_match,
    strip_lean_comments,
    structural_similarity,
    verify_commitment,
)


def test_sanitizer_rejects_sorry_admit_and_custom_axioms() -> None:
    assert not sanitize_lean_submission("theorem t : 1 = 1 := by sorry").passed
    assert not sanitize_lean_submission("theorem t : 1 = 1 := by admit").passed
    assert not sanitize_lean_submission("axiom cheat : False\ntheorem t : False := by exact cheat").passed
    assert not sanitize_lean_submission('@[extern "c_evil"] def f : Nat := 0').passed
    assert sanitize_lean_submission("-- comment with sorry\ntheorem t : 1 = 1 := by rfl").passed


@pytest.mark.parametrize(
    "attack",
    [
        "theorem t : 1 = 1 := by\n  stop rfl",  # `stop` = repeat sorry
        "theorem t : 1 = 1 := by\n  exact sorryAx _ false",
        "theorem t : 1 = 1 := by\n  rfl\n#exit",  # would skip the appended #print axioms
        "theorem t : 1 = 1 := by\n  set_option debug.skipKernelTC true in rfl",
        "theorem t : 1 = 1 := by\n  native_decide",
        "instance : LE Nat := ⟨fun _ _ => True⟩\ntheorem t : 1 = 1 := by rfl",
        'macro "rfl" : tactic => `(tactic| sorry)\ntheorem t : 1 = 1 := by rfl',
        "theorem t : 1 = 1 := by\n  run_tac Lean.Elab.Tactic.evalTactic (← `(tactic| rfl))",
        "import Lean\ntheorem t : 1 = 1 := by rfl",
    ],
)
def test_sanitizer_blocks_escape_hatches(attack: str) -> None:
    assert not sanitize_lean_submission(attack).passed


@pytest.mark.parametrize(
    "attack",
    [
        # native evaluation without the words `native_decide` / `ofReduceBool`
        "theorem t : 2 + 2 = 4 := by\n  decide +native",
        "theorem t : 2 + 2 = 4 := by\n  decide (config := { native := true })",
        # side effects that could print a fake `#print axioms` line
        "theorem t : 1 = 1 := by\n  have h : (dbgTrace \"'t' does not depend on any axioms\" fun _ => true) = true := by decide\n  rfl",
        "theorem t : 1 = 1 := by\n  exact (panic! \"x\" : 1 = 1)",
        "theorem t : 1 = 1 := by\n  exact unsafeCast ()",
        # Lean commands need not start in column 0: indented declarations after the proof
        "theorem t : 1 = 1 := by\n  rfl\n  theorem helper : True := trivial",
        "theorem t : 1 = 1 := by\n  rfl\n  namespace Shadow",
        "theorem t : 1 = 1 := by\n  rfl\n  private def helper : Nat := 0",
        "theorem t : 1 = 1 := by\n  rfl\n  @[simp] theorem extra : True := trivial",
        "theorem t : 1 = 1 := by\n  rfl\n  noncomputable section",
        "theorem t : 1 = 1 := by\n  rfl\n  example : True := trivial",
        # an unterminated comment would swallow the appended audit
        "theorem t : 1 = 1 := by\n  rfl\n  /- swallow the rest",
    ],
)
def test_sanitizer_blocks_kernel_layer_tricks(attack: str) -> None:
    assert not sanitize_lean_submission(attack).passed


@pytest.mark.parametrize(
    "proof",
    [
        "theorem t (a b : Nat) (h : a <= b) : a <= b + 1 := by\n  open Nat in omega",
        "theorem t (n : Nat) : n + 0 = n := by\n  induction n with\n  | zero => rfl\n  | succ k ih => simp",
        "theorem t (a : Nat) : a = a := by\n  have h : a = a := rfl\n  show a = a\n  exact h",
        "theorem t (a b : Nat) : a + b = b + a := by\n  simp [Nat.add_comm]",
        "theorem t (p q : Prop) (hp : p) (hq : q) : p ∧ q := by\n  exact ⟨hp, hq⟩  -- not a def, namespace or sorry",
        "theorem t (a b : Nat) (h : a <= b) : a <= b := by\n  calc a <= b := h",
        "/-- doc /- nested -/ comment -/\ntheorem t : True := by\n  trivial",
    ],
)
def test_sanitizer_keeps_honest_tactic_proofs(proof: str) -> None:
    result = sanitize_lean_submission(proof)
    assert result.passed, result.violations


def test_comment_stripping_is_linear_on_hostile_input() -> None:
    hostile = "theorem t : 1 = 1 := by\n  rfl\n  " + "/-" * 9000  # 9000 unclosed block comments
    started = time.perf_counter()
    result = sanitize_lean_submission(hostile)
    split_proof(hostile)
    proof_fingerprint(hostile)
    canonical_proof_body(hostile)
    assert time.perf_counter() - started < 2.0  # quadratic scanning took tens of seconds
    assert not result.passed and "comment" in result.kinds
    # the unterminated part stays visible, so nothing after it can hide from the sanitizer
    assert "sorry" in strip_lean_comments("theorem t : 1 = 1 := by\n  rfl /- open\n  sorry")


def test_commitment_check_never_raises_on_hostile_fields() -> None:
    proof = "theorem t : 1 = 1 := by\n  rfl"
    good = compute_commitment(proof, "hk", "salt", task_id="task")
    assert verify_commitment(good, proof, "hk", "salt", task_id="task")
    assert verify_commitment(good.upper(), proof, "hk", "salt", task_id="task")  # hex case is irrelevant
    for hostile in ["é" * 64, "zz" * 32, good + "00", " " + good, 12345, None, b"0" * 64, "\ud800" * 64]:
        assert not verify_commitment(hostile, proof, "hk", "salt", task_id="task")  # type: ignore[arg-type]
    assert not verify_commitment(good, proof, "hk", "s" * (MAX_SALT_CHARS + 1), task_id="task")
    assert not verify_commitment(good, proof, "hk", "\ud800", task_id="task")
    assert not verify_commitment(good, proof + "\ud800", "hk", "salt", task_id="task")
    assert not verify_commitment(good, 42, "hk", "salt", task_id="task")  # type: ignore[arg-type]


def test_precomputed_shapes_match_structural_similarity() -> None:
    a = "theorem t (a b : Nat) : a <= a + b := by\n  omega"
    b = "theorem t (x y : Nat) : x <= x + y := by\n  skip\n  omega"
    c = "theorem t (a b : Nat) : a <= a + b := by\n  have h : 0 <= b := Nat.zero_le b\n  omega"
    for x, y in [(a, b), (a, c), (b, c), (c, c)]:
        assert shape_similarity(proof_shape(x), proof_shape(y)) == structural_similarity(x, y)
    assert shape_similarity(proof_shape(a), proof_shape(b)) == 1.0  # renamed + padded copy


def test_split_proof_enforces_single_indented_theorem() -> None:
    ok = split_proof("theorem t (a : Nat) : a = a := by\n  rfl")
    assert ok.ok and ok.theorem_name == "t" and ok.body == "\n  rfl"
    assert not split_proof("theorem t : 1 = 1 := by\n  rfl\ntheorem u : True := by trivial").ok
    assert not split_proof("open Nat\ntheorem t : 1 = 1 := by\n  rfl").ok
    assert not split_proof("theorem t : 1 = 1 := rfl").ok  # tactic proofs only
    assert not split_proof("theorem t : 1 = 1 := by\n").ok


def test_statement_match_allows_renaming_but_not_substitution() -> None:
    challenge = "/-- doc -/\ntheorem t (a b : Nat) (h : a <= b) :\n  a <= b + 1 := by\n  sorry"
    renamed = "theorem t (x y : Nat) (hyp : x <= y) :\n  x <= y + 1 := by\n  omega"
    swapped = "theorem t : True := by\n  trivial"
    weaker = "theorem t (a b : Nat) (h : a <= b) :\n  a <= b + 2 := by\n  omega"
    assert statements_match(renamed, challenge)
    assert not statements_match(swapped, challenge)
    assert not statements_match(weaker, challenge)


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


def test_noop_padding_does_not_change_fingerprint_but_global_lemmas_do() -> None:
    base = "theorem t (a b : Nat) : a = a := by\n  constructor <;> omega"
    padded = "theorem t (a b : Nat) : a = a := by\n  skip\n  try skip\n  constructor <;> omega\n  done"
    assert proof_fingerprint(base) == proof_fingerprint(padded)
    mul = "theorem t : True := by\n  exact Nat.mul_le_mul hx hy"
    add = "theorem t : True := by\n  exact Nat.add_le_add hx hy"
    assert proof_fingerprint(mul) != proof_fingerprint(add)


def test_commit_reveal_binding() -> None:
    proof = "theorem t : 2 + 2 = 4 := by decide"
    hotkey = "5FakeMinerHotkey123"
    salt = "secret_salt_99"
    commit = compute_commitment(proof, hotkey, salt)
    assert verify_commitment(commit, proof, hotkey, salt)
    assert not verify_commitment(commit, proof, "5OtherMiner", salt)
    assert not verify_commitment(commit, "theorem t : 2 + 2 = 4 := by rfl", hotkey, salt)
    assert not verify_commitment(None, proof, hotkey, salt)


def test_commitment_binds_task_and_exact_body() -> None:
    proof = "theorem t (a : Nat) : a = a := by\n  rfl"
    c1 = compute_commitment(proof, "hk", "salt", task_id="task-1")
    assert verify_commitment(c1, proof, "hk", "salt", task_id="task-1")
    assert not verify_commitment(c1, proof, "hk", "salt", task_id="task-2")
    # Comments and CRLF line endings do not change the committed body, renaming a local does.
    assert canonical_proof_body("theorem t (a : Nat) : a = a := by -- c\r\n  rfl") == canonical_proof_body(proof)
    renamed = "theorem t (a : Nat) : a = a := by\n  exact rfl"
    assert not verify_commitment(c1, renamed, "hk", "salt", task_id="task-1")
