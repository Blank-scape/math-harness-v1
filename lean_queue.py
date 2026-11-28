"""3-Rung Successive Halving Lean 4 Queue Orchestrator + Unified INBOX.md."""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any, Optional

from axle_client import AxleCloudClient
from lean_guard import verify_lean_lock
from lean_prover import prove_or_disprove_problem
from lean_router import LeanRouter

BLIND_AUDIT_PROMPT_TEMPLATE = """You are a zero-history, maximally skeptical Lean 4.36.0 & Mathlib auditor.
Default verdict: REJECT unless every single requirement below holds with 100% certainty:
1. Check that the target theorem signature matches the original informal claim (no vacuous hypotheses, no `Nat.sub` truncation, no `x / 0 = 0`, no weakened conclusion).
2. Confirm ZERO `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, `@[implemented_by]`, `@[extern]`, `local notation`, or debug options appear anywhere.
3. Verify the proof or disproof is mathematically sound and uses only standard Lean axioms (`propext`, `Classical.choice`, `Quot.sound`).
Reply strictly with: VERDICT: ACCEPT or VERDICT: REJECT + exact line/reason."""


def list_lean_problems(
    mode: str = "open",
    lean_root: Path = Path("lean_problems"),
) -> list[str]:
    """Return sorted locked Lean problem IDs filtered by split ('calibration', 'open', or 'all')."""
    if not lean_root.exists():
        return []
    out: list[str] = []
    for child in sorted(lean_root.iterdir()):
        if not child.is_dir() or not (child / "LOCK.json").exists():
            continue
        lock = verify_lean_lock(child)
        split = lock.get("split", "open")
        if mode == "all" or split == mode:
            out.append(child.name)
    return out


def compute_lean_progress_signal(
    problem_id: str,
    lean_root: Path = Path("lean_problems"),
) -> float:
    """Rank Lean lanes by verified progress (solved/refuted, green lemmas, fewer open sorries)."""
    pdir = lean_root / problem_id
    status = {}
    if (pdir / "STATUS.json").exists():
        status = json.loads((pdir / "STATUS.json").read_text(encoding="utf-8"))
    state = status.get("state", "OPEN")
    if state in ("PROVED_VERIFIED", "REFUTED_VERIFIED"):
        return 1000.0

    cache_path = pdir / "PROVED_CACHE.lean"
    green_lemmas = 0
    if cache_path.exists():
        green_lemmas = cache_path.read_text(encoding="utf-8").count("lemma ")

    open_sorries = status.get("best_open_sorries")
    sorry_bonus = (10.0 / max(1, int(open_sorries))) if open_sorries is not None else 0.0
    penalty = 25.0 if state == "PAUSED_YELLOW" else 0.0
    return round(50.0 + green_lemmas * 15.0 + sorry_bonus - penalty, 3)


def write_lean_inbox(
    inbox_path: Path,
    *,
    problems: list[str],
    rung_log: list[str],
    usage: dict[str, Any],
    lean_root: Path = Path("lean_problems"),
) -> None:
    """Write unified 10-minute human steering INBOX.md with Green / Yellow / Red & Blind Audit."""
    green: list[str] = []
    yellow: list[str] = []
    red: list[str] = []

    lines = [
        "# Daily Steering Inbox (Phase 2 — Lean 4.36.0 Prover & Disprover)",
        "",
        f"- **Updated (UTC):** {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"- **Leanstral Status:** `{usage.get('leanstral_status', 'unknown')}`",
        f"- **API Usage:** {usage.get('ok_calls', 0)}/{usage.get('calls', 0)} calls | "
        f"in={usage.get('total_tokens_in', 0)} out={usage.get('total_tokens_out', 0)} "
        f"cached={usage.get('total_tokens_cached', 0)} | "
        f"cache_cliff_warnings={usage.get('cache_cliff_warnings', 0)}",
        "",
        "## Scoreboard",
        "| Problem | Split | State | Open Sorries | Signal |",
        "|---|---|---|---:|---:|",
    ]

    for pid in problems:
        pdir = lean_root / pid
        lock = json.loads((pdir / "LOCK.json").read_text(encoding="utf-8"))
        st = json.loads((pdir / "STATUS.json").read_text(encoding="utf-8")) if (pdir / "STATUS.json").exists() else {}
        state = st.get("state", "OPEN")
        sorries = st.get("best_open_sorries")
        sig = compute_lean_progress_signal(pid, lean_root=lean_root)
        lines.append(
            f"| `{pid}` | {lock.get('split', 'open')} | **{state}** | "
            f"{sorries if sorries is not None else '-'} | {sig:.1f} |"
        )
        if state in ("PROVED_VERIFIED", "REFUTED_VERIFIED"):
            rsha = st.get("receipt_sha256", "")[:16]
            green.append(
                f"- `{pid}` -> **{state}** (receipt `{rsha}`, "
                f"checked scope: `lean_guard.py` + AXLE `verify_proof` on `{lock.get('axle_environment')}`; "
                f"see `lean_problems/{pid}/Proof.lean` & `EXPLANATION.md`)."
            )
        elif state == "PAUSED_YELLOW":
            goal_snip = (st.get("last_goal_state") or "").replace("\n", " | ")[:220]
            yellow.append(
                f"- `{pid}` paused (flat/stagnant; open_sorries={sorries}). "
                f"Goal: `{goal_snip}` — Add a 1-sentence hint in `STEER.md`."
            )
        else:
            red.append(
                f"- `{pid}` still `{state}` (open_sorries={sorries}, stagnant={st.get('stagnant_rounds', 0)})."
            )

    lines.extend(
        [
            "",
            "## Green — Verified Lean Proofs & Kernel Disproofs",
            *(green or ["- No new proofs or disproofs verified yet."]),
            "",
            "## Yellow — Paused Lanes (Needs 1-Sentence Hint in `STEER.md`)",
            *(yellow or ["- No paused lanes."]),
            "",
            "## Red / Active Open Lanes",
            *(red or ["- None."]),
            "",
            "## Successive Halving Log",
            *(rung_log or ["- No runs executed."]),
            "",
            "## Ready-to-Paste Blind Audit Prompt (Fresh Gemini App Account)",
            "```text",
            BLIND_AUDIT_PROMPT_TEMPLATE,
            "```",
            "",
        ]
    )
    inbox_path.write_text("\n".join(lines), encoding="utf-8")


def run_lean_queue(
    *,
    mode: str = "open",
    problem: Optional[str] = None,
    max_minutes: float = 35.0,
    max_rounds: int = 4,
    lean_root: Path = Path("lean_problems"),
    runs_root: Path = Path("runs"),
    db_path: Path = Path("state.db"),
    inbox_path: Path = Path("INBOX.md"),
    steer_path: Path = Path("STEER.md"),
    router: Optional[LeanRouter] = None,
    axle: Optional[AxleCloudClient] = None,
) -> dict[str, Any]:
    """Run single-problem Lean proving or 3-Rung Successive Halving across queued conjectures."""
    if router is None:
        router = LeanRouter(db_path=db_path)
    if axle is None:
        axle = AxleCloudClient()

    if mode == "single":
        if not problem:
            raise ValueError("--problem is required when --mode single")
        targets = [problem]
        res = prove_or_disprove_problem(
            problem,
            max_minutes=max_minutes,
            max_rounds=max_rounds,
            lean_root=lean_root,
            runs_root=runs_root,
            db_path=db_path,
            steer_path=steer_path,
            router=router,
            axle=axle,
        )
        rung_log = [f"- **Single** `{problem}`: {res['outcome']} (rounds={res['rounds']}, open_sorries={res['open_sorries']})"]
        usage = router.usage_summary()
        write_lean_inbox(inbox_path, problems=targets, rung_log=rung_log, usage=usage, lean_root=lean_root)
        return {"mode": mode, "results": [res], "usage": usage}

    targets = list_lean_problems(mode=mode, lean_root=lean_root)
    if not targets:
        raise ValueError(f"No Lean problems found for mode={mode!r}")

    n = len(targets)
    rung2_k = max(1, math.ceil(n / 3)) if n >= 3 else n
    rung3_k = max(1, math.ceil(n / 6)) if n >= 4 else 1

    total_mins = max(2.0, float(max_minutes))
    rung_log = []
    results: list[dict[str, Any]] = []

    def _run_rung(pids: list[str], budget_share: float, rounds: int, label: str) -> list[str]:
        per_prob = max(0.5, (total_mins * budget_share) / max(1, len(pids)))
        active_unfinished: list[str] = []
        for pid in pids:
            r = prove_or_disprove_problem(
                pid,
                max_minutes=per_prob,
                max_rounds=rounds,
                lean_root=lean_root,
                runs_root=runs_root,
                db_path=db_path,
                steer_path=steer_path,
                router=router,
                axle=axle,
            )
            results.append(r)
            sig = compute_lean_progress_signal(pid, lean_root=lean_root)
            rung_log.append(
                f"- **{label}** `{pid}`: `{r['outcome']}` (rounds={r['rounds']}, sorries={r['open_sorries']}, signal={sig:.1f})"
            )
            if r["outcome"] == "OPEN":
                active_unfinished.append(pid)
        return active_unfinished

    # Rung 1: Light probe across all queued targets.
    unfinished_1 = _run_rung(targets, 0.30, 1, "Rung 1 (Probe)")
    ranked_1 = sorted(
        unfinished_1,
        key=lambda p: compute_lean_progress_signal(p, lean_root=lean_root),
        reverse=True,
    )

    # Rung 2: Promote top third.
    rung2_list = ranked_1[: min(len(ranked_1), rung2_k)]
    unfinished_2 = _run_rung(rung2_list, 0.35, 2, "Rung 2 (Promoted)") if rung2_list else []
    ranked_2 = sorted(
        unfinished_2,
        key=lambda p: compute_lean_progress_signal(p, lean_root=lean_root),
        reverse=True,
    )

    # Rung 3: Deep focus on top few.
    rung3_list = ranked_2[: min(len(ranked_2), rung3_k)]
    if rung3_list:
        _run_rung(rung3_list, 0.35, max_rounds, "Rung 3 (Deep Focus)")

    usage = router.usage_summary()
    write_lean_inbox(inbox_path, problems=targets, rung_log=rung_log, usage=usage, lean_root=lean_root)
    return {
        "mode": mode,
        "problems": targets,
        "rung2_promoted": rung2_list,
        "rung3_promoted": rung3_list,
        "results": results,
        "usage": usage,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 2 Lean 4 Successive Halving Queue")
    parser.add_argument("--mode", choices=["calibration", "open", "single", "all"], default="open")
    parser.add_argument("--problem", default=None, help="Problem ID when --mode single")
    parser.add_argument("--max-minutes", type=float, default=35.0)
    parser.add_argument("--max-rounds", type=int, default=4)
    args = parser.parse_args()

    out = run_lean_queue(
        mode=args.mode,
        problem=args.problem,
        max_minutes=args.max_minutes,
        max_rounds=args.max_rounds,
    )
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
