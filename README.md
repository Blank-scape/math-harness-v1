# Math Harness v1

Automated research and formal verification harness for two mathematical problem tracks:

1. **Combinatorial & Numerical Optimization (`problems/`)** — Iterative solver search (`evolve.py`, `queue_runner.py`) with isolated sandbox execution, SHA-256 locked verifiers (`LOCK.json`), and exact integer/rational checking.
2. **Formal Theorem Proving & Disproving (`lean_problems/`)** — Lean 4.36.0 + Mathlib proof/disproof pipeline (`lean_prover.py`, `lean_queue.py`) using pre-kernel anti-cheat scanning (`lean_guard.py`), statement-fidelity verification, AXLE cloud diagnostics (`axle_client.py`), and multi-job GitHub Actions verification.

---

## Architecture

- **3-Zone Isolation & Locked Verifiers (`sandbox.py`, `lean_guard.py`)**: Problem specifications (`SPEC.md`), verifiers (`verifier.py`), and formal statements (`Statement.lean`) are hash-locked in `LOCK.json` and checked before/after every run. Pre-kernel scanning rejects `sorry`, `admit`, `axiom`, `partial`, `unsafe`, `native_decide`, `@[csimp]`, `@[implemented_by]`, `@[extern]`, and macro/notation smuggling.
- **Bounded Search & Scheduling (`evolve.py`, `queue_runner.py`, `lean_queue.py`)**: Runs `FrugalEvo`-style strategy proposal and refinement, Luby restart intervals, stagnation cutoffs, and 3-rung successive halving across problem queues.
- **SQLite State & Multi-Key Router (`archive.py`, `key_router.py`, `lean_router.py`)**: Persists verified attempts, SHA-256 execution receipts, and per-key rate-limit/cooldown state in SQLite (`state.db`).
- **Steering & Daily Digest (`INBOX.md`, `STEER.md`, `TECHNIQUE_CARDS.md`)**: Summarizes verified proofs, paused problems needing a one-line hint in `STEER.md`, and condition-gated technique notes.

---

## Repository Layout

```text
math-harness-v1/
├── .github/workflows/
│   ├── lean_verify.yml        # 3-job anti-cheat, clean Lean compile & axiom check
│   └── scheduled_run.yml      # Bounded scheduled / manual discovery workflow
├── problems/                  # Combinatorial problems (SPEC.md, LOCK.json, verifier.py)
│   ├── no-three-in-line-75/
│   ├── sidon-45-set/
│   └── two-deletion-code-16/
├── lean_problems/             # Lean 4.36.0 benchmark & open conjecture lanes
├── tools/                     # Fast exact-integer helper utilities (no3_fast.py)
├── archive.py                 # SQLite attempt & receipt store
├── axle_client.py             # AXLE Lean 4 diagnostics & Mathlib lookup client
├── evolve.py                  # Phase 1 solver evolution loop
├── key_router.py              # Multi-key Gemini router with circuit breakers
├── lean_guard.py              # Pre-kernel AST/regex scanner & LOCK.json verifier
├── lean_intake.py             # Problem intake & statement validation
├── lean_prover.py             # Lean 4 falsification + proving loop
├── lean_queue.py              # Successive-halving queue & INBOX.md generator
├── lean_router.py             # Lean model fallback router
├── queue_runner.py            # Phase 1 multi-problem queue runner
├── sandbox.py                 # Isolated subprocess sandbox & log compaction
├── colab_runner.ipynb         # Bounded Colab runner with Drive checkpointing
├── INBOX.md                   # Latest run scoreboard and steering inbox
├── STEER.md                   # Optional 1-line steering hints for paused lanes
├── TECHNIQUE_CARDS.md         # Verified condition-gated proof/solver notes
└── ROADMAP.md                 # Multi-phase architecture notes
```

---

## Quickstart

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure API Keys

Copy `.env.example` to `.env` and populate your keys (`.env` is gitignored):

```bash
cp .env.example .env
```

Required/optional environment variables:
- `GEMINI_KEYS`: Comma-separated Gemini API keys
- `AXLE_API_KEY`: Axiom Math AXLE API key (for Lean 4 checking/disproving)
- `MISTRAL_API_KEY`: Optional Mistral API key for fallback Lean routing

### 3. Run Locally

```bash
# Phase 1: run a single combinatorial problem
python evolve.py --problem no-three-in-line-75 --max-minutes 10 --max-rounds 5

# Phase 1: run all locked problems via successive halving
python queue_runner.py --problems all --max-minutes 30 --trial-timeout 150

# Phase 2: run Lean 4 queue
python lean_queue.py --mode open --max-minutes 30 --max-rounds 4
```

### 4. GitHub Actions

- `.github/workflows/lean_verify.yml` runs on pushes/PRs touching `lean_problems/**/Proof.lean` to verify `LOCK.json` integrity, banned constructs, clean Lean compilation, and standard axioms (`propext`, `Classical.choice`, `Quot.sound`).
- `.github/workflows/scheduled_run.yml` supports `workflow_dispatch` runs for both `phase1_einstein` and `phase2_lean` using repository secrets (`GEMINI_KEYS`, `AXLE_API_KEY`, `MISTRAL_API_KEY`).
