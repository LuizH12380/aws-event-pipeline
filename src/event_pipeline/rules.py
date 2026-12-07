"""Regras de validação de uma linha do CSV."""

from __future__ import annotations

import ipaddress
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from event_pipeline.parser import EXPECTED_HEADER, Row

MAX_LATENCY_MS = 60_000.0
_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")


@dataclass(frozen=True)
class Measurement:
    timestamp: datetime
    host: str
    latency_ms: float


@dataclass(frozen=True)
class RowError:
    line: int
    raw: str
    reason: str


def _is_valid_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    if not host or len(host) > 253:
        return False
    return all(_LABEL.match(label) for label in host.rstrip(".").split("."))


def validate_row(row: Row) -> Measurement | RowError:
    """Valida uma linha e devolve a medição normalizada ou o erro com motivo."""

    def error(reason: str) -> RowError:
        return RowError(line=row.line, raw=row.raw, reason=reason)

    if len(row.fields) != len(EXPECTED_HEADER):
        return error(f"esperado {len(EXPECTED_HEADER)} campos, recebido {len(row.fields)}")

    raw_ts, raw_host, raw_latency = row.fields

    try:
        timestamp = datetime.fromisoformat(raw_ts)
    except ValueError:
        return error(f"timestamp invalido: {raw_ts!r}")
    if timestamp.tzinfo is None:
        return error(f"timestamp sem fuso horario: {raw_ts!r}")

    host = raw_host.lower()
    if not _is_valid_host(host):
        return error(f"host invalido: {raw_host!r}")

    try:
        latency = float(raw_latency)
    except ValueError:
        return error(f"latency_ms nao numerico: {raw_latency!r}")
    if not math.isfinite(latency):
        return error(f"latency_ms nao numerico: {raw_latency!r}")
    if not 0 <= latency <= MAX_LATENCY_MS:
        return error(f"latency_ms fora do intervalo [0, {MAX_LATENCY_MS:g}]: {raw_latency!r}")

    return Measurement(timestamp=timestamp.astimezone(UTC), host=host, latency_ms=latency)
