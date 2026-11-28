# Lean 4 Problem: `erdos_41`

- **Split:** `open`
- **Mode:** `prove_or_disprove`
- **Target Declaration:** `erdos_41`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/41.lean)

## Informal Statement

If an infinite set A ⊂ ℕ has all triple sums a_i + a_j + a_k distinct, must liminf |A ∩ [1, N]| / N^(1/3) = 0?

## Provenance & Checked Scope

Verbatim standalone Mathlib extraction of ErdosProblems/41.lean (`erdos_41`).

## Statement-Fidelity & Mathlib Junk-Value Lint

- Division-by-zero junk-value risk: `/` appears without an explicit `≠ 0` or `0 <` denominator guard (`x / 0 = 0` in Mathlib).
- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
- Vacuous-truth check: hypotheses `(h... : ...)` present without a `witness_sanity` satisfiability lemma.
