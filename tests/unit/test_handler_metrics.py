import io
import json

import pytest

from event_pipeline.handler import handle_batch
from event_pipeline.metrics import MetricsEmitter

from .fakes import FakeS3
from .test_handler import IN, MIXED_CSV, OUT, VALID_CSV, s3_event, sqs_batch


@pytest.fixture
def s3() -> FakeS3:
    return FakeS3()


@pytest.fixture
def stream() -> io.StringIO:
    return io.StringIO()


@pytest.fixture
def emitter(stream) -> MetricsEmitter:
    return MetricsEmitter(namespace="NS", pipeline="pipe", stream=stream, clock=lambda: 0)


def documents(stream: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_arquivo_resumido_emite_linhas_validas_e_invalidas(s3, emitter, stream):
    etag = s3.add(IN, "incoming/mix.csv", MIXED_CSV)
    batch = sqs_batch(s3_event("incoming/mix.csv", etag))

    handle_batch(batch, s3=s3, output_bucket=OUT, metrics=emitter)

    [doc] = documents(stream)
    assert doc["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "NS"
    assert doc["Pipeline"] == "pipe"
    assert (doc["RowsValid"], doc["RowsInvalid"]) == (2, 1)
    assert (doc["FilesProcessed"], doc["FilesRejected"], doc["FilesSkipped"]) == (1, 0, 0)
    assert doc["outcome"] == "summarized"
    assert doc["bucket"] == IN
    assert doc["key"] == "incoming/mix.csv"
    assert doc["correlation_id"] == "msg-1"


def test_cabecalho_invalido_emite_arquivo_rejeitado(s3, emitter, stream):
    etag = s3.add(IN, "incoming/ruim.csv", "host;latency\na;1\n")

    handle_batch(
        sqs_batch(s3_event("incoming/ruim.csv", etag)), s3=s3, output_bucket=OUT, metrics=emitter
    )

    [doc] = documents(stream)
    assert doc["FilesRejected"] == 1
    assert doc["RowsValid"] == doc["RowsInvalid"] == doc["FilesProcessed"] == 0


def test_arquivo_ja_processado_emite_ignorado(s3, emitter, stream):
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)
    batch = sqs_batch(s3_event("incoming/lat.csv", etag))
    handle_batch(batch, s3=s3, output_bucket=OUT, metrics=emitter)

    handle_batch(batch, s3=s3, output_bucket=OUT, metrics=emitter)

    first, second = documents(stream)
    assert first["FilesProcessed"] == 1
    assert second["FilesSkipped"] == 1
    assert second["RowsValid"] == second["FilesProcessed"] == 0


def test_falha_retentavel_nao_emite_metrica(s3, emitter, stream):
    response = handle_batch(
        sqs_batch(s3_event("incoming/sumiu.csv", "abc"), "isto nao e json"),
        s3=s3,
        output_bucket=OUT,
        metrics=emitter,
    )

    assert len(response["batchItemFailures"]) == 2
    assert documents(stream) == []


def test_sem_emissor_explicito_usa_o_stdout_com_o_ambiente(s3, monkeypatch, capsys):
    monkeypatch.setenv("METRICS_NAMESPACE", "Env/NS")
    monkeypatch.setenv("PIPELINE_NAME", "pipe-env")
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)

    handle_batch(sqs_batch(s3_event("incoming/lat.csv", etag)), s3=s3, output_bucket=OUT)

    [line] = [ln for ln in capsys.readouterr().out.splitlines() if '"_aws"' in ln]
    doc = json.loads(line)
    assert doc["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "Env/NS"
    assert doc["Pipeline"] == "pipe-env"
    assert doc["RowsValid"] == 3
