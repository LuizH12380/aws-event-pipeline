"""Leitura do CSV de medições: valida o cabeçalho e devolve linhas numeradas."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

EXPECTED_HEADER = ("timestamp", "host", "latency_ms")


class HeaderError(ValueError):
    """Cabeçalho ausente ou diferente do esperado (erro de dados, não retentável)."""


@dataclass(frozen=True)
class Row:
    line: int
    fields: list[str]
    raw: str


def parse_csv(text: str) -> list[Row]:
    """Converte o texto do CSV em linhas de dados (sem o cabeçalho).

    Linhas em branco são ignoradas, mas a numeração corresponde à linha do arquivo.
    """
    lines = text.removeprefix("﻿").splitlines()
    if not lines:
        raise HeaderError(f"arquivo vazio; cabecalho esperado: {','.join(EXPECTED_HEADER)}")

    header = tuple(col.strip().lower() for col in next(csv.reader([lines[0]])))
    if header != EXPECTED_HEADER:
        raise HeaderError(
            f"cabecalho invalido {','.join(header)!r}; esperado: {','.join(EXPECTED_HEADER)}"
        )

    rows: list[Row] = []
    for number, raw in enumerate(lines[1:], start=2):
        if not raw.strip():
            continue
        fields = next(csv.reader(io.StringIO(raw)))
        rows.append(Row(line=number, fields=[f.strip() for f in fields], raw=raw))
    return rows
