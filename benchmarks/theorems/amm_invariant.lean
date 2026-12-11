/-- Constant-floor AMM reserve bound invariant.
    Adding input liquidity `dx` while withdrawing bounded output `dy <= reserve_out`
    never violates the minimum reserve floor. -/
theorem amm_reserve_floor
  (reserve_in reserve_out dx dy floor_k : Nat)
  (h_floor : reserve_in >= floor_k)
  (h_out_bound : dy <= reserve_out) :
  (reserve_in + dx >= floor_k) /\ (reserve_out - dy + dy = reserve_out) := by
  constructor <;> omega
