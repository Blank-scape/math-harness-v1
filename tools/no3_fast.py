"""Fast exact-integer collinearity & local-search helpers for no-three-in-line grids."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Optional, Tuple

Point = Tuple[int, int]


def load_seed_points(prefer_best: bool = True) -> list[Point]:
    """Load seed_best.json (or seed_baseline.json) from the isolated sandbox dir."""
    candidates = ("seed_best.json", "seed_baseline.json") if prefer_best else ("seed_baseline.json",)
    for fname in candidates:
        p = Path(fname)
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            return [(int(x), int(y)) for x, y in data["points"]]
    return []


def canonical_line(p1: Point, p2: Point) -> Tuple[int, int, int]:
    """Return canonical exact integer line key (a, b, c) for a*x + b*y = c."""
    x1, y1 = p1
    x2, y2 = p2
    a = y2 - y1
    b = x1 - x2
    g = math.gcd(abs(a), abs(b))
    a //= g
    b //= g
    if a < 0 or (a == 0 and b < 0):
        a = -a
        b = -b
    c = a * x1 + b * y1
    return (a, b, c)


def find_collinear_triple(points: Iterable[Point]) -> Optional[Tuple[int, int, int]]:
    """O(N^2) exact-integer check via canonical line hashing; returns first offending triple or None."""
    pts = list(points)
    n = len(pts)
    for i in range(n - 2):
        p1 = pts[i]
        seen: dict[Tuple[int, int], int] = {}
        for j in range(i + 1, n):
            dx = pts[j][0] - p1[0]
            dy = pts[j][1] - p1[1]
            g = math.gcd(abs(dx), abs(dy))
            if g == 0:
                return (i, i, j)
            sx, sy = dx // g, dy // g
            if sx < 0 or (sx == 0 and sy < 0):
                sx, sy = -sx, -sy
            key = (sx, sy)
            if key in seen:
                return (i, seen[key], j)
            seen[key] = j
    return None


def build_line_counts(points: Iterable[Point]) -> dict[Tuple[int, int, int], int]:
    """Count how many pairs/points occupy each canonical line; valid iff every line has <= 2 points."""
    pts = list(points)
    line_sets: dict[Tuple[int, int, int], set[int]] = defaultdict(set)
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            k = canonical_line(pts[i], pts[j])
            line_sets[k].add(i)
            line_sets[k].add(j)
    return {k: len(v) for k, v in line_sets.items()}


def candidate_is_free(pt: Point, existing: list[Point]) -> bool:
    """Return True iff adding pt creates zero collinear triples with existing points (exact int)."""
    px, py = pt
    slopes: set[Tuple[int, int]] = set()
    for x, y in existing:
        dx = x - px
        dy = y - py
        if dx == 0 and dy == 0:
            return False
        g = math.gcd(abs(dx), abs(dy))
        sx, sy = dx // g, dy // g
        if sx < 0 or (sx == 0 and sy < 0):
            sx, sy = -sx, -sy
        key = (sx, sy)
        if key in slopes:
            return False
        slopes.add(key)
    return True
