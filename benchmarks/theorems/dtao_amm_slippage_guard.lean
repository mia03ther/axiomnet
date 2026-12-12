/-- dTAO Alpha AMM slippage & fee execution guard.
    Enforcing `net_out >= min_out` and `fee <= gross_out` keeps protocol fee deduction within bounds. -/
theorem dtao_amm_slippage_guard
  (gross_out fee min_out : Nat)
  (h_fee : fee <= gross_out)
  (h_slip : gross_out - fee >= min_out) :
  (gross_out >= min_out) /\ (gross_out - fee + fee = gross_out) := by
  constructor <;> omega
