# Verification Summary: `cal_sum_first_n_odds`

- **Machine-Verified Status:** `PROVED_VERIFIED`
- **Target Declaration:** `cal_sum_first_n_odds`
- **Immutable Receipt SHA-256:** `66fb2eb330c362879fa279676b907a4cc3174b98ccd0b126039191d53a832f2a`
- **Checked Scope:** Verified by `lean_guard.py` pre-kernel anti-cheat scanner (no `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, `local notation`, or debug flags) AND Axiom AXLE `verify_proof` on `lean-4.36.0` + Mathlib.

## Summary (Prose — Unformalized Outside Lean File)

Solved by `gemini-3.5-flash-lite` (medium) and verified cleanly via AXLE `lean-4.36.0`.

## Locked Problem Context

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

