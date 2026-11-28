"""FrugalEvo + Luby Restart + Human Steering Orchestrator (Phase 1 / Track 1)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

from archive import Archive, AttemptRecord
from key_router import ESCALATION_LADDER, KeyRouter
from sandbox import SandboxResult, run_candidate, verify_problem_lock

HARD_TURN_WIPE_LIMIT = 3
STAGNATION_KILL_ROUNDS = 5
NUM_PROPOSED_STRATEGIES = 4
LUBY_UNIT_ROUNDS = 2

STATIC_SYSTEM_PROMPT = """You are an autonomous mathematical construction & algorithm engineer.
Rules:
1. Never output prose excuses or claim limits without running exact code.
2. Output strictly valid JSON when asked for structured plans, or a single ```python ... ``` block containing `def solve() -> dict:`.
3. Never import or read `verifier.py` or `LOCK.json`. Focus on deterministic / seeded fast solvers and exact integer constructions.
4. Keep solutions deterministic (fixed seeds) and well within the wall-clock timeout.
"""


def luby_sequence(index: int) -> int:
    """Return the 1-indexed Luby restart multiplier: 1, 1, 2, 1, 1, 2, 4, 1, ..."""
    if index < 1:
        raise ValueError("Luby index must be >= 1")
    k = 1
    while (1 << k) - 1 < index:
        k += 1
    if index == (1 << k) - 1:
        return 1 << (k - 1)
    return luby_sequence(index - ((1 << (k - 1)) - 1))


def read_steering_hint(steer_path: Path = Path("STEER.md")) -> str:
    """Read optional 1-sentence human steering hint from STEER.md, ignoring comments."""
    if not steer_path.exists():
        return ""
    lines = []
    for raw in steer_path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("<!--"):
            continue
        lines.append(s)
    return " ".join(lines).strip()


def extract_json_payload(text: str) -> Any:
    """Extract first JSON object or array from model output."""
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.I)
    if fenced:
        cleaned = fenced.group(1).strip()
    start_obj = cleaned.find("{")
    start_arr = cleaned.find("[")
    starts = [i for i in (start_obj, start_arr) if i != -1]
    if not starts:
        raise ValueError("No JSON object/array found in response")
    cleaned = cleaned[min(starts) :]
    decoder = json.JSONDecoder(strict=False)
    obj, _ = decoder.raw_decode(cleaned)
    return obj


def extract_python_code(text: str) -> str:
    """Extract Python code block from model output."""
    fenced = re.search(r"```(?:python)?\s*([\s\S]*?)```", text, re.I)
    if fenced:
        return fenced.group(1).strip()
    if "def solve" in text:
        return text.strip()
    raise ValueError("No Python code block with def solve() found in LLM response")


def is_better(new_score: float, best_score: Optional[float], scoring: str, min_imp: float = 0.0) -> bool:
    """Compare verified scores respecting minimize/maximize direction."""
    if best_score is None:
        return True
    if scoring == "maximize":
        return new_score > best_score + min_imp
    return new_score < best_score - min_imp


def export_verify_best(
    problem_dir: Path,
    solution_data: dict[str, Any],
    score: float,
    receipt_sha256: str,
) -> Path:
    """Auto-export a standalone, zero-dependency, <100-line verify_best.py and run it."""
    verifier_src = (problem_dir / "verifier.py").read_text(encoding="utf-8")
    data_literal = json.dumps(solution_data, separators=(",", ":"))
    script = (
        f'"""Standalone skeptic verifier | score={score} | receipt={receipt_sha256[:16]}"""\n'
        "import json\n\n"
        f"BEST_SOLUTION = json.loads({data_literal!r})\n\n"
        f"{verifier_src.strip()}\n\n"
        'if __name__ == "__main__":\n'
        "    s = evaluate(BEST_SOLUTION)\n"
        '    print(f"VERIFIED_BEST_SCORE={s}")\n'
    )
    out_path = problem_dir / "verify_best.py"
    out_path.write_text(script, encoding="utf-8")
    (problem_dir / "best_solution.json").write_text(
        json.dumps(solution_data, separators=(",", ":")),
        encoding="utf-8",
    )

    # Enforce <100-line skeptic verifier rule.
    line_count = len(script.splitlines())
    if line_count >= 100:
        raise RuntimeError(f"verify_best.py exceeded 100 lines ({line_count} lines)")

    proc = subprocess.run(
        [sys.executable, str(out_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"verify_best.py self-check failed: {proc.stderr}")
    return out_path


def write_inbox(
    inbox_path: Path,
    *,
    problem_id: str,
    best: Optional[AttemptRecord],
    green_events: list[str],
    yellow_events: list[str],
    red_events: list[str],
    counts: dict[str, int],
    usage: dict[str, Any],
) -> None:
    """Write 10-minute daily human steering INBOX.md (Green / Yellow / Red)."""
    best_line = (
        f"**{best.score}** (strategy `{best.strategy_tag}`, receipt `{best.receipt_sha256[:16]}`)"
        if best
        else "None yet"
    )
    lines = [
        f"# Daily Steering Inbox (`{problem_id}`)",
        "",
        f"- **Updated (UTC):** {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"- **Best Machine-Verified Score:** {best_line}",
        f"- **Archive Counts:** {counts.get('verified', 0)} verified / {counts.get('rejected', 0)} rejected",
        f"- **API Usage:** {usage.get('ok_calls', 0)}/{usage.get('calls', 0)} calls | "
        f"in={usage.get('total_tokens_in', 0)} out={usage.get('total_tokens_out', 0)} "
        f"cached={usage.get('total_tokens_cached', 0)} | "
        f"cache_cliff_warnings={usage.get('cache_cliff_warnings', 0)}",
        "",
        "## Green — Verified Wins (Ready for Sign-Off)",
        *(green_events or ["- No new wins this run."]),
        "",
        "## Yellow — Paused / Needs 1-Sentence Hint in `STEER.md`",
        *(yellow_events or ["- No stalled branches awaiting steering."]),
        "",
        "## Red — Auto-Killed (Stagnation / Timeout / Rejected)",
        *(red_events or ["- None this run."]),
        "",
    ]
    inbox_path.write_text("\n".join(lines), encoding="utf-8")


def _summarize_parent_for_prompt(parent: AttemptRecord, include_code: bool) -> str:
    """Format parent context without pasting raw weak-model code into stronger models."""
    header = (
        f"- Attempt #{parent.id} | tag=`{parent.strategy_tag}` | "
        f"score={parent.score} | novelty={parent.surprisal_or_novelty} | model={parent.model_used}"
    )
    if include_code:
        snippet = parent.code[:2500]
        return f"{header}\n```python\n{snippet}\n```"
    return f"{header} (raw code omitted to prevent predecessor anchoring; use verified structure + technique cards)"


def _seed_baseline_if_empty(
    problem_id: str,
    problem_dir: Path,
    archive: Archive,
    scoring: str,
    *,
    problems_root: Path,
    runs_root: Path,
    tools_dir: Path,
) -> Optional[AttemptRecord]:
    """Verify baseline.json through sandbox.py if archive has zero verified runs."""
    best = archive.best_verified(problem_id, scoring=scoring)
    if best is not None:
        return best
    baseline_file = problem_dir / "baseline.json"
    if not baseline_file.exists():
        return None
    sol_text = baseline_file.read_text(encoding="utf-8")
    baseline_code = (
        "import json\n"
        f"_DATA = json.loads({sol_text!r})\n"
        "def solve() -> dict:\n"
        "    return _DATA\n"
    )
    res = run_candidate(
        problem_id,
        baseline_code,
        problems_root=problems_root,
        runs_root=runs_root,
        tools_dir=tools_dir,
        timeout_s=60,
    )
    if res.status == "VERIFIED" and res.score is not None and res.solution_data is not None:
        archive.record_attempt(
            problem_id=problem_id,
            parent_id=None,
            strategy_tag="seeded_baseline",
            code=baseline_code,
            score=res.score,
            status="VERIFIED",
            verifier_output_short=f"Seeded baseline score={res.score}",
            receipt_sha256=res.receipt_sha256,
            model_used="deterministic_baseline",
            surprisal_or_novelty=0.5,
        )
        export_verify_best(problem_dir, res.solution_data, res.score, res.receipt_sha256)
    return archive.best_verified(problem_id, scoring=scoring)


def run_evolution(
    *,
    problem_id: str,
    max_minutes: float = 30.0,
    max_rounds: int = 10,
    trial_timeout_s: int = 120,
    db_path: Path = Path("state.db"),
    problems_root: Path = Path("problems"),
    runs_root: Path = Path("runs"),
    tools_dir: Path = Path("tools"),
    inbox_path: Path = Path("INBOX.md"),
    steer_path: Path = Path("STEER.md"),
    router: Optional[KeyRouter] = None,
) -> dict[str, Any]:
    """Run FrugalEvo + Luby restarts + 3-turn hard wipes for a single problem."""
    problem_dir = problems_root / problem_id
    lock = verify_problem_lock(problem_dir)
    scoring = lock.get("scoring", "maximize")
    spec_text = (problem_dir / "SPEC.md").read_text(encoding="utf-8")

    # Byte-identical static system prefix across all calls for implicit prefix caching.
    frozen_system = f"{STATIC_SYSTEM_PROMPT}\n--- LOCKED PROBLEM SPEC ---\n{spec_text}"

    archive = Archive(db_path=db_path, tools_dir=tools_dir)
    if router is None:
        router = KeyRouter(db_path=db_path)

    # Hydrate from Git-backed snapshot if running on a fresh stateless runner.
    snapshot_path = problem_dir / "archive_verified.json"
    archive.import_verified_json(snapshot_path)

    best = _seed_baseline_if_empty(
        problem_id,
        problem_dir,
        archive,
        scoring,
        problems_root=problems_root,
        runs_root=runs_root,
        tools_dir=tools_dir,
    )
    steering_hint = read_steering_hint(steer_path)

    deadline = time.monotonic() + max(1.0, max_minutes) * 60.0
    green_events: list[str] = []
    yellow_events: list[str] = []
    red_events: list[str] = []

    luby_idx = 1
    round_num = 0
    escalation_level = 0
    stagnant_rounds = 0

    while round_num < max_rounds and time.monotonic() < deadline:
        round_num += 1
        luby_budget = luby_sequence(luby_idx) * LUBY_UNIT_ROUNDS

        parents = archive.sample_parents(problem_id, scoring=scoring, k=3)
        cards = archive.read_technique_cards()
        tools = archive.list_tools()
        tools_desc = ", ".join(f"{t['name']} ({t['summary']})" for t in tools) or "none yet"

        next_model, _ = ESCALATION_LADDER[min(escalation_level, len(ESCALATION_LADDER) - 1)]
        include_parent_code = not next_model.startswith("gemini-4")
        parent_summary = "\n".join(
            _summarize_parent_for_prompt(p, include_code=include_parent_code) for p in parents
        ) or "No verified parents yet."

        # Step A: Propose 3-4 distinct mathematical/algorithmic strategies (1 fresh prompt).
        propose_prompt = (
            f"Current best verified score: {best.score if best else 'None'}.\n"
            f"Human steering hint (STEER.md): {steering_hint or 'None'}.\n"
            f"Reusable tools in tools/: {tools_desc}\n"
            f"Verified Parents:\n{parent_summary}\n\n"
            f"Condition-Gated Technique Cards:\n{cards}\n\n"
            f"Propose {NUM_PROPOSED_STRATEGIES} DISTINCT mathematical or algorithmic strategies "
            "for `solve() -> dict`. Return ONLY a JSON array of objects with keys: "
            '`strategy_tag`, `hypothesis`, `trigger`, `anti_conditions`, `novelty_score` (0.0-1.0), '
            "and `code` (complete standalone Python script defining `def solve() -> dict:`)."
        )

        try:
            resp = router.generate(
                propose_prompt,
                system_instruction=frozen_system,
                escalation_level=escalation_level,
                max_output_tokens=16384,
            )
            proposals = extract_json_payload(resp.text)
            if not isinstance(proposals, list) or not proposals:
                raise ValueError("Expected non-empty JSON array of strategy proposals")
        except Exception as exc:  # noqa: BLE001
            red_events.append(f"- Round {round_num}: proposal generation failed (`{type(exc).__name__}: {exc}`).")
            escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)
            continue

        # Step B: 1 fast trial per proposed strategy (mechanical ranking via sandbox.py).
        trial_results: list[tuple[dict[str, Any], SandboxResult, int]] = []
        for prop in proposals[:NUM_PROPOSED_STRATEGIES]:
            if time.monotonic() >= deadline:
                break
            tag = str(prop.get("strategy_tag", f"strat_r{round_num}"))[:80]
            code = str(prop.get("code", "")).strip()
            if not code or "def solve" not in code:
                continue
            sres = run_candidate(
                problem_id,
                code,
                problems_root=problems_root,
                runs_root=runs_root,
                tools_dir=tools_dir,
                timeout_s=trial_timeout_s,
            )
            parent_id = parents[0].id if parents else None
            attempt_id = archive.record_attempt(
                problem_id=problem_id,
                parent_id=parent_id,
                strategy_tag=tag,
                code=code,
                score=sres.score,
                status=sres.status,
                verifier_output_short=sres.error or f"score={sres.score}",
                receipt_sha256=sres.receipt_sha256,
                model_used=resp.model,
                tokens_in=resp.tokens_in,
                tokens_out=resp.tokens_out,
                surprisal_or_novelty=float(prop.get("novelty_score", 0.5) or 0.5),
            )
            if sres.status == "VERIFIED" and sres.score is not None:
                trial_results.append((prop, sres, attempt_id))
                if is_better(sres.score, best.score if best else None, scoring):
                    best = archive.best_verified(problem_id, scoring=scoring)
                    if sres.solution_data is not None:
                        export_verify_best(problem_dir, sres.solution_data, sres.score, sres.receipt_sha256)
                    archive.append_technique_card(
                        title=tag,
                        trigger=str(prop.get("trigger", prop.get("hypothesis", "Valid construction"))),
                        technique=str(prop.get("hypothesis", tag)),
                        anti_conditions=str(prop.get("anti_conditions", "Timeouts or collinear triples")),
                        verified_score=sres.score,
                        receipt_sha256=sres.receipt_sha256,
                    )
                    green_events.append(
                        f"- Round {round_num} (`{tag}`): NEW BEST **{sres.score}** "
                        f"(receipt `{sres.receipt_sha256[:16]}`)"
                    )
                    stagnant_rounds = 0
                    escalation_level = 0
            else:
                red_events.append(
                    f"- Trial `{tag}` rejected ({sres.error}, receipt `{sres.receipt_sha256[:12]}`)."
                )

        if not trial_results:
            stagnant_rounds += 1
            escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)
            if stagnant_rounds >= STAGNATION_KILL_ROUNDS:
                yellow_events.append(
                    f"- Round {round_num}: {STAGNATION_KILL_ROUNDS} stagnant rounds without verified improvement; "
                    "Luby restart triggered. Add a hint in `STEER.md` if needed."
                )
                luby_idx += 1
                stagnant_rounds = 0
            continue

        # Step C: Refine ONLY the winning strategy with hard 3-turn chat wipe + Luby budget.
        # Note: omit previous_interaction_id so rotating across 8 projects never hits project-scoped 404s.
        trial_results.sort(key=lambda item: float(item[1].score), reverse=(scoring == "maximize"))
        win_prop, win_res, win_id = trial_results[0]
        win_tag = str(win_prop.get("strategy_tag", "winner"))
        current_code = str(win_prop.get("code", ""))
        current_score = float(win_res.score)
        last_diag = f"Verified score={current_score}. Stdout: {win_res.stdout_compact[:1000]}"

        refine_turns = min(HARD_TURN_WIPE_LIMIT, max(1, luby_budget))
        branch_improved = False

        for turn in range(1, refine_turns + 1):
            if time.monotonic() >= deadline:
                break
            refine_prompt = (
                f"Winning strategy `{win_tag}` achieved verified score={current_score} "
                f"(global best={best.score if best else current_score}).\n"
                f"Diagnostics from clean sandbox:\n{last_diag}\n\n"
                "Improve the algorithm/search to beat the current score. "
                "Return ONE ```python ... ``` block defining `def solve() -> dict:`."
            )
            try:
                r_resp = router.generate(
                    refine_prompt,
                    system_instruction=frozen_system,
                    escalation_level=escalation_level,
                    max_output_tokens=16384,
                )
                refined_code = extract_python_code(r_resp.text)
            except Exception as exc:  # noqa: BLE001
                red_events.append(f"- Refine `{win_tag}` turn {turn} failed: `{exc}`")
                escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)
                break

            r_sres = run_candidate(
                problem_id,
                refined_code,
                problems_root=problems_root,
                runs_root=runs_root,
                tools_dir=tools_dir,
                timeout_s=trial_timeout_s,
            )
            archive.record_attempt(
                problem_id=problem_id,
                parent_id=win_id,
                strategy_tag=f"{win_tag}_ref{turn}",
                code=refined_code,
                score=r_sres.score,
                status=r_sres.status,
                verifier_output_short=r_sres.error or f"score={r_sres.score}",
                receipt_sha256=r_sres.receipt_sha256,
                model_used=r_resp.model,
                tokens_in=r_resp.tokens_in,
                tokens_out=r_resp.tokens_out,
            )
            if r_sres.status == "VERIFIED" and r_sres.score is not None:
                if is_better(r_sres.score, current_score, scoring):
                    current_score = r_sres.score
                    current_code = refined_code
                    branch_improved = True
                if is_better(r_sres.score, best.score if best else None, scoring):
                    best = archive.best_verified(problem_id, scoring=scoring)
                    if r_sres.solution_data is not None:
                        export_verify_best(problem_dir, r_sres.solution_data, r_sres.score, r_sres.receipt_sha256)
                    green_events.append(
                        f"- Refine `{win_tag}` turn {turn}: NEW BEST **{r_sres.score}** "
                        f"(receipt `{r_sres.receipt_sha256[:16]}`)"
                    )
                    stagnant_rounds = 0
                    escalation_level = 0
                last_diag = f"Verified score={r_sres.score}. Stdout: {r_sres.stdout_compact[:1000]}"
            else:
                last_diag = f"REJECTED: {r_sres.error}. Stderr: {r_sres.stderr_compact[:1000]}"
                escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)

        if not branch_improved:
            stagnant_rounds += 1
        if stagnant_rounds >= STAGNATION_KILL_ROUNDS:
            yellow_events.append(
                f"- Branch `{win_tag}` hit {STAGNATION_KILL_ROUNDS}-round stagnation kill-switch; "
                f"executing Luby restart #{luby_idx + 1}."
            )
            luby_idx += 1
            stagnant_rounds = 0

    # Persist verified snapshot for stateless cloud runners & update INBOX.md.
    archive.export_verified_json(problem_id, snapshot_path)
    counts = archive.counts(problem_id)
    usage = router.usage_summary()
    write_inbox(
        inbox_path,
        problem_id=problem_id,
        best=best,
        green_events=green_events,
        yellow_events=yellow_events,
        red_events=red_events,
        counts=counts,
        usage=usage,
    )
    return {
        "problem_id": problem_id,
        "rounds_executed": round_num,
        "best_score": best.score if best else None,
        "counts": counts,
        "usage": usage,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="FrugalEvo Math Discovery Harness (Phase 1)")
    parser.add_argument("--problem", required=True, help="Problem ID under problems/")
    parser.add_argument("--max-minutes", type=float, default=30.0, help="Wall-clock budget in minutes")
    parser.add_argument("--max-rounds", type=int, default=10, help="Maximum FrugalEvo rounds")
    parser.add_argument("--trial-timeout", type=int, default=120, help="Per-candidate timeout seconds")
    args = parser.parse_args()

    summary = run_evolution(
        problem_id=args.problem,
        max_minutes=args.max_minutes,
        max_rounds=args.max_rounds,
        trial_timeout_s=args.trial_timeout,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
