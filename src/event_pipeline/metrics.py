"""Métricas customizadas no CloudWatch Embedded Metric Format (EMF).

Cada arquivo tratado vira um documento JSON numa linha do stdout; o CloudWatch
Logs extrai as métricas sem chamada de API (ADR 0007). Só biblioteca padrão.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable
from typing import Any, TextIO

DEFAULT_NAMESPACE = "AwsEventPipeline"
DEFAULT_PIPELINE = "aws-event-pipeline"
DIMENSION = "Pipeline"

METRIC_NAMES = ("RowsValid", "RowsInvalid", "FilesProcessed", "FilesRejected", "FilesSkipped")

_FILE_COUNTER = {
    "summarized": "FilesProcessed",
    "rejected": "FilesRejected",
    "skipped": "FilesSkipped",
}


def file_metrics(outcome: str, rows_valid: int = 0, rows_invalid: int = 0) -> dict[str, int]:
    """Valores das cinco métricas para um arquivo (zero quando não se aplica)."""
    if outcome not in _FILE_COUNTER:
        raise ValueError(f"resultado desconhecido: {outcome!r}")
    values = dict.fromkeys(METRIC_NAMES, 0)
    values["RowsValid"] = rows_valid
    values["RowsInvalid"] = rows_invalid
    values[_FILE_COUNTER[outcome]] = 1
    return values


def emf_document(
    values: dict[str, int],
    *,
    namespace: str,
    pipeline: str,
    timestamp_ms: int,
    properties: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Monta um documento EMF com dimensão única ``Pipeline`` e unidade ``Count``.

    ``properties`` entram como chaves sem dimensão (pesquisáveis no Logs
    Insights, sem criar séries novas).
    """
    reserved = {"_aws", DIMENSION, *values}
    clash = reserved.intersection(properties or {})
    if clash:
        raise ValueError(f"propriedade conflita com metrica ou dimensao: {sorted(clash)}")
    return {
        "_aws": {
            "Timestamp": timestamp_ms,
            "CloudWatchMetrics": [
                {
                    "Namespace": namespace,
                    "Dimensions": [[DIMENSION]],
                    "Metrics": [{"Name": name, "Unit": "Count"} for name in values],
                }
            ],
        },
        DIMENSION: pipeline,
        **values,
        **(properties or {}),
    }


class MetricsEmitter:
    """Escreve um documento EMF por arquivo tratado em ``stream`` (stdout)."""

    def __init__(
        self,
        namespace: str = DEFAULT_NAMESPACE,
        pipeline: str = DEFAULT_PIPELINE,
        stream: TextIO | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.namespace = namespace
        self.pipeline = pipeline
        self._stream = stream
        self._clock = clock

    @classmethod
    def from_env(cls, stream: TextIO | None = None) -> MetricsEmitter:
        return cls(
            namespace=os.environ.get("METRICS_NAMESPACE") or DEFAULT_NAMESPACE,
            pipeline=os.environ.get("PIPELINE_NAME") or DEFAULT_PIPELINE,
            stream=stream,
        )

    def file_result(
        self, outcome: str, rows_valid: int = 0, rows_invalid: int = 0, **properties: Any
    ) -> None:
        document = emf_document(
            file_metrics(outcome, rows_valid, rows_invalid),
            namespace=self.namespace,
            pipeline=self.pipeline,
            timestamp_ms=int(self._clock() * 1000),
            properties={"outcome": outcome, **properties},
        )
        stream = self._stream or sys.stdout
        stream.write(json.dumps(document, ensure_ascii=False, default=str) + "\n")
        stream.flush()
