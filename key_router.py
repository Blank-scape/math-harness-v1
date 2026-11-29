"""8-Project Gemini API Key Router, Circuit Breaker, and Budget Guard."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

COOLDOWN_SECONDS = 15 * 60  # 15-minute cooldown after 2 consecutive 429/503s
CONSECUTIVE_LIMIT = 2
GEMINI4_CACHE_CLIFF_TOKENS = 2050

# Cheap-first escalation ladder: start fast/low-effort, escalate only after verified failures.
ESCALATION_LADDER: tuple[tuple[str, str], ...] = (
    ("gemini-3.8-flash", "low"),
    ("gemini-3.8-flash", "medium"),
    ("gemini-4-hydrogen", "low"),
    ("gemini-4-hydrogen", "high"),
)

# Automatic fallback when primary models experience temporary global 503 high demand.
GLOBAL_503_FALLBACKS: tuple[tuple[str, str], ...] = (
    ("gemini-3.5-flash-lite", "medium"),
    ("gemini-3.5-flash-lite", "high"),
)

_PLACEHOLDER_RE = re.compile(r"^(key\d+|your[_-]?key.*|changeme|replace[_-]?me)$", re.I)


def load_gemini_keys(env_path: Optional[Path] = None) -> list[str]:
    """Load real Gemini API keys from .env or environment variables, skipping placeholders."""
    if env_path is not None:
        load_dotenv(dotenv_path=env_path, override=False)
    else:
        load_dotenv(override=False)

    raw = os.environ.get("GEMINI_KEYS", "") or os.environ.get("GEMINI_API_KEY", "")
    keys: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        k = part.strip().strip('"').strip("'")
        if not k or _PLACEHOLDER_RE.match(k):
            continue
        if k not in seen:
            seen.add(k)
            keys.append(k)
    return keys


def _key_fingerprint(api_key: str) -> str:
    """Return a non-reversible short ID for logging/DB tracking without storing raw keys."""
    return "k_" + hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]


def _classify_error(exc: Exception) -> str:
    """Classify API exceptions into 'rate_or_unavailable', 'invalid_key', or 'other'."""
    msg = str(exc)
    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status_code in (429, 503):
        return "rate_or_unavailable"
    upper = msg.upper()
    if any(
        tok in upper
        for tok in (
            "429",
            "503",
            "RESOURCE_EXHAUSTED",
            "RATE_LIMIT",
            "UNAVAILABLE",
            "OVERLOADED",
            "TIMED OUT",
            "TIMEOUT",
        )
    ):
        return "rate_or_unavailable"
    if status_code in (400, 401, 403) and any(tok in upper for tok in ("API_KEY_INVALID", "API KEY NOT VALID", "PERMISSION_DENIED")):
        return "invalid_key"
    if "API_KEY_INVALID" in upper or "API KEY NOT VALID" in upper:
        return "invalid_key"
    return "other"


@dataclass
class LLMResponse:
    """Structured response and telemetry from a routed Gemini call."""

    text: str
    model: str
    thinking_level: str
    key_id: str
    tokens_in: int
    tokens_out: int
    tokens_cached: int
    tokens_thought: int
    latency_ms: int
    cache_cliff_warning: bool
    interaction_id: Optional[str] = None


class AllKeysExhaustedError(RuntimeError):
    """Raised when every configured API key is cooling down or disabled."""


class KeyRouter:
    """Manages multi-project Gemini keys with SQLite telemetry and 429/503 circuit breaking."""

    def __init__(
        self,
        db_path: Path | str = "state.db",
        keys: Optional[Iterable[str]] = None,
        env_path: Optional[Path] = None,
        client_factory: Optional[Callable[[str], Any]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db_path = Path(db_path)
        self.clock = clock
        self._client_factory = client_factory or (
            lambda api_key: genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    timeout=120_000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        )
        raw_keys = list(keys) if keys is not None else load_gemini_keys(env_path=env_path)
        if not raw_keys:
            raise ValueError("No valid Gemini API keys found. Set GEMINI_KEYS in .env or environment.")

        self._keys_by_id: dict[str, str] = {}
        self._key_order: list[str] = []
        for k in raw_keys:
            kid = _key_fingerprint(k)
            if kid not in self._keys_by_id:
                self._keys_by_id[kid] = k
                self._key_order.append(kid)

        self._rr_cursor = 0
        self._model_cooldowns: dict[str, float] = {}
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS api_keys (
                    key_id TEXT PRIMARY KEY,
                    consecutive_rate_errors INTEGER NOT NULL DEFAULT 0,
                    cooldown_until REAL NOT NULL DEFAULT 0.0,
                    disabled INTEGER NOT NULL DEFAULT 0,
                    disabled_reason TEXT,
                    total_calls INTEGER NOT NULL DEFAULT 0,
                    total_errors INTEGER NOT NULL DEFAULT 0,
                    last_used_at REAL NOT NULL DEFAULT 0.0
                );
                CREATE TABLE IF NOT EXISTS llm_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key_id TEXT NOT NULL,
                    model TEXT NOT NULL,
                    thinking_level TEXT NOT NULL,
                    escalation_level INTEGER NOT NULL,
                    tokens_in INTEGER NOT NULL,
                    tokens_out INTEGER NOT NULL,
                    tokens_cached INTEGER NOT NULL,
                    tokens_thought INTEGER NOT NULL,
                    latency_ms INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    error_msg TEXT,
                    cache_cliff_warning INTEGER NOT NULL DEFAULT 0,
                    timestamp REAL NOT NULL
                );
                """
            )
            for kid in self._key_order:
                conn.execute(
                    "INSERT OR IGNORE INTO api_keys (key_id) VALUES (?)",
                    (kid,),
                )

    def healthy_key_ids(self) -> list[str]:
        """Return currently usable (non-disabled, off-cooldown) key IDs in round-robin order."""
        now = self.clock()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT key_id, cooldown_until, disabled FROM api_keys"
            ).fetchall()
        status = {r["key_id"]: r for r in rows}
        healthy: list[str] = []
        n = len(self._key_order)
        for offset in range(n):
            kid = self._key_order[(self._rr_cursor + offset) % n]
            row = status.get(kid)
            if row and not row["disabled"] and float(row["cooldown_until"]) <= now:
                healthy.append(kid)
        return healthy

    def key_stats(self) -> list[dict[str, Any]]:
        """Return per-key telemetry snapshots without exposing secrets."""
        now = self.clock()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT key_id, consecutive_rate_errors, cooldown_until, disabled, "
                "disabled_reason, total_calls, total_errors, last_used_at FROM api_keys"
            ).fetchall()
        out = []
        for r in rows:
            if r["key_id"] not in self._keys_by_id:
                continue
            d = dict(r)
            d["cooldown_remaining_s"] = max(0, int(float(d["cooldown_until"]) - now))
            out.append(d)
        return out

    def usage_summary(self) -> dict[str, Any]:
        """Aggregate token and call statistics from SQLite."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS calls,
                    SUM(CASE WHEN status = 'OK' THEN 1 ELSE 0 END) AS ok_calls,
                    COALESCE(SUM(tokens_in), 0) AS total_tokens_in,
                    COALESCE(SUM(tokens_out), 0) AS total_tokens_out,
                    COALESCE(SUM(tokens_cached), 0) AS total_tokens_cached,
                    COALESCE(SUM(tokens_thought), 0) AS total_tokens_thought,
                    COALESCE(SUM(cache_cliff_warning), 0) AS cache_cliff_warnings
                FROM llm_calls
                """
            ).fetchone()
        return dict(row) if row else {}

    def _record_success(
        self,
        kid: str,
        model: str,
        thinking_level: str,
        escalation_level: int,
        tokens_in: int,
        tokens_out: int,
        tokens_cached: int,
        tokens_thought: int,
        latency_ms: int,
        cache_cliff_warning: bool,
    ) -> None:
        now = self.clock()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE api_keys
                SET consecutive_rate_errors = 0,
                    cooldown_until = 0.0,
                    total_calls = total_calls + 1,
                    last_used_at = ?
                WHERE key_id = ?
                """,
                (now, kid),
            )
            conn.execute(
                """
                INSERT INTO llm_calls (
                    key_id, model, thinking_level, escalation_level,
                    tokens_in, tokens_out, tokens_cached, tokens_thought,
                    latency_ms, status, error_msg, cache_cliff_warning, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OK', NULL, ?, ?)
                """,
                (
                    kid,
                    model,
                    thinking_level,
                    escalation_level,
                    tokens_in,
                    tokens_out,
                    tokens_cached,
                    tokens_thought,
                    latency_ms,
                    int(cache_cliff_warning),
                    now,
                ),
            )

    def _record_failure(
        self,
        kid: str,
        model: str,
        thinking_level: str,
        escalation_level: int,
        latency_ms: int,
        exc: Exception,
    ) -> str:
        now = self.clock()
        kind = _classify_error(exc)
        err_text = f"{type(exc).__name__}: {exc}"[:500]
        with self._connect() as conn:
            row = conn.execute(
                "SELECT consecutive_rate_errors FROM api_keys WHERE key_id = ?",
                (kid,),
            ).fetchone()
            prev = int(row["consecutive_rate_errors"]) if row else 0
            if kind == "rate_or_unavailable":
                new_consec = prev + 1
                cooldown = now + COOLDOWN_SECONDS if new_consec >= CONSECUTIVE_LIMIT else 0.0
                conn.execute(
                    """
                    UPDATE api_keys
                    SET consecutive_rate_errors = ?,
                        cooldown_until = ?,
                        total_calls = total_calls + 1,
                        total_errors = total_errors + 1,
                        last_used_at = ?
                    WHERE key_id = ?
                    """,
                    (new_consec, cooldown, now, kid),
                )
            elif kind == "invalid_key":
                conn.execute(
                    """
                    UPDATE api_keys
                    SET disabled = 1,
                        disabled_reason = ?,
                        total_calls = total_calls + 1,
                        total_errors = total_errors + 1,
                        last_used_at = ?
                    WHERE key_id = ?
                    """,
                    (err_text, now, kid),
                )
            else:
                conn.execute(
                    """
                    UPDATE api_keys
                    SET total_calls = total_calls + 1,
                        total_errors = total_errors + 1,
                        last_used_at = ?
                    WHERE key_id = ?
                    """,
                    (now, kid),
                )
            conn.execute(
                """
                INSERT INTO llm_calls (
                    key_id, model, thinking_level, escalation_level,
                    tokens_in, tokens_out, tokens_cached, tokens_thought,
                    latency_ms, status, error_msg, cache_cliff_warning, timestamp
                ) VALUES (?, ?, ?, ?, 0, 0, 0, 0, ?, ?, ?, 0, ?)
                """,
                (kid, model, thinking_level, escalation_level, latency_ms, kind.upper(), err_text, now),
            )
        return kind

    def generate(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        escalation_level: int = 0,
        model_override: Optional[str] = None,
        thinking_override: Optional[str] = None,
        max_output_tokens: int = 8192,
        previous_interaction_id: Optional[str] = None,
        turn_delta_chars: Optional[int] = None,
    ) -> LLMResponse:
        """Execute an Interactions API call with cheap-first routing and 429/503 rotation."""
        lvl = max(0, min(escalation_level, len(ESCALATION_LADDER) - 1))
        default_model, default_thinking = ESCALATION_LADDER[lvl]
        now = self.clock()
        if model_override:
            candidate_models: list[tuple[str, str]] = [
                (model_override, thinking_override or default_thinking)
            ]
        else:
            raw_candidates: list[tuple[str, str]] = [(default_model, thinking_override or default_thinking)]
            fb_order = (
                (("gemini-3.5-flash-lite", "high"), ("gemini-3.5-flash-lite", "medium"))
                if lvl >= 1
                else GLOBAL_503_FALLBACKS
            )
            for fb in fb_order:
                if fb[0] != default_model:
                    raw_candidates.append(fb)
            # Skip models that recently tripped a global 503/timeout cooldown unless all are cooling.
            active = [m for m in raw_candidates if self._model_cooldowns.get(m[0], 0.0) <= now]
            candidate_models = active or raw_candidates

        last_error: Optional[Exception] = None
        # Allow enough attempts for key rotation + global-503 model fallback.
        max_attempts = max(1, len(self._key_order) * CONSECUTIVE_LIMIT * len(candidate_models))
        model_idx = 0
        model_503_keys: set[str] = set()

        for _ in range(max_attempts):
            healthy = self.healthy_key_ids()
            if not healthy:
                raise AllKeysExhaustedError(
                    "All configured Gemini API keys are in cooldown or disabled."
                )
            model, thinking_level = candidate_models[model_idx]
            kid = healthy[0]
            self._rr_cursor = (self._key_order.index(kid) + 1) % len(self._key_order)
            api_key = self._keys_by_id[kid]

            t0 = self.clock()
            try:
                client = self._client_factory(api_key)
                kwargs: dict[str, Any] = {
                    "model": model,
                    "input": prompt,
                    "generation_config": {
                        "thinking_level": thinking_level,
                        "max_output_tokens": max_output_tokens,
                    },
                }
                if system_instruction:
                    kwargs["system_instruction"] = system_instruction
                if previous_interaction_id:
                    kwargs["previous_interaction_id"] = previous_interaction_id

                interaction = client.interactions.create(**kwargs)
                latency_ms = max(0, int((self.clock() - t0) * 1000))
                text = getattr(interaction, "output_text", None) or ""
                usage = getattr(interaction, "usage", None)
                tokens_in = int(getattr(usage, "total_input_tokens", 0) or 0)
                tokens_out = int(getattr(usage, "total_output_tokens", 0) or 0)
                tokens_cached = int(getattr(usage, "total_cached_tokens", 0) or 0)
                tokens_thought = int(getattr(usage, "total_thought_tokens", 0) or 0)

                # Flag Gemini 4 cache cliff risk (<2,050 new tokens on turn).
                est_delta_tokens = (
                    (turn_delta_chars // 4)
                    if turn_delta_chars is not None
                    else (tokens_in - tokens_cached if tokens_in else len(prompt) // 4)
                )
                cache_cliff_warning = (
                    model.startswith("gemini-4") and est_delta_tokens < GEMINI4_CACHE_CLIFF_TOKENS
                )

                self._record_success(
                    kid=kid,
                    model=model,
                    thinking_level=thinking_level,
                    escalation_level=lvl,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    tokens_cached=tokens_cached,
                    tokens_thought=tokens_thought,
                    latency_ms=latency_ms,
                    cache_cliff_warning=cache_cliff_warning,
                )
                return LLMResponse(
                    text=text,
                    model=model,
                    thinking_level=thinking_level,
                    key_id=kid,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    tokens_cached=tokens_cached,
                    tokens_thought=tokens_thought,
                    latency_ms=latency_ms,
                    cache_cliff_warning=cache_cliff_warning,
                    interaction_id=getattr(interaction, "id", None),
                )
            except Exception as exc:  # noqa: BLE001 - intentional boundary to classify & rotate
                latency_ms = max(0, int((self.clock() - t0) * 1000))
                last_error = exc
                kind = self._record_failure(
                    kid=kid,
                    model=model,
                    thinking_level=thinking_level,
                    escalation_level=lvl,
                    latency_ms=latency_ms,
                    exc=exc,
                )
                if kind in ("rate_or_unavailable", "invalid_key"):
                    msg_u = str(exc).upper()
                    is_503_or_timeout = (
                        getattr(exc, "status_code", None) == 503
                        or "503" in msg_u
                        or "UNAVAILABLE" in msg_u
                        or "TIMED OUT" in msg_u
                        or "TIMEOUT" in msg_u
                    )
                    if is_503_or_timeout:
                        model_503_keys.add(kid)
                        if len(model_503_keys) >= min(2, len(healthy)) and model_idx + 1 < len(candidate_models):
                            if not model_override:
                                self._model_cooldowns[model] = self.clock() + 300.0
                            model_idx += 1
                            model_503_keys.clear()
                    continue
                raise

        raise AllKeysExhaustedError(
            f"Exhausted key rotation attempts; last error: {last_error}"
        ) from last_error
