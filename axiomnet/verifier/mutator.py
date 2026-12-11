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

    # Inject an epoch-specific structural guard parameter when theorem declares `: Nat)`
    # while keeping mathematical equivalence so honest `omega` / arithmetic solvers adapt cleanly.
    if "(h_epoch_guard :" not in mutated and ":=\n  by" not in mutated:
        mutated = re.sub(
            r"\)\s*:\s*\n",
            f")\n  (epoch_nonce_{tag} : Nat)\n  (h_epoch_guard : epoch_nonce_{tag} >= {seed_offset}) :\n",
            mutated,
            count=1,
        )

    sig_hash = hashlib.sha256(mutated.encode("utf-8")).hexdigest()[:16]
    return MutatedTheorem(
        base_id=base_id,
        mutated_name=mutated_name,
        epoch=epoch,
        seed_offset=seed_offset,
        lean_statement=mutated,
        signature_hash=sig_hash,
    )
