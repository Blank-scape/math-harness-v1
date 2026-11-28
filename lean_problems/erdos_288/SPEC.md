# Lean 4 Problem: `erdos_288`

- **Split:** `open`
- **Mode:** `prove_or_disprove`
- **Target Declaration:** `erdos_288`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/288.lean)

## Informal Statement

Are there only finitely many pairs of intervals I_1, I_2 whose reciprocal sums add to an integer?

## Provenance & Checked Scope

Verbatim standalone Mathlib extraction of ErdosProblems/288.lean; `erdos_288` encodes finiteness over Fin 2 -> ℕ+ × ℕ+.

## Statement-Fidelity & Mathlib Junk-Value Lint

- Polarity trap (atp-checkers): `∃ x, P x → Q x` detected; verify whether `∃ x, P x ∧ Q x` was intended.
- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
