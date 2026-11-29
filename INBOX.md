# Daily Steering Inbox (Phase 2 — Lean 4.36.0 Prover & Disprover)

- **Updated (UTC):** 2026-11-29T18:54:07Z
- **Leanstral Status:** `labs-leanstral-1-5-1 retired/unavailable (51 active models); 8-key Gemini primary + magistral-medium-latest fallback`
- **API Usage:** 14/20 calls | in=23022 out=9553 cached=0 | cache_cliff_warnings=0

## Scoreboard
| Problem | Split | State | Open Sorries | Signal |
|---|---|---|---:|---:|
| `erdos_1002` | open | **OPEN** | 10 | 51.0 |
| `erdos_1093` | open | **OPEN** | - | 50.0 |
| `erdos_282` | open | **OPEN** | - | 50.0 |
| `erdos_288` | open | **OPEN** | 19 | 50.5 |
| `erdos_307` | open | **OPEN** | 25 | 50.4 |
| `erdos_41` | open | **PAUSED_YELLOW** | 10 | 26.0 |

## Green — Verified Lean Proofs & Kernel Disproofs
- No new proofs or disproofs verified yet.

## Yellow — Paused Lanes (Needs 1-Sentence Hint in `STEER.md`)
- `erdos_41` paused (flat/stagnant; open_sorries=10). Goal: `Line 58: A : Set ℕ | h_triple : Erdos41.NtupleCondition A 3 | h_infinite : A.Infinite | ⊢ Filter.liminf (fun N => ↑(A ∩ Set.Icc 1 N).ncard / ↑N ^ (1 / 3)) Filter.atTop = 0 | Line 59: A : Set ℕ | h_triple : Erdos41.Ntuple` — Add a 1-sentence hint in `STEER.md`.

## Red / Active Open Lanes
- `erdos_1002` still `OPEN` (open_sorries=10, stagnant=0).
- `erdos_1093` still `OPEN` (open_sorries=None, stagnant=2).
- `erdos_282` still `OPEN` (open_sorries=None, stagnant=1).
- `erdos_288` still `OPEN` (open_sorries=19, stagnant=0).
- `erdos_307` still `OPEN` (open_sorries=25, stagnant=0).

## Successive Halving Log
- **Rung 1 (Probe)** `erdos_1002`: `OPEN` (rounds=1, sorries=10, signal=51.0)
- **Rung 1 (Probe)** `erdos_1093`: `OPEN` (rounds=1, sorries=6, signal=51.7)
- **Rung 1 (Probe)** `erdos_282`: `OPEN` (rounds=1, sorries=None, signal=50.0)
- **Rung 1 (Probe)** `erdos_288`: `OPEN` (rounds=1, sorries=19, signal=50.5)
- **Rung 1 (Probe)** `erdos_307`: `OPEN` (rounds=1, sorries=25, signal=50.4)
- **Rung 1 (Probe)** `erdos_41`: `OPEN` (rounds=1, sorries=8, signal=51.2)
- **Rung 2 (Promoted)** `erdos_1093`: `OPEN` (rounds=2, sorries=None, signal=50.0)
- **Rung 2 (Promoted)** `erdos_41`: `OPEN` (rounds=2, sorries=3, signal=53.3)
- **Rung 3 (Deep Focus)** `erdos_41`: `PAUSED_YELLOW` (rounds=3, sorries=10, signal=26.0)

## Ready-to-Paste Blind Audit Prompt (Fresh Gemini App Account)
```text
You are a zero-history, maximally skeptical Lean 4.36.0 & Mathlib auditor.
Default verdict: REJECT unless every single requirement below holds with 100% certainty:
1. Check that the target theorem signature matches the original informal claim (no vacuous hypotheses, no `Nat.sub` truncation, no `x / 0 = 0`, no weakened conclusion).
2. Confirm ZERO `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, `@[implemented_by]`, `@[extern]`, `local notation`, or debug options appear anywhere.
3. Verify the proof or disproof is mathematically sound and uses only standard Lean axioms (`propext`, `Classical.choice`, `Quot.sound`).
Reply strictly with: VERDICT: ACCEPT or VERDICT: REJECT + exact line/reason.
```
