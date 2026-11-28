# Technique Cards (Condition-Gated)

Rules:
- Never paste raw weaker-model code verbatim into a stronger model ("Predecessor Anchoring").
- Distill only machine-verified insights into:
  1. **Trigger condition**
  2. **Verified technique**
  3. **Anti-conditions (when it fails)**

## Lean4-cal_sum_first_n_odds (verified score: 1.0, receipt: `66fb2eb330c3`)
- **Trigger condition:** Theorem `cal_sum_first_n_odds` in `lean-4.36.0`
- **Verified technique:** Solved via `gemini-3.5-flash-lite` with AXLE diagnostics + Loogle hints.
- **Anti-conditions (when it fails):** Avoid unverified lemma names or `Nat.sub` truncation.
