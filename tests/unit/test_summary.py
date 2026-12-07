from datetime import UTC, datetime

from event_pipeline.rules import Measurement
from event_pipeline.summary import host_stats, summarize


def m(host: str, latency: float, minute: int = 0) -> Measurement:
    return Measurement(
        timestamp=datetime(2026, 12, 1, 10, minute, tzinfo=UTC), host=host, latency_ms=latency
    )


def test_estatisticas_de_um_host():
    stats = host_stats([10.0, 20.0, 30.0])

    assert stats == {"count": 3, "min_ms": 10.0, "max_ms": 30.0, "avg_ms": 20.0, "p95_ms": 30.0}


def test_p95_usa_nearest_rank():
    values = [float(v) for v in range(1, 101)]

    assert host_stats(values)["p95_ms"] == 95.0


def test_media_e_arredondada_em_tres_casas():
    assert host_stats([1.0, 1.0, 2.0])["avg_ms"] == 1.333


def test_resumo_agrupa_por_host_em_ordem_alfabetica_e_tem_janela_de_tempo():
    measurements = [
        m("web-02.example.com", 50, minute=5),
        m("web-01.example.com", 10, minute=1),
        m("web-01.example.com", 30, minute=3),
    ]

    result = summarize(measurements, rows_invalid=2)

    assert result["rows_total"] == 5
    assert result["rows_valid"] == 3
    assert result["rows_invalid"] == 2
    assert list(result["hosts"]) == ["web-01.example.com", "web-02.example.com"]
    assert result["hosts"]["web-01.example.com"]["avg_ms"] == 20.0
    assert result["overall"]["count"] == 3
    assert result["overall"]["max_ms"] == 50.0
    assert result["window"] == {
        "start": "2026-12-01T10:01:00Z",
        "end": "2026-12-01T10:05:00Z",
    }


def test_resumo_sem_medicoes_validas():
    result = summarize([], rows_invalid=1)

    assert result["rows_valid"] == 0
    assert result["hosts"] == {}
    assert result["overall"] is None
    assert result["window"] is None
