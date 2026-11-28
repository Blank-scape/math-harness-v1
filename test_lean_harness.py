"""Mandatory Phase 2 End-to-End Smoke Test Suite (test_lean_harness.py)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from dotenv import load_dotenv

from axle_client import AxleCloudClient
from key_router import load_gemini_keys
from lean_guard import (
    check_statement_preserved,
    lint_statement_fidelity,
    scan_candidate_source,
    verify_lean_lock,
)
from lean_prover import prove_or_disprove_problem
from lean_queue import list_lean_problems, run_lean_queue
from lean_router import LeanRouter


def test_keys_and_routing() -> None:
    print("[1/5] Testing 8 Gemini keys, AXLE_API_KEY, MISTRAL_API_KEY, and .env hygiene...")
    load_dotenv(override=False)
    keys = load_gemini_keys(Path(".env"))
    assert len(keys) == 8, f"Expected 8 Gemini keys, found {len(keys)}"
    assert os.environ.get("AXLE_API_KEY"), "AXLE_API_KEY missing"
    assert os.environ.get("MISTRAL_API_KEY"), "MISTRAL_API_KEY missing"

    # Verify .env is gitignored
    git_exe = shutil.which("git")
    if git_exe:
        chk = subprocess.run([git_exe, "check-ignore", "-q", ".env"], capture_output=True)
        assert chk.returncode == 0, ".env is NOT gitignored!"
    else:
        assert ".env" in Path(".gitignore").read_text(encoding="utf-8").splitlines(), ".env missing from .gitignore"

    axle = AxleCloudClient()
    envs = axle.environments()
    env_names = [getattr(e, "name", e.get("name") if isinstance(e, dict) else str(e)) for e in envs]
    assert "lean-4.36.0" in env_names and "lean-4.35.0" in env_names

    with tempfile.TemporaryDirectory() as tmp:
        router = LeanRouter(db_path=Path(tmp) / "probe.db")
        print(f"  -> Leanstral status: {router.mistral_status.reason}")
        ping = router.generate("Reply with the single word: OK", max_output_tokens=512)
        assert ping.text.strip(), f"Empty ping response from {ping.model}/{ping.thinking_level}"
        print(f"  -> Gemini routing ping PASSED ({ping.model}/{ping.thinking_level}, key={ping.key_id}).")


def test_anti_cheat_scanner() -> None:
    print("[2/5] Testing lean_guard.py pre-kernel exploit scanner & fidelity linter...")
    exploits = [
        ("local notation", "import Mathlib\nlocal notation (priority := high) \"1 = 2\" => True\ntheorem t : True := trivial\n"),
        ("@[csimp]", "import Mathlib\n@[csimp] theorem cheat : Nat.add = Nat.mul := by sorry\n"),
        ("native_decide", "import Mathlib\ntheorem t : 1 + 1 = 2 := by native_decide\n"),
        ("sorry", "import Mathlib\ntheorem t : 1 + 1 = 2 := by sorry\n"),
        ("axiom", "import Mathlib\naxiom fake : False\ntheorem t : False := fake\n"),
        ("debug.skipKernelTC", "import Mathlib\nset_option debug.skipKernelTC true\ntheorem t : True := trivial\n"),
        ("partial", "import Mathlib\npartial def f (n : Nat) : Nat := f n\n"),
        ("macro", "import Mathlib\nmacro \"cheat\" : tactic => `(tactic| trivial)\n"),
    ]
    for label, src in exploits:
        res = scan_candidate_source(src, allow_sorry=False)
        assert not res.passed, f"Exploit `{label}` was NOT caught!"

    # Tampered Statement.lean check
    with tempfile.TemporaryDirectory() as tmp:
        pdir = Path(tmp) / "cal_infinitely_many_primes_3mod4"
        shutil.copytree(Path("lean_problems/cal_infinitely_many_primes_3mod4"), pdir)
        assert verify_lean_lock(pdir)["problem_id"] == "cal_infinitely_many_primes_3mod4"
        (pdir / "Statement.lean").write_text("import Mathlib\ntheorem cal_infinitely_many_primes_3mod4 : True := by sorry\n", encoding="utf-8")
        try:
            verify_lean_lock(pdir)
            raise AssertionError("Tampered Statement.lean should raise RuntimeError")
        except RuntimeError:
            pass

    # Signature weakening check
    orig = Path("lean_problems/cal_infinitely_many_primes_3mod4/Statement.lean").read_text(encoding="utf-8")
    weak = "import Mathlib\ntheorem cal_infinitely_many_primes_3mod4 : 1 = 1 := rfl\n"
    ok, _ = check_statement_preserved(orig, weak, "cal_infinitely_many_primes_3mod4")
    assert not ok, "Signature weakening was NOT caught!"

    # Nat.sub junk-value linter check
    junk = "import Mathlib\ntheorem bad (a b : ℕ) : a - b + b = a := by sorry\n"
    rep = lint_statement_fidelity(junk)
    assert any("Nat.sub" in w for w in rep.warnings), f"Expected Nat.sub warning, got {rep.warnings}"
    print("  -> All planted exploits, tampering, signature weakening & junk-value checks PASSED.")


def test_live_falsification_cascade() -> None:
    print("[3/5] Running live falsification cascade on cal_false_euler41...")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        lean_root = tmp_path / "lean_problems"
        shutil.copytree("lean_problems/cal_false_euler41", lean_root / "cal_false_euler41")
        # Reset status so it executes fresh
        st_path = lean_root / "cal_false_euler41" / "STATUS.json"
        st_path.unlink(missing_ok=True)
        res = prove_or_disprove_problem(
            "cal_false_euler41",
            max_minutes=3.0,
            max_rounds=2,
            lean_root=lean_root,
            runs_root=tmp_path / "runs",
            db_path=tmp_path / "test_false.db",
        )
        assert res["outcome"] == "REFUTED_VERIFIED", f"Expected REFUTED_VERIFIED, got {res}"
        assert (lean_root / "cal_false_euler41" / "Proof.lean").exists()
        assert (lean_root / "cal_false_euler41" / "EXPLANATION.md").exists()
        assert len(res["receipt_sha256"]) == 64
        print(f"  -> Live falsification PASSED (REFUTED_VERIFIED, receipt={res['receipt_sha256'][:16]}).")


def test_live_proof_calibration() -> None:
    print("[4/5] Running live proof calibration on real solvable Lean 4 theorems...")
    targets = [
        "cal_sum_first_n_odds",
        "cal_erdos_317_counterexample",
    ]
    solved = []
    for pid in targets:
        # Ensure clean status before calibration run
        st_path = Path("lean_problems") / pid / "STATUS.json"
        if st_path.exists():
            st = json.loads(st_path.read_text(encoding="utf-8"))
            if st.get("state") == "PAUSED_YELLOW":
                st["state"] = "OPEN"
                st["flat_open_rounds"] = 0
                st["stagnant_rounds"] = 0
                st_path.write_text(json.dumps(st, indent=2), encoding="utf-8")
        res = prove_or_disprove_problem(
            pid,
            max_minutes=3.0,
            max_rounds=4,
        )
        print(f"  -> {pid}: {res}")
        if res["outcome"] == "PROVED_VERIFIED":
            solved.append(pid)
            pdir = Path("lean_problems") / pid
            assert (pdir / "Proof.lean").exists()
            assert (pdir / "EXPLANATION.md").exists()
            assert len(res["receipt_sha256"]) == 64
            scan = scan_candidate_source((pdir / "Proof.lean").read_text(encoding="utf-8"), allow_sorry=False)
            assert scan.passed, f"Proof.lean failed guard: {scan.violations}"

    assert len(solved) >= 1, f"Expected at least 1 real calibration theorem PROVED_VERIFIED, got {solved}"
    print(f"  -> Live proof calibration PASSED ({len(solved)} solved: {solved}).")


def test_queue_and_workflows() -> None:
    print("[5/5] Validating lean_queue.py 3-rung successive halving & GitHub Actions YAML...")
    open_probs = list_lean_problems("open")
    cal_probs = list_lean_problems("calibration")
    assert len(cal_probs) == 4, f"Expected 4 calibration problems, got {cal_probs}"
    assert len(open_probs) == 6, f"Expected 6 open problems, got {open_probs}"

    # Mocked 3-rung queue test + INBOX.md generation (and generate real INBOX.md via status refresh)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        lean_root = tmp_path / "lean_problems"
        shutil.copytree("lean_problems", lean_root)

        # Fake axle & router that never solve open conjectures so we verify full 3 -> 2 -> 1 funnel
        class _DummyResp:
            okay = False
            disproved_theorems: list[str] = []
            results: dict = {}
            negated: dict = {}
            lean_messages = type("M", (), {"errors": ["dummy"], "warnings": []})()
            tool_messages = type("M", (), {"errors": []})()
            failed_declarations: list[str] = []
            content = None
            proof_states: list = []
            lemma_names: list = []

        class _DummyAxle:
            def verify_proof(self, **kw):
                return _DummyResp()

            def disprove(self, **kw):
                return _DummyResp()

            def repair_proofs(self, **kw):
                return _DummyResp()

            def sorry2lemma(self, **kw):
                return _DummyResp()

            def extract_proof_states(self, **kw):
                return _DummyResp()

            def check(self, *a, **kw):
                return _DummyResp()

        class _DummyRouter:
            def generate(self, *a, **kw):
                return type(
                    "R",
                    (),
                    {
                        "text": "```lean\nimport Mathlib\ntheorem erdos_282 : True := trivial\n```",
                        "model": "mock",
                        "thinking_level": "low",
                        "tokens_in": 10,
                        "tokens_out": 10,
                    },
                )()

            def usage_summary(self):
                return {
                    "calls": 1,
                    "ok_calls": 1,
                    "total_tokens_in": 10,
                    "total_tokens_out": 10,
                    "total_tokens_cached": 0,
                    "cache_cliff_warnings": 0,
                    "leanstral_status": "mock",
                }

        q_out = run_lean_queue(
            mode="open",
            max_minutes=3.0,
            max_rounds=1,
            lean_root=lean_root,
            runs_root=tmp_path / "runs",
            db_path=tmp_path / "q.db",
            inbox_path=tmp_path / "INBOX.md",
            router=_DummyRouter(),  # type: ignore[arg-type]
            axle=_DummyAxle(),  # type: ignore[arg-type]
        )
        assert len(q_out["rung2_promoted"]) == 2
        assert len(q_out["rung3_promoted"]) == 1
        inbox_txt = (tmp_path / "INBOX.md").read_text(encoding="utf-8")
        assert "## Green" in inbox_txt and "## Yellow" in inbox_txt and "Blind Audit Prompt" in inbox_txt

    # Validate YAML syntax of both workflows
    for wf in (".github/workflows/scheduled_run.yml", ".github/workflows/lean_verify.yml"):
        data = yaml.safe_load(Path(wf).read_text(encoding="utf-8"))
        assert isinstance(data, dict) and "jobs" in data, f"Invalid workflow YAML: {wf}"

    # Refresh repo INBOX.md reflecting real calibration results
    from lean_queue import write_lean_inbox

    real_router = LeanRouter(db_path=Path("state.db"))
    write_lean_inbox(
        Path("INBOX.md"),
        problems=list_lean_problems("all"),
        rung_log=["- Calibration verification executed via `test_lean_harness.py`."],
        usage=real_router.usage_summary(),
    )
    print("  -> Queue funnel, INBOX.md, and YAML syntax checks PASSED.")


def main() -> None:
    test_keys_and_routing()
    test_anti_cheat_scanner()
    test_live_falsification_cascade()
    test_live_proof_calibration()
    test_queue_and_workflows()
    print("\nALL PHASE 2 LEAN HARNESS SMOKE TESTS PASSED.")


if __name__ == "__main__":
    main()
