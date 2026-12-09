import io
import json

import pytest

from event_pipeline import metrics
from event_pipeline.metrics import METRIC_NAMES, MetricsEmitter, emf_document, file_metrics


def test_documento_emf_segue_a_especificacao():
    doc = emf_document(
        {"RowsValid": 2, "RowsInvalid": 1},
        namespace="NS",
        pipeline="pipe-dev",
        timestamp_ms=1796800000000,
        properties={"correlation_id": "abc"},
    )

    assert doc["_aws"] == {
        "Timestamp": 1796800000000,
        "CloudWatchMetrics": [
            {
                "Namespace": "NS",
                "Dimensions": [["Pipeline"]],
                "Metrics": [
                    {"Name": "RowsValid", "Unit": "Count"},
                    {"Name": "RowsInvalid", "Unit": "Count"},
                ],
            }
        ],
    }
    assert doc["Pipeline"] == "pipe-dev"
    assert doc["RowsValid"] == 2
    assert doc["RowsInvalid"] == 1
    assert doc["correlation_id"] == "abc"


def test_propriedade_nao_sobrescreve_metrica_nem_dimensao():
    with pytest.raises(ValueError, match="conflita"):
        emf_document(
            {"RowsValid": 1},
            namespace="NS",
            pipeline="p",
            timestamp_ms=0,
            properties={"Pipeline": "outro"},
        )


@pytest.mark.parametrize(
    ("outcome", "valid", "invalid", "expected"),
    [
        ("summarized", 2, 1, {"RowsValid": 2, "RowsInvalid": 1, "FilesProcessed": 1}),
        ("rejected", 0, 0, {"FilesRejected": 1}),
        ("skipped", 0, 0, {"FilesSkipped": 1}),
    ],
)
def test_metricas_por_resultado_incluem_todas_as_cinco(outcome, valid, invalid, expected):
    values = file_metrics(outcome, rows_valid=valid, rows_invalid=invalid)

    assert tuple(values) == METRIC_NAMES
    assert values == {name: expected.get(name, 0) for name in METRIC_NAMES}


def test_resultado_desconhecido_e_erro():
    with pytest.raises(ValueError, match="resultado desconhecido"):
        file_metrics("talvez")


def test_emissor_escreve_uma_linha_json_por_arquivo():
    stream = io.StringIO()
    emitter = MetricsEmitter(namespace="NS", pipeline="p", stream=stream, clock=lambda: 1.5)

    emitter.file_result("summarized", rows_valid=3, rows_invalid=0, key="incoming/a.csv")
    emitter.file_result("skipped", key="incoming/a.csv")

    lines = stream.getvalue().splitlines()
    assert len(lines) == 2
    first, second = (json.loads(line) for line in lines)
    assert first["_aws"]["Timestamp"] == 1500
    assert first["RowsValid"] == 3
    assert first["FilesProcessed"] == 1
    assert first["outcome"] == "summarized"
    assert first["key"] == "incoming/a.csv"
    assert second["FilesSkipped"] == 1
    assert [m["Name"] for m in first["_aws"]["CloudWatchMetrics"][0]["Metrics"]] == list(
        METRIC_NAMES
    )


def test_emissor_le_namespace_e_pipeline_do_ambiente(monkeypatch):
    monkeypatch.setenv("METRICS_NAMESPACE", "Outro/NS")
    monkeypatch.setenv("PIPELINE_NAME", "aws-event-pipeline-local")

    emitter = MetricsEmitter.from_env(stream=io.StringIO())

    assert emitter.namespace == "Outro/NS"
    assert emitter.pipeline == "aws-event-pipeline-local"


def test_emissor_usa_padroes_sem_ambiente(monkeypatch):
    monkeypatch.delenv("METRICS_NAMESPACE", raising=False)
    monkeypatch.delenv("PIPELINE_NAME", raising=False)

    emitter = MetricsEmitter.from_env()

    assert emitter.namespace == metrics.DEFAULT_NAMESPACE == "AwsEventPipeline"
    assert emitter.pipeline == metrics.DEFAULT_PIPELINE == "aws-event-pipeline"
