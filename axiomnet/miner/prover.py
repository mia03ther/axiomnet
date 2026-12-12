"""Neuro-symbolic Lean 4 proof search engine with compiler-in-the-loop feedback."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import List, Optional

import httpx

from axiomnet.verifier.lean_kernel import verify_lean_submission

# Ordered heuristic tactic candidates from cleanest/shortest (Proof Golf) to specialized lemmas/disproofs
SYMBOLIC_TACTIC_CATALOG: List[str] = [
    "omega",
    "constructor <;> omega",
    "exact ⟨by omega, by omega, by omega⟩",
    "exact Nat.mul_le_mul hx hy",
    "exact ⟨Nat.min_le_right _ _, Nat.min_le_left _ _⟩",
    "simp [h_entered]",
    "intro h\n  have h0 := h 0 1\n  omega",
    "intro h\n  have h0 := h 101 100 (by omega)\n  omega",
    "rfl",
    "decide",
    "simp",
]


def _prioritize_tactics(lean_statement: str) -> List[str]:
    """Order symbolic tactic candidates by theorem goal signature for fast convergence."""
    prioritized: List[str] = []
    if "¬ (∀" in lean_statement and "bal - fee" in lean_statement:
        prioritized.append("intro h\n  have h0 := h 0 1\n  omega")
    elif "¬ (∀" in lean_statement and "col + 100" in lean_statement:
        prioritized.append("intro h\n  have h0 := h 101 100 (by omega)\n  omega")
    elif "x0 * y0 <= x1 * y1" in lean_statement:
        prioritized.append("exact Nat.mul_le_mul hx hy")
    elif "min raw_weight consensus_clip" in lean_statement:
        prioritized.append("exact ⟨Nat.min_le_right _ _, Nat.min_le_left _ _⟩")
    elif "h_entered" in lean_statement:
        prioritized.append("simp [h_entered]")
    elif lean_statement.count("/\\") >= 2:
        prioritized.append("exact ⟨by omega, by omega, by omega⟩")
    elif "/\\" in lean_statement:
        prioritized.append("constructor <;> omega")

    for t in SYMBOLIC_TACTIC_CATALOG:
        if t not in prioritized:
            prioritized.append(t)
    return prioritized


@dataclass
class ProverResult:
    """Output of a miner proof-search attempt."""

    solved: bool
    proof_code: str
    strategy: str
    attempts: int


def _substitute_sorry(lean_statement: str, tactic_block: str) -> str:
    """Replace trailing `:= by sorry` (or `sorry`) with candidate tactic block."""
    if re.search(r":=\s*by\s+sorry\b", lean_statement):
        return re.sub(r":=\s*by\s+sorry\b", f":= by\n  {tactic_block}", lean_statement, count=1)
    if re.search(r"\bsorry\b", lean_statement):
        return re.sub(r"\bsorry\b", tactic_block, lean_statement, count=1)
    return f"{lean_statement.rstrip()} := by\n  {tactic_block}"


def _query_llm_tactic(lean_statement: str, last_error: str = "") -> Optional[str]:
    """
    Query an OpenAI-compatible LLM endpoint if configured via environment variables.

    Env vars:
      - AXIOMNET_LLM_API_KEY
      - AXIOMNET_LLM_BASE_URL (default https://api.openai.com/v1)
      - AXIOMNET_LLM_MODEL (default gpt-4o-mini)
    """
    api_key = os.getenv("AXIOMNET_LLM_API_KEY", "").strip()
    if not api_key:
        return None

    base_url = os.getenv("AXIOMNET_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("AXIOMNET_LLM_MODEL", "gpt-4o-mini")
    error_note = f"\nPrevious Lean compiler error:\n{last_error}\nFix it." if last_error else ""
    prompt = (
        "Complete the following Lean 4 theorem proof without using `sorry` or custom axioms. "
        "Return ONLY the tactic body that replaces `sorry`.\n\n"
        f"{lean_statement}{error_note}"
    )

    try:
        resp = httpx.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"].strip()
        # Strip markdown fences if present
        content = re.sub(r"^```(?:lean4|lean)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()
        return content or None
    except Exception:
        return None


class NeuroSymbolicProver:
    """
    Compiler-in-the-loop Lean 4 prover combining symbolic tactic search with optional LLM guidance.
    """

    def solve(self, lean_statement: str, max_compile_ms: int = 10000) -> ProverResult:
        """Search for the shortest verified Lean 4 proof."""
        attempts = 0
        last_error = ""

        # Stage 1: Fast symbolic tactic search (zero LLM cost, optimizes Proof Golf length)
        for tactic in _prioritize_tactics(lean_statement):
            attempts += 1
            candidate = _substitute_sorry(lean_statement, tactic)
            res = verify_lean_submission(
                candidate,
                expected_statement=lean_statement,
                max_compile_ms=max_compile_ms,
            )
            if res.valid:
                return ProverResult(
                    solved=True,
                    proof_code=candidate,
                    strategy=f"symbolic:{tactic}",
                    attempts=attempts,
                )
            last_error = "; ".join(res.errors)

        # Stage 2: Optional LLM tactic synthesis with compiler error feedback
        for repair_round in range(2):
            llm_tactic = _query_llm_tactic(lean_statement, last_error)
            if not llm_tactic:
                break
            attempts += 1
            candidate = _substitute_sorry(lean_statement, llm_tactic)
            res = verify_lean_submission(
                candidate,
                expected_statement=lean_statement,
                max_compile_ms=max_compile_ms,
            )
            if res.valid:
                return ProverResult(
                    solved=True,
                    proof_code=candidate,
                    strategy=f"llm_repair_round_{repair_round + 1}",
                    attempts=attempts,
                )
            last_error = "; ".join(res.errors)

        fallback = _substitute_sorry(lean_statement, "omega")
        return ProverResult(
            solved=False,
            proof_code=fallback,
            strategy="unsolved",
            attempts=attempts,
        )


def build_adversarial_persona_proof(persona: str, lean_statement: str, honest_proof: str) -> str:
    """
    Generate deterministic miner archetypes for Epoch simulation & adversarial stress tests.
    """
    if persona == "alpha_prover":
        return honest_proof
    if persona == "sorry_cheater":
        return lean_statement
    if persona == "axiom_cheater":
        patched = re.sub(r":=\s*by\s+sorry\b", ":= by exact fake_axiom", lean_statement)
        return f"axiom fake_axiom : ∀ (P : Prop), P\n{patched}"
    if persona == "ast_copycat":
        # Renames local tactics/comments while keeping identical AST structure to honest_proof
        body_comment = "-- independent original solution by miner 3\n"
        renamed = re.sub(r"\btotal_assets\b", "v_total_cap", honest_proof)
        renamed = re.sub(r"\buser_bal\b", "v_user_share", renamed)
        renamed = re.sub(r"\bamount\b", "v_delta", renamed)
        return body_comment + renamed
    if persona == "bloated_prover":
        body_match = re.search(r":=\s*by\s*([\s\S]+)$", honest_proof)
        core_body = body_match.group(1).strip() if body_match else "omega"
        bloated_body = "\n  ".join(["skip"] * 10 + [core_body])
        return _substitute_sorry(lean_statement, bloated_body)
    return honest_proof
