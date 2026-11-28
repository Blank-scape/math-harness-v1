# Math & Science Autonomous Discovery Harness — Roadmap (Phase 2 & Phase 3)

This document preserves the full Phase 2 and Phase 3 architecture specifications so nothing is lost while we build and verify **Phase 1 (Track 1: Open Math Constructions, Bound Tightening & Finite Counterexamples)** first.

---

## Core Non-Negotiable Architecture Rules (All Phases)

1. **Minimal Single-Agent Loop (`h1` / `mini-Lean-agent`):** Keep default workers clean single-agent loops with <=12 tools (or pure `bash` + small CLI scripts) to avoid the 15-20 tool MCP accuracy cliff and ~55K standing-token bloat. Escalate to Tier-2 Global Coordination only in Phase 3 on verified stalls.
2. **Verified Shared Archive + Hard Chat Resets:** Persist all scored/verified attempts in SQLite/Git. Hard ban on unchecked prose pessimism across resets (no "false floors"). Enforce hard 3-turn / ~45-minute chat wipes reading only locked specs, best verified files, `tools/`, and condition-gated `TECHNIQUE_CARDS.md` (`Trigger / Verified Trick / Anti-Conditions`—no raw weak-model code pasting).
3. **Verbatim Mechanical Truncation (`CliffCompaction`):** Never LLM-summarize chats. Slice `stdout`/`stderr` (first 2,000 + last 4,000 chars) and keep exit codes/compact signatures. Never re-compact an older compaction.
4. **Cheap-First Effort Escalation:** $0 deterministic solvers/checks first -> lowest thinking effort / fastest free model (`gemini-3.8-flash` / `gemini-4-hydrogen` low effort) -> escalate strictly after verified failure.
5. **8-Project Circuit Breaker & Gemini 4 Cache Cliff (2,050 Tokens):** Track per-key requests in SQLite; 2 consecutive `429`/`503` errors trigger a 15-minute cooldown and immediate rotation. Keep static instructions + locked problem `SPEC.md` byte-identical at the top of prompts, and batch diagnostics so Gemini 4 turns clear the 2,050-token cache threshold.
6. **`FrugalEvo` + Luby Restarts + Surprisal Selection + Successive Halving:** Propose 3-5 strategies -> 1 fast trial each -> refine only top-ranked strategy -> 5-round stagnation kill-switch; sample diverse/high-surprisal parents; use Luby restart spacing (`1, 1, 2, 1, 1, 2, 4... * unit`); use 3-rung successive halving across problem queues.
7. **Optimistic Concurrency Control (`incidentmesh` pattern):** Stamp parallel blueprint/plan proposals with monotonic `decisionRevision` (`basedOnRevision`) and reject stale non-safe writes.
8. **3-Zone Isolation & Mechanical Rejection (`DOPPLERGEIST` rule):** Separate Untrusted Agent Sandbox, Clean Execution/Compile, and Immutable Locked Verifier. Agents never edit verifiers or write synthetic test suites. Failures/crashes are mechanically marked `REJECTED` in Python.
9. **Exact Arithmetic & Anti-Tolerance-Witness Discipline:** Fast float/Numba/GPU search followed by exact integer/rational snapping (`fractions.Fraction`, `python-flint` Arb ball arithmetic, `mpmath` intervals).
10. **Claim-to-Artifact Receipts, Scope Labeling & 100-Line Skeptic Verifier:** Immutable JSON receipts + SHA-256 hashes of raw execution logs; explicit machine-verified vs. prose-only labeling; standalone <100-line zero-dependency `verify_best.py` on every new best.
11. **10-Minute Daily Human Steering Inbox (`INBOX.md` + `STEER.md`):** Green / Yellow / Red triage; sabotage-test blind adversarial audit prompts (run manually on fresh Gemini App accounts) with planted 1-line bugs before trusting them.

---

## Compute & Account Constraints

* **Local PC (Windows 11):** Frequently powered off; never rely on local machine staying awake. Sync durable state to public GitHub / Google Drive.
* **8 Separate-Project Google AI Studio Free-Tier Keys:** Resets midnight PT; supports `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.5-flash-lite` (no Batch API / Search Grounding on free tier). Stored only in `.env` (gitignored), Colab Secrets, and GitHub Actions Secrets.
* **Google Colab (Google AI Pro / Jio Promo, 200 CU/month):** No closed-tab background execution; checkpoint to Git/Drive every 10-15 min and auto-call `google.colab.runtime.unassign()` on finish. Prefer **L4 GPU** (12 CPU cores, 52 GiB RAM @ ~1.94 CU/hr) for CPU/RAM-heavy bursts or **Default CPU** (0.08 CU/hr) for pure API orchestration; avoid T4/A100 for CPU-bound work.
* **Free Public GitHub Actions:** Primary hands-off cloud runner (30-60 min bounded scheduled chunks) and 24/7 zero-cheat verification gate.
* **5 Gemini App Accounts (Web UI):** Manual human-only high-leverage tasks (literature checks, long PDFs, zero-history blind adversarial audits).

---

## Phase 2: Formal Theorem Proving & Disproving (Lean 4.35.0+)

Build only after Phase 1 passes end-to-end.

### 1. Lean Toolchain
* Pin **Lean 4.35.0+** (per-theorem pinning like `integer-factoring`).
* Use native `lake check` / `lake comparator`, faster `Bool`-backed `Decidable`, and built-in **`grind`** (retiring deprecated `lean-egg`).

### 2. Pre-Flight Statement Linting
* Run **`Shashi456/atp-checkers`** (polarity-aware semantic checks).
* Run Mathlib junk-value linter (`Nat.sub`, `x/0 = 0`, `sqrt(-1) = 0`, vacuous hypotheses).
* Enforce mandatory **vacuous-truth witness sanity lemma** (`Exists x, P x`).
* Enforce `Theo` type-first definitions and Entailment-Graph formalization bracketing.

### 3. Certified Falsification Cascade (Before Proving)
1. **`Plausible`** (sub-second quickcheck).
2. **`/lean4:disprove`** (6-phase refuter lifting counterexamples into kernel proofs).
3. **`AXLE v1.9.1 disprove`** (`axle.axiommath.ai` / `mcp.axiommath.ai`; up to Lean 4.36.0, 20 concurrent requests with free API key, 15-min timeout, 15 deterministic zero-token metaprograms) with explicit `NONE` abstention to prevent `SymCE` calibration collapse.
4. **`DAP`**: Discover unknown constants/answers in Python/CAS first, plug into theorem, then prove.

### 4. Zero-Token Lean Plumbing & Cheap Grinding
* Built-in `grind` & `bv_decide` (LRAT) + **`lean-crush`** + **`LeanHammer`** (placed before `mathlib` in `lakefile`).
* Free **`AXLE`** (`sorry2lemma`, `have2lemma`, `repair_proofs`, `extract_proof_states`) + **`ProofAug`** MCSP block lifting.
* Local `rg` + `Loogle` + `LeanSearch` + free **`labs-leanstral-1-5-1`** (verify live console availability first; Apache 2.0 weights fallback) via `lean-lsp-mcp` with `LEAN_REPL=true`.
* Escalate to Antigravity `Hydrogen` strictly on stuck lemmas.

### 5. Zero-Cheat 3-Container CI Gate (Free Public GitHub Actions, cached via `lake exe cache get`)
1. **3-Container Isolation:** Agent edits in Container 1 -> networkless clean compile (`-DwarningAsError=true`) in Container 2 -> Reference Scorer in Container 3.
2. **Pre-Kernel Source Scanner:** Ban `local notation`, `local infix`, `macro`, `syntax`, `@[implemented_by]`, `@[extern]`, **`@[csimp]` axiom smuggling (#7463)**, `run_elab`/`run_meta`, `partial`, `unsafe`, and `debug.skipKernelTC`.
3. **Kernel & Axiom Audit:** `SafeVerify --disallow-partial` + **`lake comparator`** + transitive 3-axiom check (`propext`, `Classical.choice`, `Quot.sound`) + **`NativeTrust`** lifting for `native_decide` + latest **`nanoda` / `con-leche`** independent replay for flagship results.

---

## Phase 3: Global Coordination, CAP/Science Arsenal, Problem Mining & Self-Evolution

### 1. Tier-2 Stall Escalation
* Promote stalled Lean lanes (when open-line estimates fail to halve across 2 rounds) to a **`Maestro`-style Global Blueprint Coordinator** (`sorry_using` DAG with `guide`/`correct`/`retract` actions) protected by `incidentmesh`-style `decisionRevision` OCC.
* Apply **3-rung Successive Halving** across queued conjectures.

### 2. Pre-LLM Heavy Artillery & Non-Lean Science Engines (Colab L4)
* **Math CAPs:** `Mace4`/`Prover9`, `Vampire`/`E Prover`, `nauty`/`geng`/`plantri`, `CaDiCaL`/`Kissat`, `Z3`, `cvxpy` Sum-of-Squares (exact rational rounding), `SageMath` + `Context7` (15-call cap), `python-flint` (Arb), `FlagSOS.jl`, `RadiiPolynomial.jl`.
* **Novel Conjectures & Science:** `PatternMiner` (tiny Colab neural net + **mandatory withheld-set check**), `PySR` (dimensional analysis + division-pole checks), `PySINDy`, `SRHarness`, `JAX`/`Diffrax`, `RDKit` + `xTB` + `PySCF` + `pymatgen` + multi-MLIP consensus (`MACE-MP`/`UMA`/`Orb-V3`), guarded by **3-tier Nested OOD Holdouts** (fit small -> evolve medium -> grade once on extreme unseen regime).

### 3. Automated Problem Mining & Literature Deduplication
* Weekly GitHub Actions scraper pulling raw **arXiv `.tex` source** (archived locally with SHA-256 since withdrawn papers vanish) + vulnerability scorer + `OEIS`, `House of Graphs`, `codetables.de`, `Formal Conjectures`, `REUF2F`, `FATE-H/X`, `HorizonMath`.
* Deduplicate via **`zbMATH Open`** REST API + **`OpenAlex`** (free API key = 100K credits/day) + cached `arXiv` (<=1 req/3s) + 1-hop `Semantic Scholar` (1 RPS).

### 4. Self-Evolution Gate (`GEPA`)
* Skip short dense-reward TTT.
* Use **`GEPA`** reflective prompt evolution on a training split.
* **Merge Gate:** Only merge any new harness/controller module if it beats **BOTH** the frozen baseline **AND** a frequency-matched random placebo on an unsaturated 2026 held-out slice (`FC100SolvedSet1`, `FATE-X`, `REUF2F`, `EinsteinArena`, `HorizonMath`—never saturated `miniF2F`/`PutnamBench`).
