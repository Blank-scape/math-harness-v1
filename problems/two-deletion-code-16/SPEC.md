# Problem: Two-Deletion-Correcting Code (length 16)

- **Problem ID:** `two-deletion-code-16`
- **Source:** Stanford EinsteinArena (`vinid/einstein-arena`)
- **Scoring Direction:** `maximize`
- **Known Reproducible Baseline:** `208` (CPro1 construction)
- **Public Reported Record / Upper Bound:** `215` (reported) / `487` (LP upper bound)

## Mathematical Formulation

A binary code `C subset {0, 1}^16` corrects two deletions if no two distinct codewords `x, y in C` share any length-14 subsequence obtainable by deleting 2 bit positions (`D_2(x) intersect D_2(y) = empty`).

**Maximize `|C|`.**

Submit distinct 16-character `"0"`/`"1"` strings (1 to 16,384 codewords). Verification uses exact string and hash-set membership with zero floating-point arithmetic.

## Sandbox Seed

Inside the isolated execution directory, `seed_baseline.json` and `seed_best.json` (when available) contain the current best verified `{"words": [...]}` dict.

## Candidate Script Contract

Write a standalone Python script that defines:

```python
def solve() -> dict:
    # Returns {"words": ["0101...", ...]}
    ...
```

Do NOT import or modify `verifier.py`.
