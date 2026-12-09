"""Métricas EMF e dashboard na LocalStack (ADR 0007).

A LocalStack 4.9 grava o documento EMF no CloudWatch Logs, mas não extrai
métricas dele; por isso a prova aqui é o documento no log group (o que a AWS
consome) e o dashboard publicado via API.
"""

from __future__ import annotations

import json
import uuid

import pytest
from botocore.exceptions import ClientError

from .conftest import wait_until

pytestmark = pytest.mark.integration

MIXED_CSV = (
    "timestamp,host,latency_ms\n"
    "2026-12-01T10:00:00Z,web-01.example.com,10\n"
    "2026-12-01T10:01:00Z,web-02.example.com,abc\n"
    "2026-12-01T10:02:00Z,web-02.example.com,40\n"
)


def emf_documents(messages) -> list[dict]:
    """Extrai os documentos EMF do log (a LocalStack pode juntar linhas num evento)."""
    decoder = json.JSONDecoder()
    found = []
    for text in messages:
        start = text.find('{"_aws"')
        while start != -1:
            obj, end = decoder.raw_decode(text, start)
            found.append(obj)
            start = text.find('{"_aws"', end)
    return found


def test_arquivo_processado_emite_documento_emf_no_log(stack, s3, logs, wait_for_summary):
    run_id = uuid.uuid4().hex[:8]
    key = f"incoming/{run_id}/mix.csv"
    s3.put_object(Bucket=stack["input_bucket"], Key=key, Body=MIXED_CSV)
    wait_for_summary(stack["output_bucket"], f"{run_id}/mix")

    group = f"/aws/lambda/{stack['function_name']}"

    def emf_for_key() -> dict | None:
        try:
            events = logs.filter_log_events(logGroupName=group)["events"]
        except ClientError:
            return None
        for doc in emf_documents(event["message"] for event in events):
            if doc.get("key") == key:
                return doc
        return None

    doc = wait_until(emf_for_key, 60, "documento EMF no log da Lambda")

    [directive] = doc["_aws"]["CloudWatchMetrics"]
    assert directive["Namespace"] == stack["metrics_namespace"]
    assert directive["Dimensions"] == [["Pipeline"]]
    assert {m["Name"] for m in directive["Metrics"]} == {
        "RowsValid",
        "RowsInvalid",
        "FilesProcessed",
        "FilesRejected",
        "FilesSkipped",
    }
    assert isinstance(doc["_aws"]["Timestamp"], int)
    assert doc["Pipeline"] == stack["dashboard_name"]  # ambos são <projeto>-<env>
    assert (doc["RowsValid"], doc["RowsInvalid"], doc["FilesProcessed"]) == (2, 1, 1)
    assert doc["outcome"] == "summarized"
    assert doc["correlation_id"]


def test_dashboard_publicado_referencia_metricas_lambda_e_filas(stack, cloudwatch):
    body = json.loads(
        cloudwatch.get_dashboard(DashboardName=stack["dashboard_name"])["DashboardBody"]
    )

    metric_refs = [
        item
        for widget in body["widgets"]
        for line in widget.get("properties", {}).get("metrics", [])
        for item in line
        if isinstance(item, str)
    ]
    for expected in (
        stack["metrics_namespace"],
        "RowsValid",
        "RowsInvalid",
        "FilesProcessed",
        stack["function_name"],
        stack["dlq_url"].rsplit("/", 1)[-1],
        stack["queue_url"].rsplit("/", 1)[-1],
    ):
        assert expected in metric_refs
