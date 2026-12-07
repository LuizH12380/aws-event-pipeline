"""Cálculo determinístico do resumo de latência por host."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime
from typing import Any

from event_pipeline.rules import Measurement


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def host_stats(values: list[float]) -> dict[str, float | int]:
    """count, min, max, média e p95 (nearest-rank), arredondados em 3 casas."""
    ordered = sorted(values)
    rank = math.ceil(0.95 * len(ordered))
    return {
        "count": len(ordered),
        "min_ms": round(ordered[0], 3),
        "max_ms": round(ordered[-1], 3),
        "avg_ms": round(sum(ordered) / len(ordered), 3),
        "p95_ms": round(ordered[rank - 1], 3),
    }


def summarize(measurements: list[Measurement], rows_invalid: int) -> dict[str, Any]:
    """Monta o resumo. Não inclui horário de processamento (saída idempotente)."""
    by_host: dict[str, list[float]] = defaultdict(list)
    for item in measurements:
        by_host[item.host].append(item.latency_ms)

    timestamps = [item.timestamp for item in measurements]
    return {
        "rows_total": len(measurements) + rows_invalid,
        "rows_valid": len(measurements),
        "rows_invalid": rows_invalid,
        "window": (
            {"start": _iso(min(timestamps)), "end": _iso(max(timestamps))} if timestamps else None
        ),
        "overall": host_stats([m.latency_ms for m in measurements]) if measurements else None,
        "hosts": {host: host_stats(by_host[host]) for host in sorted(by_host)},
    }
