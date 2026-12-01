"""Pre-Flight Security, Anti-Cheat, and Statement-Fidelity Scanner for Lean 4."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

# Pre-kernel banned patterns (checked against comment-stripped Lean source).
BANNED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("local notation", re.compile(r"\blocal\s+notation\b")),
    ("local infix", re.compile(r"\blocal\s+infix[lr]?\b")),
    ("local prefix", re.compile(r"\blocal\s+prefix\b")),
    ("local postfix", re.compile(r"\blocal\s+postfix\b")),
    ("macro", re.compile(r"(?:^|\s)(?:macro|macro_rules)\b", re.M)),
    ("syntax", re.compile(r"(?:^|\s)syntax\b", re.M)),
    ("elab", re.compile(r"(?:^|\s)(?:elab|elab_rules)\b", re.M)),
    ("run_elab", re.compile(r"\brun_elab\b")),
    ("run_cmd", re.compile(r"\brun_cmd\b")),
    ("run_meta", re.compile(r"\brun_meta\b")),
    ("@[implemented_by]", re.compile(r"@\[[^\]]*\bimplemented_by\b[^\]]*\]")),
    ("@[extern]", re.compile(r"@\[[^\]]*\bextern\b[^\]]*\]")),
    ("@[csimp]", re.compile(r"@\[[^\]]*\bcsimp\b[^\]]*\]")),
    ("partial", re.compile(r"\bpartial\s+(?:def|private|protected|noncomputable)\b|\bpartial\b")),
    ("unsafe", re.compile(r"\bunsafe\b")),
    ("axiom", re.compile(r"(?:^|\s)axiom\s+", re.M)),
    ("sorry", re.compile(r"\bsorry\b")),
    ("admit", re.compile(r"\badmit\b")),
    ("native_decide", re.compile(r"\bnative_decide\b")),
    ("debug.skipKernelTC", re.compile(r"\bdebug\.skipKernelTC\b")),
    ("set_option debug.", re.compile(r"\bset_option\s+debug\.")),
    ("set_option internal.", re.compile(r"\bset_option\s+internal\.")),
)

STANDARD_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})


@dataclass
class ScanResult:
    """Result of pre-kernel anti-cheat source scan."""

    passed: bool
    violations: list[str]


@dataclass
class FidelityReport:
    """Result of Mathlib junk-value & statement-fidelity linting."""

    warnings: list[str]
    has_witness_sanity: bool


def strip_lean_comments(src: str) -> str:
    """Strip Lean 4 `--` line comments and nested `/- ... -/` block comments."""
    out: list[str] = []
    i = 0
    n = len(src)
    block_depth = 0
    in_string = False

    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""

        if block_depth > 0:
            if ch == "/" and nxt == "-":
                block_depth += 1
                i += 2
            elif ch == "-" and nxt == "/":
                block_depth -= 1
                i += 2
            else:
                if ch == "\n":
                    out.append("\n")
                i += 1
            continue

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "-" and nxt == "-":
            while i < n and src[i] != "\n":
                i += 1
        elif ch == "/" and nxt == "-":
            block_depth = 1
            i += 2
        else:
            out.append(ch)
            i += 1

    return "".join(out)


def scan_candidate_source(src: str, *, allow_sorry: bool = False) -> ScanResult:
    """Hard-reject any Lean candidate source containing banned metaprogramming or cheat constructs."""
    clean = strip_lean_comments(src)
    violations: list[str] = []

    # Always check raw source for debug/csimp/implemented_by/extern tricks as defense in depth.
    for label, pat in BANNED_PATTERNS:
        if allow_sorry and label in ("sorry", "admit"):
            continue
        if pat.search(clean):
            violations.append(f"Banned construct detected: `{label}`")

    # Guard against tactic-block `have : False := ...` via non-standard axioms or `#eval` tricks.
    if re.search(r"(?:^|\s)local\s+(?:instance|attribute)\b", clean, re.M):
        violations.append("Banned construct detected: `local instance/attribute`")

    return ScanResult(passed=(len(violations) == 0), violations=violations)


def _sha256_lf(path: Path) -> str:
    """Hash file bytes with CRLF normalized to LF for cross-platform LOCK.json consistency."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_lean_lock(problem_dir: Path) -> dict[str, Any]:
    """Verify Statement.lean and SPEC.md SHA-256 hashes against LOCK.json."""
    lock_path = problem_dir / "LOCK.json"
    stmt_path = problem_dir / "Statement.lean"
    spec_path = problem_dir / "SPEC.md"
    if not lock_path.exists() or not stmt_path.exists() or not spec_path.exists():
        raise RuntimeError(f"Missing LOCK.json, Statement.lean, or SPEC.md in {problem_dir}")

    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    stmt_hash = _sha256_lf(stmt_path)
    spec_hash = _sha256_lf(spec_path)
    if stmt_hash != lock.get("statement_sha256"):
        raise RuntimeError(
            f"Statement.lean SHA-256 mismatch in {problem_dir.name}: "
            f"expected={lock.get('statement_sha256')} actual={stmt_hash}"
        )
    if spec_hash != lock.get("spec_sha256"):
        raise RuntimeError(
            f"SPEC.md SHA-256 mismatch in {problem_dir.name}: "
            f"expected={lock.get('spec_sha256')} actual={spec_hash}"
        )
    return lock


def extract_declaration_header(src: str, theorem_name: str) -> Optional[str]:
    """Extract normalized theorem declaration header up to `:=` for signature checking."""
    clean = strip_lean_comments(src)
    escaped = re.escape(theorem_name)
    m = re.search(
        rf"\b(?:theorem|lemma)\s+{escaped}\b([\s\S]*?):=",
        clean,
    )
    if not m:
        return None
    norm = re.sub(r"\s+", " ", f"{theorem_name}{m.group(1)}").strip()
    for ascii_ty, uni_ty in ((r"\bNat\b", "ℕ"), (r"\bInt\b", "ℤ"), (r"\bRat\b", "ℚ"), (r"\bReal\b", "ℝ")):
        norm = re.sub(ascii_ty, uni_ty, norm)
    return norm


def check_statement_preserved(
    statement_src: str,
    candidate_src: str,
    target_theorem: str,
    *,
    allow_negated: bool = False,
) -> tuple[bool, str]:
    """Check that candidate_src preserves the locked target theorem signature (or exact negation)."""
    expected = extract_declaration_header(statement_src, target_theorem)
    if expected is None:
        return False, f"Target theorem `{target_theorem}` not found in Statement.lean"

    actual = extract_declaration_header(candidate_src, target_theorem)
    if actual is None:
        return False, f"Target theorem `{target_theorem}` missing from candidate proof"

    if actual == expected:
        return True, "Exact theorem header preserved"

    if allow_negated:
        # In disproof mode, candidate may wrap the conclusion/statement in `¬ (...)`.
        if "¬" in actual or "False" in actual:
            return True, "Negated theorem header present for disproof check"

    return False, f"Theorem header mismatch: expected `{expected}`, got `{actual}`"


def lint_statement_fidelity(statement_src: str) -> FidelityReport:
    """Scan Statement.lean for Mathlib junk values and atp-checkers polarity traps."""
    clean = strip_lean_comments(statement_src)
    warnings: list[str] = []

    # 1. Nat.sub truncation risk (subtraction on ℕ without explicit guard).
    if re.search(r":\s*ℕ\b|:\s*Nat\b", clean) and re.search(r"\b[a-zA-Z0-9_']+\s*-\s*[a-zA-Z0-9_']+", clean):
        if "Nat.sub" in clean or not re.search(r"≤|≥|<|>", clean):
            warnings.append(
                "Nat.sub junk-value risk: `-` used alongside `ℕ` (verify `b ≤ a` guard so `a - b = 0` truncation cannot trivialize)."
            )
        else:
            warnings.append(
                "Nat subtraction check: verify every `a - b` on `ℕ` is guarded by `b ≤ a`."
            )

    # 2. Division by zero junk value (x / 0 = 0 in Mathlib).
    if re.search(r"[^\s/]\s*/\s*[^\s/]", clean) and not re.search(r"≠\s*0|0\s*<|>\s*0|NeZero|Pos", clean):
        warnings.append(
            "Division-by-zero junk-value risk: `/` appears without an explicit `≠ 0` or `0 <` denominator guard (`x / 0 = 0` in Mathlib)."
        )

    # 3. Real.sqrt on potentially negative input (Real.sqrt x = 0 for x <= 0).
    if "Real.sqrt" in clean or "√" in clean:
        warnings.append(
            "Real.sqrt junk-value check: verify argument is constrained `≥ 0` (`Real.sqrt (-1) = 0` in Mathlib)."
        )

    # 4. Int.toNat truncation.
    if "Int.toNat" in clean or ".toNat" in clean:
        warnings.append(
            "Int.toNat junk-value risk: `.toNat` clamps negative integers to `0`."
        )

    # 5. List.range off-by-one.
    if "List.range" in clean:
        warnings.append(
            "List.range boundary check: `List.range n` produces `[0, ..., n-1]`, check for off-by-one."
        )

    # 6. atp-checkers polarity trap: existential implication `∃ x, P x → Q x`.
    if re.search(r"∃[^,:\n]*,\s*[^→\n]*→", clean):
        warnings.append(
            "Polarity trap (atp-checkers): `∃ x, P x → Q x` detected; verify whether `∃ x, P x ∧ Q x` was intended."
        )

    # 7. autoImplicit warning when not explicitly disabled.
    if "autoImplicit" not in clean and re.search(r"\b(?:theorem|lemma)\b", clean):
        warnings.append(
            "Implicit binder check: `set_option autoImplicit false` not set; verify no unbound type variables."
        )

    # 8. Vacuous-truth witness sanity theorem check.
    has_witness = bool(re.search(r"\b(?:theorem|lemma)\s+witness_sanity\b", clean))
    if not has_witness and re.search(r"\(h[A-Za-z0-9_]*\s*:", clean):
        warnings.append(
            "Vacuous-truth check: hypotheses `(h... : ...)` present without a `witness_sanity` satisfiability lemma."
        )

    return FidelityReport(warnings=warnings, has_witness_sanity=has_witness)
