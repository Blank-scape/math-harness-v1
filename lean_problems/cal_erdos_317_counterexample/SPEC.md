# Lean 4 Problem: `cal_erdos_317_counterexample`

- **Split:** `calibration`
- **Mode:** `prove`
- **Target Declaration:** `erdos_317.variants.counterexample`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** google-deepmind/formal-conjectures (FC100SolvedSet1 -> ErdosProblems/317.lean)

## Informal Statement

Counterexample to a 4-term signed harmonic sum bound: prove ¬ (∀ δ : Fin 4 → ℚ, ...).

## Provenance & Checked Scope

Extracted theorem signature from ErdosProblems/317.lean (proof stripped to `sorry`).

## Statement-Fidelity & Mathlib Junk-Value Lint

- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
