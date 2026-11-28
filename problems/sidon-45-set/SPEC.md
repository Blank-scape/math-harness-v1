# Problem: Sidon Subsets of (4,5)-Sets

- **Problem ID:** `sidon-45-set`
- **Source:** Stanford EinsteinArena (`vinid/einstein-arena`)
- **Scoring Direction:** `minimize`
- **Known Lower Bound:** `9/17 ~= 0.52941176`
- **Known Baseline:** `8/14 = 4/7 ~= 0.5714285714` (Ma & Tang's 14-point construction)

## Mathematical Formulation

A finite set `A` of integers is a **(4,5)-set** if every 4-element subset `{a, b, c, d}` determines at least **5 distinct** absolute pairwise differences `|x - y|`.
A subset `S <= A` is **Sidon** if all pairwise sums `x + y` (with `x <= y`, `x, y in S`) are distinct.

Let `h(A)` be the maximum size of a Sidon subset of `A`. **Construct an integer (4,5)-set `A` minimizing:**

    h(A) / |A|

Submit between 4 and 18 distinct integers `x` with `|x| <= 10^9`. A valid construction scoring strictly below `4/7` improves the world-record upper bound.

## Sandbox Seed

Inside the isolated execution directory, `seed_baseline.json` and `seed_best.json` (when available) contain the current best verified `{"elements": [...]}` dict.

## Candidate Script Contract

Write a standalone Python script that defines:

```python
def solve() -> dict:
    # Returns {"elements": [x0, x1, ...]}
    ...
```

All verification uses exact integer arithmetic. Do NOT import or modify `verifier.py`.
