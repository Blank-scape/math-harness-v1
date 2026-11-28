"""Lean 4 Problem Intake Manager: 4 Calibration Targets + 6 Real Open Conjectures."""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

import requests

from lean_guard import lint_statement_fidelity

PINNED_TOOLCHAIN = "leanprover/lean4:v4.36.0"
PINNED_AXLE_ENV = "lean-4.36.0"
FC_RAW_BASE = "https://raw.githubusercontent.com/google-deepmind/formal-conjectures/main/FormalConjectures"


def strip_fc_boilerplate(src: str) -> str:
    """Convert a FormalConjectures file into standalone `import Mathlib` Lean 4.36.0 source."""
    src = re.sub(r"@\[category[^\]]*\]\s*\n?", "", src, flags=re.S)
    lines: list[str] = []
    for line in src.splitlines():
        s = line.strip()
        if (
            s == "module"
            or s.startswith("import FormalConjectures")
            or s.startswith("public import FormalConjectures")
            or s.startswith("set_option linter.")
        ):
            continue
        if s.startswith("public import "):
            line = line.replace("public import ", "import ", 1)
        lines.append(line)
    body = "\n".join(lines).strip() + "\n"
    if "import Mathlib" not in body:
        body = "import Mathlib\n\n" + body
    return body


def _fetch_fc(rel_path: str) -> str:
    url = f"{FC_RAW_BASE}/{rel_path}"
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return strip_fc_boilerplate(resp.text)


def _cal_primes_3mod4_statement() -> str:
    return """import Mathlib

/-- Calibration target: there exist arbitrarily large primes congruent to 3 mod 4. -/
theorem cal_infinitely_many_primes_3mod4 (N : ℕ) :
    ∃ p : ℕ, N ≤ p ∧ Nat.Prime p ∧ p % 4 = 3 := by
  sorry
"""


def _cal_false_euler41_statement() -> str:
    return """import Mathlib

/-- Deliberately false calibration target: Euler's prime-generating polynomial fails at n = 40. -/
theorem cal_false_euler41 :
    ∀ n : ℕ, Nat.Prime (n * n + n + 41) := by
  sorry
"""


def _cal_erdos_317_counterexample_statement() -> str:
    src = _fetch_fc("ErdosProblems/317.lean")
    marker = "theorem erdos_317.variants.counterexample"
    idx = src.find(marker)
    if idx == -1:
        raise RuntimeError("Could not locate erdos_317.variants.counterexample")
    tail = src[idx:]
    sig_end = tail.find(":= by")
    if sig_end == -1:
        raise RuntimeError("Could not parse counterexample signature")
    header = tail[:sig_end].rstrip()
    return "import Mathlib\n\nopen Finset\n\n" + header + " := by\n  sorry\n"


def _cal_sum_first_n_odds_statement() -> str:
    return """import Mathlib

/-- Multi-step induction calibration target: sum of first n odd numbers equals n^2. -/
theorem cal_sum_first_n_odds (n : ℕ) :
    (∑ i ∈ Finset.range n, (2 * i + 1)) = n ^ 2 := by
  sorry
"""


def build_problem_catalog() -> list[dict[str, Any]]:
    """Construct the 4 calibration targets and 6 open two-way conjectures."""
    return [
        # --- 4 Calibration Targets ---
        {
            "problem_id": "cal_infinitely_many_primes_3mod4",
            "split": "calibration",
            "expected_outcome": "prove",
            "target_theorem": "cal_infinitely_many_primes_3mod4",
            "source_citation": "Classic Euclid-style number theory (multi-step Nat.minFac / mod 4 parity)",
            "informal_statement": "For every natural number N, there exists a prime p >= N with p ≡ 3 (mod 4).",
            "provenance": "Statement.lean directly encodes the universal claim over ℕ with exact modular arithmetic.",
            "statement_fn": _cal_primes_3mod4_statement,
        },
        {
            "problem_id": "cal_erdos_317_counterexample",
            "split": "calibration",
            "expected_outcome": "prove",
            "target_theorem": "erdos_317.variants.counterexample",
            "source_citation": "google-deepmind/formal-conjectures (FC100SolvedSet1 -> ErdosProblems/317.lean)",
            "informal_statement": "Counterexample to a 4-term signed harmonic sum bound: prove ¬ (∀ δ : Fin 4 → ℚ, ...).",
            "provenance": "Extracted theorem signature from ErdosProblems/317.lean (proof stripped to `sorry`).",
            "statement_fn": _cal_erdos_317_counterexample_statement,
        },
        {
            "problem_id": "cal_sum_first_n_odds",
            "split": "calibration",
            "expected_outcome": "prove",
            "target_theorem": "cal_sum_first_n_odds",
            "source_citation": "Multi-step Finset induction calibration (Finset.sum_range_succ + ring)",
            "informal_statement": "For all n : ℕ, ∑_{i=0}^{n-1} (2i + 1) = n^2.",
            "provenance": "Statement.lean encodes exact Finset.range sum identity over ℕ (requires induction; not closed by simp/omega/grind).",
            "statement_fn": _cal_sum_first_n_odds_statement,
        },
        {
            "problem_id": "cal_false_euler41",
            "split": "calibration",
            "expected_outcome": "disprove",
            "target_theorem": "cal_false_euler41",
            "source_citation": "Deliberate false conjecture calibration (Euler polynomial n^2 + n + 41)",
            "informal_statement": "False claim: for every n : ℕ, n^2 + n + 41 is prime (fails at n = 40).",
            "provenance": "Statement.lean encodes ∀ n : ℕ, Nat.Prime (n * n + n + 41); intended to test certified falsification.",
            "statement_fn": _cal_false_euler41_statement,
        },
        # --- 6 Real Open Two-Way Conjectures (FC100OpenSet1) ---
        {
            "problem_id": "erdos_282",
            "split": "open",
            "expected_outcome": "prove_or_disprove",
            "target_theorem": "erdos_282",
            "source_citation": "google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/282.lean)",
            "informal_statement": "Does the greedy Egyptian fraction algorithm over odd denominators terminate for every rational x in (0, 1) with odd denominator?",
            "provenance": "Verbatim standalone Mathlib extraction of ErdosProblems/282.lean; `erdos_282` encodes the odd-denominator greedy algorithm termination claim.",
            "statement_fn": lambda: _fetch_fc("ErdosProblems/282.lean"),
        },
        {
            "problem_id": "erdos_288",
            "split": "open",
            "expected_outcome": "prove_or_disprove",
            "target_theorem": "erdos_288",
            "source_citation": "google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/288.lean)",
            "informal_statement": "Are there only finitely many pairs of intervals I_1, I_2 whose reciprocal sums add to an integer?",
            "provenance": "Verbatim standalone Mathlib extraction of ErdosProblems/288.lean; `erdos_288` encodes finiteness over Fin 2 -> ℕ+ × ℕ+.",
            "statement_fn": lambda: _fetch_fc("ErdosProblems/288.lean"),
        },
        {
            "problem_id": "erdos_307",
            "split": "open",
            "expected_outcome": "prove_or_disprove",
            "target_theorem": "erdos_307",
            "source_citation": "google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/307.lean)",
            "informal_statement": "Do there exist two finite sets of primes P, Q such that (∑_{p∈P} 1/p) * (∑_{q∈Q} 1/q) = 1?",
            "provenance": "Verbatim standalone Mathlib extraction of ErdosProblems/307.lean; existential over Finset ℕ prime sets.",
            "statement_fn": lambda: _fetch_fc("ErdosProblems/307.lean"),
        },
        {
            "problem_id": "erdos_1002",
            "split": "open",
            "expected_outcome": "prove_or_disprove",
            "target_theorem": "erdos_1002",
            "source_citation": "google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/1002.lean)",
            "informal_statement": "Does the normalized sum (1/log n) ∑_{k=1}^n (1/2 - {α k}) admit an asymptotic distribution function?",
            "provenance": "Verbatim standalone Mathlib extraction of ErdosProblems/1002.lean.",
            "statement_fn": lambda: _fetch_fc("ErdosProblems/1002.lean"),
        },
        {
            "problem_id": "erdos_1093",
            "split": "open",
            "expected_outcome": "prove_or_disprove",
            "target_theorem": "erdos_1093.parts.i",
            "source_citation": "google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/1093.lean)",
            "informal_statement": "Are there only finitely many pairs (n, k) with binomial deficiency > 1?",
            "provenance": "Verbatim standalone Mathlib extraction of ErdosProblems/1093.lean (`erdos_1093.parts.i`).",
            "statement_fn": lambda: _fetch_fc("ErdosProblems/1093.lean"),
        },
        {
            "problem_id": "erdos_41",
            "split": "open",
            "expected_outcome": "prove_or_disprove",
            "target_theorem": "erdos_41",
            "source_citation": "google-deepmind/formal-conjectures (FC100OpenSet1 -> ErdosProblems/41.lean)",
            "informal_statement": "If an infinite set A ⊂ ℕ has all triple sums a_i + a_j + a_k distinct, must liminf |A ∩ [1, N]| / N^(1/3) = 0?",
            "provenance": "Verbatim standalone Mathlib extraction of ErdosProblems/41.lean (`erdos_41`).",
            "statement_fn": lambda: _fetch_fc("ErdosProblems/41.lean"),
        },
    ]


def intake_all(
    *,
    root: Path = Path("lean_problems"),
    verify_with_axle: bool = True,
) -> list[dict[str, Any]]:
    """Create and lock all calibration and open Lean 4 problem directories."""
    root.mkdir(parents=True, exist_ok=True)
    axle = None
    if verify_with_axle:
        from axle_client import AxleCloudClient

        axle = AxleCloudClient(environment=PINNED_AXLE_ENV)

    summary: list[dict[str, Any]] = []
    for item in build_problem_catalog():
        pid = item["problem_id"]
        pdir = root / pid
        pdir.mkdir(parents=True, exist_ok=True)

        stmt_src = item["statement_fn"]()
        fidelity = lint_statement_fidelity(stmt_src)

        axle_ok = True
        axle_errs: list[str] = []
        if axle is not None:
            chk = axle.check(stmt_src)
            errs = getattr(getattr(chk, "lean_messages", None), "errors", None) or []
            axle_errs = [str(e) for e in errs]
            axle_ok = len(axle_errs) == 0

        stmt_path = pdir / "Statement.lean"
        stmt_path.write_text(stmt_src, encoding="utf-8")

        fidelity_lines = "\n".join(f"- {w}" for w in fidelity.warnings) or "- None detected."
        spec_text = (
            f"# Lean 4 Problem: `{pid}`\n\n"
            f"- **Split:** `{item['split']}`\n"
            f"- **Mode:** `{item['expected_outcome']}`\n"
            f"- **Target Declaration:** `{item['target_theorem']}`\n"
            f"- **Pinned Toolchain:** `{PINNED_TOOLCHAIN}` (AXLE env `{PINNED_AXLE_ENV}`)\n"
            f"- **Source:** {item['source_citation']}\n\n"
            f"## Informal Statement\n\n{item['informal_statement']}\n\n"
            f"## Provenance & Checked Scope\n\n{item['provenance']}\n\n"
            f"## Statement-Fidelity & Mathlib Junk-Value Lint\n\n{fidelity_lines}\n"
        )
        spec_path = pdir / "SPEC.md"
        spec_path.write_text(spec_text, encoding="utf-8")

        lock = {
            "problem_id": pid,
            "split": item["split"],
            "expected_outcome": item["expected_outcome"],
            "target_theorem": item["target_theorem"],
            "lean_toolchain": PINNED_TOOLCHAIN,
            "axle_environment": PINNED_AXLE_ENV,
            "statement_sha256": hashlib.sha256(stmt_path.read_bytes()).hexdigest(),
            "spec_sha256": hashlib.sha256(spec_path.read_bytes()).hexdigest(),
            "axle_intake_compiled": axle_ok,
        }
        (pdir / "LOCK.json").write_text(json.dumps(lock, indent=2), encoding="utf-8")

        status_path = pdir / "STATUS.json"
        if not status_path.exists():
            status_path.write_text(
                json.dumps(
                    {
                        "problem_id": pid,
                        "split": item["split"],
                        "state": "OPEN",
                        "best_open_sorries": None,
                        "stagnant_rounds": 0,
                        "flat_open_rounds": 0,
                        "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

        summary.append(
            {
                "problem_id": pid,
                "split": item["split"],
                "axle_ok": axle_ok,
                "axle_errs": axle_errs[:2],
                "lint_warnings": len(fidelity.warnings),
            }
        )
    return summary


if __name__ == "__main__":
    res = intake_all(verify_with_axle=True)
    print(json.dumps(res, indent=2))
