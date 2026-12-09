"""Handler da Lambda: consome lotes SQS com notificações S3 e grava resumos.

Resumos vão para ``summaries/aaaa/mm/dd/`` (data do evento S3, ADR 0008) e
cada arquivo concluído emite uma métrica EMF (ADR 0007).

Erros de dados (cabeçalho, linhas, encoding) viram relatório em ``errors/`` e a
mensagem é concluída. Falhas inesperadas (mensagem malformada, objeto ausente,
erro do S3) entram em ``batchItemFailures`` para retentativa e, por fim, DLQ.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote_plus

import boto3
from botocore.exceptions import ClientError

from event_pipeline import jsonlog
from event_pipeline.metrics import MetricsEmitter
from event_pipeline.parser import HeaderError, parse_csv
from event_pipeline.rules import Measurement, RowError, validate_row
from event_pipeline.summary import summarize

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

INPUT_PREFIX = "incoming/"
SUMMARY_PREFIX = "summaries"
ERRORS_PREFIX = "errors"
ETAG_METADATA = "source-etag"


class MalformedMessageError(ValueError):
    """O corpo da mensagem não é uma notificação S3 válida."""


@dataclass(frozen=True)
class S3Object:
    """Objeto citado num registro da notificação S3."""

    bucket: str
    key: str
    etag: str = ""
    event_time: str | None = None


@dataclass(frozen=True)
class FileResult:
    """Resultado do processamento de um arquivo (vira métrica EMF, ADR 0007)."""

    outcome: str  # skipped | rejected | summarized
    rows_valid: int = 0
    rows_invalid: int = 0


def _log(event: str, **fields: Any) -> None:
    jsonlog.log_event(logger, event, **fields)


def correlation_id_for(message: dict) -> str | None:
    """Id que acompanha a mensagem em retentativas e no redrive.

    Prioridade: atributo ``correlation_id`` da mensagem (propagado por um
    produtor), ``x-amz-request-id`` do evento S3 (liga o upload ao
    processamento) e, por fim, o ``messageId`` da SQS.
    """
    attribute = (message.get("messageAttributes") or {}).get("correlation_id") or {}
    if attribute.get("stringValue"):
        return attribute["stringValue"]
    try:
        records = json.loads(message.get("body", ""))["Records"]
        request_id = records[0]["responseElements"]["x-amz-request-id"]
    except (ValueError, KeyError, IndexError, TypeError):
        request_id = None
    if isinstance(request_id, str) and request_id:
        return request_id
    return message.get("messageId")


def output_key(prefix: str, key: str) -> str:
    """``incoming/a/b.csv`` -> ``<prefix>/a/b.json`` (determinística)."""
    name = key.removeprefix(INPUT_PREFIX)
    name = re.sub(r"\.csv$", "", name, flags=re.IGNORECASE)
    return f"{prefix}/{name}.json"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def summary_key(key: str, event_time: str | None) -> str:
    """``incoming/a/b.csv`` -> ``summaries/aaaa/mm/dd/a/b.json`` (ADR 0008).

    A data é a do ``eventTime`` da notificação S3, em UTC, para que retentativas
    e redrive caiam na mesma partição. Sem ``eventTime``, usa a data atual (UTC).
    """
    if event_time is None:
        moment = _utcnow()
    else:
        try:
            moment = datetime.fromisoformat(event_time)
        except (TypeError, ValueError) as exc:
            raise MalformedMessageError(f"eventTime invalido: {event_time!r}") from exc
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
    partition = moment.astimezone(UTC).strftime("%Y/%m/%d")
    return output_key(f"{SUMMARY_PREFIX}/{partition}", key)


def _put_json(s3: Any, bucket: str, key: str, payload: dict, metadata: dict | None = None) -> None:
    body = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode()
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=body,
        ContentType="application/json",
        Metadata=metadata or {},
    )


def _already_processed(s3: Any, bucket: str, key: str, etag: str) -> bool:
    try:
        head = s3.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
            return False
        raise
    return head.get("Metadata", {}).get(ETAG_METADATA) == etag


def process_object(s3: Any, target: S3Object, output_bucket: str) -> FileResult:
    """Processa um CSV. O resultado é ``skipped``, ``rejected`` ou ``summarized``."""
    bucket, key, etag = target.bucket, target.key, target.etag
    summary_path = summary_key(key, target.event_time)
    errors_key = output_key(ERRORS_PREFIX, key)

    if etag and _already_processed(s3, output_bucket, summary_path, etag):
        _log("skipped", bucket=bucket, key=key, etag=etag, reason="ja processado")
        return FileResult("skipped")

    obj = s3.get_object(Bucket=bucket, Key=key)
    etag = etag or obj.get("ETag", "").strip('"')
    source = {"bucket": bucket, "key": key, "etag": etag}
    raw = obj["Body"].read()

    try:
        rows = parse_csv(raw.decode("utf-8"))
    except UnicodeDecodeError:
        header_error = "arquivo nao esta em UTF-8"
        rows = None
    except HeaderError as exc:
        header_error = str(exc)
        rows = None

    if rows is None:
        report = {"source": source, "header_error": header_error, "errors": []}
        _put_json(s3, output_bucket, errors_key, report)
        _log("rejected", **source, reason=header_error)
        return FileResult("rejected")

    results = [validate_row(row) for row in rows]
    valid = [r for r in results if isinstance(r, Measurement)]
    invalid = [r for r in results if isinstance(r, RowError)]

    if invalid:
        report = {
            "source": source,
            "header_error": None,
            "errors": [{"line": e.line, "raw": e.raw, "reason": e.reason} for e in invalid],
        }
        _put_json(s3, output_bucket, errors_key, report)
    else:
        s3.delete_object(Bucket=output_bucket, Key=errors_key)

    summary = {"source": source, **summarize(valid, rows_invalid=len(invalid))}
    # O resumo é gravado por último: ele é o marcador de "concluído" da idempotência.
    _put_json(s3, output_bucket, summary_path, summary, metadata={ETAG_METADATA: etag})
    _log("summarized", **source, rows_valid=len(valid), rows_invalid=len(invalid))
    return FileResult("summarized", rows_valid=len(valid), rows_invalid=len(invalid))


def _s3_records(body: str) -> list[dict]:
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise MalformedMessageError("corpo da mensagem nao e JSON") from exc
    if not isinstance(payload, dict):
        raise MalformedMessageError("corpo da mensagem nao e um objeto JSON")
    if payload.get("Event") == "s3:TestEvent":
        return []
    records = payload.get("Records")
    if not isinstance(records, list) or not records:
        raise MalformedMessageError("mensagem sem Records")
    return records


def process_message(
    body: str, s3: Any, output_bucket: str, metrics: MetricsEmitter | None = None
) -> list[FileResult]:
    """Processa os registros S3 da mensagem e emite uma métrica por arquivo concluído."""
    metrics = metrics or MetricsEmitter.from_env()
    results = []
    for record in _s3_records(body):
        try:
            bucket = record["s3"]["bucket"]["name"]
            key = unquote_plus(record["s3"]["object"]["key"])
        except (KeyError, TypeError) as exc:
            raise MalformedMessageError(f"registro S3 incompleto: {exc!r}") from exc
        target = S3Object(
            bucket=bucket,
            key=key,
            etag=record["s3"]["object"].get("eTag", ""),
            event_time=record.get("eventTime"),
        )
        result = process_object(s3, target, output_bucket)
        metrics.file_result(
            result.outcome,
            rows_valid=result.rows_valid,
            rows_invalid=result.rows_invalid,
            correlation_id=jsonlog.current_correlation_id(),
            bucket=bucket,
            key=key,
        )
        results.append(result)
    return results


def handle_batch(
    event: dict, s3: Any, output_bucket: str, metrics: MetricsEmitter | None = None
) -> dict:
    """Processa cada mensagem isoladamente e devolve *partial batch response*."""
    metrics = metrics or MetricsEmitter.from_env()
    failures = []
    for message in event.get("Records", []):
        message_id = message.get("messageId")
        with jsonlog.correlation_scope(correlation_id_for(message)):
            _log("received", messageId=message_id)
            try:
                process_message(message.get("body", ""), s3, output_bucket, metrics)
            except Exception as exc:  # noqa: BLE001 - qualquer falha deve ir para retentativa
                jsonlog.log_event(
                    logger,
                    "failed",
                    level=logging.ERROR,
                    exc_info=True,
                    messageId=message_id,
                    error=repr(exc),
                )
                failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}


def _s3_client() -> Any:
    return boto3.client("s3")


def lambda_handler(event: dict, context: Any) -> dict:
    jsonlog.configure()
    with jsonlog.request_scope(getattr(context, "aws_request_id", None)):
        return handle_batch(event, s3=_s3_client(), output_bucket=os.environ["OUTPUT_BUCKET"])
