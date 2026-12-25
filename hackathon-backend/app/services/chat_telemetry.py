"""Per-turn structured telemetry for the chat assistant (JSONL, no database).

Writes one JSON object per chat turn so intent recognition, fallback and
escalation rates can be reviewed later (``python -m app.services.chat_telemetry``
prints a summary). The default file lives in the OS temp directory; override
with QUALITY_MATRIX_CHAT_TELEMETRY_FILE. Never touches the domain CSVs.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from collections import Counter
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_lock = threading.Lock()


def telemetry_path() -> Path:
    override = os.getenv("QUALITY_MATRIX_CHAT_TELEMETRY_FILE", "").strip()
    if override:
        return Path(override)
    return Path(tempfile.gettempdir()) / "matrix_chat_telemetry.jsonl"


def log_turn(record: dict[str, Any]) -> None:
    """Append one JSONL telemetry record; failures are logged, never raised."""
    try:
        path = telemetry_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with _lock:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except Exception:
        logger.warning("chat telemetry write failed", exc_info=True)


def _percent(part: int, total: int) -> float:
    return round(100.0 * part / total, 1) if total else 0.0


def summarize(path: Path | None = None) -> dict[str, Any]:
    """Aggregate a telemetry file into intent/fallback/escalation/latency stats."""
    target = path or telemetry_path()
    records: list[dict[str, Any]] = []
    if target.exists():
        for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    total = len(records)
    intents = Counter(str(item.get("intent") or "") for item in records)
    fallback = sum(
        1 for item in records if item.get("fallback_tier") not in (None, "", "none")
    )
    escalated = sum(1 for item in records if item.get("fallback_tier") == "escalate")
    latencies = sorted(
        int(item.get("latency_ms") or 0) for item in records if item.get("nyra_called")
    )

    def quantile(values: list[int], q: float) -> int:
        if not values:
            return 0
        index = min(len(values) - 1, int(q * (len(values) - 1)))
        return values[index]

    return {
        "turns": total,
        "intents": dict(intents.most_common()),
        "fallback_rate_pct": _percent(fallback, total),
        "escalation_rate_pct": _percent(escalated, total),
        "p50_latency_ms": quantile(latencies, 0.5),
        "p95_latency_ms": quantile(latencies, 0.95),
    }


def main() -> None:
    print(json.dumps(summarize(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
