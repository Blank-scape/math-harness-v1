import Mathlib

/-- Multi-step induction calibration target: sum of first n odd numbers equals n^2. -/
theorem cal_sum_first_n_odds (n : ℕ) :
    (∑ i ∈ Finset.range n, (2 * i + 1)) = n ^ 2 := by
  induction' n with n ih
  · simp
  · rw [Finset.sum_range_succ, ih]
    ring
