# Lean 4 Problem: `cal_infinitely_many_primes_3mod4`

- **Split:** `calibration`
- **Mode:** `prove`
- **Target Declaration:** `cal_infinitely_many_primes_3mod4`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** Classic Euclid-style number theory (multi-step Nat.minFac / mod 4 parity)

## Informal Statement

For every natural number N, there exists a prime p >= N with p ≡ 3 (mod 4).

## Provenance & Checked Scope

Statement.lean directly encodes the universal claim over ℕ with exact modular arithmetic.

## Statement-Fidelity & Mathlib Junk-Value Lint

- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
