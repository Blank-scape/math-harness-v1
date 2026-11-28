"""3-Rung Successive Halving Multi-Problem Queue Orchestrator."""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any, Optional

from archive import Archive
from evolve import run_evolution
from key_router import KeyRouter
from sandbox import verify_problem_lock


def discover_problems(problems_root: Path = Path("problems")) -> list[str]:
    """Return sorted list of valid locked problem IDs under problems/."""
    found: list[str] = []
    if not problems_root.exists():
        return found
    for child in sorted(problems_root.iterdir()):
        if child.is_dir() and (child / "LOCK.json").exists():
            verify_problem_lock(child)
            found.append(child.name)
    return found


def compute_progress_signal(
    problem_id: str,
    *,
    problems_root: Path = Path("problems"),
    db_path: Path = Path("state.db"),
) -> float:
    """Objective progress signal for Successive Halving promotion."""
    lock = verify_problem_lock(problems_root / problem_id)
    scoring = lock.get("scoring", "maximize")
    baseline = float(lock.get("baseline_score", 0.0))

    archive = Archive(db_path=db_path)
    best = archive.best_verified(problem_id, scoring=scoring)
    counts = archive.counts(problem_id)
    verified = counts.get("verified", 0)
    total = max(1, counts.get("total", 1))

    # Measure best non-baseline LLM score closeness/improvement.
    recent = archive.recent_attempts(problem_id, limit=50)
    llm_scores = [
        float(r.score)
        for r in recent
        if r.status == "VERIFIED" and r.score is not None and r.strategy_tag != "seeded_baseline"
    ]

    signal = (verified / total) * 10.0
    if best and best.score is not None:
        if scoring == "maximize" and best.score > baseline:
            signal += 1000.0 + ((best.score - baseline) / max(1.0, abs(baseline))) * 100.0
        elif scoring == "minimize" and best.score < baseline:
            signal += 1000.0 + ((baseline - best.score) / max(1e-9, abs(baseline))) * 100.0

    if llm_scores:
        best_llm = max(llm_scores) if scoring == "maximize" else min(llm_scores)
        if scoring == "maximize":
            ratio = best_llm / max(1e-9, baseline)
        else:
            ratio = baseline / max(1e-9, best_llm)
        signal += max(0.0, min(2.0, ratio)) * 20.0
        signal += min(10.0, len(llm_scores) * 1.5)

    return round(signal, 4)


def write_multi_problem_inbox(
    inbox_path: Path,
    *,
    problems: list[str],
    rung_log: list[str],
    problems_root: Path = Path("problems"),
    db_path: Path = Path("state.db"),
    usage: dict[str, Any],
) -> None:
    """Render consolidated INBOX.md across all queued problems."""
    archive = Archive(db_path=db_path)
    lines = [
        "# Daily Steering Inbox (Multi-Problem Queue)",
        "",
        f"- **Updated (UTC):** {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"- **API Usage:** {usage.get('ok_calls', 0)}/{usage.get('calls', 0)} calls | "
        f"in={usage.get('total_tokens_in', 0)} out={usage.get('total_tokens_out', 0)} "
        f"cached={usage.get('total_tokens_cached', 0)} | "
        f"cache_cliff_warnings={usage.get('cache_cliff_warnings', 0)}",
        "",
        "## Scoreboard",
        "| Problem | Scoring | Baseline | Best Verified | Verified / Rejected | Signal |",
        "|---|---|---:|---:|---:|---:|",
    ]
    green: list[str] = []
    yellow: list[str] = []

    for pid in problems:
        lock = json.loads((problems_root / pid / "LOCK.json").read_text(encoding="utf-8"))
        scoring = lock.get("scoring", "maximize")
        baseline = float(lock.get("baseline_score", 0.0))
        best = archive.best_verified(pid, scoring=scoring)
        counts = archive.counts(pid)
        sig = compute_progress_signal(pid, problems_root=problems_root, db_path=db_path)
        best_str = f"{best.score:.6g}" if best and best.score is not None else "None"
        lines.append(
            f"| `{pid}` | {scoring} | {baseline:.6g} | **{best_str}** | "
            f"{counts['verified']} / {counts['rejected']} | {sig:.1f} |"
        )
        if best and best.score is not None and (
            (scoring == "maximize" and best.score > baseline)
            or (scoring == "minimize" and best.score < baseline)
        ):
            green.append(
                f"- `{pid}` beat baseline! Best=**{best.score:.6g}** (vs {baseline:.6g}, receipt `{best.receipt_sha256[:16]}`)"
            )
        else:
            yellow.append(
                f"- `{pid}` at baseline `{baseline:.6g}` ({counts['verified']} verified / {counts['rejected']} rejected). Add a hint in `STEER.md` if stalled."
            )

    lines.extend(
        [
            "",
            "## Green — Verified Wins Above Baseline",
            *(green or ["- No new records above baseline yet."]),
            "",
            "## Yellow — Active / Needs Optional Hint in `STEER.md`",
            *(yellow or ["- None."]),
            "",
            "## Successive Halving Schedule Log",
            *(rung_log or ["- No runs executed."]),
            "",
        ]
    )
    inbox_path.write_text("\n".join(lines), encoding="utf-8")


def run_successive_halving(
    *,
    problems: Optional[list[str]] = None,
    max_minutes: float = 35.0,
    trial_timeout_s: int = 150,
    db_path: Path = Path("state.db"),
    problems_root: Path = Path("problems"),
    runs_root: Path = Path("runs"),
    tools_dir: Path = Path("tools"),
    inbox_path: Path = Path("INBOX.md"),
    steer_path: Path = Path("STEER.md"),
    router: Optional[KeyRouter] = None,
) -> dict[str, Any]:
    """Run 3-Rung Successive Halving across queued problems within bounded time."""
    all_problems = problems or discover_problems(problems_root)
    if not all_problems:
        raise ValueError("No locked problems found under problems/")

    if router is None:
        router = KeyRouter(db_path=db_path)

    n = len(all_problems)
    rung1_list = list(all_problems)
    rung2_k = 2 if n == 3 else max(1, math.ceil(n / 3))
    rung3_k = 1 if n <= 4 else max(1, math.ceil(n / 6))

    total_budget = max(3.0, float(max_minutes))
    r1_budget_each = (total_budget * 0.30) / max(1, len(rung1_list))
    rung_log: list[str] = []

    def _run_slice(pid: str, mins: float, rounds: int, rung_name: str) -> None:
        res = run_evolution(
            problem_id=pid,
            max_minutes=max(0.5, mins),
            max_rounds=rounds,
            trial_timeout_s=trial_timeout_s,
            db_path=db_path,
            problems_root=problems_root,
            runs_root=runs_root,
            tools_dir=tools_dir,
            inbox_path=inbox_path,
            steer_path=steer_path,
            router=router,
        )
        sig = compute_progress_signal(pid, problems_root=problems_root, db_path=db_path)
        rung_log.append(
            f"- **{rung_name}** `{pid}`: rounds={res['rounds_executed']}, "
            f"best={res['best_score']}, signal={sig:.1f}"
        )

    # Rung 1: Light probe across all problems.
    for pid in rung1_list:
        _run_slice(pid, r1_budget_each, 2, "Rung 1 (Probe)")

    ranked = sorted(
        rung1_list,
        key=lambda p: compute_progress_signal(p, problems_root=problems_root, db_path=db_path),
        reverse=True,
    )

    # Rung 2: Promote top slice.
    rung2_list = ranked[: min(len(ranked), rung2_k)]
    r2_budget_each = (total_budget * 0.35) / max(1, len(rung2_list))
    for pid in rung2_list:
        _run_slice(pid, r2_budget_each, 3, "Rung 2 (Promoted)")

    ranked2 = sorted(
        rung2_list,
        key=lambda p: compute_progress_signal(p, problems_root=problems_root, db_path=db_path),
        reverse=True,
    )

    # Rung 3: Deep compute on top few.
    rung3_list = ranked2[: min(len(ranked2), rung3_k)]
    r3_budget_each = (total_budget * 0.35) / max(1, len(rung3_list))
    for pid in rung3_list:
        _run_slice(pid, r3_budget_each, 5, "Rung 3 (Deep Focus)")

    usage = router.usage_summary()
    write_multi_problem_inbox(
        inbox_path,
        problems=all_problems,
        rung_log=rung_log,
        problems_root=problems_root,
        db_path=db_path,
        usage=usage,
    )
    return {
        "problems": all_problems,
        "rung2_promoted": rung2_list,
        "rung3_promoted": rung3_list,
        "usage": usage,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="3-Rung Successive Halving Queue Runner")
    parser.add_argument("--problems", default="all", help="Comma-separated problem IDs or 'all'")
    parser.add_argument("--max-minutes", type=float, default=35.0, help="Total wall-clock budget (minutes)")
    parser.add_argument("--trial-timeout", type=int, default=150, help="Per-candidate timeout seconds")
    args = parser.parse_args()

    plist = None if args.problems.strip().lower() == "all" else [p.strip() for p in args.problems.split(",") if p.strip()]
    summary = run_successive_halving(
        problems=plist,
        max_minutes=args.max_minutes,
        trial_timeout_s=args.trial_timeout,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
