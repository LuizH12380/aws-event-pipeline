"""Operação da DLQ na LocalStack: alarme → SNS, redrive e logs com correlation id."""

from __future__ import annotations

import json
import time
import uuid

import pytest
from botocore.exceptions import ClientError

from event_pipeline import redrive

from .conftest import find_summary, wait_until

pytestmark = pytest.mark.integration

CSV = (
    "timestamp,host,latency_ms\n"
    "2026-12-01T10:00:00Z,web-01.example.com,10\n"
    "2026-12-01T10:01:00Z,web-01.example.com,30\n"
)


def s3_notification(bucket: str, key: str, request_id: str) -> str:
    return json.dumps(
        {
            "Records": [
                {
                    "eventSource": "aws:s3",
                    "eventName": "ObjectCreated:Put",
                    "responseElements": {"x-amz-request-id": request_id},
                    "s3": {"bucket": {"name": bucket}, "object": {"key": key}},
                }
            ]
        }
    )


def json_lines(messages) -> list[dict]:
    """Extrai os objetos JSON do log (a LocalStack pode juntar linhas num evento)."""
    decoder = json.JSONDecoder()
    found = []
    for text in messages:
        start = text.find('{"timestamp"')
        while start != -1:
            obj, end = decoder.raw_decode(text, start)
            found.append(obj)
            start = text.find('{"timestamp"', end)
    return found


def visible(sqs, url: str) -> int:
    attrs = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages"])
    return int(attrs["Attributes"]["ApproximateNumberOfMessages"])


def remove_from(sqs, url: str, body: str) -> bool:
    response = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1)
    for message in response.get("Messages", []):
        if message["Body"] == body:
            sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
            return True
    return False


@pytest.fixture
def alarm_ok(stack, cloudwatch) -> str:
    """Parte de um estado conhecido para que a transição para ALARM gere notificação."""
    alarm = stack["dlq_alarm_name"]
    cloudwatch.set_alarm_state(AlarmName=alarm, StateValue="OK", StateReason="inicio do teste")
    return alarm


@pytest.fixture
def alert_inbox(stack, sqs, sns, alarm_ok):
    """Fila assinada no tópico de alertas (no lugar do e-mail), criada depois do reset."""
    name = f"alert-inbox-{uuid.uuid4().hex[:8]}"
    url = sqs.create_queue(QueueName=name)["QueueUrl"]
    arn = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"][
        "QueueArn"
    ]
    subscription = sns.subscribe(TopicArn=stack["alerts_topic_arn"], Protocol="sqs", Endpoint=arn)[
        "SubscriptionArn"
    ]
    yield url
    sns.unsubscribe(SubscriptionArn=subscription)
    sqs.delete_queue(QueueUrl=url)


def test_mensagem_na_dlq_dispara_alarme_e_notifica_o_sns(
    stack, sqs, cloudwatch, alarm_ok, alert_inbox
):
    alarm, inbox = alarm_ok, alert_inbox
    marker = f"mensagem-envenenada-{uuid.uuid4().hex[:8]}"
    try:
        sqs.send_message(QueueUrl=stack["queue_url"], MessageBody=marker)
        wait_until(lambda: visible(sqs, stack["dlq_url"]) > 0, 180, "mensagem na DLQ")

        def alarm_state() -> bool:
            [metric_alarm] = cloudwatch.describe_alarms(AlarmNames=[alarm])["MetricAlarms"]
            return metric_alarm["StateValue"] == "ALARM"

        assert wait_until(alarm_state, 300, "alarme em ALARM", interval=5)

        def alarm_notification() -> dict | None:
            response = sqs.receive_message(QueueUrl=inbox, MaxNumberOfMessages=10)
            for message in response.get("Messages", []):
                envelope = json.loads(message["Body"])
                if envelope.get("Subject", "").startswith("ALARM"):
                    return json.loads(envelope["Message"])
            return None

        notification = wait_until(alarm_notification, 60, "notificacao ALARM no SNS")
        assert notification["AlarmName"] == alarm
        assert notification["NewStateValue"] == "ALARM"
    finally:
        wait_until(lambda: remove_from(sqs, stack["dlq_url"], marker), 60, "limpar a DLQ")


@pytest.mark.parametrize("strategy", ["move-task", "manual"])
def test_redrive_reprocessa_a_mensagem_depois_de_corrigido_o_problema(
    stack, s3, sqs, logs, wait_for_summary, strategy
):
    run_id = uuid.uuid4().hex[:8]
    # Sufixo .CSV maiúsculo: o filtro da notificação (.csv) diferencia maiúsculas,
    # então restaurar o objeto não gera evento novo; só o redrive o processa.
    key = f"incoming/{run_id}/reprocessar.CSV"
    request_id = f"S3REQ-{run_id}"

    # 1. Notificação de um objeto que ainda não existe está na DLQ (já esgotou as tentativas).
    sqs.send_message(
        QueueUrl=stack["dlq_url"],
        MessageBody=s3_notification(stack["input_bucket"], key, request_id),
    )
    wait_until(lambda: visible(sqs, stack["dlq_url"]) > 0, 30, "mensagem na DLQ")

    # 2. Corrige a causa: o objeto é restaurado. Nada é processado ainda.
    s3.put_object(Bucket=stack["input_bucket"], Key=key, Body=CSV)
    time.sleep(5)
    assert find_summary(s3, stack["output_bucket"], f"{run_id}/reprocessar") is None

    # 3. Simulação e redrive.
    dry = redrive.redrive(
        sqs, stack["dlq_url"], stack["queue_url"], strategy=strategy, dry_run=True
    )
    assert dry.found >= 1
    assert dry.moved == 0

    result = redrive.redrive(sqs, stack["dlq_url"], stack["queue_url"], strategy=strategy)
    assert result.moved >= 1
    assert result.failed == 0

    # Notificação sem eventTime: partição da data do processamento (ADR 0008).
    _, summary = wait_for_summary(stack["output_bucket"], f"{run_id}/reprocessar")
    assert summary["rows_valid"] == 2
    assert summary["hosts"]["web-01.example.com"]["avg_ms"] == 20.0
    wait_until(lambda: visible(sqs, stack["dlq_url"]) == 0, 30, "DLQ vazia")

    # 4. Logs da Lambda: JSON, com o x-amz-request-id do evento como correlation id.
    group = f"/aws/lambda/{stack['function_name']}"

    def summarized_line() -> dict | None:
        try:
            events = logs.filter_log_events(logGroupName=group)["events"]
        except ClientError:
            return None
        for line in json_lines(event["message"] for event in events):
            if line.get("correlation_id") == request_id and line["message"] == "summarized":
                return line
        return None

    line = wait_until(summarized_line, 60, "log JSON do processamento")
    assert line["correlation_id"] == request_id
    assert line["level"] == "INFO"
    assert line["aws_request_id"]
