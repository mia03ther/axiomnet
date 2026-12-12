/-- Timelock / drand reveal delay invariant.
    Executing only once `now >= commit_time + delay` guarantees full elapsed wait period. -/
theorem timelock_reveal_delay_guard
  (commit_time delay now : Nat)
  (h_ready : now >= commit_time + delay) :
  (now >= commit_time) /\ (now - commit_time >= delay) := by
  constructor <;> omega
