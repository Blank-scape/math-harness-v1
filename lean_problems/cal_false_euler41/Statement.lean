import Mathlib

/-- Deliberately false calibration target: Euler's prime-generating polynomial fails at n = 40. -/
theorem cal_false_euler41 :
    ∀ n : ℕ, Nat.Prime (n * n + n + 41) := by
  sorry
