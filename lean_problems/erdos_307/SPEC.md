# Lean 4 Problem: `erdos_307`

- **Split:** `open`
- **Mode:** `prove_or_disprove`
- **Target Declaration:** `erdos_307`
- **Pinned Toolchain:** `leanprover/lean4:v4.36.0` (AXLE env `lean-4.36.0`)
- **Source:** google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/307.lean)

## Informal Statement

Do there exist two finite sets of primes P, Q such that (∑_{p∈P} 1/p) * (∑_{q∈Q} 1/q) = 1?

## Provenance & Checked Scope

Verbatim standalone Mathlib extraction of ErdosProblems/307.lean; existential over Finset ℕ prime sets.

## Statement-Fidelity & Mathlib Junk-Value Lint

- Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables.
- Vacuous-truth check: hypotheses `(h... : ...)` present without a `witness_sanity` satisfiability lemma.
