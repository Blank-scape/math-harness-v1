"""Mandatory Phase 1 Smoke Test Suite (test_harness.py)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from archive import Archive
from evolve import run_evolution
from key_router import AllKeysExhaustedError, KeyRouter, load_gemini_keys
from queue_runner import discover_problems, run_successive_halving
from sandbox import VerifierTamperError, cliff_compact, run_candidate, verify_problem_lock

PROBLEM_ID = "no-three-in-line-75"


class _FakeRateLimitError(Exception):
    def __init__(self, code: int = 429, msg: str = "429 RESOURCE_EXHAUSTED"):
        super().__init__(msg)
        self.status_code = code


class _FakeUsage:
    total_input_tokens = 2500
    total_output_tokens = 300
    total_cached_tokens = 1200
    total_thought_tokens = 50


class _FakeInteraction:
    id = "int_mock_1"
    output_text = "PONG"
    usage = _FakeUsage()


def test_env_keys_and_circuit_breaker() -> None:
    print("[1/4] Testing .env key loading, rotation, circuit breaker, and live API ping...")
    keys = load_gemini_keys(Path(".env"))
    assert len(keys) >= 1, "Expected at least 1 real key in .env"
    print(f"  -> Loaded {len(keys)} non-placeholder key(s) from .env.")

    # Mocked 429 circuit breaker test on 2 synthetic keys in a temp DB.
    with tempfile.TemporaryDirectory() as tmp:
        tmp_db = Path(tmp) / "router_test.db"
        call_log: list[str] = []
        now_box = [1000.0]

        def fake_client_factory(api_key: str):
            class _FakeInteractions:
                def create(self, **kwargs):
                    call_log.append(api_key)
                    if api_key == "real_like_key_A":
                        raise _FakeRateLimitError(429, "429 RESOURCE_EXHAUSTED")
                    return _FakeInteraction()

            class _FakeClient:
                interactions = _FakeInteractions()

            return _FakeClient()

        router = KeyRouter(
            db_path=tmp_db,
            keys=["real_like_key_A", "real_like_key_B"],
            client_factory=fake_client_factory,
            clock=lambda: now_box[0],
        )
        # First call hits A (429 #1), rotates immediately to B and succeeds.
        r1 = router.generate("hello", model_override="gemini-3.8-flash", thinking_override="low")
        assert r1.text == "PONG"
        assert call_log == ["real_like_key_A", "real_like_key_B"]

        # Next call: round-robin picks B (succeeds). Third call hits A (429 #2 -> 15-min cooldown), rotates to B!
        r2 = router.generate("hello2", model_override="gemini-3.8-flash", thinking_override="low")
        assert r2.text == "PONG"
        r3 = router.generate("hello3", model_override="gemini-3.8-flash", thinking_override="low")
        assert r3.text == "PONG"

        stats = {s["cooldown_remaining_s"] for s in router.key_stats()}
        assert 900 in stats, f"Expected 900s cooldown on key A after 2 consecutive 429s, got {router.key_stats()}"
        assert len(router.healthy_key_ids()) == 1, "Key A should be in 15-minute cooldown"

        # Advance clock past 15 minutes -> Key A recovers!
        now_box[0] += 901.0
        assert len(router.healthy_key_ids()) == 2, "Key A should recover after 15-minute cooldown"

        # Verify AllKeysExhaustedError if all keys 503 twice.
        def always_503(api_key: str):
            class _FailInteractions:
                def create(self, **kwargs):
                    raise _FakeRateLimitError(503, "503 UNAVAILABLE")

            class _FailClient:
                interactions = _FailInteractions()

            return _FailClient()

        router_fail = KeyRouter(
            db_path=Path(tmp) / "fail.db",
            keys=["k_only_1"],
            client_factory=always_503,
            clock=lambda: 2000.0,
        )
        try:
            router_fail.generate("boom")
            raise AssertionError("Expected AllKeysExhaustedError")
        except AllKeysExhaustedError:
            pass
    print("  -> Mocked 429/503 circuit-breaker & 15-min cooldown tests PASSED.")

    # Live API ping with real keys from .env.
    with tempfile.TemporaryDirectory() as tmp:
        live_router = KeyRouter(db_path=Path(tmp) / "live_ping.db")
        ping_resp = live_router.generate(
            "Reply with the single word: OK",
            escalation_level=0,
            max_output_tokens=64,
        )
        assert ping_resp.text.strip(), "Expected non-empty live Gemini API response"
        print(
            f"  -> Live API ping PASSED ({ping_resp.model}/{ping_resp.thinking_level}, "
            f"key={ping_resp.key_id}, {ping_resp.latency_ms}ms)."
        )

    # Model-level 503 skip test: 2 keys hitting 503 on gemini-3.8-flash should skip it for 5m without exhausting keys.
    with tempfile.TemporaryDirectory() as tmp:
        now_box = [5000.0]
        seen_models: list[str] = []

        def model_503_factory(api_key: str):
            class _Interactions:
                def create(self, **kwargs):
                    seen_models.append(kwargs["model"])
                    if kwargs["model"] == "gemini-3.8-flash":
                        raise _FakeRateLimitError(503, "503 UNAVAILABLE")
                    return _FakeInteraction()

            class _Client:
                interactions = _Interactions()

            return _Client()

        m_router = KeyRouter(
            db_path=Path(tmp) / "m503.db",
            keys=["mk_1", "mk_2", "mk_3", "mk_4"],
            client_factory=model_503_factory,
            clock=lambda: now_box[0],
        )
        r_m1 = m_router.generate("q1")
        assert r_m1.model == "gemini-3.5-flash-lite"
        # Next call within 5 min should go straight to gemini-3.5-flash-lite without hitting gemini-3.8-flash again.
        before = len(seen_models)
        r_m2 = m_router.generate("q2")
        assert r_m2.model == "gemini-3.5-flash-lite"
        assert seen_models[before:] == ["gemini-3.5-flash-lite"]
        assert len(m_router.healthy_key_ids()) == 4, "No keys should be stuck in 15m cooldown"
        print("  -> Model-level 503 5-min skip test PASSED.")


def test_sandbox_mechanical_rejections() -> None:
    print("[2/4] Testing sandbox mechanical rejections (broken, infinite loop, tamper, CliffCompaction)...")

    # (a1) Broken syntax/runtime crash
    res_crash = run_candidate(PROBLEM_ID, "def solve():\n    return {'points': 1/0}\n", timeout_s=10)
    assert res_crash.status == "REJECTED", f"Expected REJECTED, got {res_crash}"
    assert Path(res_crash.receipt_path).exists()

    # (a2) Collinear / mathematically invalid points rejected by verifier.py
    collinear_code = "def solve():\n    return {'points': [[0, 0], [1, 1], [2, 2]]}\n"
    res_bad = run_candidate(PROBLEM_ID, collinear_code, timeout_s=10)
    assert res_bad.status == "REJECTED"

    # (b) Infinite loop timeout rejection
    loop_code = "def solve():\n    while True:\n        pass\n"
    res_loop = run_candidate(PROBLEM_ID, loop_code, timeout_s=2)
    assert res_loop.status == "REJECTED"
    assert res_loop.error and "Timeout" in res_loop.error

    # (c) Verifier tampering check on isolated copy of problem dir
    with tempfile.TemporaryDirectory() as tmp:
        probs_copy = Path(tmp) / "problems"
        shutil.copytree(Path("problems") / PROBLEM_ID, probs_copy / PROBLEM_ID)
        assert verify_problem_lock(probs_copy / PROBLEM_ID)["problem_id"] == PROBLEM_ID
        # Tamper with verifier.py
        (probs_copy / PROBLEM_ID / "verifier.py").write_text("def evaluate(d): return 999.0\n", encoding="utf-8")
        try:
            run_candidate(PROBLEM_ID, "def solve():\n    return {'points': [[0,0]]}\n", problems_root=probs_copy, runs_root=Path(tmp) / "runs")
            raise AssertionError("Expected VerifierTamperError on modified verifier.py")
        except VerifierTamperError:
            pass

    # CliffCompaction truncation check
    long_text = "A" * 3000 + "MIDDLE" * 1000 + "Z" * 5000
    compacted = cliff_compact(long_text)
    assert compacted.startswith("A" * 2000)
    assert compacted.endswith("Z" * 4000)
    assert "CLIFF_COMPACTED" in compacted

    # Seed injection + tools/no3_fast.py + all 3 locked problems check
    locked = discover_problems(Path("problems"))
    assert set(locked) >= {"no-three-in-line-75", "sidon-45-set", "two-deletion-code-16"}, locked
    tool_seed_code = (
        "from tools.no3_fast import load_seed_points, find_collinear_triple\n"
        "def solve():\n"
        "    pts = load_seed_points(prefer_best=False)\n"
        "    assert len(pts) == 148\n"
        "    assert find_collinear_triple(pts) is None\n"
        "    return {'points': [list(p) for p in pts]}\n"
    )
    res_tool = run_candidate(PROBLEM_ID, tool_seed_code, timeout_s=20)
    assert res_tool.status == "VERIFIED" and res_tool.score == 148.0, res_tool
    print("  -> Sandbox mechanical rejection, seed injection, no3_fast & tamper tests PASSED.")


def test_queue_successive_halving_mocked() -> None:
    print("[3/5] Testing 3-rung successive halving queue_runner across 3 locked problems...")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        probs = tmp_path / "problems"
        shutil.copytree("problems", probs)
        # Seed baseline-wrapping mock responses per problem from seed_baseline.json
        code_wrap = (
            "```python\n"
            "import json\n"
            "def solve():\n"
            "    return json.load(open('seed_baseline.json'))\n"
            "```"
        )
        prop = [{
            "strategy_tag": "seed_wrap",
            "hypothesis": "read seed_baseline",
            "trigger": "always",
            "anti_conditions": "none",
            "novelty_score": 0.5,
            "code": "import json\ndef solve():\n    return json.load(open('seed_baseline.json'))\n",
        }]

        def q_factory(api_key: str):
            class _I:
                def create(self, **kw):
                    txt = json.dumps(prop) if "Propose" in kw["input"] else code_wrap
                    return type("R", (), {"id": "qid", "output_text": txt, "usage": _FakeUsage()})()

            return type("C", (), {"interactions": _I()})()

        q_router = KeyRouter(db_path=tmp_path / "q.db", keys=["qk1", "qk2"], client_factory=q_factory)
        q_res = run_successive_halving(
            problems=["no-three-in-line-75", "sidon-45-set", "two-deletion-code-16"],
            max_minutes=3.0,
            trial_timeout_s=30,
            db_path=tmp_path / "q.db",
            problems_root=probs,
            runs_root=tmp_path / "runs",
            tools_dir=Path("tools"),
            inbox_path=tmp_path / "INBOX.md",
            steer_path=Path("STEER.md"),
            router=q_router,
        )
        assert len(q_res["rung2_promoted"]) == 2
        assert len(q_res["rung3_promoted"]) == 1
        assert (tmp_path / "INBOX.md").exists()
        print(f"  -> 3-rung successive halving PASSED (promoted: {q_res['rung2_promoted']} -> {q_res['rung3_promoted']}).")


def test_evolve_three_iterations() -> None:
    print("[4/5] Running 3 real end-to-end FrugalEvo iterations on no-three-in-line-75...")
    summary = run_evolution(
        problem_id=PROBLEM_ID,
        max_minutes=6.0,
        max_rounds=3,
        trial_timeout_s=45,
    )
    print(f"  -> Evolution summary: {json.dumps(summary)}")
    assert summary["rounds_executed"] == 3, f"Expected 3 rounds, got {summary}"
    assert summary["best_score"] is not None and summary["best_score"] >= 148.0


def test_outputs_and_artifacts() -> None:
    print("[5/5] Verifying state.db, SHA-256 receipts, verify_best.py, and INBOX.md...")
    assert Path("state.db").exists(), "state.db missing"
    archive = Archive(db_path=Path("state.db"))
    best = archive.best_verified(PROBLEM_ID, scoring="maximize")
    assert best is not None and best.score is not None and best.score >= 148.0
    assert len(best.receipt_sha256) == 64

    receipts = list(Path("runs").glob("*/receipt.json"))
    assert len(receipts) >= 3, f"Expected >=3 receipts in runs/, found {len(receipts)}"

    verify_best = Path("problems") / PROBLEM_ID / "verify_best.py"
    assert verify_best.exists(), "verify_best.py missing"
    line_count = len(verify_best.read_text(encoding="utf-8").splitlines())
    assert line_count < 100, f"verify_best.py must be <100 lines, got {line_count}"
    proc = subprocess.run([sys.executable, str(verify_best)], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, f"verify_best.py failed: {proc.stderr}"
    assert "VERIFIED_BEST_SCORE=" in proc.stdout

    inbox = Path("INBOX.md")
    assert inbox.exists(), "INBOX.md missing"
    inbox_text = inbox.read_text(encoding="utf-8")
    assert "## Green" in inbox_text and "## Yellow" in inbox_text and "## Red" in inbox_text
    print(f"  -> All artifacts verified! Best score={best.score}, verify_best.py={line_count} lines.")


def main() -> None:
    test_env_keys_and_circuit_breaker()
    test_sandbox_mechanical_rejections()
    test_queue_successive_halving_mocked()
    test_evolve_three_iterations()
    test_outputs_and_artifacts()
    print("\nALL PHASE 1 SMOKE TESTS PASSED.")


if __name__ == "__main__":
    main()
