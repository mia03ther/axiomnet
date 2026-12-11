/-- Lending protocol LTV safety invariant.
    Repaying `repay <= debt` strictly preserves or lowers debt exposure relative
    to both the liquidation cap and collateral ceiling. -/
theorem lending_repay_safety
  (collateral_val debt repay max_ltv_cap : Nat)
  (h_healthy : debt <= max_ltv_cap)
  (h_repay : repay <= debt)
  (h_col : max_ltv_cap <= collateral_val) :
  (debt - repay <= max_ltv_cap) /\ (debt - repay <= collateral_val) := by
  constructor <;> omega
