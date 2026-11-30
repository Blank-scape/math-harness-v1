# Daily Steering Inbox (Phase 2 — Lean 4.36.0 Prover & Disprover)

- **Updated (UTC):** 2026-11-30T13:03:37Z
- **Leanstral Status:** `labs-leanstral-1-5-1 retired/unavailable (51 active models); 8-key Gemini primary + magistral-medium-latest fallback`
- **API Usage:** 5/22 calls | in=9172 out=3416 cached=0 | cache_cliff_warnings=0

## Scoreboard
| Problem | Split | State | Open Sorries | Signal |
|---|---|---|---:|---:|
| `erdos_1002` | open | **OPEN** | - | 50.0 |
| `erdos_1093` | open | **OPEN** | - | 50.0 |
| `erdos_282` | open | **OPEN** | - | 50.0 |
| `erdos_288` | open | **OPEN** | 17 | 50.6 |
| `erdos_307` | open | **OPEN** | - | 50.0 |
| `erdos_41` | open | **OPEN** | - | 50.0 |

## Green — Verified Lean Proofs & Kernel Disproofs
- No new proofs or disproofs verified yet.

## Yellow — Paused Lanes (Needs 1-Sentence Hint in `STEER.md`)
- No paused lanes.

## Red / Active Open Lanes
- `erdos_1002` still `OPEN` (open_sorries=None, stagnant=2).
- `erdos_1093` still `OPEN` (open_sorries=None, stagnant=4).
- `erdos_282` still `OPEN` (open_sorries=None, stagnant=1).
- `erdos_288` still `OPEN` (open_sorries=17, stagnant=0).
- `erdos_307` still `OPEN` (open_sorries=None, stagnant=1).
- `erdos_41` still `OPEN` (open_sorries=None, stagnant=1).

## Successive Halving Log
- **Rung 1 (Probe)** `erdos_1002`: `OPEN` (rounds=1, sorries=8, signal=51.2)
- **Rung 1 (Probe)** `erdos_1093`: `OPEN` (rounds=1, sorries=3, signal=53.3)
- **Rung 1 (Probe)** `erdos_282`: `OPEN` (rounds=1, sorries=None, signal=50.0)
- **Rung 1 (Probe)** `erdos_288`: `OPEN` (rounds=1, sorries=17, signal=50.6)
- **Rung 1 (Probe)** `erdos_307`: `OPEN` (rounds=1, sorries=None, signal=50.0)
- **Rung 1 (Probe)** `erdos_41`: `OPEN` (rounds=1, sorries=None, signal=50.0)
- **Rung 2 (Promoted)** `erdos_1093`: `OPEN` (rounds=2, sorries=None, signal=50.0)
- **Rung 2 (Promoted)** `erdos_1002`: `OPEN` (rounds=2, sorries=None, signal=50.0)
- **Rung 3 (Deep Focus)** `erdos_1093`: `OPEN` (rounds=4, sorries=None, signal=50.0)

## Ready-to-Paste Blind Audit Prompt (Fresh Gemini App Account)
```text
You are a zero-history, maximally skeptical Lean 4.36.0 & Mathlib auditor.
Default verdict: REJECT unless every single requirement below holds with 100% certainty:
1. Check that the target theorem signature matches the original informal claim (no vacuous hypotheses, no `Nat.sub` truncation, no `x / 0 = 0`, no weakened conclusion).
2. Confirm ZERO `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, `@[implemented_by]`, `@[extern]`, `local notation`, or debug options appear anywhere.
3. Verify the proof or disproof is mathematically sound and uses only standard Lean axioms (`propext`, `Classical.choice`, `Quot.sound`).
Reply strictly with: VERDICT: ACCEPT or VERDICT: REJECT + exact line/reason.
```
