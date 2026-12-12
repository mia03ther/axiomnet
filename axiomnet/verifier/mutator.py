"""Parametric Isomorphic Theorem Mutator to prevent benchmark memorization."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class MutatedTheorem:
    """A deterministically mutated theorem variant for an epoch."""

    base_id: str
    mutated_name: str
    epoch: int
    seed_offset: int
    lean_statement: str
    signature_hash: str


def _inject_epoch_guard(source: str, tag: str, seed_offset: int) -> str:
    """Insert an epoch nonce hypothesis without changing the proof goal.

    Theorems with binders use the final ``) :`` before the goal. Red-team
    disproofs are declared as ``theorem name :`` and need the same guard so
    a memorized statement from another epoch does not match.
    """
    if "(h_epoch_guard :" in source:
        return source
    guard_lines = (
        f")\n  (epoch_nonce_{tag} : Nat)\n"
        f"  (h_epoch_guard : epoch_nonce_{tag} >= {seed_offset}) :\n"
    )
    updated, count = re.subn(r"\)\s*:\s*\n", guard_lines, source, count=1)
    if count:
        return updated
    updated, count = re.subn(
        r"(\btheorem\s+[A-Za-z_][A-Za-z0-9_']*)\s*:\s*\n",
        lambda match: (
            f"{match.group(1)}\n"
            f"  (epoch_nonce_{tag} : Nat)\n"
            f"  (h_epoch_guard : epoch_nonce_{tag} >= {seed_offset}) :\n"
        ),
        source,
        count=1,
    )
    return updated if count else source


def mutate_theorem(
    base_id: str,
    lean_statement: str,
    epoch: int,
    hotkey_salt: str = "validator-epoch",
) -> MutatedTheorem:
    """
    Generate an isomorphic, epoch-unique variant of a Lean 4 theorem.

    Applies deterministic identifier suffixing and a non-trivial numeric offset / bound
    guard so miners cannot return memorized static proofs from public repositories.
    """
    seed_digest = hashlib.sha256(f"{base_id}:{epoch}:{hotkey_salt}".encode("utf-8")).hexdigest()
    seed_offset = (int(seed_digest[:8], 16) % 97) + 3
    tag = seed_digest[:6]

    mutated = lean_statement
    theorem_match = re.search(r"\btheorem\s+([A-Za-z_][A-Za-z0-9_']*)", mutated)
    orig_name = theorem_match.group(1) if theorem_match else base_id
    mutated_name = f"{orig_name}_ep{epoch}_{tag}"

    if theorem_match:
        mutated = re.sub(
            rf"\btheorem\s+{re.escape(orig_name)}\b",
            f"theorem {mutated_name}",
            mutated,
            count=1,
        )

    mutated = _inject_epoch_guard(mutated, tag=tag, seed_offset=seed_offset)

    sig_hash = hashlib.sha256(mutated.encode("utf-8")).hexdigest()[:16]
    return MutatedTheorem(
        base_id=base_id,
        mutated_name=mutated_name,
        epoch=epoch,
        seed_offset=seed_offset,
        lean_statement=mutated,
        signature_hash=sig_hash,
    )
