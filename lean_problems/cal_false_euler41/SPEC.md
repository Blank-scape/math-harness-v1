# Lean 4 Problem: `cal_false_euler41`

- **Split:** `calibration`
- **Mode:** `disprove`
- **Target Declaration:** `cal_false_euler41`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** Deliberate false conjecture calibration (Euler polynomial n^2 + n + 41)

## Informal Statement

False claim: for every n : ℕ, n^2 + n + 41 is prime (fails at n = 40).

## Provenance & Checked Scope

Statement.lean encodes ∀ n : ℕ, Nat.Prime (n * n + n + 41); intended to test certified falsification.

## Statement-Fidelity & Mathlib Junk-Value Lint

- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
