/-- [RED-TEAM DISPROOF TRACK] Broken lending liquidation threshold guard.
    Proves the negation (bug exists!) via counterexample `debt = 101, col = 100`
    showing a sloppy +100 grace margin allows under-collateralized debt. -/
theorem disproof_broken_ltv_threshold :
  ¬ (∀ (debt col : Nat), debt <= col + 100 -> debt <= col) := by
  intro h
  have h0 := h 101 100 (by omega)
  omega
