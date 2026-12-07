"""Redrive da DLQ: devolve mensagens à fila principal depois de corrigida a causa.

Estratégias (ADR 0006):

- ``move-task`` (padrão): ``StartMessageMoveTask``, executada pela própria SQS.
- ``manual``: receber → reenviar (corpo e atributos) → apagar só o reenviado.

Uso::

    python -m event_pipeline.redrive --dlq-url URL --queue-url URL --dry-run
    python -m event_pipeline.redrive --dlq-url URL --queue-url URL
    python -m event_pipeline.redrive --dlq-url URL --queue-url URL --strategy manual --max 5

Credenciais pela cadeia padrão da AWS; ``--endpoint`` (ou ``LOCALSTACK_ENDPOINT``)
aponta para a LocalStack com credenciais falsas.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

import boto3
from botocore.exceptions import ClientError

from event_pipeline import jsonlog
from event_pipeline.handler import correlation_id_for

logger = logging.getLogger("event_pipeline.redrive")  # nome fixo também com -m
logger.setLevel(logging.INFO)

STRATEGIES = ("move-task", "manual")
_ATTRIBUTE_KEYS = ("StringValue", "BinaryValue", "DataType")
_RECEIVE_VISIBILITY_SECONDS = 30


class RedriveError(RuntimeError):
    """O redrive não pôde ser concluído."""


@dataclass(frozen=True)
class RedriveResult:
    strategy: str
    dry_run: bool
    found: int
    moved: int
    failed: int = 0
    task_handle: str | None = None


def _attributes(sqs: Any, url: str) -> dict[str, str]:
    return sqs.get_queue_attributes(
        QueueUrl=url, AttributeNames=["QueueArn", "ApproximateNumberOfMessages"]
    )["Attributes"]


@dataclass(frozen=True)
class _Polling:
    timeout: float
    interval: float
    sleep: Callable[[float], None]
    clock: Callable[[], float]


def _move_task(
    sqs: Any, dlq_arn: str, queue_arn: str, found: int, polling: _Polling
) -> RedriveResult:
    handle = sqs.start_message_move_task(SourceArn=dlq_arn, DestinationArn=queue_arn)["TaskHandle"]
    jsonlog.log_event(logger, "move_task_started", source=dlq_arn, destination=queue_arn)
    deadline = polling.clock() + polling.timeout
    while True:
        results = sqs.list_message_move_tasks(SourceArn=dlq_arn, MaxResults=1).get("Results", [])
        task = results[0] if results else {"Status": "RUNNING"}
        status = task["Status"]
        if status == "COMPLETED":
            moved = int(task.get("ApproximateNumberOfMessagesMoved", 0))
            jsonlog.log_event(logger, "move_task_completed", moved=moved)
            return RedriveResult("move-task", False, found, moved, 0, handle)
        if status in {"FAILED", "CANCELLED"}:
            reason = task.get("FailureReason", "sem motivo informado")
            raise RedriveError(f"tarefa de movimentacao terminou com {status}: {reason}")
        if polling.clock() >= deadline:
            raise RedriveError(
                f"timeout de {polling.timeout:.0f}s esperando a tarefa {handle} (status {status}); "
                "ela continua em execucao na SQS"
            )
        polling.sleep(polling.interval)


def _manual(
    sqs: Any, dlq_url: str, queue_url: str, found: int, max_messages: int | None
) -> RedriveResult:
    moved = failed = 0
    while max_messages is None or moved + failed < max_messages:
        batch_size = 10 if max_messages is None else min(10, max_messages - moved - failed)
        messages = sqs.receive_message(
            QueueUrl=dlq_url,
            MaxNumberOfMessages=batch_size,
            WaitTimeSeconds=1,
            VisibilityTimeout=_RECEIVE_VISIBILITY_SECONDS,
            MessageAttributeNames=["All"],
        ).get("Messages", [])
        if not messages:
            break

        by_id = {str(i): m for i, m in enumerate(messages)}
        entries = []
        for entry_id, message in by_id.items():
            entry: dict[str, Any] = {"Id": entry_id, "MessageBody": message["Body"]}
            attributes = {
                name: {k: v for k, v in value.items() if k in _ATTRIBUTE_KEYS}
                for name, value in message.get("MessageAttributes", {}).items()
            }
            if attributes:
                entry["MessageAttributes"] = attributes
            entries.append(entry)

        response = sqs.send_message_batch(QueueUrl=queue_url, Entries=entries)
        sent = [by_id[item["Id"]] for item in response.get("Successful", [])]
        for item in response.get("Failed", []):
            message = by_id[item["Id"]]
            with jsonlog.correlation_scope(_correlation_id(message)):
                jsonlog.log_event(
                    logger,
                    "redrive_failed",
                    level=logging.WARNING,
                    messageId=message["MessageId"],
                    error=item.get("Message"),
                )
            failed += 1

        # Só apaga da DLQ o que já está na fila principal; o resto volta a ficar visível.
        if sent:
            sqs.delete_message_batch(
                QueueUrl=dlq_url,
                Entries=[
                    {"Id": str(i), "ReceiptHandle": m["ReceiptHandle"]} for i, m in enumerate(sent)
                ],
            )
        for message in sent:
            with jsonlog.correlation_scope(_correlation_id(message)):
                jsonlog.log_event(logger, "redriven", messageId=message["MessageId"])
        moved += len(sent)
        if not sent:
            break  # nada passou neste lote: evita laço infinito com falhas persistentes
    return RedriveResult("manual", False, found, moved, failed)


def _correlation_id(message: dict) -> str | None:
    """Adapta o formato da API (``Body``) ao do evento da Lambda (``body``)."""
    return correlation_id_for(
        {
            "messageId": message.get("MessageId"),
            "body": message.get("Body", ""),
            "messageAttributes": {
                name: {"stringValue": value.get("StringValue")}
                for name, value in message.get("MessageAttributes", {}).items()
            },
        }
    )


def redrive(  # noqa: PLR0913 - opções só por palavra-chave
    sqs: Any,
    dlq_url: str,
    queue_url: str,
    *,
    strategy: str = "move-task",
    max_messages: int | None = None,
    dry_run: bool = False,
    timeout: float = 300,
    poll_interval: float = 2,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> RedriveResult:
    """Move mensagens de ``dlq_url`` para ``queue_url``.

    Linhas de log da execução usam o correlation id ``redrive-<id>``; as de cada
    mensagem (estratégia manual) usam o correlation id da própria mensagem.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"estrategia desconhecida: {strategy!r}")
    if max_messages is not None and strategy != "manual":
        raise ValueError("--max so e suportado na estrategia manual")

    with jsonlog.correlation_scope(f"redrive-{uuid.uuid4().hex[:12]}"):
        dlq = _attributes(sqs, dlq_url)
        found = int(dlq.get("ApproximateNumberOfMessages", 0))
        jsonlog.log_event(
            logger, "redrive_started", strategy=strategy, dry_run=dry_run, found=found
        )
        if dry_run or found == 0:
            return RedriveResult(strategy, dry_run, found, 0)
        if strategy == "manual":
            return _manual(sqs, dlq_url, queue_url, found, max_messages)
        queue_arn = _attributes(sqs, queue_url)["QueueArn"]
        polling = _Polling(timeout, poll_interval, sleep, clock)
        try:
            return _move_task(sqs, dlq["QueueArn"], queue_arn, found, polling)
        except RedriveError as exc:
            jsonlog.log_event(logger, "redrive_error", level=logging.ERROR, error=str(exc))
            raise


def _sqs_client(endpoint: str | None, region: str) -> Any:
    if endpoint:
        return boto3.client(
            "sqs",
            endpoint_url=endpoint,
            region_name=region,
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )
    return boto3.client("sqs", region_name=region)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m event_pipeline.redrive",
        description="Devolve mensagens da DLQ para a fila principal.",
    )
    parser.add_argument("--dlq-url", required=True)
    parser.add_argument("--queue-url", required=True)
    parser.add_argument("--strategy", choices=STRATEGIES, default="move-task")
    parser.add_argument("--max", type=int, dest="max_messages", help="só na estratégia manual")
    parser.add_argument("--dry-run", action="store_true", help="só conta, não move nada")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--endpoint", default=os.environ.get("LOCALSTACK_ENDPOINT"))
    parser.add_argument("--region", default=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"))
    args = parser.parse_args(argv)

    jsonlog.configure()
    sqs = _sqs_client(args.endpoint, args.region)
    try:
        result = redrive(
            sqs,
            args.dlq_url,
            args.queue_url,
            strategy=args.strategy,
            max_messages=args.max_messages,
            dry_run=args.dry_run,
            timeout=args.timeout,
        )
    except (RedriveError, ValueError, ClientError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(asdict(result), ensure_ascii=False))
    return 1 if result.failed else 0


if __name__ == "__main__":
    sys.exit(main())
