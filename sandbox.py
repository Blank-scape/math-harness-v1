"""3-Zone Isolated Sandbox & Zero-Cheat Mechanical Verification Gate."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

STDOUT_HEAD_CHARS = 2000
STDOUT_TAIL_CHARS = 4000

_CANDIDATE_RUNNER = """
import json, os, sys, traceback
sys.path.insert(0, os.getcwd())
try:
    import candidate
    if not hasattr(candidate, "solve"):
        raise AttributeError("Candidate script must define solve() -> dict")
    result = candidate.solve()
    if not isinstance(result, dict):
        raise TypeError(f"solve() must return dict, got {type(result).__name__}")
    out_path = os.environ["MATH_HARNESS_OUT"]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, allow_nan=False)
except Exception:
    traceback.print_exc()
    sys.exit(2)
"""

_VERIFIER_RUNNER = """
import json, math, sys, traceback
verifier_dir = sys.argv[1]
solution_path = sys.argv[2]
sys.path.insert(0, verifier_dir)
try:
    import verifier
    with open(solution_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    score = verifier.evaluate(data)
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(float(score)):
        raise ValueError(f"Verifier returned non-finite score: {score!r}")
    print(json.dumps({"score": float(score)}))
except Exception:
    traceback.print_exc()
    sys.exit(3)
"""


class VerifierTamperError(RuntimeError):
    """Raised if locked verifier.py or SPEC.md does not match LOCK.json SHA-256."""


def cliff_compact(text: str, head: int = STDOUT_HEAD_CHARS, tail: int = STDOUT_TAIL_CHARS) -> str:
    """Mechanically truncate long logs (CliffCompaction): keep head + tail, never LLM-summarize."""
    if not text:
        return ""
    if len(text) <= head + tail:
        return text
    dropped = len(text) - head - tail
    return f"{text[:head]}\n...[CLIFF_COMPACTED {dropped} CHARS]...\n{text[-tail:]}"


def sha256_bytes(data: bytes) -> str:
    """Compute hex SHA-256 of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Compute hex SHA-256 of UTF-8 text."""
    return sha256_bytes(text.encode("utf-8"))


def verify_problem_lock(problem_dir: Path) -> dict[str, Any]:
    """Verify LOCK.json SHA-256 hashes for verifier.py and SPEC.md before/after execution."""
    lock_path = problem_dir / "LOCK.json"
    verifier_path = problem_dir / "verifier.py"
    spec_path = problem_dir / "SPEC.md"
    if not lock_path.exists() or not verifier_path.exists() or not spec_path.exists():
        raise VerifierTamperError(f"Missing LOCK.json, verifier.py, or SPEC.md in {problem_dir}")

    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    actual_verifier = sha256_bytes(verifier_path.read_bytes())
    if actual_verifier != lock.get("verifier_sha256"):
        raise VerifierTamperError(
            f"verifier.py SHA-256 mismatch! expected={lock.get('verifier_sha256')} actual={actual_verifier}"
        )
    actual_spec = sha256_bytes(spec_path.read_bytes())
    if actual_spec != lock.get("spec_sha256"):
        raise VerifierTamperError(
            f"SPEC.md SHA-256 mismatch! expected={lock.get('spec_sha256')} actual={actual_spec}"
        )
    return lock


@dataclass
class SandboxResult:
    """Mechanical execution result and immutable receipt metadata."""

    run_id: str
    problem_id: str
    status: str  # "VERIFIED" or "REJECTED"
    score: Optional[float]
    error: Optional[str]
    stdout_compact: str
    stderr_compact: str
    duration_s: float
    candidate_sha256: str
    verifier_sha256: str
    receipt_path: Path
    receipt_sha256: str
    solution_data: Optional[dict[str, Any]] = None


def _build_preexec_mem_guard(memory_mb: int):
    """Return POSIX preexec_fn setting RLIMIT_AS when supported; None on Windows."""
    if os.name == "nt" or memory_mb <= 0:
        return None
    import resource  # POSIX only

    limit_bytes = memory_mb * 1024 * 1024

    def _set_limit() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))

    return _set_limit


def _isolated_env(extra: Optional[dict[str, str]] = None) -> dict[str, str]:
    """Create a stripped subprocess environment without API keys or parent PYTHONPATH."""
    keep_keys = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "LANG", "LC_ALL")
    env = {k: os.environ[k] for k in keep_keys if k in os.environ}
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def run_candidate(
    problem_id: str,
    candidate_code: str,
    *,
    problems_root: Path = Path("problems"),
    runs_root: Path = Path("runs"),
    tools_dir: Optional[Path] = Path("tools"),
    timeout_s: int = 300,
    verifier_timeout_s: int = 60,
    memory_mb: int = 2048,
    save_solution: bool = True,
) -> SandboxResult:
    """Execute candidate_code in Zone 1, verify in Zone 2, and emit Zone 3 SHA-256 receipt."""
    problem_dir = problems_root / problem_id
    lock = verify_problem_lock(problem_dir)

    run_id = f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
    run_dir = runs_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    candidate_sha = sha256_text(candidate_code)
    (run_dir / "candidate.py").write_text(candidate_code, encoding="utf-8")

    t0 = time.monotonic()
    cand_stdout = ""
    cand_stderr = ""
    ver_stdout = ""
    ver_stderr = ""
    status = "REJECTED"
    score: Optional[float] = None
    error: Optional[str] = None
    solution_data: Optional[dict[str, Any]] = None

    with tempfile.TemporaryDirectory(prefix="math_sandbox_") as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "candidate.py").write_text(candidate_code, encoding="utf-8")
        # Expose persistent reusable helpers from tools/ read-only inside the temp dir.
        if tools_dir is not None and tools_dir.exists():
            dst_tools = tmp_path / "tools"
            shutil.copytree(tools_dir, dst_tools, dirs_exist_ok=True)
        # Expose read-only seed copies of baseline/best solutions if present.
        for src_name, dst_name in (("baseline.json", "seed_baseline.json"), ("best_solution.json", "seed_best.json")):
            src_file = problem_dir / src_name
            if src_file.exists():
                shutil.copy2(src_file, tmp_path / dst_name)

        solution_out = tmp_path / "solution.json"
        env_cand = _isolated_env({"MATH_HARNESS_OUT": str(solution_out)})

        try:
            proc = subprocess.run(
                [sys.executable, "-c", _CANDIDATE_RUNNER],
                cwd=str(tmp_path),
                env=env_cand,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                preexec_fn=_build_preexec_mem_guard(memory_mb),
            )
            cand_stdout = proc.stdout or ""
            cand_stderr = proc.stderr or ""
            if proc.returncode != 0:
                error = f"Candidate exited with code {proc.returncode}"
            elif not solution_out.exists():
                error = "Candidate did not produce solution.json"
            else:
                # Re-verify lock right before Zone 2 in case candidate tampered with problems/.
                verify_problem_lock(problem_dir)
                raw_sol = solution_out.read_text(encoding="utf-8")
                solution_data = json.loads(raw_sol)
                if save_solution:
                    (run_dir / "solution.json").write_text(raw_sol, encoding="utf-8")

                # Zone 2: Clean verification subprocess.
                ver_proc = subprocess.run(
                    [sys.executable, "-c", _VERIFIER_RUNNER, str(problem_dir.resolve()), str(solution_out)],
                    cwd=str(tmp_path),
                    env=_isolated_env(),
                    capture_output=True,
                    text=True,
                    timeout=verifier_timeout_s,
                )
                ver_stdout = ver_proc.stdout or ""
                ver_stderr = ver_proc.stderr or ""
                if ver_proc.returncode != 0:
                    error = f"Verifier rejected candidate (exit {ver_proc.returncode})"
                else:
                    parsed = json.loads(ver_stdout.strip().splitlines()[-1])
                    val = float(parsed["score"])
                    if not math.isfinite(val):
                        error = f"Non-finite score: {val}"
                    else:
                        score = val
                        status = "VERIFIED"
        except subprocess.TimeoutExpired as exc:
            cand_stdout = (exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""))
            cand_stderr = (exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""))
            error = f"Timeout after {timeout_s}s"
        except VerifierTamperError:
            raise
        except Exception as exc:  # noqa: BLE001 - mechanical rejection on any failure
            error = f"{type(exc).__name__}: {exc}"

    # Final post-run tamper check.
    verify_problem_lock(problem_dir)
    duration_s = round(time.monotonic() - t0, 4)

    raw_stdout = cand_stdout + ("\n--- VERIFIER STDOUT ---\n" + ver_stdout if ver_stdout else "")
    raw_stderr = cand_stderr + ("\n--- VERIFIER STDERR ---\n" + ver_stderr if ver_stderr else "")
    stdout_compact = cliff_compact(raw_stdout)
    stderr_compact = cliff_compact(raw_stderr)

    (run_dir / "stdout.log").write_text(raw_stdout, encoding="utf-8")
    (run_dir / "stderr.log").write_text(raw_stderr, encoding="utf-8")

    receipt_core = {
        "run_id": run_id,
        "problem_id": problem_id,
        "status": status,
        "score": score,
        "error": error,
        "duration_s": duration_s,
        "candidate_sha256": candidate_sha,
        "verifier_sha256": lock["verifier_sha256"],
        "stdout_sha256": sha256_text(raw_stdout),
        "stderr_sha256": sha256_text(raw_stderr),
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    canonical = json.dumps(receipt_core, sort_keys=True, separators=(",", ":"))
    receipt_sha = sha256_text(canonical)
    receipt = {**receipt_core, "receipt_sha256": receipt_sha}

    receipt_path = run_dir / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    return SandboxResult(
        run_id=run_id,
        problem_id=problem_id,
        status=status,
        score=score,
        error=error,
        stdout_compact=stdout_compact,
        stderr_compact=stderr_compact,
        duration_s=duration_s,
        candidate_sha256=candidate_sha,
        verifier_sha256=lock["verifier_sha256"],
        receipt_path=receipt_path,
        receipt_sha256=receipt_sha,
        solution_data=solution_data if status == "VERIFIED" else None,
    )
