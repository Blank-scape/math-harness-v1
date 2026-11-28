import Mathlib

/-- Calibration target: there exist arbitrarily large primes congruent to 3 mod 4. -/
theorem cal_infinitely_many_primes_3mod4 (N : ℕ) :
    ∃ p : ℕ, N ≤ p ∧ Nat.Prime p ∧ p % 4 = 3 := by
  sorry
