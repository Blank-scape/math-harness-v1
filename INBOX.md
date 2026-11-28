# Daily Steering Inbox (Phase 2 — Lean 4.36.0 Prover & Disprover)

- **Updated (UTC):** 2026-11-28T12:09:02Z
- **Leanstral Status:** `labs-leanstral-1-5-1 retired/unavailable on account (51 active models); using 8-key Gemini router`
- **API Usage:** 29/55 calls | in=40616 out=22079 cached=0 | cache_cliff_warnings=0

## Scoreboard
| Problem | Split | State | Open Sorries | Signal |
|---|---|---|---:|---:|
| `cal_erdos_317_counterexample` | calibration | **PAUSED_YELLOW** | 21 | 25.5 |
| `cal_false_euler41` | calibration | **OPEN** | - | 50.0 |
| `cal_infinitely_many_primes_3mod4` | calibration | **PAUSED_YELLOW** | - | 25.0 |
| `cal_sum_first_n_odds` | calibration | **PROVED_VERIFIED** | 0 | 1000.0 |
| `erdos_1002` | open | **OPEN** | - | 50.0 |
| `erdos_1093` | open | **OPEN** | - | 50.0 |
| `erdos_282` | open | **OPEN** | - | 50.0 |
| `erdos_288` | open | **OPEN** | - | 50.0 |
| `erdos_307` | open | **OPEN** | - | 50.0 |
| `erdos_41` | open | **OPEN** | - | 50.0 |

## Green — Verified Lean Proofs & Kernel Disproofs
- `cal_sum_first_n_odds` -> **PROVED_VERIFIED** (receipt `66fb2eb330c36287`, checked scope: `lean_guard.py` + AXLE `verify_proof` on `lean-4.36.0`; see `lean_problems/cal_sum_first_n_odds/Proof.lean` & `EXPLANATION.md`).

## Yellow — Paused Lanes (Needs 1-Sentence Hint in `STEER.md`)
- `cal_erdos_317_counterexample` paused (flat/stagnant; open_sorries=21). Goal: `Line 29: ⊢ ¬∀ (δ : Fin 4 → ℚ), |       δ '' Set.univ ⊆ {-1, 0, 1} → |∑ k, δ k / (↑↑k + 1)| ≠ 0 → |∑ k, δ k / (↑↑k + 1)| > 1 / ↑((Finset.Icc 1 4).lcm id) | Line 30: h : |   ∀ (δ : Fin 4 → ℚ), |     δ '' Set.univ ⊆ {-1, 0,` — Add a 1-sentence hint in `STEER.md`.
- `cal_infinitely_many_primes_3mod4` paused (flat/stagnant; open_sorries=None). Goal: `` — Add a 1-sentence hint in `STEER.md`.

## Red / Active Open Lanes
- `cal_false_euler41` still `OPEN` (open_sorries=None, stagnant=0).
- `erdos_1002` still `OPEN` (open_sorries=None, stagnant=0).
- `erdos_1093` still `OPEN` (open_sorries=None, stagnant=0).
- `erdos_282` still `OPEN` (open_sorries=None, stagnant=0).
- `erdos_288` still `OPEN` (open_sorries=None, stagnant=0).
- `erdos_307` still `OPEN` (open_sorries=None, stagnant=0).
- `erdos_41` still `OPEN` (open_sorries=None, stagnant=0).

## Successive Halving Log
- Calibration verification executed via `test_lean_harness.py`.

## Ready-to-Paste Blind Audit Prompt (Fresh Gemini App Account)
```text
You are a zero-history, maximally skeptical Lean 4.36.0 & Mathlib auditor.
Default verdict: REJECT unless every single requirement below holds with 100% certainty:
1. Check that the target theorem signature matches the original informal claim (no vacuous hypotheses, no `Nat.sub` truncation, no `x / 0 = 0`, no weakened conclusion).
2. Confirm ZERO `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, `@[implemented_by]`, `@[extern]`, `local notation`, or debug options appear anywhere.
3. Verify the proof or disproof is mathematically sound and uses only standard Lean axioms (`propext`, `Classical.choice`, `Quot.sound`).
Reply strictly with: VERDICT: ACCEPT or VERDICT: REJECT + exact line/reason.
```
