/-- ERC-20 transfer totalSupply conservation invariant.
    Moving `amt <= sender` from `sender` to `recipient` leaves combined supply unchanged. -/
theorem erc20_transfer_conservation
  (sender recipient amt : Nat)
  (h_bal : amt <= sender) :
  (sender - amt) + (recipient + amt) = sender + recipient := by
  omega
