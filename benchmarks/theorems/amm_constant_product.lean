/-- Non-linear AMM constant-product reserve monotonicity invariant.
    If both pool reserves weakly increase (`x0 <= x1` and `y0 <= y1`),
    the invariant product `x * y` strictly cannot decrease. -/
theorem amm_product_monotonicity
  (x0 y0 x1 y1 : Nat)
  (hx : x0 <= x1)
  (hy : y0 <= y1) :
  x0 * y0 <= x1 * y1 := by
  exact Nat.mul_le_mul hx hy
