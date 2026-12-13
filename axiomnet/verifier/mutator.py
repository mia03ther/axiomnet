"""Per-epoch challenge mutation: every task statement is unique and unpredictable.

The mutation is truth-preserving by construction:

* the theorem is renamed ``<name>_ep<epoch>_<tag>``;
* two binders are inserted right after the name: a fresh ``epoch_nonce_<tag> : Nat`` and an
  unused guard hypothesis ``h_epoch_guard : epoch_nonce_<tag> >= k``.

Adding an unused hypothesis can only make a theorem easier, so every honest proof of the
base theorem still works. What the mutation buys:

* answer caches keyed on statement text never hit and nothing can be pre-committed;
* with a *secret* per-epoch salt (live validators use ``secrets.token_hex``) miners can't
  predict the statement, the task id or the theorem name before the challenge arrives.

It does NOT make the proof obligation itself harder: for the small public benchmark set a
miner can still memorise tactic bodies. That is why rewards go to the *shortest* proof,
committed first, and why the roadmap adds generated obligations (see docs).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class MutatedTheorem:
    """A mutated theorem variant for one epoch."""

    base_id: str
    mutated_name: str
    epoch: int
    seed_offset: int
    lean_statement: str
    signature_hash: str


_THEOREM_RE = re.compile(r"\btheorem\s+([A-Za-z_][A-Za-z0-9_']*)")


def _first_theorem_outside_comments(source: str) -> "re.Match[str] | None":
    """Find the `theorem NAME` keyword that is not inside a (doc) comment."""
    for match in _THEOREM_RE.finditer(source):
        prefix = source[: match.start()]
        if prefix.count("/-") > prefix.count("-/"):
            continue  # inside a block / doc comment
        line_start = prefix.rfind("\n") + 1
        if "--" in source[line_start: match.start()]:
            continue  # inside a line comment
        return match
    return None


def mutate_theorem(
    base_id: str,
    lean_statement: str,
    epoch: int,
    hotkey_salt: str = "validator-epoch",
) -> MutatedTheorem:
    """
    Generate an epoch-unique, truth-preserving variant of a Lean 4 theorem statement.

    ``hotkey_salt`` makes the variant unpredictable; demos and tests use a fixed salt so
    results are reproducible, live validators pass a fresh random secret every epoch.
    """
    seed_digest = hashlib.sha256(f"{base_id}:{epoch}:{hotkey_salt}".encode("utf-8")).hexdigest()
    seed_offset = (int(seed_digest[:8], 16) % 97) + 3
    tag = seed_digest[:6]

    match = _first_theorem_outside_comments(lean_statement)
    orig_name = match.group(1) if match else base_id
    mutated_name = f"{orig_name}_ep{epoch}_{tag}"
    mutated = lean_statement

    if match:
        guard = (
            f"theorem {mutated_name}\n"
            f"  (epoch_nonce_{tag} : Nat)\n"
            f"  (h_epoch_guard : epoch_nonce_{tag} >= {seed_offset})"
        )
        mutated = lean_statement[: match.start()] + guard + lean_statement[match.end():]

    sig_hash = hashlib.sha256(mutated.encode("utf-8")).hexdigest()[:16]
    return MutatedTheorem(
        base_id=base_id,
        mutated_name=mutated_name,
        epoch=epoch,
        seed_offset=seed_offset,
        lean_statement=mutated,
        signature_hash=sig_hash,
    )
