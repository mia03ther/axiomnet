/-- Bittensor Yuma Consensus clipping invariant.
    Clipping miner weight against consensus median never exceeds either the consensus bound or raw weight. -/
theorem yuma_weight_clip_invariant
  (raw_weight consensus_clip : Nat) :
  (min raw_weight consensus_clip <= consensus_clip) /\ (min raw_weight consensus_clip <= raw_weight) := by
  exact ⟨Nat.min_le_right _ _, Nat.min_le_left _ _⟩
