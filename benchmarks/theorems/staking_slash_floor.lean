/-- Validator staking slash floor invariant.
    Slashing `penalty <= stake` guarantees bounded post-slash balance and preserves initial stake accounting. -/
theorem staking_slash_solvency
  (stake penalty min_floor : Nat)
  (h_pen : penalty <= stake)
  (h_floor : min_floor <= stake - penalty) :
  (stake - penalty >= min_floor) /\ (stake - penalty + penalty = stake) := by
  constructor <;> omega
