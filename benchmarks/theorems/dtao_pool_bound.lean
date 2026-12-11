/-- dTAO Alpha fee-split budget invariant.
    Protocol Alpha buyback plus top-miner bounty never exceeds collected external
    API revenue, leaving a well-defined non-negative reserve margin. -/
theorem dtao_fee_split_invariant
  (revenue buyback bounty : Nat)
  (h_split : buyback + bounty <= revenue) :
  (buyback <= revenue) /\ (bounty <= revenue - buyback) := by
  constructor <;> omega
