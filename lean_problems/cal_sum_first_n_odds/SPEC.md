# Lean 4 Problem: `cal_sum_first_n_odds`

- **Split:** `calibration`
- **Mode:** `prove`
- **Target Declaration:** `cal_sum_first_n_odds`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** Multi-step Finset induction calibration (Finset.sum_range_succ + ring)

## Informal Statement

For all n : ℕ, ∑_{i=0}^{n-1} (2i + 1) = n^2.

## Provenance & Checked Scope

Statement.lean encodes exact Finset.range sum identity over ℕ (requires induction; not closed by simp/omega/grind).

## Statement-Fidelity & Mathlib Junk-Value Lint

- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
