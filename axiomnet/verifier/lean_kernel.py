"""Lean 4 compiler kernel verifier with deterministic isolated fallback."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from axiomnet.verifier.anti_cheat import (
    alpha_normalize_lean,
    extract_tactic_metrics,
    sanitize_lean_submission,
    statement_alpha_hash,
    strip_lean_comments,
)

SIMULATION_NOTE = (
    "Deterministic simulation only. The Lean 4 kernel did not check this proof."
)
KERNEL_NOTE = "Checked with lean --trust=0."
SANITIZER_NOTE = "Rejected by the anti-cheat sanitizer before any kernel or simulation check."

STANDARD_LEAN_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
CORE_VALID_TACTICS = {
    "omega",
    "simp",
    "decide",
    "rfl",
    "ring",
    "linarith",
    "intro",
    "intros",
    "exact",
    "apply",
    "constructor",
    "have",
    "cases",
    "rcases",
    "obtain",
    "left",
    "right",
    "assumption",
    "trivial",
    "skip",
}


@dataclass
class VerificationResult:
    """Outcome of running anti-cheat sanitization and Lean 4 kernel verification."""

    valid: bool
    backend: str  # "lean4_cli" | "deterministic_sim"
    compile_ms: float
    theorem_name: str
    ast_hash: str
    token_length: int
    tactic_steps: int
    axioms_used: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    kernel_checked: bool = False
    assurance: str = "not_checked"  # lean4_kernel | deterministic_simulation | rejected_before_kernel
    note: str = ""


def _detect_lean_binary() -> Optional[str]:
    """Locate `lean` compiler binary if installed via elan or PATH."""
    direct = shutil.which("lean")
    if direct:
        return direct
    elan_bin = os.path.expanduser("~/.elan/bin/lean")
    if os.path.isfile(elan_bin):
        return elan_bin
    elan_exe = os.path.expanduser("~/.elan/bin/lean.exe")
    if os.path.isfile(elan_exe):
        return elan_exe
    return None


def _extract_theorem_name(code: str) -> str:
    match = re.search(r"\btheorem\s+([A-Za-z_][A-Za-z0-9_']*)", strip_lean_comments(code))
    return match.group(1) if match else "unknown_theorem"


def _parse_printed_axioms(stdout: str) -> List[str]:
    match = re.search(r"depends on axioms:\s*\[([^\]]*)\]", stdout)
    if not match:
        return []
    raw = match.group(1).strip()
    if not raw:
        return []
    return [ax.strip() for ax in raw.split(",") if ax.strip()]


def _run_real_lean_cli(
    lean_bin: str,
    full_code: str,
    theorem_name: str,
    timeout_ms: int,
) -> tuple[bool, float, List[str], List[str]]:
    """Invoke `lean --trust=0` in a temporary isolated file and verify axiom whitelist."""
    audit_source = f"{full_code.rstrip()}\n\n#print axioms {theorem_name}\n"
    start = time.perf_counter()
    with tempfile.NamedTemporaryFile("w", suffix=".lean", delete=False, encoding="utf-8") as tmp:
        tmp.write(audit_source)
        tmp_path = tmp.name

    try:
        proc = subprocess.run(
            [lean_bin, "--trust=0", tmp_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(0.2, timeout_ms / 1000.0),
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        combined = f"{proc.stdout}\n{proc.stderr}"
        axioms = _parse_printed_axioms(combined)
        errors: List[str] = []

        if proc.returncode != 0:
            errors.append(combined.strip() or f"Lean exited with code {proc.returncode}")
            return False, elapsed_ms, axioms, errors

        if "sorryAx" in axioms:
            errors.append("Kernel axiom check detected `sorryAx`")
            return False, elapsed_ms, axioms, errors

        disallowed = [ax for ax in axioms if ax not in STANDARD_LEAN_AXIOMS]
        if disallowed:
            errors.append(f"Non-standard axioms forbidden: {', '.join(disallowed)}")
            return False, elapsed_ms, axioms, errors

        return True, elapsed_ms, axioms, []
    except subprocess.TimeoutExpired:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return False, elapsed_ms, [], [f"Lean compilation exceeded timeout ({timeout_ms} ms)"]
    except OSError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return False, elapsed_ms, [], [f"Lean binary could not be started: {exc}"]
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def _run_deterministic_fallback(
    full_code: str,
    expected_statement: Optional[str],
    timeout_ms: int,
) -> tuple[bool, float, List[str], List[str]]:
    """
    Deterministic verifier used when the `lean` CLI binary is unavailable in the host env.

    This is not a Lean kernel check. It only rejects structurally implausible
    submissions so the offline demo can still exercise anti-cheat and scoring.

    Checks:
      1. Alpha-equivalent theorem header against the validator challenge
      2. Explicit `:= by` tactic block structure
      3. Valid core Lean 4 tactic closure (no empty body or unresolved stubs)
    """
    start = time.perf_counter()
    cleaned = strip_lean_comments(full_code)
    errors: List[str] = []

    if expected_statement:
        exp_name = _extract_theorem_name(expected_statement)
        sub_name = _extract_theorem_name(cleaned)
        if exp_name != "unknown_theorem" and sub_name != exp_name:
            errors.append(f"Theorem name mismatch: expected `{exp_name}`, got `{sub_name}`")
        if statement_alpha_hash(cleaned) != statement_alpha_hash(expected_statement):
            errors.append(
                "Theorem statement does not match the validator challenge. "
                "Deterministic simulation is not a Lean kernel check."
            )

    if errors:
        return False, (time.perf_counter() - start) * 1000.0, [], errors

    by_match = re.search(r":=\s*by\b", cleaned)
    if not by_match:
        errors.append("Missing `:= by` tactic proof block")
        return False, (time.perf_counter() - start) * 1000.0, [], errors

    tactic_body = cleaned[by_match.end() :].strip()
    if not tactic_body:
        errors.append("Proof tactic block is empty")
        return False, (time.perf_counter() - start) * 1000.0, [], errors

    words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_']*", tactic_body))
    if not (words & CORE_VALID_TACTICS):
        errors.append("Tactic block contains no recognized terminating Lean 4 core tactic")
        return False, (time.perf_counter() - start) * 1000.0, [], errors

    if "invalid_proof_marker" in tactic_body or "fail" in words:
        errors.append("Tactic execution failed to close proof goal")
        return False, (time.perf_counter() - start) * 1000.0, [], errors

    # Simulated compile latency scales naturally with proof length, bounded by timeout_ms
    metrics = extract_tactic_metrics(full_code)
    sim_ms = min(float(timeout_ms) + 50.0, 12.0 + metrics["normalized_token_count"] * 0.45)
    if sim_ms > timeout_ms:
        errors.append(f"Compilation exceeded time budget ({timeout_ms} ms)")
        return False, sim_ms, [], errors

    elapsed_ms = max(sim_ms, (time.perf_counter() - start) * 1000.0)
    # No `#print axioms` output exists in simulation mode, so the axiom list stays empty.
    return True, elapsed_ms, [], []


def verify_lean_submission(
    proof_code: str,
    expected_statement: Optional[str] = None,
    max_compile_ms: int = 10000,
    prefer_cli: bool = True,
) -> VerificationResult:
    """
    Execute AxiomNet's full zero-trust proof verification pipeline on a miner submission.
    """
    theorem_name = _extract_theorem_name(proof_code)
    _, ast_hash = alpha_normalize_lean(proof_code)
    metrics = extract_tactic_metrics(proof_code)

    sanitized = sanitize_lean_submission(proof_code)
    if not sanitized.passed:
        return VerificationResult(
            valid=False,
            backend="anti_cheat_sanitizer",
            compile_ms=0.5,
            theorem_name=theorem_name,
            ast_hash=ast_hash,
            token_length=metrics["normalized_token_count"],
            tactic_steps=metrics["tactic_step_count"],
            axioms_used=[],
            errors=sanitized.violations,
            kernel_checked=False,
            assurance="rejected_before_kernel",
            note=SANITIZER_NOTE,
        )

    lean_bin = _detect_lean_binary() if prefer_cli else None
    # REQUIRE forces the kernel only when the caller asked for the CLI.
    # prefer_cli=False is an explicit simulation request and must stay one.
    if prefer_cli and os.getenv("AXIOMNET_REQUIRE_LEAN_CLI", "").strip() == "1" and not lean_bin:
        raise RuntimeError("AXIOMNET_REQUIRE_LEAN_CLI=1 set, but `lean` binary was not found on PATH.")
    if lean_bin:
        valid, compile_ms, axioms, errors = _run_real_lean_cli(
            lean_bin, proof_code, theorem_name, max_compile_ms
        )
        backend = "lean4_cli"
        kernel_checked = True
        assurance = "lean4_kernel"
        note = KERNEL_NOTE
    else:
        valid, compile_ms, axioms, errors = _run_deterministic_fallback(
            proof_code, expected_statement, max_compile_ms
        )
        backend = "deterministic_sim"
        kernel_checked = False
        assurance = "deterministic_simulation"
        note = SIMULATION_NOTE

    return VerificationResult(
        valid=valid,
        backend=backend,
        compile_ms=round(compile_ms, 2),
        theorem_name=theorem_name,
        ast_hash=ast_hash,
        token_length=metrics["normalized_token_count"],
        tactic_steps=metrics["tactic_step_count"],
        axioms_used=axioms,
        errors=errors,
        kernel_checked=kernel_checked,
        assurance=assurance,
        note=note,
    )
