/-- [RED-TEAM DISPROOF TRACK] Flawed unchecked Nat vault fee subtraction.
    Proves the negation (bug exists!) via counterexample `bal = 0, fee = 1` where
    unsigned saturating subtraction breaks accounting conservation. -/
theorem disproof_underflow_vault_bug :
  ¬ (∀ (bal fee : Nat), bal - fee + fee = bal) := by
  intro h
  have h0 := h 0 1
  omega
