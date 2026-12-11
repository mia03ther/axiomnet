/-- ERC-4626 Vault withdrawal solvency invariant.
    Withdrawing `amount <= user_bal` when `user_bal <= total_assets` preserves
    non-negative vault liquidity and total asset conservation. -/
theorem erc4626_withdraw_solvency
  (total_assets user_bal amount : Nat)
  (h_bound : user_bal <= total_assets)
  (h_withdraw : amount <= user_bal) :
  (user_bal - amount <= total_assets - amount) /\ (total_assets - amount + amount = total_assets) := by
  constructor <;> omega
