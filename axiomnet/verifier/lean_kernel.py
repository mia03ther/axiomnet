"""
Zero-trust Lean 4 verification of miner submissions.

Pipeline (each step fails closed):

1. Static sanitizer (``anti_cheat.sanitize_lean_submission``).
2. Structure + statement binding: the submission must be one ``theorem ... := by`` whose
   statement equals the validator's challenge (up to renaming of local names).
3. The validator compiles **its own** challenge header + the miner's tactic body, so a
   miner can never change what is being proved.
4. ``lean --trust=0`` followed by ``#print axioms <challenge theorem>``. The audit line
   must be present (``#exit`` or silent output = reject) and may only list
   ``propext``, ``Classical.choice`` and ``Quot.sound``.

This follows the Lean reference manual's guidance for untrusted proofs ("Validating
Proofs": challenge statement owned by the checker + axiom audit). The next hardening
step on the roadmap is ``lake comparator`` with external kernels (Lean >= 4.35).

When no ``lean`` binary is installed, a clearly labelled *simulation* backend runs the
same pipeline minus step 4. Its results carry ``kernel_checked=False`` and must never be
presented as a proof check; live validators refuse to run in that mode.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from axiomnet.verifier.anti_cheat import (
    extract_tactic_metrics,
    proof_fingerprint,
    sanitize_lean_submission,
    split_proof,
    statements_match,
)

SIMULATION_NOTE = "Deterministic simulation only. The Lean 4 kernel did not check this proof."
KERNEL_NOTE = "Checked with lean --trust=0 and a #print axioms audit."
SANITIZER_NOTE = "Rejected by the anti-cheat sanitizer before any kernel or simulation check."
STATEMENT_NOTE = "Rejected before compilation: the submission does not prove the validator's statement."

STANDARD_LEAN_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})
DEFAULT_LEAN_TOOLCHAIN = "leanprover/lean4:v4.36.0"
_REPO_ROOT = Path(__file__).resolve().parents[2]

# Words that indicate a closing tactic. Only used by the *simulation* backend.
CORE_VALID_TACTICS = {
    "omega", "simp", "simp_all", "decide", "rfl", "exact", "apply", "constructor",
    "intro", "intros", "have", "cases", "rcases", "obtain", "left", "right",
    "assumption", "trivial", "refine", "contradiction", "exfalso", "use", "linarith",
}

_CACHE_MAX = 512
_RESULT_CACHE: "OrderedDict[str, VerificationResult]" = OrderedDict()


@dataclass
class VerificationResult:
    """Outcome of anti-cheat sanitisation, statement binding and Lean kernel checking."""

    valid: bool
    backend: str  # "lean4_cli" | "deterministic_sim" | "anti_cheat_sanitizer" | "statement_check"
    compile_ms: float
    theorem_name: str
    ast_hash: str  # alpha-normalised proof fingerprint (used for duplicate detection)
    token_length: int
    tactic_steps: int
    axioms_used: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    kernel_checked: bool = False  # True only when the real Lean kernel accepted the proof
    failure_kind: str = ""  # "", sanitizer, structure, statement, compile, timeout, axiom, audit
    lean_version: Optional[str] = None
    source_sha256: str = ""  # hash of the exact Lean source that was checked
    notes: List[str] = field(default_factory=list)
    assurance: str = "not_checked"  # lean4_kernel | deterministic_simulation | rejected_before_kernel
    note: str = ""  # one-line, human readable statement of what was (not) checked


def pinned_toolchain() -> str:
    """Toolchain every validator must use (read from the repository's ``lean-toolchain``)."""
    pin_file = _REPO_ROOT / "lean-toolchain"
    try:
        value = pin_file.read_text(encoding="utf-8").strip()
        return value or DEFAULT_LEAN_TOOLCHAIN
    except OSError:
        return DEFAULT_LEAN_TOOLCHAIN


def detect_lean_binary() -> Optional[str]:
    """Locate ``lean``: ``AXIOMNET_LEAN_BIN`` env var, then PATH, then the default elan dir."""
    override = os.getenv("AXIOMNET_LEAN_BIN", "").strip()
    if override:
        return override if os.path.isfile(override) else None
    direct = shutil.which("lean")
    if direct:
        return direct
    for candidate in ("~/.elan/bin/lean", "~/.elan/bin/lean.exe"):
        path = os.path.expanduser(candidate)
        if os.path.isfile(path):
            return path
    return None


# Backwards-compatible alias (older imports used the private name).
_detect_lean_binary = detect_lean_binary


@lru_cache(maxsize=8)
def lean_version(lean_bin: str) -> Optional[str]:
    """Return the first line of ``lean --version`` (cached per binary)."""
    try:
        proc = subprocess.run(
            [lean_bin, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    text = (proc.stdout or proc.stderr or "").strip()
    return text.splitlines()[0] if text else None


def lean_status() -> Dict[str, object]:
    """Describe the verification backend that ``verify_lean_submission`` will use."""
    lean_bin = detect_lean_binary()
    version = lean_version(lean_bin) if lean_bin else None
    pin = pinned_toolchain()
    pin_version = pin.rsplit(":", 1)[-1].lstrip("v")
    return {
        "available": bool(lean_bin),
        "binary": lean_bin,
        "version": version,
        "pinned_toolchain": pin,
        "matches_pin": bool(version and f"version {pin_version}" in version),
        "backend": "lean4_cli" if lean_bin else "deterministic_sim",
        "kernel_checked": bool(lean_bin),
    }


def _assemble_source(proof_code: str, expected_statement: Optional[str]) -> Tuple[Optional[str], str, str, List[str], List[str]]:
    """
    Build the exact Lean source the kernel will check.

    Returns ``(source, theorem_name, failure_kind, problems, notes)``; ``source`` is None
    when the submission must be rejected before compilation.
    """
    notes: List[str] = []
    parts = split_proof(proof_code)
    if not parts.ok:
        return None, parts.theorem_name, "structure", parts.problems, notes

    if not expected_statement:
        source = f"{parts.header.strip()} := by{parts.body}"
        return source, parts.theorem_name, "", [], notes

    challenge = split_proof(expected_statement)
    challenge_header = challenge.header.strip() if challenge.header.strip() else expected_statement.strip()
    if not statements_match(proof_code, expected_statement):
        return (
            None,
            challenge.theorem_name,
            "statement",
            ["Theorem statement differs from the validator's challenge (statement substitution)"],
            notes,
        )
    if parts.theorem_name != challenge.theorem_name:
        return (
            None,
            challenge.theorem_name,
            "statement",
            [f"Theorem name mismatch: expected `{challenge.theorem_name}`, got `{parts.theorem_name}`"],
            notes,
        )
    if " ".join(parts.header.split()) != " ".join(challenge.header.split()):
        notes.append("Submission header differs only by local names; validator compiled its own statement")
    source = f"{challenge_header} := by{parts.body}"
    return source, challenge.theorem_name, "", [], notes


def _parse_axiom_audit(output: str, theorem_name: str) -> Optional[List[str]]:
    """
    Parse the *last* ``#print axioms`` message for ``theorem_name``.

    Returns None when the audit line is missing (e.g. ``#exit``), which callers treat as
    a failure. Using the last match means earlier, miner-controlled messages can't spoof it.
    """
    name = re.escape(theorem_name)
    pattern = re.compile(
        rf"'{name}'\s+(?:depends on axioms:\s*\[([^\]]*)\]|does not depend on any axioms)"
    )
    matches = list(pattern.finditer(output))
    if not matches:
        return None
    raw = matches[-1].group(1)
    if raw is None:
        return []
    return [ax.strip() for ax in raw.replace("\n", " ").split(",") if ax.strip()]


def _run_real_lean_cli(
    lean_bin: str,
    source: str,
    theorem_name: str,
    timeout_ms: int,
) -> Tuple[bool, float, List[str], List[str], str]:
    """Run ``lean --trust=0`` on ``source`` + axiom audit in an isolated temp directory."""
    audit_source = f"{source.rstrip()}\n\n#print axioms {theorem_name}\n"
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="axiomnet-") as tmp_dir:
        path = os.path.join(tmp_dir, "AxiomNetSubmission.lean")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(audit_source)
        try:
            proc = subprocess.run(
                [lean_bin, "--trust=0", path],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(1.0, timeout_ms / 1000.0),
                cwd=tmp_dir,
            )
        except subprocess.TimeoutExpired:
            elapsed = (time.perf_counter() - start) * 1000.0
            return False, elapsed, [], [f"Lean exceeded the {timeout_ms} ms compile budget"], "timeout"
        except OSError as exc:
            elapsed = (time.perf_counter() - start) * 1000.0
            return False, elapsed, [], [f"Could not start Lean: {exc}"], "audit"
        elapsed = (time.perf_counter() - start) * 1000.0
        combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".replace(path, "<submission>")

    if proc.returncode != 0 or re.search(r":\d+:\d+:\s*error", combined):
        message = combined.strip() or f"Lean exited with code {proc.returncode}"
        return False, elapsed, [], [message[:1500]], "compile"
    if "declaration uses 'sorry'" in combined:
        return False, elapsed, ["sorryAx"], ["Kernel reported `declaration uses 'sorry'`"], "axiom"

    axioms = _parse_axiom_audit(combined, theorem_name)
    if axioms is None:
        return False, elapsed, [], ["Axiom audit output missing (proof skipped `#print axioms`)"], "audit"
    if "sorryAx" in axioms:
        return False, elapsed, axioms, ["Kernel axiom audit detected `sorryAx`"], "axiom"
    disallowed = [ax for ax in axioms if ax not in STANDARD_LEAN_AXIOMS]
    if disallowed:
        return False, elapsed, axioms, [f"Non-standard axioms forbidden: {', '.join(disallowed)}"], "axiom"
    return True, elapsed, axioms, [], ""


def _run_deterministic_fallback(
    source: str,
    timeout_ms: int,
    token_count: int,
) -> Tuple[bool, float, List[str], List[str], str]:
    """
    Simulation used only when ``lean`` is not installed.

    It re-checks structure and looks for a closing tactic, but it can NOT decide whether
    the tactics actually prove the goal. Results are labelled ``kernel_checked=False``.
    """
    start = time.perf_counter()
    body = split_proof(source).body
    words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_']*", body))
    if not (words & CORE_VALID_TACTICS):
        return False, (time.perf_counter() - start) * 1000.0, [], [
            "Tactic block contains no recognised closing Lean 4 tactic"
        ], "compile"
    if "invalid_proof_marker" in body or "fail" in words:
        return False, (time.perf_counter() - start) * 1000.0, [], ["Tactic execution failed to close the goal"], "compile"

    sim_ms = min(float(timeout_ms) + 50.0, 12.0 + token_count * 0.45)
    if sim_ms > timeout_ms:
        return False, sim_ms, [], [f"Compilation exceeded time budget ({timeout_ms} ms)"], "timeout"
    return True, max(sim_ms, (time.perf_counter() - start) * 1000.0), [], [], ""


def _cache_get(key: str) -> Optional[VerificationResult]:
    hit = _RESULT_CACHE.get(key)
    if hit is not None:
        _RESULT_CACHE.move_to_end(key)
    return hit


def _cache_put(key: str, value: VerificationResult) -> None:
    _RESULT_CACHE[key] = value
    _RESULT_CACHE.move_to_end(key)
    while len(_RESULT_CACHE) > _CACHE_MAX:
        _RESULT_CACHE.popitem(last=False)


def clear_verification_cache() -> None:
    _RESULT_CACHE.clear()


def verify_lean_submission(
    proof_code: str,
    expected_statement: Optional[str] = None,
    max_compile_ms: int = 10000,
    prefer_cli: bool = True,
) -> VerificationResult:
    """
    Run AxiomNet's zero-trust verification pipeline on one submission.

    ``expected_statement`` is the validator's challenge. When given, the proof body is
    re-attached to that statement before compiling, so statement substitution fails.
    """
    max_compile_ms = int(min(60000, max(500, max_compile_ms)))
    metrics = extract_tactic_metrics(proof_code)
    fingerprint = proof_fingerprint(proof_code)
    base = dict(
        theorem_name=split_proof(expected_statement or proof_code).theorem_name,
        ast_hash=fingerprint,
        token_length=metrics["normalized_token_count"],
        tactic_steps=metrics["tactic_step_count"],
    )

    sanitized = sanitize_lean_submission(proof_code)
    if not sanitized.passed:
        return VerificationResult(
            valid=False, backend="anti_cheat_sanitizer", compile_ms=0.0,
            errors=sanitized.violations, failure_kind="sanitizer",
            assurance="rejected_before_kernel", note=SANITIZER_NOTE, **base,
        )

    source, theorem_name, failure_kind, problems, notes = _assemble_source(proof_code, expected_statement)
    base["theorem_name"] = theorem_name
    if source is None:
        return VerificationResult(
            valid=False, backend="statement_check", compile_ms=0.0,
            errors=problems, failure_kind=failure_kind, notes=notes,
            assurance="rejected_before_kernel", note=STATEMENT_NOTE, **base,
        )
    source_sha = hashlib.sha256(source.encode("utf-8")).hexdigest()

    lean_bin = detect_lean_binary() if prefer_cli else None
    if prefer_cli and not lean_bin and os.getenv("AXIOMNET_REQUIRE_LEAN_CLI", "").strip() == "1":
        raise RuntimeError("AXIOMNET_REQUIRE_LEAN_CLI=1 is set, but no `lean` binary was found.")

    if lean_bin:
        version = lean_version(lean_bin)
        key = hashlib.sha256(f"{lean_bin}|{version}|{max_compile_ms}|{source}".encode("utf-8")).hexdigest()
        cached = _cache_get(key)
        if cached is not None:
            return replace(
                cached,
                ast_hash=fingerprint,
                token_length=base["token_length"],
                tactic_steps=base["tactic_steps"],
                notes=notes + ["Kernel result reused from cache (identical source)"],
            )
        valid, compile_ms, axioms, errors, kind = _run_real_lean_cli(
            lean_bin, source, theorem_name, max_compile_ms
        )
        result = VerificationResult(
            valid=valid, backend="lean4_cli", compile_ms=round(compile_ms, 2),
            axioms_used=axioms, errors=errors, kernel_checked=valid, failure_kind=kind,
            lean_version=version, source_sha256=source_sha, notes=notes,
            assurance="lean4_kernel", note=KERNEL_NOTE if valid else f"Lean kernel rejected the proof ({kind}).",
            **base,
        )
        if kind not in ("timeout", "audit") or valid:
            _cache_put(key, result)
        return result

    valid, compile_ms, axioms, errors, kind = _run_deterministic_fallback(
        source, max_compile_ms, base["token_length"]
    )
    return VerificationResult(
        valid=valid, backend="deterministic_sim", compile_ms=round(compile_ms, 2),
        axioms_used=axioms, errors=errors, kernel_checked=False, failure_kind=kind,
        source_sha256=source_sha,
        notes=notes + ["SIMULATION: Lean is not installed, the proof was NOT kernel-checked"],
        assurance="deterministic_simulation", note=SIMULATION_NOTE,
        **base,
    )
