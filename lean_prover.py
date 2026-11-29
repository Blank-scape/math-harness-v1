"""Two-Way Lean 4 Falsification Cascade + Minimal h1 Proving Loop + ProofAug."""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from archive import Archive
from axle_client import AxleCloudClient, format_axle_diagnostics, lookup_mathlib
from evolve import HARD_TURN_WIPE_LIMIT, STAGNATION_KILL_ROUNDS, luby_sequence, read_steering_hint
from key_router import ESCALATION_LADDER
from lean_guard import (
    check_statement_preserved,
    scan_candidate_source,
    verify_lean_lock,
)
from lean_router import LeanRouter
from sandbox import cliff_compact

ZERO_TOKEN_TACTICS: tuple[str, ...] = (
    "by grind",
    "by bv_decide",
    "by omega",
    "by simp",
    "by aesop",
)

LEAN_SYSTEM_PROMPT = """You are a formal Lean 4.36.0 + Mathlib theorem prover.
Non-negotiable rules:
1. NEVER use sorry, admit, axiom, partial, unsafe, local notation/infix, macro, syntax, elab, @[csimp], @[implemented_by], @[extern], native_decide, or debug options.
2. NEVER modify or weaken the target theorem signature from Statement.lean.
3. Output ONE ```lean ... ``` code block containing a complete compiling Lean 4 file starting with `import Mathlib` (plus any valid helper lemmas and the target theorem proved completely).
4. If the statement is provably FALSE, do not fabricate a proof; instead write a complete proof of its negation `theorem <name> : ¬ (...) := by ...` using only standard axioms.
"""


def extract_lean_code(text: str) -> str:
    """Extract Lean 4 code block from LLM output, stripping any prose before `import`."""
    def _clean(raw: str) -> str:
        m_imp = re.search(r"(?m)^[ \t]*import\s+\S+", raw)
        if m_imp:
            return raw[m_imp.start():].strip() + "\n"
        idx = raw.find("import Mathlib")
        if idx != -1:
            return raw[idx:].strip() + "\n"
        return raw.strip() + "\n"

    lean_blocks = re.findall(r"```(?:lean4?|lean)\s*([\s\S]*?)```", text, re.I)
    if lean_blocks:
        for blk in reversed(lean_blocks):
            if "theorem " in blk or "import " in blk:
                return _clean(blk)
        return _clean(lean_blocks[-1])

    any_blocks = re.findall(r"```\s*([\s\S]*?)```", text)
    for blk in reversed(any_blocks):
        if "theorem " in blk or "import " in blk:
            return _clean(blk)

    if "import " in text and "theorem " in text:
        return _clean(text)
    raise ValueError("No Lean code block found in LLM response")


def _replace_target_sorry(stmt_src: str, target_theorem: str, replacement_proof: str) -> str:
    """Replace the target theorem's `:= by sorry` / `:= sorry` with a tactic block."""
    esc = re.escape(target_theorem)
    pat = re.compile(
        rf"((?:theorem|lemma)\s+{esc}\b[\s\S]*?:=)\s*(?:by\s+)?sorry\b"
    )
    new_src, count = pat.subn(rf"\1 {replacement_proof}", stmt_src, count=1)
    if count == 0:
        # Fallback: replace final `by sorry` or `sorry`
        new_src = re.sub(r":=\s*(?:by\s+)?sorry\s*$", f":= {replacement_proof}\n", stmt_src.strip())
    return new_src


def _write_receipt(
    runs_root: Path,
    *,
    problem_id: str,
    outcome: str,
    lean_code: str,
    diagnostics: str,
    model_used: str,
    axle_info: Optional[dict[str, Any]] = None,
) -> tuple[Path, str]:
    """Write immutable SHA-256 receipt JSON for a Lean proving/disproving attempt."""
    run_id = f"lean_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
    rdir = runs_root / run_id
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "candidate.lean").write_text(lean_code, encoding="utf-8")
    (rdir / "diagnostics.log").write_text(diagnostics, encoding="utf-8")

    core = {
        "run_id": run_id,
        "problem_id": problem_id,
        "outcome": outcome,
        "model_used": model_used,
        "candidate_sha256": hashlib.sha256(lean_code.encode("utf-8")).hexdigest(),
        "diagnostics_sha256": hashlib.sha256(diagnostics.encode("utf-8")).hexdigest(),
        "axle_request_id": (axle_info or {}).get("request_id"),
        "axle_environment": (axle_info or {}).get("environment"),
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    canonical = json.dumps(core, sort_keys=True, separators=(",", ":"))
    receipt_sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    receipt = {**core, "receipt_sha256": receipt_sha}
    rpath = rdir / "receipt.json"
    rpath.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return rpath, receipt_sha


def _write_explanation(
    problem_dir: Path,
    *,
    problem_id: str,
    outcome: str,
    target_theorem: str,
    receipt_sha256: str,
    summary_note: str,
    spec_text: str,
) -> Path:
    """Write EXPLANATION.md with explicit machine-verified vs prose scope labeling."""
    path = problem_dir / "EXPLANATION.md"
    content = (
        f"# Verification Summary: `{problem_id}`\n\n"
        f"- **Machine-Verified Status:** `{outcome}`\n"
        f"- **Target Declaration:** `{target_theorem}`\n"
        f"- **Immutable Receipt SHA-256:** `{receipt_sha256}`\n"
        f"- **Checked Scope:** Verified by `lean_guard.py` pre-kernel anti-cheat scanner "
        "(no `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, "
        "`local notation`, or debug flags) AND Axiom AXLE `verify_proof` on `lean-4.36.0` + Mathlib.\n\n"
        f"## Summary (Prose — Unformalized Outside Lean File)\n\n{summary_note}\n\n"
        f"## Locked Problem Context\n\n{spec_text[:1500]}\n"
    )
    path.write_text(content, encoding="utf-8")
    return path


def _harvest_green_lemmas(
    problem_dir: Path,
    repaired_src: str,
    axle: AxleCloudClient,
) -> int:
    """Extract zero-sorry helper lemmas from repaired_src and persist verified ones to PROVED_CACHE.lean."""
    cache_path = problem_dir / "PROVED_CACHE.lean"
    existing = cache_path.read_text(encoding="utf-8") if cache_path.exists() else "-- Green Verified Helper Lemmas\n"
    added = 0
    for m in re.finditer(r"(?m)^(?:private\s+)?lemma\s+([A-Za-z0-9_.']+).*?(?=^(?:theorem|lemma|def|end)\s|\Z)", repaired_src, re.S):
        name = m.group(1)
        block = m.group(0).strip()
        if "sorry" in block or "admit" in block or name in existing:
            continue
        scan = scan_candidate_source(block, allow_sorry=False)
        if not scan.passed:
            continue
        probe = f"import Mathlib\n\n{block}\n"
        chk = axle.check(probe)
        errs = getattr(getattr(chk, "lean_messages", None), "errors", None) or []
        if not errs:
            existing = existing.rstrip() + "\n\n" + block + "\n"
            added += 1
    if added:
        cache_path.write_text(existing, encoding="utf-8")
    return added


def _query_loogle_hints(goal_text: str) -> str:
    """Extract key identifiers from failing goal state and fetch verified Mathlib signatures."""
    tokens = re.findall(r"\b[A-Z][A-Za-z0-9_.']+\b", goal_text)
    seen: list[str] = []
    for t in tokens:
        if t not in seen and t not in ("Prop", "Type", "Nat", "Int", "Real", "Rat", "Finset", "Set"):
            seen.append(t)
    hints: list[str] = []
    for sym in seen[:3]:
        for h in lookup_mathlib(sym, max_hits=3):
            hints.append(f"- `{h['name']}` : `{h['type']}`")
    return "\n".join(hints[:6]) if hints else "None fetched."


def _is_verified_negation(vp: Any) -> bool:
    """AXLE verify_proof(..., verify_negation=True) sets vp.negation.okay=True on valid disproof."""
    neg = getattr(vp, "negation", None)
    return bool(getattr(neg, "okay", False))


def _try_deterministic_disproof(
    stmt_src: str,
    target_theorem: str,
    disprove_results: dict[str, Any],
    negated_map: dict[str, Any],
    axle: AxleCloudClient,
    router: LeanRouter,
    frozen_system: str,
) -> Optional[tuple[str, Any]]:
    """Attempt to lift an AXLE `disprove` hit into a kernel-checked Lean negation proof."""
    neg_prop = str(negated_map.get(target_theorem, "")).strip()
    result_text = str(disprove_results.get(target_theorem, ""))

    # 1. Zero-token witness extraction for single-variable counterexamples (e.g. `n := 40`).
    candidates: list[str] = []
    witness_match = re.search(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*:=\s*(-?\d+)", result_text)
    if neg_prop and witness_match:
        wval = witness_match.group(2)
        for tactic in (
            f"by intro h; have hw := h {wval}; norm_num [Nat.Prime] at hw",
            f"by intro h; have hw := h {wval}; norm_num at hw",
            f"by intro h; have hw := h {wval}; decide",
            f"by intro h; have hw := h {wval}; simp_all [Nat.Prime]",
        ):
            candidates.append(
                f"import Mathlib\n\ntheorem {target_theorem} : {neg_prop} := {tactic}\n"
            )

    for cand in candidates:
        scan = scan_candidate_source(cand, allow_sorry=False)
        if not scan.passed:
            continue
        vp = axle.verify_proof(formal_statement=stmt_src, content=cand, verify_negation=True)
        if _is_verified_negation(vp):
            return cand, vp

    # 2. If zero-token synthesis didn't close, spend 1 LLM turn to formalize the counterexample.
    prompt = (
        f"AXLE `disprove` reported a counterexample for `{target_theorem}`:\n"
        f"Negated proposition: `{neg_prop}`\n"
        f"Counterexample output:\n{cliff_compact(result_text)}\n\n"
        f"Write a complete zero-`sorry` Lean 4 file proving `theorem {target_theorem} : {neg_prop} := by ...`."
    )
    try:
        resp = router.generate(prompt, system_instruction=frozen_system, escalation_level=0)
        cand = extract_lean_code(resp.text)
        scan = scan_candidate_source(cand, allow_sorry=False)
        if scan.passed:
            vp = axle.verify_proof(formal_statement=stmt_src, content=cand, verify_negation=True)
            if _is_verified_negation(vp):
                return cand, vp
    except Exception:  # noqa: BLE001
        pass
    return None


def _update_status(
    problem_dir: Path,
    *,
    state: str,
    best_open_sorries: Optional[int],
    stagnant_rounds: int,
    flat_open_rounds: int,
    last_goal_state: str = "",
    receipt_sha256: str = "",
) -> None:
    status = {
        "problem_id": problem_dir.name,
        "state": state,
        "best_open_sorries": best_open_sorries,
        "stagnant_rounds": stagnant_rounds,
        "flat_open_rounds": flat_open_rounds,
        "last_goal_state": last_goal_state[:1000],
        "receipt_sha256": receipt_sha256,
        "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (problem_dir / "STATUS.json").write_text(json.dumps(status, indent=2), encoding="utf-8")


def prove_or_disprove_problem(
    problem_id: str,
    *,
    max_minutes: float = 10.0,
    max_rounds: int = 4,
    lean_root: Path = Path("lean_problems"),
    runs_root: Path = Path("runs"),
    db_path: Path = Path("state.db"),
    steer_path: Path = Path("STEER.md"),
    router: Optional[LeanRouter] = None,
    axle: Optional[AxleCloudClient] = None,
) -> dict[str, Any]:
    """Run Stage A (Certified Falsification Cascade) + Stage B (h1 + ProofAug) on one problem."""
    problem_dir = lean_root / problem_id
    lock = verify_lean_lock(problem_dir)
    target_theorem = lock["target_theorem"]
    axle_env = lock.get("axle_environment", "lean-4.36.0")

    stmt_src = (problem_dir / "Statement.lean").read_text(encoding="utf-8")
    spec_text = (problem_dir / "SPEC.md").read_text(encoding="utf-8")
    frozen_system = f"{LEAN_SYSTEM_PROMPT}\n--- LOCKED SPEC ---\n{spec_text}\n--- STATEMENT ---\n{stmt_src}"

    archive = Archive(db_path=db_path)
    if router is None:
        router = LeanRouter(db_path=db_path)
    if axle is None:
        axle = AxleCloudClient(environment=axle_env)

    # Check if already solved/refuted cleanly.
    proof_file = problem_dir / "Proof.lean"
    status_file = problem_dir / "STATUS.json"
    if status_file.exists():
        cur_status = json.loads(status_file.read_text(encoding="utf-8"))
        if cur_status.get("state") in ("PROVED_VERIFIED", "REFUTED_VERIFIED") and proof_file.exists():
            return {
                "problem_id": problem_id,
                "outcome": cur_status["state"],
                "receipt_sha256": cur_status.get("receipt_sha256", ""),
                "rounds": 0,
                "open_sorries": 0,
            }

    # --- STAGE A: Certified Falsification Cascade & $0 Deterministic Tactics ---
    for tactic in ZERO_TOKEN_TACTICS:
        cand = _replace_target_sorry(stmt_src, target_theorem, tactic)
        scan = scan_candidate_source(cand, allow_sorry=False)
        if not scan.passed:
            continue
        vp = axle.verify_proof(formal_statement=stmt_src, content=cand)
        if getattr(vp, "okay", False):
            rpath, rsha = _write_receipt(
                runs_root,
                problem_id=problem_id,
                outcome="PROVED_VERIFIED",
                lean_code=cand,
                diagnostics=f"Closed with zero-token tactic `{tactic}`",
                model_used="deterministic_axle",
                axle_info=getattr(vp, "info", None),
            )
            proof_file.write_text(cand, encoding="utf-8")
            _write_explanation(
                problem_dir,
                problem_id=problem_id,
                outcome="PROVED_VERIFIED",
                target_theorem=target_theorem,
                receipt_sha256=rsha,
                summary_note=f"Closed directly via deterministic Lean tactic `{tactic}`.",
                spec_text=spec_text,
            )
            _update_status(
                problem_dir,
                state="PROVED_VERIFIED",
                best_open_sorries=0,
                stagnant_rounds=0,
                flat_open_rounds=0,
                receipt_sha256=rsha,
            )
            archive.record_attempt(
                problem_id=problem_id,
                parent_id=None,
                strategy_tag=f"zero_token_{tactic.replace(' ', '_')}",
                code=cand,
                score=1.0,
                status="VERIFIED",
                verifier_output_short="PROVED_VERIFIED",
                receipt_sha256=rsha,
                model_used="deterministic_axle",
            )
            return {"problem_id": problem_id, "outcome": "PROVED_VERIFIED", "receipt_sha256": rsha, "rounds": 0, "open_sorries": 0}

    # Run AXLE disprove (with explicit NONE abstention when no counterexample is found).
    dp = axle.disprove(content=stmt_src, names=[target_theorem])
    disproved = getattr(dp, "disproved_theorems", None) or []
    if target_theorem in disproved or disproved:
        lifted = _try_deterministic_disproof(
            stmt_src,
            target_theorem,
            getattr(dp, "results", {}) or {},
            getattr(dp, "negated", {}) or {},
            axle,
            router,
            frozen_system,
        )
        if lifted is not None:
            disproof_src, vp = lifted
            diag = cliff_compact(json.dumps(getattr(dp, "results", {}), default=str))
            _, rsha = _write_receipt(
                runs_root,
                problem_id=problem_id,
                outcome="REFUTED_VERIFIED",
                lean_code=disproof_src,
                diagnostics=diag,
                model_used="axle_disprove",
                axle_info=getattr(vp, "info", None),
            )
            proof_file.write_text(disproof_src, encoding="utf-8")
            (problem_dir / "Disproof.lean").write_text(disproof_src, encoding="utf-8")
            _write_explanation(
                problem_dir,
                problem_id=problem_id,
                outcome="REFUTED_VERIFIED",
                target_theorem=target_theorem,
                receipt_sha256=rsha,
                summary_note=f"Certified kernel-checked disproof via AXLE disprove (`{target_theorem}`).\n\n{diag}",
                spec_text=spec_text,
            )
            _update_status(
                problem_dir,
                state="REFUTED_VERIFIED",
                best_open_sorries=0,
                stagnant_rounds=0,
                flat_open_rounds=0,
                receipt_sha256=rsha,
            )
            archive.record_attempt(
                problem_id=problem_id,
                parent_id=None,
                strategy_tag="axle_disprove_kernel",
                code=disproof_src,
                score=1.0,
                status="VERIFIED",
                verifier_output_short="REFUTED_VERIFIED",
                receipt_sha256=rsha,
                model_used="axle_disprove",
            )
            return {"problem_id": problem_id, "outcome": "REFUTED_VERIFIED", "receipt_sha256": rsha, "rounds": 0, "open_sorries": 0}

    # --- STAGE B: Minimal h1 Single-Agent Proving Loop + ProofAug ---
    deadline = time.monotonic() + max(0.5, max_minutes) * 60.0
    steering_hint = read_steering_hint(steer_path)
    cache_path = problem_dir / "PROVED_CACHE.lean"
    if not cache_path.exists():
        cache_path.write_text("-- Green Verified Helper Lemmas\n", encoding="utf-8")

    best_open_sorries: Optional[int] = None
    stagnant_rounds = 0
    flat_open_rounds = 0
    escalation_level = 0
    luby_idx = 1
    rounds_run = 0
    last_diag = "No prior attempt yet; inspect Statement.lean carefully and prove step-by-step."
    last_goal_state = ""
    loogle_hints = "None yet."

    while rounds_run < max_rounds and time.monotonic() < deadline:
        rounds_run += 1
        luby_turns = min(HARD_TURN_WIPE_LIMIT, luby_sequence(luby_idx))
        round_improved = False

        for turn in range(1, luby_turns + 1):
            if time.monotonic() >= deadline:
                break
            proved_cache = cache_path.read_text(encoding="utf-8")[-2500:]
            cards = archive.read_technique_cards(max_chars=1800)
            prompt = (
                f"Round {rounds_run}, Fresh Turn {turn}/{luby_turns} (hard chat reset).\n"
                f"Human steering hint (STEER.md): {steering_hint or 'None'}\n"
                f"Verified Helper Lemmas (PROVED_CACHE.lean):\n{proved_cache}\n\n"
                f"Condition-Gated Technique Cards:\n{cards}\n\n"
                f"Last Lean Diagnostics / Failing Subgoals:\n{last_diag}\n\n"
                f"Loogle Verified Mathlib Hits:\n{loogle_hints}\n\n"
                f"Produce ONE ```lean ... ``` block copying the exact theorem header `{target_theorem}` "
                "from `Statement.lean` verbatim up to `:= by` and proving it completely with zero `sorry` "
                "(or proving its exact negation `¬ (...)` if you discover a concrete counterexample)."
            )

            try:
                resp = router.generate(
                    prompt,
                    system_instruction=frozen_system,
                    escalation_level=escalation_level,
                    max_output_tokens=12288,
                )
                cand_src = extract_lean_code(resp.text)
            except Exception as exc:  # noqa: BLE001
                last_diag = f"Generation error: {type(exc).__name__}: {exc}"
                escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)
                continue

            # 1. Pre-kernel exploit & signature scanner (hard mechanical rejection on security violations).
            sec_scan = scan_candidate_source(cand_src, allow_sorry=True)
            if not sec_scan.passed:
                _, rsha = _write_receipt(
                    runs_root,
                    problem_id=problem_id,
                    outcome="REJECTED_GUARD",
                    lean_code=cand_src,
                    diagnostics="; ".join(sec_scan.violations),
                    model_used=resp.model,
                )
                archive.record_attempt(
                    problem_id=problem_id,
                    parent_id=None,
                    strategy_tag="lean_guard_rejected",
                    code=cand_src,
                    score=0.0,
                    status="REJECTED",
                    verifier_output_short="; ".join(sec_scan.violations),
                    receipt_sha256=rsha,
                    model_used=resp.model,
                    tokens_in=resp.tokens_in,
                    tokens_out=resp.tokens_out,
                )
                last_diag = "REJECTED by pre-kernel security scanner: " + "; ".join(sec_scan.violations)
                escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)
                continue

            sig_ok, sig_msg = check_statement_preserved(
                stmt_src, cand_src, target_theorem, allow_negated=True
            )
            if not sig_ok:
                last_diag = f"REJECTED signature mismatch: {sig_msg}"
                escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)
                continue

            # 2. Strict AXLE kernel verification (only if zero-sorry/admit).
            is_neg = sig_msg.startswith("Negated")
            complete_scan = scan_candidate_source(cand_src, allow_sorry=False)
            vp = None
            if complete_scan.passed:
                vp = axle.verify_proof(
                    formal_statement=stmt_src,
                    content=cand_src,
                    verify_negation=is_neg,
                )
                verified_ok = _is_verified_negation(vp) if is_neg else bool(getattr(vp, "okay", False))
                if verified_ok:
                    outcome = "REFUTED_VERIFIED" if is_neg else "PROVED_VERIFIED"
                    diag = format_axle_diagnostics(vp) or outcome
                    _, rsha = _write_receipt(
                        runs_root,
                        problem_id=problem_id,
                        outcome=outcome,
                        lean_code=cand_src,
                        diagnostics=diag,
                        model_used=resp.model,
                        axle_info=getattr(vp, "info", None),
                    )
                    proof_file.write_text(cand_src, encoding="utf-8")
                    _write_explanation(
                        problem_dir,
                        problem_id=problem_id,
                        outcome=outcome,
                        target_theorem=target_theorem,
                        receipt_sha256=rsha,
                        summary_note=f"Solved by `{resp.model}` ({resp.thinking_level}) and verified cleanly via AXLE `{axle_env}`.",
                        spec_text=spec_text,
                    )
                    _update_status(
                        problem_dir,
                        state=outcome,
                        best_open_sorries=0,
                        stagnant_rounds=0,
                        flat_open_rounds=0,
                        receipt_sha256=rsha,
                    )
                    archive.record_attempt(
                        problem_id=problem_id,
                        parent_id=None,
                        strategy_tag=f"lean_{resp.model}",
                        code=cand_src,
                        score=1.0,
                        status="VERIFIED",
                        verifier_output_short=outcome,
                        receipt_sha256=rsha,
                        model_used=resp.model,
                        tokens_in=resp.tokens_in,
                        tokens_out=resp.tokens_out,
                    )
                    archive.append_technique_card(
                        title=f"Lean4-{problem_id}",
                        trigger=f"Theorem `{target_theorem}` in `{axle_env}`",
                        technique=f"Solved via `{resp.model}` with AXLE diagnostics + Loogle hints.",
                        anti_conditions="Avoid unverified lemma names or `Nat.sub` truncation.",
                        verified_score=1.0,
                        receipt_sha256=rsha,
                    )
                    return {
                        "problem_id": problem_id,
                        "outcome": outcome,
                        "receipt_sha256": rsha,
                        "rounds": rounds_run,
                        "open_sorries": 0,
                    }

            # 3. Zero-token AXLE repair & ProofAug block lifting on failing/partial proof.
            repaired_res = axle.repair_proofs(
                content=cand_src,
                terminal_tactics=["grind", "omega", "norm_num", "simp", "decide", "aesop"],
            )
            repaired_src = getattr(repaired_res, "content", None) or cand_src
            if getattr(repaired_res, "okay", False) and scan_candidate_source(repaired_src, allow_sorry=False).passed:
                vp_rep = axle.verify_proof(formal_statement=stmt_src, content=repaired_src, verify_negation=is_neg)
                if _is_verified_negation(vp_rep) if is_neg else bool(getattr(vp_rep, "okay", False)):
                    outcome = "REFUTED_VERIFIED" if is_neg else "PROVED_VERIFIED"
                    _, rsha = _write_receipt(
                        runs_root,
                        problem_id=problem_id,
                        outcome=outcome,
                        lean_code=repaired_src,
                        diagnostics="Verified after AXLE repair_proofs",
                        model_used=f"{resp.model}+axle_repair",
                        axle_info=getattr(vp_rep, "info", None),
                    )
                    proof_file.write_text(repaired_src, encoding="utf-8")
                    _write_explanation(
                        problem_dir,
                        problem_id=problem_id,
                        outcome=outcome,
                        target_theorem=target_theorem,
                        receipt_sha256=rsha,
                        summary_note=f"Solved by `{resp.model}` and repaired cleanly via AXLE `repair_proofs`.",
                        spec_text=spec_text,
                    )
                    _update_status(
                        problem_dir,
                        state=outcome,
                        best_open_sorries=0,
                        stagnant_rounds=0,
                        flat_open_rounds=0,
                        receipt_sha256=rsha,
                    )
                    return {"problem_id": problem_id, "outcome": outcome, "receipt_sha256": rsha, "rounds": rounds_run, "open_sorries": 0}

            green_added = _harvest_green_lemmas(problem_dir, repaired_src, axle)
            s2l = axle.sorry2lemma(content=repaired_src, extract_errors=True)
            lifted_src = getattr(s2l, "content", None) or repaired_src
            eps = axle.extract_proof_states(content=lifted_src)
            states = getattr(eps, "proof_states", None) or []
            open_sorries = max(1, len(states) + len(getattr(s2l, "lemma_names", None) or []))

            if best_open_sorries is None or open_sorries < best_open_sorries or green_added > 0:
                best_open_sorries = open_sorries if best_open_sorries is None else min(best_open_sorries, open_sorries)
                round_improved = True

            goal_lines = "\n".join(
                f"Line {getattr(st, 'line', '?')}: {getattr(st, 'proof_state', '')}"
                for st in states[:3]
            )
            vp_diag = format_axle_diagnostics(vp if vp is not None else repaired_res)
            last_goal_state = cliff_compact(goal_lines or vp_diag, head=600, tail=600)
            last_diag = cliff_compact(
                f"{vp_diag}\n--- EXTRACTED PROOF STATES ({open_sorries} open) ---\n{goal_lines}"
            )
            loogle_hints = _query_loogle_hints(goal_lines + "\n" + vp_diag)
            escalation_level = min(escalation_level + 1, len(ESCALATION_LADDER) - 1)

        if round_improved:
            stagnant_rounds = 0
            flat_open_rounds = 0
        else:
            stagnant_rounds += 1
            if best_open_sorries is not None and rounds_run >= 2:
                flat_open_rounds += 1

        if flat_open_rounds >= 2 or stagnant_rounds >= STAGNATION_KILL_ROUNDS:
            _update_status(
                problem_dir,
                state="PAUSED_YELLOW",
                best_open_sorries=best_open_sorries,
                stagnant_rounds=stagnant_rounds,
                flat_open_rounds=flat_open_rounds,
                last_goal_state=last_goal_state,
            )
            return {
                "problem_id": problem_id,
                "outcome": "PAUSED_YELLOW",
                "receipt_sha256": "",
                "rounds": rounds_run,
                "open_sorries": best_open_sorries,
                "last_goal_state": last_goal_state,
            }
        luby_idx += 1

    _update_status(
        problem_dir,
        state="OPEN",
        best_open_sorries=best_open_sorries,
        stagnant_rounds=stagnant_rounds,
        flat_open_rounds=flat_open_rounds,
        last_goal_state=last_goal_state,
    )
    return {
        "problem_id": problem_id,
        "outcome": "OPEN",
        "receipt_sha256": "",
        "rounds": rounds_run,
        "open_sorries": best_open_sorries,
        "last_goal_state": last_goal_state,
    }
