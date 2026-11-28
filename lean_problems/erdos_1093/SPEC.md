# Lean 4 Problem: `erdos_1093`

- **Split:** `open`
- **Mode:** `prove_or_disprove`
- **Target Declaration:** `erdos_1093.parts.i`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/1093.lean)

## Informal Statement

Are there only finitely many pairs (n, k) with binomial deficiency > 1?

## Provenance & Checked Scope

Verbatim standalone Mathlib extraction of ErdosProblems/1093.lean (`erdos_1093.parts.i`).

## Statement-Fidelity & Mathlib Junk-Value Lint

- Nat subtraction check: verify every `a - b` on `ℕ` is guarded by `b ≤ a`.
- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
