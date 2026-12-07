"""Logs estruturados do handler: JSON por linha e correlation id por mensagem."""

import io
import json
import logging

import pytest

from event_pipeline import handler, jsonlog

from .fakes import FakeS3
from .test_handler import IN, OUT, VALID_CSV, s3_event


@pytest.fixture
def log_lines():
    stream = io.StringIO()
    capture = logging.StreamHandler(stream)
    capture.setFormatter(jsonlog.JsonFormatter())
    pkg_logger = logging.getLogger("event_pipeline")
    pkg_logger.addHandler(capture)

    def lines() -> list[dict]:
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    yield lines
    pkg_logger.removeHandler(capture)


def with_request_id(body: str, request_id: str) -> str:
    payload = json.loads(body)
    payload["Records"][0]["responseElements"] = {"x-amz-request-id": request_id}
    return json.dumps(payload)


def message(body: str, message_id: str = "msg-1", attributes: dict | None = None) -> dict:
    return {
        "messageId": message_id,
        "body": body,
        "eventSource": "aws:sqs",
        "messageAttributes": attributes or {},
    }


@pytest.mark.parametrize(
    ("msg", "expected"),
    [
        (
            message(
                with_request_id(s3_event("incoming/a.csv", "e"), "S3REQ1"),
                attributes={"correlation_id": {"stringValue": "do-produtor", "dataType": "String"}},
            ),
            "do-produtor",
        ),
        (message(with_request_id(s3_event("incoming/a.csv", "e"), "S3REQ1")), "S3REQ1"),
        (message(s3_event("incoming/a.csv", "e"), message_id="m-77"), "m-77"),
        (message("isto nao e json", message_id="m-88"), "m-88"),
    ],
)
def test_correlation_id_prioriza_atributo_depois_request_id_s3_depois_message_id(msg, expected):
    assert handler.correlation_id_for(msg) == expected


def test_todas_as_linhas_da_mensagem_tem_o_correlation_id_do_evento_s3(log_lines):
    s3 = FakeS3()
    etag = s3.add(IN, "incoming/lat.csv", VALID_CSV)
    body = with_request_id(s3_event("incoming/lat.csv", etag), "S3REQ-ABC")

    handler.handle_batch({"Records": [message(body)]}, s3=s3, output_bucket=OUT)

    lines = log_lines()
    assert [x["message"] for x in lines] == ["received", "summarized"]
    assert {x["correlation_id"] for x in lines} == {"S3REQ-ABC"}
    assert lines[0]["messageId"] == "msg-1"
    assert lines[1]["key"] == "incoming/lat.csv"
    assert lines[1]["rows_valid"] == 3


def test_falha_loga_erro_com_message_id_como_correlation_id(log_lines):
    handler.handle_batch(
        {"Records": [message("isto nao e json", message_id="m-1")]}, s3=FakeS3(), output_bucket=OUT
    )

    failed = [x for x in log_lines() if x["message"] == "failed"]
    assert len(failed) == 1
    assert failed[0]["level"] == "ERROR"
    assert failed[0]["correlation_id"] == "m-1"
    assert "MalformedMessageError" in failed[0]["exception"]


def test_lambda_handler_configura_logs_json_e_request_id(monkeypatch, log_lines):
    configured = []
    monkeypatch.setenv("OUTPUT_BUCKET", OUT)
    monkeypatch.setattr(handler, "_s3_client", FakeS3)
    monkeypatch.setattr(jsonlog, "configure", lambda *a, **k: configured.append(True))

    class Context:
        aws_request_id = "lambda-req-1"

    handler.lambda_handler({"Records": [message("x", message_id="m-2")]}, Context())

    assert configured == [True]
    assert {x["aws_request_id"] for x in log_lines()} == {"lambda-req-1"}
