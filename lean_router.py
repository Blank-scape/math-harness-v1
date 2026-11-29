"""Unified Multi-Provider Lean Router (Mistral Leanstral/Fallback + 8-Key Gemini Router)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from key_router import GEMINI4_CACHE_CLIFF_TOKENS, KeyRouter, LLMResponse

LEANSTRAL_MODEL = "labs-leanstral-1-5-1"
MISTRAL_FALLBACK_PREFERENCE: tuple[str, ...] = (
    "magistral-medium-latest",
    "codestral-latest",
    "magistral-small-latest",
    "mistral-medium-latest",
)
MISTRAL_MODELS_URL = "https://api.mistral.ai/v1/models"
MISTRAL_CHAT_URL = "https://api.mistral.ai/v1/chat/completions"


@dataclass
class ProviderStatus:
    """Live availability status for optional Mistral Leanstral and fallback tiers."""

    mistral_key_present: bool
    leanstral_active: bool
    reason: str
    active_models_count: int = 0
    fallback_model: str = ""


def _normalize_mistral_content(raw_content: Any) -> str:
    """Extract plain text from string or Magistral structured content-chunk responses."""
    if isinstance(raw_content, list):
        parts: list[str] = []
        for chunk in raw_content:
            if isinstance(chunk, dict) and chunk.get("type") == "text":
                parts.append(str(chunk.get("text", "")))
            elif isinstance(chunk, str):
                parts.append(chunk)
        return "\n".join(p for p in parts if p).strip()
    return str(raw_content or "")


def probe_mistral_leanstral(api_key: Optional[str] = None, timeout_s: int = 10) -> ProviderStatus:
    """Check Mistral /v1/models for labs-leanstral-1-5-1 and select an active fallback model."""
    load_dotenv(override=False)
    key = (api_key if api_key is not None else os.environ.get("MISTRAL_API_KEY", "")).strip()
    if not key:
        return ProviderStatus(False, False, "MISTRAL_API_KEY not configured")
    try:
        resp = requests.get(
            MISTRAL_MODELS_URL,
            headers={"Authorization": f"Bearer {key}"},
            timeout=timeout_s,
        )
        if not resp.ok:
            return ProviderStatus(True, False, f"Mistral models HTTP {resp.status_code}")
        ids = [str(m.get("id", "")) for m in resp.json().get("data", [])]
        fallback = next((m for m in MISTRAL_FALLBACK_PREFERENCE if m in ids), "")
        if LEANSTRAL_MODEL in ids:
            return ProviderStatus(True, True, f"{LEANSTRAL_MODEL} active", len(ids), fallback)
        fb_note = f" + {fallback} fallback" if fallback else ""
        return ProviderStatus(
            True,
            False,
            f"{LEANSTRAL_MODEL} retired/unavailable ({len(ids)} active models); 8-key Gemini primary{fb_note}",
            len(ids),
            fallback,
        )
    except Exception as exc:  # noqa: BLE001
        return ProviderStatus(True, False, f"Mistral probe error: {type(exc).__name__}")


class LeanRouter:
    """Routes Lean tactic generation: Leanstral Tier-1 (if live) -> 8-key Gemini -> Mistral fallback."""

    def __init__(
        self,
        db_path: Path | str = "state.db",
        *,
        gemini_router: Optional[KeyRouter] = None,
        mistral_api_key: Optional[str] = None,
        probe_mistral: bool = True,
    ) -> None:
        load_dotenv(override=False)
        self.db_path = Path(db_path)
        self.gemini = gemini_router or KeyRouter(db_path=self.db_path)
        self.mistral_api_key = (
            mistral_api_key
            if mistral_api_key is not None
            else os.environ.get("MISTRAL_API_KEY", "")
        ).strip()
        self.mistral_status = (
            probe_mistral_leanstral(self.mistral_api_key)
            if probe_mistral
            else ProviderStatus(bool(self.mistral_api_key), False, "Mistral probe skipped")
        )
        self._mistral_cooldown_until = 0.0
        self._mistral_fallback_calls = 0

    def _call_mistral(
        self,
        prompt: str,
        *,
        model: str,
        system_instruction: str,
        max_output_tokens: int,
        thinking_level: str = "specialist",
    ) -> LLMResponse:
        t0 = time.time()
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})
        resp = requests.post(
            MISTRAL_CHAT_URL,
            headers={
                "Authorization": f"Bearer {self.mistral_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": messages,
                "max_tokens": max_output_tokens,
                "temperature": 0.2,
            },
            timeout=120,
        )
        if not resp.ok:
            raise RuntimeError(f"Mistral {model} HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        text = _normalize_mistral_content(data["choices"][0]["message"]["content"])
        usage = data.get("usage", {})
        return LLMResponse(
            text=text,
            model=model,
            thinking_level=thinking_level,
            key_id="mistral",
            tokens_in=int(usage.get("prompt_tokens", 0) or 0),
            tokens_out=int(usage.get("completion_tokens", 0) or 0),
            tokens_cached=0,
            tokens_thought=0,
            latency_ms=max(0, int((time.time() - t0) * 1000)),
            cache_cliff_warning=False,
        )

    def _call_leanstral(
        self,
        prompt: str,
        *,
        system_instruction: str,
        max_output_tokens: int,
    ) -> LLMResponse:
        return self._call_mistral(
            prompt,
            model=LEANSTRAL_MODEL,
            system_instruction=system_instruction,
            max_output_tokens=max_output_tokens,
            thinking_level="specialist",
        )

    def generate(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        escalation_level: int = 0,
        max_output_tokens: int = 8192,
        turn_delta_chars: Optional[int] = None,
    ) -> LLMResponse:
        """Use Leanstral on level 0 if live; escalate through 8-key Gemini; fall back to Mistral if Gemini fails."""
        now = time.time()
        if (
            escalation_level == 0
            and self.mistral_status.leanstral_active
            and now >= self._mistral_cooldown_until
        ):
            try:
                return self._call_leanstral(
                    prompt,
                    system_instruction=system_instruction,
                    max_output_tokens=max_output_tokens,
                )
            except Exception:  # noqa: BLE001
                self._mistral_cooldown_until = now + 300.0

        try:
            resp = self.gemini.generate(
                prompt,
                system_instruction=system_instruction,
                escalation_level=escalation_level,
                max_output_tokens=max_output_tokens,
                turn_delta_chars=turn_delta_chars,
            )
            if resp.model.startswith("gemini-4") and (len(prompt) // 4) < GEMINI4_CACHE_CLIFF_TOKENS:
                resp.cache_cliff_warning = True
            return resp
        except Exception as gemini_exc:  # noqa: BLE001
            now = time.time()
            fb = self.mistral_status.fallback_model
            if fb and self.mistral_api_key and now >= self._mistral_cooldown_until:
                try:
                    self._mistral_fallback_calls += 1
                    return self._call_mistral(
                        prompt,
                        model=fb,
                        system_instruction=system_instruction,
                        max_output_tokens=max_output_tokens,
                        thinking_level="mistral_fallback",
                    )
                except Exception:  # noqa: BLE001
                    self._mistral_cooldown_until = now + 300.0
            raise gemini_exc

    def usage_summary(self) -> dict[str, Any]:
        """Expose underlying Gemini KeyRouter usage telemetry + Mistral status."""
        summary = self.gemini.usage_summary()
        summary["leanstral_active"] = self.mistral_status.leanstral_active
        summary["leanstral_status"] = self.mistral_status.reason
        summary["mistral_fallback_model"] = self.mistral_status.fallback_model
        summary["mistral_fallback_calls"] = self._mistral_fallback_calls
        return summary
