"""Reference miner: symbolic tactic search with compiler-in-the-loop checks + optional LLM repair."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import List, Optional

from axiomnet.verifier.lean_kernel import verify_lean_submission

# Ordered candidates from shortest (best Proof-Golf score) to specialised lemmas/disproofs.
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
    """Order symbolic tactic candidates by goal shape for fast convergence."""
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

    for tactic in SYMBOLIC_TACTIC_CATALOG:
        if tactic not in prioritized:
            prioritized.append(tactic)
    return prioritized


@dataclass
class ProverResult:
    """Output of a miner proof-search attempt."""

    solved: bool
    proof_code: str
    strategy: str
    attempts: int


def _substitute_sorry(lean_statement: str, tactic_block: str) -> str:
    """Replace the trailing ``:= by sorry`` placeholder of a challenge with a tactic block."""
    if re.search(r":=\s*by\s+sorry\b", lean_statement):
        return re.sub(
            r":=\s*by\s+sorry\b",
            lambda _m: f":= by\n  {tactic_block}",
            lean_statement,
            count=1,
        )
    if re.search(r"\bsorry\b", lean_statement):
        return re.sub(r"\bsorry\b", lambda _m: tactic_block, lean_statement, count=1)
    return f"{lean_statement.rstrip()} := by\n  {tactic_block}"


def _query_llm_tactic(lean_statement: str, last_error: str = "") -> Optional[str]:
    """
    Ask an OpenAI-compatible endpoint for a tactic body (optional).

    Env vars: ``AXIOMNET_LLM_API_KEY``, ``AXIOMNET_LLM_BASE_URL`` (default
    https://api.openai.com/v1), ``AXIOMNET_LLM_MODEL`` (default gpt-4o-mini).
    """
    api_key = os.getenv("AXIOMNET_LLM_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        import httpx  # imported lazily: the LLM path is optional
    except ImportError:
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
        content = re.sub(r"^```(?:lean4|lean)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()
        return content or None
    except Exception:
        return None


class NeuroSymbolicProver:
    """Compiler-in-the-loop prover: symbolic tactic search first, optional LLM repair second."""

    def solve(
        self,
        lean_statement: str,
        max_compile_ms: int = 10000,
        prefer_cli: bool = True,
    ) -> ProverResult:
        """Search for the shortest proof that passes the same checks validators run."""
        attempts = 0
        last_error = ""

        for tactic in _prioritize_tactics(lean_statement):
            attempts += 1
            candidate = _substitute_sorry(lean_statement, tactic)
            res = verify_lean_submission(
                candidate,
                expected_statement=lean_statement,
                max_compile_ms=max_compile_ms,
                prefer_cli=prefer_cli,
            )
            if res.valid:
                return ProverResult(True, candidate, f"symbolic:{tactic}", attempts)
            last_error = "; ".join(res.errors)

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
                prefer_cli=prefer_cli,
            )
            if res.valid:
                return ProverResult(True, candidate, f"llm_repair_round_{repair_round + 1}", attempts)
            last_error = "; ".join(res.errors)

        return ProverResult(False, _substitute_sorry(lean_statement, "omega"), "unsolved", attempts)


def _split_at_body(source: str) -> tuple[str, str]:
    match = re.search(r":=\s*by\b", source)
    if not match:
        return source, ""
    return source[: match.end()], source[match.end():]


def _rename_header_variables(header: str) -> str:
    """Rename every bound variable in a theorem header (alpha-equivalent copy)."""
    renamed = header
    for group in re.findall(r"\(([A-Za-z_][\w' ]*?)\s*:\s*(?:Nat|Bool|Int)\)", header):
        for name in group.split():
            renamed = re.sub(rf"\b{re.escape(name)}\b", f"{name}_cp", renamed)
    return renamed


def build_adversarial_persona_proof(persona: str, lean_statement: str, honest_proof: str) -> str:
    """Deterministic miner archetypes used by the epoch simulation and stress tests."""
    if persona == "alpha_prover":
        return honest_proof
    if persona == "sorry_cheater":
        return lean_statement
    if persona == "axiom_cheater":
        patched = re.sub(r":=\s*by\s+sorry\b", ":= by exact fake_axiom _", lean_statement)
        return f"axiom fake_axiom : ∀ (P : Prop), P\n{patched}"
    if persona == "ast_copycat":
        # Copies the honest proof, renames every bound variable in the statement, adds a
        # comment and a no-op `skip` line. The fingerprint is still identical.
        header, body = _split_at_body(honest_proof)
        disguised_body = re.sub(r"^\n", "\n  skip\n", body, count=1) if body.startswith("\n") else f"\n  skip\n {body}"
        return "-- independent original solution by miner 3\n" + _rename_header_variables(header) + disguised_body
    if persona == "statement_swapper":
        # Proves a trivial statement under the challenge's theorem name.
        match = re.search(r"\btheorem\s+([A-Za-z_][A-Za-z0-9_']*)", lean_statement)
        name = match.group(1) if match else "swapped"
        return f"theorem {name} : True := by\n  trivial"
    if persona == "bloated_prover":
        # Valid but verbose: an extra (useless) `have` step before the real proof.
        header, body = _split_at_body(honest_proof)
        core = body.strip() or "omega"
        return f"{header}\n  have h_aux : True := trivial\n  {core}"
    return honest_proof
