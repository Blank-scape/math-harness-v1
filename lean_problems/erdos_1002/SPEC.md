# Lean 4 Problem: `erdos_1002`

- **Split:** `open`
- **Mode:** `prove_or_disprove`
- **Target Declaration:** `erdos_1002`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/1002.lean)

## Informal Statement

Does the normalized sum (1/log n) ∑_{k=1}^n (1/2 - {α k}) admit an asymptotic distribution function?

## Provenance & Checked Scope

Verbatim standalone Mathlib extraction of ErdosProblems/1002.lean.

## Statement-Fidelity & Mathlib Junk-Value Lint

- Nat subtraction check: verify every `a - b` on `ℕ` is guarded by `b ≤ a`.
- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
