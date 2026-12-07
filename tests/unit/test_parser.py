import pytest

from event_pipeline.parser import EXPECTED_HEADER, HeaderError, parse_csv


def test_retorna_linhas_com_numero_da_linha_no_arquivo():
    text = (
        "timestamp,host,latency_ms\n"
        "2026-12-01T10:00:00Z,web-01.example.com,12.5\n"
        "2026-12-01T10:01:00Z,web-02.example.com,30\n"
    )

    rows = parse_csv(text)

    assert [r.line for r in rows] == [2, 3]
    assert rows[0].fields == ["2026-12-01T10:00:00Z", "web-01.example.com", "12.5"]
    assert rows[0].raw == "2026-12-01T10:00:00Z,web-01.example.com,12.5"


def test_ignora_linhas_em_branco_mas_preserva_numeracao():
    text = "timestamp,host,latency_ms\n\n2026-12-01T10:00:00Z,a.example.com,1\n   \n"

    rows = parse_csv(text)

    assert [r.line for r in rows] == [3]


def test_aceita_bom_e_crlf_e_espacos_no_cabecalho():
    text = "﻿timestamp, host ,latency_ms\r\n2026-12-01T10:00:00Z,a.example.com,1\r\n"

    rows = parse_csv(text)

    assert len(rows) == 1
    assert rows[0].fields[2] == "1"


def test_cabecalho_diferente_gera_header_error():
    with pytest.raises(HeaderError) as exc:
        parse_csv("host,latency\na.example.com,1\n")

    assert "timestamp,host,latency_ms" in str(exc.value)


def test_arquivo_vazio_gera_header_error():
    with pytest.raises(HeaderError):
        parse_csv("")


def test_cabecalho_esperado_e_exposto():
    assert EXPECTED_HEADER == ("timestamp", "host", "latency_ms")
