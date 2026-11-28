# Problem: No-Three-in-Line (75 x 75 grid)

- **Problem ID:** `no-three-in-line-75`
- **Source:** Stanford EinsteinArena (`vinid/einstein-arena`)
- **Scoring Direction:** `maximize`
- **Upper Bound:** `150`
- **Known Baseline:** `148` (Thomas Prellberg's 74 x 74 construction embedded in 75 x 75)

## Mathematical Formulation

Choose as many distinct points as possible from the 75 x 75 integer grid:

    {0, 1, ..., 74}^2

such that **no three chosen points lie on one straight line**. Lines of every slope count (not only rows, columns, and diagonals).

For every triple of distinct chosen points `(x1, y1), (x2, y2), (x3, y3)`:

    (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1) != 0

Every row and every column can contain at most 2 chosen points, so `D(75) <= 150`.
A valid 149-point construction improves the public lower bound; 150 points settles `D(75) = 150`.

## Exact Verification Rules

- Pure integer arithmetic only (no floating-point tolerances or approximations).
- Output must be a JSON-serializable Python `dict` with key `"points"`:
  - `points`: list of 1 to 150 distinct `[x, y]` integer pairs (`int`, not `bool` or `float`), with `0 <= x, y <= 74`.

## Sandbox Seed & Helpers

Inside the isolated execution directory, read-only files and utilities are available:
- `seed_baseline.json` (148-point Prellberg baseline) and `seed_best.json` (current best verified solution).
- `tools.no3_fast` (`load_seed_points`, `find_collinear_triple`, `candidate_is_free`, `canonical_line`) for fast exact-integer O(N^2) line hashing and local-search perturbations.

## Candidate Script Contract

Write a standalone Python script that defines:

```python
def solve() -> dict:
    # Returns {"points": [[x0, y0], [x1, y1], ...]}
    ...
```

The script may use Python standard library modules, `numpy` (if available), `seed_best.json`/`seed_baseline.json`, and `tools.*`, and MUST return deterministic or seeded reproducible results within the sandbox time budget. Do NOT import or modify `verifier.py`.
