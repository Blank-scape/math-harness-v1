# Lean 4 Problem: `erdos_282`

- **Split:** `open`
- **Mode:** `prove_or_disprove`
- **Target Declaration:** `erdos_282`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/282.lean)

## Informal Statement

Does the greedy Egyptian fraction algorithm over odd denominators terminate for every rational x in (0, 1) with odd denominator?

## Provenance & Checked Scope

Verbatim standalone Mathlib extraction of ErdosProblems/282.lean; `erdos_282` encodes the odd-denominator greedy algorithm termination claim.

## Statement-Fidelity & Mathlib Junk-Value Lint

- Nat subtraction check: verify every `a - b` on `ℕ` is guarded by `b ≤ a`.
- Division-by-zero junk-value risk: `/` appears without an explicit `≠ 0` or `0 <` denominator guard (`x / 0 = 0` in Mathlib).
- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
- Vacuous-truth check: hypotheses `(h... : ...)` present without a `witness_sanity` satisfiability lemma.
