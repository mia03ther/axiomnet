/-- Cross-chain bridge replay protection invariant.
    Strictly incrementing nonce guarantees the new nonce exceeds and never equals previous nonce. -/
theorem bridge_nonce_replay_guard
  (prev_nonce next_nonce : Nat)
  (h_inc : next_nonce = prev_nonce + 1) :
  (next_nonce > prev_nonce) /\ (next_nonce ≠ prev_nonce) := by
  constructor <;> omega
