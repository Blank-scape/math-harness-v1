# Daily Steering Inbox (Phase 2 — Lean 4.36.0 Prover & Disprover)

- **Updated (UTC):** 2026-12-01T08:19:13Z
- **Leanstral Status:** `labs-leanstral-1-5-1 retired/unavailable (51 active models); 8-key Gemini primary + magistral-medium-latest fallback`
- **API Usage:** 14/20 calls | in=23351 out=8283 cached=0 | cache_cliff_warnings=0

## Scoreboard
| Problem | Split | State | Open Sorries | Signal |
|---|---|---|---:|---:|
| `erdos_1002` | open | **OPEN** | 9 | 51.1 |
| `erdos_1093` | open | **PAUSED_YELLOW** | 4 | 27.5 |
| `erdos_282` | open | **OPEN** | - | 50.0 |
| `erdos_288` | open | **OPEN** | - | 50.0 |
| `erdos_307` | open | **OPEN** | - | 50.0 |
| `erdos_41` | open | **OPEN** | 8 | 51.2 |

## Green — Verified Lean Proofs & Kernel Disproofs
- No new proofs or disproofs verified yet.

## Yellow — Paused Lanes (Needs 1-Sentence Hint in `STEER.md`)
- `erdos_1093` paused (flat/stagnant; open_sorries=4). Goal: `Line 52: ⊢ {x | |       let k := x.1; |       let n := x.2; |       2 * k ≤ n ∧ Erdos1093.deficiency n k = 1 ∧ ∀ (p : ℕ), Nat.Prime p → p ∣ n.choose k → k < p}.Infinite | Line 53: ⊢ {x | |       let k := x.1; |       let` — Add a 1-sentence hint in `STEER.md`.

## Red / Active Open Lanes
- `erdos_1002` still `OPEN` (open_sorries=9, stagnant=1).
- `erdos_282` still `OPEN` (open_sorries=None, stagnant=1).
- `erdos_288` still `OPEN` (open_sorries=None, stagnant=1).
- `erdos_307` still `OPEN` (open_sorries=None, stagnant=1).
- `erdos_41` still `OPEN` (open_sorries=8, stagnant=0).

## Successive Halving Log
- **Rung 1 (Probe)** `erdos_1002`: `OPEN` (rounds=1, sorries=8, signal=51.2)
- **Rung 1 (Probe)** `erdos_1093`: `OPEN` (rounds=1, sorries=2, signal=55.0)
- **Rung 1 (Probe)** `erdos_282`: `OPEN` (rounds=1, sorries=None, signal=50.0)
- **Rung 1 (Probe)** `erdos_288`: `OPEN` (rounds=1, sorries=None, signal=50.0)
- **Rung 1 (Probe)** `erdos_307`: `OPEN` (rounds=1, sorries=None, signal=50.0)
- **Rung 1 (Probe)** `erdos_41`: `OPEN` (rounds=1, sorries=8, signal=51.2)
- **Rung 2 (Promoted)** `erdos_1093`: `OPEN` (rounds=2, sorries=1, signal=60.0)
- **Rung 2 (Promoted)** `erdos_1002`: `OPEN` (rounds=2, sorries=9, signal=51.1)
- **Rung 3 (Deep Focus)** `erdos_1093`: `PAUSED_YELLOW` (rounds=3, sorries=4, signal=27.5)

## Ready-to-Paste Blind Audit Prompt (Fresh Gemini App Account)
```text
You are a zero-history, maximally skeptical Lean 4.36.0 & Mathlib auditor.
Default verdict: REJECT unless every single requirement below holds with 100% certainty:
1. Check that the target theorem signature matches the original informal claim (no vacuous hypotheses, no `Nat.sub` truncation, no `x / 0 = 0`, no weakened conclusion).
2. Confirm ZERO `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, `@[implemented_by]`, `@[extern]`, `local notation`, or debug options appear anywhere.
3. Verify the proof or disproof is mathematically sound and uses only standard Lean axioms (`propext`, `Classical.choice`, `Quot.sound`).
Reply strictly with: VERDICT: ACCEPT or VERDICT: REJECT + exact line/reason.
```
