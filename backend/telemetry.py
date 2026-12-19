from __future__ import annotations

import math
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens += max(0, int(input_tokens))
        self.output_tokens += max(0, int(output_tokens))


_current_usage: ContextVar[TokenUsage | None] = ContextVar(
    "current_token_usage", default=None
)


@contextmanager
def collect_token_usage() -> Iterator[TokenUsage]:
    usage = TokenUsage()
    token = _current_usage.set(usage)
    try:
        yield usage
    finally:
        _current_usage.reset(token)


def record_token_usage(input_tokens: int, output_tokens: int) -> None:
    usage = _current_usage.get()
    if usage is not None:
        usage.add(input_tokens, output_tokens)


class TelemetryStore:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.database_path, timeout=30)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_requests (
                    id INTEGER PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    first_token_ms REAL,
                    input_tokens INTEGER NOT NULL,
                    output_tokens INTEGER NOT NULL,
                    succeeded INTEGER NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_requests_user_created "
                "ON chat_requests(user_id, created_at)"
            )
            connection.commit()

    def record_request(
        self,
        user_id: str,
        *,
        latency_ms: float,
        first_token_ms: float | None,
        input_tokens: int,
        output_tokens: int,
        succeeded: bool,
    ) -> None:
        with closing(sqlite3.connect(self.database_path, timeout=30)) as connection:
            connection.execute(
                """
                INSERT INTO chat_requests (
                    user_id, created_at, latency_ms, first_token_ms,
                    input_tokens, output_tokens, succeeded
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    datetime.now(timezone.utc).isoformat(),
                    max(0.0, latency_ms),
                    first_token_ms,
                    max(0, input_tokens),
                    max(0, output_tokens),
                    int(succeeded),
                ),
            )
            connection.commit()

    def summary(self, user_id: str, *, days: int = 30) -> dict:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with closing(sqlite3.connect(self.database_path, timeout=30)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT created_at, latency_ms, first_token_ms, input_tokens,
                       output_tokens, succeeded
                FROM chat_requests
                WHERE user_id = ? AND created_at >= ?
                ORDER BY created_at
                """,
                (user_id, cutoff),
            ).fetchall()

        latencies = sorted(float(row["latency_ms"]) for row in rows)
        first_token_latencies = [
            float(row["first_token_ms"])
            for row in rows
            if row["first_token_ms"] is not None
        ]
        failures = sum(not bool(row["succeeded"]) for row in rows)
        input_tokens = sum(int(row["input_tokens"]) for row in rows)
        output_tokens = sum(int(row["output_tokens"]) for row in rows)

        def percentile(values: list[float], value: float) -> float:
            if not values:
                return 0.0
            index = max(0, math.ceil(value * len(values)) - 1)
            return round(values[index], 1)

        return {
            "period_days": days,
            "tokens": {
                "input": input_tokens,
                "output": output_tokens,
                "total": input_tokens + output_tokens,
            },
            "requests": len(rows),
            "failures": failures,
            "error_rate": failures / len(rows) if rows else 0.0,
            "latency_ms": {
                "p50": percentile(latencies, 0.50),
                "p95": percentile(latencies, 0.95),
                "first_token_average": round(
                    sum(first_token_latencies) / len(first_token_latencies), 1
                )
                if first_token_latencies
                else 0.0,
            },
            "last_request_at": rows[-1]["created_at"] if rows else None,
        }
