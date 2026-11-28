"""Verified Shared Archive, Anti-Anchoring Memory, Tools & Technique Cards."""

from __future__ import annotations

import ast
from contextlib import contextmanager
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Optional


@dataclass
class AttemptRecord:
    """Single scored attempt stored in SQLite (no unchecked prose opinions)."""

    id: int
    problem_id: str
    parent_id: Optional[int]
    strategy_tag: str
    code: str
    score: Optional[float]
    status: str  # "VERIFIED" or "REJECTED"
    verifier_output_short: str
    receipt_sha256: str
    model_used: str
    tokens_in: int
    tokens_out: int
    surprisal_or_novelty: float
    timestamp: float


def compute_code_novelty(code: str, existing_codes: list[str]) -> float:
    """Estimate structural novelty (0..1) via AST/token Jaccard distance vs. prior attempts."""
    tokens_new = set(code.split())
    if not tokens_new or not existing_codes:
        return 1.0
    max_sim = 0.0
    for old in existing_codes[-20:]:
        tokens_old = set(old.split())
        if not tokens_old:
            continue
        inter = len(tokens_new & tokens_old)
        union = len(tokens_new | tokens_old)
        sim = inter / union if union else 0.0
        if sim > max_sim:
            max_sim = sim
    return round(max(0.0, 1.0 - max_sim), 4)


class Archive:
    """SQLite-backed verified archive + persistent tools/ + condition-gated TECHNIQUE_CARDS.md."""

    def __init__(
        self,
        db_path: Path | str = "state.db",
        tools_dir: Path | str = "tools",
        cards_path: Path | str = "TECHNIQUE_CARDS.md",
    ) -> None:
        self.db_path = Path(db_path)
        self.tools_dir = Path(tools_dir)
        self.cards_path = Path(cards_path)
        self.tools_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._ensure_cards_file()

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
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    problem_id TEXT NOT NULL,
                    parent_id INTEGER,
                    strategy_tag TEXT NOT NULL,
                    code TEXT NOT NULL,
                    score REAL,
                    status TEXT NOT NULL,
                    verifier_output_short TEXT NOT NULL,
                    receipt_sha256 TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    tokens_in INTEGER NOT NULL DEFAULT 0,
                    tokens_out INTEGER NOT NULL DEFAULT 0,
                    surprisal_or_novelty REAL NOT NULL DEFAULT 0.0,
                    timestamp REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_attempts_problem_status
                    ON attempts (problem_id, status, score);
                """
            )

    def _ensure_cards_file(self) -> None:
        if not self.cards_path.exists():
            self.cards_path.write_text(
                "# Technique Cards (Condition-Gated)\n\n"
                "Rules: Never paste raw weak-model code into stronger models. "
                "Record only verified triggers, mechanisms, and anti-conditions.\n",
                encoding="utf-8",
            )

    def record_attempt(
        self,
        *,
        problem_id: str,
        parent_id: Optional[int],
        strategy_tag: str,
        code: str,
        score: Optional[float],
        status: str,
        verifier_output_short: str,
        receipt_sha256: str,
        model_used: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
        surprisal_or_novelty: Optional[float] = None,
    ) -> int:
        """Persist a verified or rejected attempt. Rejects unchecked prose opinions."""
        if status not in ("VERIFIED", "REJECTED"):
            raise ValueError(f"Invalid status: {status}")
        existing = [a.code for a in self.recent_attempts(problem_id, limit=20)]
        novelty = (
            float(surprisal_or_novelty)
            if surprisal_or_novelty is not None
            else compute_code_novelty(code, existing)
        )
        now = time.time()
        short_out = (verifier_output_short or "")[:600]
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO attempts (
                    problem_id, parent_id, strategy_tag, code, score, status,
                    verifier_output_short, receipt_sha256, model_used,
                    tokens_in, tokens_out, surprisal_or_novelty, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    problem_id,
                    parent_id,
                    strategy_tag[:120],
                    code,
                    score,
                    status,
                    short_out,
                    receipt_sha256,
                    model_used,
                    int(tokens_in),
                    int(tokens_out),
                    novelty,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def _row_to_record(self, row: sqlite3.Row) -> AttemptRecord:
        return AttemptRecord(
            id=int(row["id"]),
            problem_id=row["problem_id"],
            parent_id=row["parent_id"],
            strategy_tag=row["strategy_tag"],
            code=row["code"],
            score=row["score"],
            status=row["status"],
            verifier_output_short=row["verifier_output_short"],
            receipt_sha256=row["receipt_sha256"],
            model_used=row["model_used"],
            tokens_in=int(row["tokens_in"]),
            tokens_out=int(row["tokens_out"]),
            surprisal_or_novelty=float(row["surprisal_or_novelty"]),
            timestamp=float(row["timestamp"]),
        )

    def best_verified(self, problem_id: str, scoring: str = "maximize") -> Optional[AttemptRecord]:
        """Return the highest-scoring (or lowest-scoring) verified attempt."""
        order = "DESC" if scoring == "maximize" else "ASC"
        with self._connect() as conn:
            row = conn.execute(
                f"""
                SELECT * FROM attempts
                WHERE problem_id = ? AND status = 'VERIFIED' AND score IS NOT NULL
                ORDER BY score {order}, id ASC
                LIMIT 1
                """,
                (problem_id,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def recent_attempts(self, problem_id: str, limit: int = 10) -> list[AttemptRecord]:
        """Return most recent attempts for a problem."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM attempts WHERE problem_id = ? ORDER BY id DESC LIMIT ?",
                (problem_id, limit),
            ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def sample_parents(
        self, problem_id: str, scoring: str = "maximize", k: int = 3
    ) -> list[AttemptRecord]:
        """Surprisal/novelty-guided parent selection: #1 best + diverse high-novelty verified runs."""
        order = "DESC" if scoring == "maximize" else "ASC"
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM attempts
                WHERE problem_id = ? AND status = 'VERIFIED' AND score IS NOT NULL
                ORDER BY score {order}, id ASC
                """,
                (problem_id,),
            ).fetchall()
        records = [self._row_to_record(r) for r in rows]
        if not records:
            return []

        selected: list[AttemptRecord] = [records[0]]
        seen_tags = {records[0].strategy_tag}
        seen_ids = {records[0].id}

        # Pick diverse high-novelty/surprisal verified candidates rather than cloning only #1.
        by_novelty = sorted(
            records[1:],
            key=lambda r: (r.strategy_tag not in seen_tags, r.surprisal_or_novelty),
            reverse=True,
        )
        for rec in by_novelty:
            if len(selected) >= k:
                break
            if rec.id not in seen_ids:
                selected.append(rec)
                seen_ids.add(rec.id)
                seen_tags.add(rec.strategy_tag)
        return selected

    def counts(self, problem_id: str) -> dict[str, int]:
        """Return verified and rejected counts for a problem."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'VERIFIED' THEN 1 ELSE 0 END) AS verified,
                    SUM(CASE WHEN status = 'REJECTED' THEN 1 ELSE 0 END) AS rejected
                FROM attempts WHERE problem_id = ?
                """,
                (problem_id,),
            ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "verified": int(row["verified"] or 0),
            "rejected": int(row["rejected"] or 0),
        }

    def list_tools(self) -> list[dict[str, str]]:
        """List reusable Python helper modules in tools/ with their docstrings."""
        tools: list[dict[str, str]] = []
        for path in sorted(self.tools_dir.glob("*.py")):
            if path.name == "__init__.py":
                continue
            src = path.read_text(encoding="utf-8")
            doc = ""
            try:
                tree = ast.parse(src)
                doc = ast.get_docstring(tree) or ""
            except SyntaxError:
                doc = "(syntax error)"
            tools.append({"name": path.name, "summary": doc[:200]})
        return tools

    def save_tool(self, filename: str, code: str) -> Optional[Path]:
        """Persist a syntax-verified helper script into tools/."""
        safe_name = Path(filename).name
        if not safe_name.endswith(".py") or safe_name == "__init__.py":
            return None
        try:
            ast.parse(code)
        except SyntaxError:
            return None
        out = self.tools_dir / safe_name
        out.write_text(code, encoding="utf-8")
        return out

    def read_technique_cards(self, max_chars: int = 2500) -> str:
        """Read concise condition-gated TECHNIQUE_CARDS.md."""
        self._ensure_cards_file()
        text = self.cards_path.read_text(encoding="utf-8")
        return text[-max_chars:] if len(text) > max_chars else text

    def append_technique_card(
        self,
        *,
        title: str,
        trigger: str,
        technique: str,
        anti_conditions: str,
        verified_score: float,
        receipt_sha256: str,
    ) -> None:
        """Append a condition-gated technique card (never raw weak-model code)."""
        self._ensure_cards_file()
        existing = self.cards_path.read_text(encoding="utf-8")
        if receipt_sha256[:12] in existing:
            return
        block = (
            f"\n## {title.strip()} (verified score: {verified_score}, receipt: `{receipt_sha256[:12]}`)\n"
            f"- **Trigger condition:** {trigger.strip()}\n"
            f"- **Verified technique:** {technique.strip()}\n"
            f"- **Anti-conditions (when it fails):** {anti_conditions.strip()}\n"
        )
        self.cards_path.write_text(existing.rstrip() + "\n" + block, encoding="utf-8")

    def export_verified_json(self, problem_id: str, out_path: Path) -> None:
        """Export verified attempts to a compact JSON snapshot for Git-backed stateless runners."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM attempts WHERE problem_id = ? AND status = 'VERIFIED' ORDER BY id ASC",
                (problem_id,),
            ).fetchall()
        data = [dict(r) for r in rows]
        out_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def import_verified_json(self, json_path: Path) -> int:
        """Hydrate SQLite archive from a Git-backed verified JSON snapshot if missing."""
        if not json_path.exists():
            return 0
        rows = json.loads(json_path.read_text(encoding="utf-8"))
        inserted = 0
        with self._connect() as conn:
            existing_hashes = {
                r[0]
                for r in conn.execute("SELECT receipt_sha256 FROM attempts").fetchall()
            }
            for item in rows:
                if item.get("receipt_sha256") in existing_hashes:
                    continue
                conn.execute(
                    """
                    INSERT INTO attempts (
                        problem_id, parent_id, strategy_tag, code, score, status,
                        verifier_output_short, receipt_sha256, model_used,
                        tokens_in, tokens_out, surprisal_or_novelty, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["problem_id"],
                        item.get("parent_id"),
                        item["strategy_tag"],
                        item["code"],
                        item["score"],
                        "VERIFIED",
                        item.get("verifier_output_short", ""),
                        item["receipt_sha256"],
                        item.get("model_used", "snapshot"),
                        int(item.get("tokens_in", 0)),
                        int(item.get("tokens_out", 0)),
                        float(item.get("surprisal_or_novelty", 0.5)),
                        float(item.get("timestamp", time.time())),
                    ),
                )
                inserted += 1
        return inserted
