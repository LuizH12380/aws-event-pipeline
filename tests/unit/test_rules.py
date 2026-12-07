from datetime import UTC, datetime

import pytest

from event_pipeline.parser import Row
from event_pipeline.rules import Measurement, RowError, validate_row


def row(*fields: str, line: int = 2) -> Row:
    return Row(line=line, fields=list(fields), raw=",".join(fields))


def test_linha_valida_vira_medicao():
    result = validate_row(row("2026-12-01T10:00:00Z", "Web-01.Example.com", "12.5"))

    assert result == Measurement(
        timestamp=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        host="web-01.example.com",
        latency_ms=12.5,
    )


def test_aceita_offset_de_fuso():
    result = validate_row(row("2026-12-01T07:00:00-03:00", "a.example.com", "1"))

    assert isinstance(result, Measurement)
    assert result.timestamp == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        (("2026-12-01T10:00:00Z", "a.example.com"), "esperado 3 campos, recebido 2"),
        (("ontem", "a.example.com", "1"), "timestamp invalido"),
        (("2026-12-01T10:00:00", "a.example.com", "1"), "timestamp sem fuso horario"),
        (("2026-12-01T10:00:00Z", "", "1"), "host invalido"),
        (("2026-12-01T10:00:00Z", "host com espaco", "1"), "host invalido"),
        (("2026-12-01T10:00:00Z", "-a.example.com", "1"), "host invalido"),
        (("2026-12-01T10:00:00Z", "a.example.com", "abc"), "latency_ms nao numerico"),
        (("2026-12-01T10:00:00Z", "a.example.com", "nan"), "latency_ms nao numerico"),
        (("2026-12-01T10:00:00Z", "a.example.com", "-1"), "latency_ms fora do intervalo"),
        (("2026-12-01T10:00:00Z", "a.example.com", "60001"), "latency_ms fora do intervalo"),
    ],
)
def test_linhas_invalidas_viram_erro_com_motivo(fields, reason):
    result = validate_row(row(*fields, line=7))

    assert isinstance(result, RowError)
    assert result.line == 7
    assert result.raw == ",".join(fields)
    assert result.reason.startswith(reason)


def test_limites_do_intervalo_sao_validos():
    assert isinstance(validate_row(row("2026-12-01T10:00:00Z", "a.example.com", "0")), Measurement)
    assert isinstance(
        validate_row(row("2026-12-01T10:00:00Z", "a.example.com", "60000")), Measurement
    )


def test_host_pode_ser_ip_de_documentacao():
    result = validate_row(row("2026-12-01T10:00:00Z", "192.0.2.10", "5"))

    assert isinstance(result, Measurement)
    assert result.host == "192.0.2.10"
