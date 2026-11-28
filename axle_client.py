"""Zero-Token Cloud Lean 4 Plumbing via AXLE v1.9.1 + Loogle Mathlib Lookup."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Any, Optional

import requests
from axle import AxleClient
from dotenv import load_dotenv

from sandbox import cliff_compact

DEFAULT_AXLE_ENV = "lean-4.36.0"
MAX_AXLE_CONCURRENCY = 8  # Well under AXLE's 20-request free cap


def _run_coro(coro: Any) -> Any:
    """Execute an async coroutine cleanly whether or not an event loop is active."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    box: dict[str, Any] = {}

    def _runner() -> None:
        try:
            box["result"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]
    return box["result"]


def format_axle_diagnostics(resp: Any) -> str:
    """Format compact, CliffCompacted Lean diagnostics from an AXLE response."""
    parts: list[str] = []
    lean_msgs = getattr(resp, "lean_messages", None)
    if lean_msgs:
        errs = getattr(lean_msgs, "errors", None) or []
        warns = getattr(lean_msgs, "warnings", None) or []
        if errs:
            parts.append("ERRORS:\n" + "\n".join(str(e).strip() for e in errs))
        if warns:
            parts.append("WARNINGS:\n" + "\n".join(str(w).strip() for w in warns[:5]))
    tool_msgs = getattr(resp, "tool_messages", None)
    if tool_msgs:
        t_errs = getattr(tool_msgs, "errors", None) or []
        if t_errs:
            parts.append("TOOL_ERRORS:\n" + "\n".join(str(e).strip() for e in t_errs))
    failed_decls = getattr(resp, "failed_declarations", None)
    if failed_decls:
        parts.append("FAILED_DECLS: " + ", ".join(str(d) for d in failed_decls))
    return cliff_compact("\n".join(parts))


class AxleCloudClient:
    """Synchronous, concurrency-bounded wrapper over Axiom Math's AXLE v1.9.1 cloud API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        environment: str = DEFAULT_AXLE_ENV,
        timeout_seconds: float = 120.0,
        max_concurrency: int = MAX_AXLE_CONCURRENCY,
    ) -> None:
        load_dotenv(override=False)
        self.api_key = api_key or os.environ.get("AXLE_API_KEY", "").strip()
        if not self.api_key:
            raise ValueError("AXLE_API_KEY is not set in environment or .env")
        self.environment = environment
        self.timeout_seconds = timeout_seconds
        self.max_concurrency = max(1, min(max_concurrency, 20))

    async def _with_client(self, fn_name: str, **kwargs: Any) -> Any:
        sem = asyncio.Semaphore(self.max_concurrency)
        env = kwargs.pop("environment", self.environment)
        timeout = kwargs.pop("timeout_seconds", self.timeout_seconds)
        last_exc: Optional[Exception] = None

        for attempt in range(3):
            async with sem:
                try:
                    async with AxleClient(api_key=self.api_key) as client:
                        method = getattr(client, fn_name)
                        if fn_name == "environments":
                            return await method()
                        return await method(environment=env, timeout_seconds=timeout, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    msg = str(exc)
                    if any(tok in msg for tok in ("429", "502", "503", "504", "Timeout")) and attempt < 2:
                        await asyncio.sleep(1.5 * (attempt + 1))
                        continue
                    raise
        raise RuntimeError(f"AXLE {fn_name} failed: {last_exc}") from last_exc

    def environments(self) -> list[dict[str, Any]]:
        """List available AXLE Lean environments."""
        return _run_coro(self._with_client("environments"))

    def check(self, content: str, *, environment: Optional[str] = None) -> Any:
        """Type-check Lean source in AXLE."""
        return _run_coro(
            self._with_client("check", content=content, environment=environment or self.environment)
        )

    def verify_proof(
        self,
        *,
        formal_statement: str,
        content: str,
        environment: Optional[str] = None,
        permitted_sorries: Optional[list[str]] = None,
        verify_negation: bool = False,
    ) -> Any:
        """Verify candidate proof against formal_statement under AXLE strict kernel checks."""
        kwargs: dict[str, Any] = {
            "formal_statement": formal_statement,
            "content": content,
            "environment": environment or self.environment,
        }
        if permitted_sorries is not None:
            kwargs["permitted_sorries"] = permitted_sorries
        if verify_negation:
            kwargs["verify_negation"] = True
        return _run_coro(self._with_client("verify_proof", **kwargs))

    def disprove(
        self,
        *,
        content: str,
        names: Optional[list[str]] = None,
        terminal_tactics: Optional[list[str]] = None,
        environment: Optional[str] = None,
    ) -> Any:
        """Attempt automated falsification / counterexample search via AXLE disprove."""
        kwargs: dict[str, Any] = {
            "content": content,
            "environment": environment or self.environment,
        }
        if names is not None:
            kwargs["names"] = names
        if terminal_tactics is not None:
            kwargs["terminal_tactics"] = terminal_tactics
        return _run_coro(self._with_client("disprove", **kwargs))

    def repair_proofs(
        self,
        *,
        content: str,
        names: Optional[list[str]] = None,
        repairs: Optional[list[str]] = None,
        terminal_tactics: Optional[list[str]] = None,
        environment: Optional[str] = None,
    ) -> Any:
        """Run AXLE deterministic proof repair / sorry insertion / tactic pruning."""
        kwargs: dict[str, Any] = {
            "content": content,
            "environment": environment or self.environment,
            "repairs": repairs
            or ["remove_extraneous_tactics", "insert_sorries", "apply_terminal_tactics"],
        }
        if names is not None:
            kwargs["names"] = names
        if terminal_tactics is not None:
            kwargs["terminal_tactics"] = terminal_tactics
        return _run_coro(self._with_client("repair_proofs", **kwargs))

    def sorry2lemma(
        self,
        *,
        content: str,
        names: Optional[list[str]] = None,
        extract_errors: bool = True,
        environment: Optional[str] = None,
    ) -> Any:
        """Lift sorries and broken subgoals into standalone lemma declarations (ProofAug)."""
        kwargs: dict[str, Any] = {
            "content": content,
            "extract_errors": extract_errors,
            "extract_sorries": True,
            "environment": environment or self.environment,
        }
        if names is not None:
            kwargs["names"] = names
        return _run_coro(self._with_client("sorry2lemma", **kwargs))

    def have2lemma(
        self,
        *,
        content: str,
        names: Optional[list[str]] = None,
        environment: Optional[str] = None,
    ) -> Any:
        """Extract `have` blocks into standalone lemmas."""
        kwargs: dict[str, Any] = {
            "content": content,
            "environment": environment or self.environment,
        }
        if names is not None:
            kwargs["names"] = names
        return _run_coro(self._with_client("have2lemma", **kwargs))

    def extract_proof_states(
        self,
        *,
        content: str,
        environment: Optional[str] = None,
    ) -> Any:
        """Extract exact Lean goal states at every sorry location."""
        return _run_coro(
            self._with_client(
                "extract_proof_states",
                content=content,
                environment=environment or self.environment,
            )
        )

    def simplify_theorems(
        self,
        *,
        content: str,
        names: Optional[list[str]] = None,
        environment: Optional[str] = None,
    ) -> Any:
        """Simplify redundant proof steps via AXLE."""
        kwargs: dict[str, Any] = {
            "content": content,
            "environment": environment or self.environment,
        }
        if names is not None:
            kwargs["names"] = names
        return _run_coro(self._with_client("simplify_theorems", **kwargs))


def lookup_mathlib(query: str, max_hits: int = 5, timeout_s: int = 10) -> list[dict[str, str]]:
    """Query Loogle for verified Mathlib declaration names and types."""
    q = query.strip()
    if not q:
        return []
    try:
        resp = requests.get(
            "https://loogle.lean-lang.org/json",
            params={"q": q},
            timeout=timeout_s,
        )
        if not resp.ok:
            return []
        hits = resp.json().get("hits", []) or []
        out: list[dict[str, str]] = []
        for h in hits[:max_hits]:
            out.append(
                {
                    "name": str(h.get("name", "")),
                    "type": str(h.get("type", ""))[:220],
                    "module": str(h.get("module", "")),
                }
            )
        return out
    except Exception:  # noqa: BLE001
        return []
