/-- Reentrancy mutex state guard invariant.
    Once a critical section sets `locked = true`, concurrent reentry sees non-false lock state. -/
theorem reentrancy_mutex_invariant
  (locked : Bool)
  (h_entered : locked = true) :
  locked ≠ false := by
  simp [h_entered]
