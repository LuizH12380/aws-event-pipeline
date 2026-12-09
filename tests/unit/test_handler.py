import json
from datetime import UTC, datetime
from urllib.parse import quote_plus

import pytest

from event_pipeline import handler
from event_pipeline.handler import MalformedMessageError, handle_batch, output_key, summary_key

from .fakes import FakeS3

IN = "entrada-bucket"
OUT = "saida-bucket"
EVENT_TIME = "2026-12-09T13:45:00.000Z"
DAY = "summaries/2026/12/09"  # partição da data de EVENT_TIME (ADR 0008)

VALID_CSV = (
    "timestamp,host,latency_ms\n"
    "2026-12-01T10:00:00Z,web-01.example.com,10\n"
    "2026-12-01T10:01:00Z,web-01.example.com,20\n"
    "2026-12-01T10:02:00Z,web-01.example.com,30\n"
)

MIXED_CSV = (
    "timestamp,host,latency_ms\n"
    "2026-12-01T10:00:00Z,web-01.example.com,10\n"
    "2026-12-01T10:01:00Z,web-02.example.com,abc\n"
    "2026-12-01T10:02:00Z,web-02.example.com,40\n"
)


def s3_event(
    key: str, etag: str | None, bucket: str = IN, event_time: str | None = EVENT_TIME
) -> str:
    obj = {"key": quote_plus(key), "size": 1}
    if etag is not None:
        obj["eTag"] = etag
    record = {
        "eventSource": "aws:s3",
        "eventName": "ObjectCreated:Put",
        "s3": {"bucket": {"name": bucket}, "object": obj},
    }
    if event_time is not None:
        record["eventTime"] = event_time
    return json.dumps({"Records": [record]})


def sqs_batch(*bodies: str) -> dict:
    return {
        "Records": [
            {"messageId": f"msg-{i}", "body": body, "eventSource": "aws:sqs"}
            for i, body in enumerate(bodies, start=1)
        ]
    }


@pytest.fixture
def s3() -> FakeS3:
    return FakeS3()


@pytest.mark.parametrize(
    ("key", "prefix", "expected"),
    [
        ("incoming/lat.csv", "summaries", "summaries/lat.json"),
        ("incoming/2026/12/lat.csv", "errors", "errors/2026/12/lat.json"),
        ("outro/lat.CSV", "summaries", "summaries/outro/lat.json"),
        ("incoming/sem-extensao", "summaries", "summaries/sem-extensao.json"),
    ],
)
def test_output_key_e_deterministica(key, prefix, expected):
    assert output_key(prefix, key) == expected


def test_csv_valido_gera_resumo_com_metadado_de_etag(s3):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)

    response = handle_batch(sqs_batch(s3_event("incoming/lat.csv", etag)), s3=s3, output_bucket=OUT)

    assert response == {"batchItemFailures": []}
    summary = s3.json(OUT, f"{DAY}/lat.json")
    assert summary["source"] == {"bucket": IN, "key": "incoming/lat.csv", "etag": etag}
    assert summary["rows_valid"] == 3
    assert summary["rows_invalid"] == 0
    assert summary["hosts"]["web-01.example.com"] == {
        "count": 3,
        "min_ms": 10.0,
        "max_ms": 30.0,
        "avg_ms": 20.0,
        "p95_ms": 30.0,
    }
    stored = s3.objects[(OUT, f"{DAY}/lat.json")]
    assert stored.metadata == {"source-etag": etag}
    assert stored.content_type == "application/json"
    assert (OUT, "errors/lat.json") not in s3.objects


def test_chave_com_espaco_codificada_no_evento_e_decodificada(s3):
    etag = s3.add(IN, "incoming/lat dez.csv", VALID_CSV)

    handle_batch(sqs_batch(s3_event("incoming/lat dez.csv", etag)), s3=s3, output_bucket=OUT)

    assert (OUT, f"{DAY}/lat dez.json") in s3.objects


def test_linhas_invalidas_vao_para_relatorio_e_validas_para_o_resumo(s3):
    etag = s3.add(IN, "incoming/mix.csv", MIXED_CSV)

    response = handle_batch(sqs_batch(s3_event("incoming/mix.csv", etag)), s3=s3, output_bucket=OUT)

    assert response == {"batchItemFailures": []}
    summary = s3.json(OUT, f"{DAY}/mix.json")
    assert summary["rows_valid"] == 2
    assert summary["rows_invalid"] == 1
    report = s3.json(OUT, "errors/mix.json")
    assert report["source"]["key"] == "incoming/mix.csv"
    assert report["header_error"] is None
    assert report["errors"] == [
        {
            "line": 3,
            "raw": "2026-12-01T10:01:00Z,web-02.example.com,abc",
            "reason": "latency_ms nao numerico: 'abc'",
        }
    ]


def test_cabecalho_invalido_gera_so_relatorio_e_nao_e_retentado(s3):
    etag = s3.add(IN, "incoming/ruim.csv", "host;latency\na;1\n")

    response = handle_batch(
        sqs_batch(s3_event("incoming/ruim.csv", etag)), s3=s3, output_bucket=OUT
    )

    assert response == {"batchItemFailures": []}
    assert (OUT, f"{DAY}/ruim.json") not in s3.objects
    report = s3.json(OUT, "errors/ruim.json")
    assert report["header_error"].startswith("cabecalho invalido")
    assert report["errors"] == []


def test_arquivo_que_nao_e_utf8_gera_relatorio(s3):
    etag = s3.add(IN, "incoming/bin.csv", b"\xff\xfe\x00\x01")

    response = handle_batch(sqs_batch(s3_event("incoming/bin.csv", etag)), s3=s3, output_bucket=OUT)

    assert response == {"batchItemFailures": []}
    assert "UTF-8" in s3.json(OUT, "errors/bin.json")["header_error"]


def test_reprocessar_arquivo_corrigido_remove_relatorio_antigo(s3):
    s3.add(IN, "incoming/mix.csv", MIXED_CSV)
    s3.put_object(Bucket=OUT, Key="errors/mix.json", Body=b"{}")
    etag = s3.add(IN, "incoming/mix.csv", VALID_CSV)

    handle_batch(sqs_batch(s3_event("incoming/mix.csv", etag)), s3=s3, output_bucket=OUT)

    assert (OUT, "errors/mix.json") not in s3.objects


def test_mesmo_etag_ja_processado_nao_regrava(s3):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)
    batch = sqs_batch(s3_event("incoming/lat.csv", etag))
    handle_batch(batch, s3=s3, output_bucket=OUT)
    s3.puts.clear()
    s3.gets.clear()

    response = handle_batch(batch, s3=s3, output_bucket=OUT)

    assert response == {"batchItemFailures": []}
    assert s3.puts == []
    assert s3.gets == []


def test_etag_diferente_reprocessa(s3):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)
    handle_batch(sqs_batch(s3_event("incoming/lat.csv", etag)), s3=s3, output_bucket=OUT)
    new_etag = s3.add(IN, "incoming/lat.csv", MIXED_CSV)

    handle_batch(sqs_batch(s3_event("incoming/lat.csv", new_etag)), s3=s3, output_bucket=OUT)

    assert s3.json(OUT, f"{DAY}/lat.json")["rows_invalid"] == 1


def test_evento_sem_etag_usa_etag_do_objeto(s3):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)

    handle_batch(sqs_batch(s3_event("incoming/lat.csv", None)), s3=s3, output_bucket=OUT)

    assert s3.objects[(OUT, f"{DAY}/lat.json")].metadata == {"source-etag": etag}


def test_resultado_e_identico_entre_execucoes(s3):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)
    handle_batch(sqs_batch(s3_event("incoming/lat.csv", etag)), s3=s3, output_bucket=OUT)
    first = s3.objects[(OUT, f"{DAY}/lat.json")].body
    s3.objects.pop((OUT, f"{DAY}/lat.json"))

    handle_batch(sqs_batch(s3_event("incoming/lat.csv", etag)), s3=s3, output_bucket=OUT)

    assert s3.objects[(OUT, f"{DAY}/lat.json")].body == first


def test_s3_test_event_e_ignorado(s3):
    body = json.dumps({"Service": "Amazon S3", "Event": "s3:TestEvent", "Bucket": IN})

    response = handle_batch(sqs_batch(body), s3=s3, output_bucket=OUT)

    assert response == {"batchItemFailures": []}
    assert s3.puts == []


def test_lote_misto_reporta_so_a_mensagem_que_falhou(s3):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)

    response = handle_batch(
        sqs_batch("isto nao e json", s3_event("incoming/lat.csv", etag)), s3=s3, output_bucket=OUT
    )

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    assert (OUT, f"{DAY}/lat.json") in s3.objects


@pytest.mark.parametrize(
    "body",
    [json.dumps({"sem": "records"}), json.dumps({"Records": [{"s3": {}}]}), "[]"],
)
def test_corpo_sem_evento_s3_valido_e_falha_retentavel(s3, body):
    response = handle_batch(sqs_batch(body), s3=s3, output_bucket=OUT)

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}


def test_objeto_inexistente_e_falha_retentavel(s3):
    response = handle_batch(
        sqs_batch(s3_event("incoming/sumiu.csv", "abc")), s3=s3, output_bucket=OUT
    )

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    assert s3.puts == []


# ------------------------------------------------ partição por data (ADR 0008)


@pytest.mark.parametrize(
    ("key", "event_time", "expected"),
    [
        ("incoming/lat.csv", "2026-12-09T13:45:00.000Z", "summaries/2026/12/09/lat.json"),
        ("incoming/a/b.csv", "2026-01-05T00:00:00Z", "summaries/2026/01/05/a/b.json"),
        # Data em UTC: 23:30 em -03:00 já é o dia seguinte.
        ("incoming/lat.csv", "2026-12-31T23:30:00-03:00", "summaries/2027/01/01/lat.json"),
    ],
)
def test_summary_key_particiona_pela_data_utc_do_evento(key, event_time, expected):
    assert summary_key(key, event_time) == expected


def test_summary_key_sem_event_time_usa_a_data_do_processamento(monkeypatch):
    monkeypatch.setattr(handler, "_utcnow", lambda: datetime(2026, 2, 3, 4, 5, tzinfo=UTC))

    assert summary_key("incoming/lat.csv", None) == "summaries/2026/02/03/lat.json"


def test_summary_key_com_event_time_invalido_e_mensagem_malformada():
    with pytest.raises(MalformedMessageError, match="eventTime"):
        summary_key("incoming/lat.csv", "ontem")


def test_resumo_vai_para_a_particao_do_evento_e_erros_ficam_sem_particao(s3):
    etag = s3.add(IN, "incoming/mix.csv", MIXED_CSV)

    handle_batch(
        sqs_batch(s3_event("incoming/mix.csv", etag, event_time="2026-11-30T10:00:00Z")),
        s3=s3,
        output_bucket=OUT,
    )

    assert (OUT, "summaries/2026/11/30/mix.json") in s3.objects
    assert (OUT, "errors/mix.json") in s3.objects


def test_retentativa_em_outro_dia_mantem_particao_e_idempotencia(s3, monkeypatch):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)
    batch = sqs_batch(s3_event("incoming/lat.csv", etag))
    handle_batch(batch, s3=s3, output_bucket=OUT)
    monkeypatch.setattr(handler, "_utcnow", lambda: datetime(2026, 12, 10, 0, 5, tzinfo=UTC))
    s3.puts.clear()

    handle_batch(batch, s3=s3, output_bucket=OUT)

    assert s3.puts == []
    assert [k for (_, k) in s3.objects if k.startswith("summaries/")] == [f"{DAY}/lat.json"]


def test_notificacao_sem_event_time_usa_data_do_processamento(s3, monkeypatch):
    monkeypatch.setattr(handler, "_utcnow", lambda: datetime(2026, 7, 4, 12, 0, tzinfo=UTC))
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)

    handle_batch(
        sqs_batch(s3_event("incoming/lat.csv", etag, event_time=None)), s3=s3, output_bucket=OUT
    )

    assert (OUT, "summaries/2026/07/04/lat.json") in s3.objects


def test_event_time_invalido_e_falha_retentavel(s3):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)

    response = handle_batch(
        sqs_batch(s3_event("incoming/lat.csv", etag, event_time="ontem")), s3=s3, output_bucket=OUT
    )

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
