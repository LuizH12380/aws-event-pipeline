import io
import json
import logging

import pytest

from event_pipeline import jsonlog, redrive

from .fake_sqs import FakeSQS


@pytest.fixture
def sqs() -> FakeSQS:
    fake = FakeSQS()
    fake.create("events")
    fake.create("events-dlq")
    return fake


@pytest.fixture
def urls(sqs):
    return {"dlq_url": FakeSQS.url("events-dlq"), "queue_url": FakeSQS.url("events")}


@pytest.fixture
def no_sleep():
    slept = []
    return slept, slept.append


@pytest.fixture
def log_lines():
    stream = io.StringIO()
    capture = logging.StreamHandler(stream)
    capture.setFormatter(jsonlog.JsonFormatter())
    pkg_logger = logging.getLogger("event_pipeline")
    pkg_logger.addHandler(capture)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    pkg_logger.removeHandler(capture)


# ----------------------------------------------------------------- move-task


def test_move_task_move_da_dlq_para_a_fila_principal(sqs, urls, no_sleep):
    sqs.put(urls["dlq_url"], "m1")
    sqs.put(urls["dlq_url"], "m2")
    sqs.move_task_statuses = [
        {"Status": "RUNNING"},
        {"Status": "COMPLETED", "ApproximateNumberOfMessagesMoved": 2},
    ]
    slept, sleep = no_sleep

    result = redrive.redrive(sqs, **urls, strategy="move-task", sleep=sleep)

    assert sqs.move_task_calls == [
        {"SourceArn": FakeSQS.arn("events-dlq"), "DestinationArn": FakeSQS.arn("events")}
    ]
    assert result == redrive.RedriveResult(
        strategy="move-task", dry_run=False, found=2, moved=2, failed=0, task_handle="handle-1"
    )
    assert len(slept) == 1


def test_move_task_com_falha_levanta_erro_com_o_motivo(sqs, urls, no_sleep):
    sqs.put(urls["dlq_url"], "m1")
    sqs.move_task_statuses = [{"Status": "FAILED", "FailureReason": "AccessDenied"}]

    with pytest.raises(redrive.RedriveError, match="FAILED.*AccessDenied"):
        redrive.redrive(sqs, **urls, sleep=no_sleep[1])


def test_move_task_que_nao_termina_estoura_timeout(sqs, urls):
    sqs.put(urls["dlq_url"], "m1")
    clock = iter(range(0, 1000, 5))

    with pytest.raises(redrive.RedriveError, match="timeout"):
        redrive.redrive(sqs, **urls, timeout=30, sleep=lambda _: None, clock=lambda: next(clock))


def test_dlq_vazia_nao_inicia_tarefa(sqs, urls):
    result = redrive.redrive(sqs, **urls, sleep=lambda _: None)

    assert result.found == 0
    assert result.moved == 0
    assert "start_message_move_task" not in sqs.calls


def test_move_task_nao_aceita_limite_de_mensagens(sqs, urls):
    with pytest.raises(ValueError, match="manual"):
        redrive.redrive(sqs, **urls, strategy="move-task", max_messages=1)


# -------------------------------------------------------------------- manual


def test_manual_preserva_corpo_e_atributos_e_esvazia_a_dlq(sqs, urls):
    attrs = {
        "correlation_id": {
            "StringValue": "c-1",
            "DataType": "String",
            "StringListValues": [],
            "BinaryListValues": [],
        }
    }
    for i in range(12):
        sqs.put(urls["dlq_url"], f"m{i}", attrs if i == 0 else None)

    result = redrive.redrive(sqs, **urls, strategy="manual")

    assert result.moved == 12
    assert result.failed == 0
    assert sqs.queues[urls["dlq_url"]] == []
    assert sqs.bodies(urls["queue_url"]) == [f"m{i}" for i in range(12)]
    assert sqs.queues[urls["queue_url"]][0].attributes == {
        "correlation_id": {"StringValue": "c-1", "DataType": "String"}
    }
    assert sqs.in_flight == {}


def test_manual_apaga_da_dlq_so_o_que_foi_reenviado(sqs, urls):
    sqs.put(urls["dlq_url"], "ok-1")
    sqs.put(urls["dlq_url"], "falha")
    sqs.put(urls["dlq_url"], "ok-2")
    sqs.fail_bodies = {"falha"}

    result = redrive.redrive(sqs, **urls, strategy="manual")
    sqs.expire_in_flight()

    assert (result.moved, result.failed) == (2, 1)
    assert sqs.bodies(urls["queue_url"]) == ["ok-1", "ok-2"]
    assert sqs.bodies(urls["dlq_url"]) == ["falha"]


def test_manual_respeita_o_limite(sqs, urls):
    for i in range(15):
        sqs.put(urls["dlq_url"], f"m{i}")

    result = redrive.redrive(sqs, **urls, strategy="manual", max_messages=11)

    assert result.moved == 11
    assert len(sqs.queues[urls["dlq_url"]]) == 4


def test_manual_loga_cada_mensagem_com_seu_correlation_id(sqs, urls, log_lines):
    s3_body = json.dumps(
        {"Records": [{"responseElements": {"x-amz-request-id": "S3REQ"}, "s3": {}}]}
    )
    sqs.put(urls["dlq_url"], s3_body)

    redrive.redrive(sqs, **urls, strategy="manual")

    moved = [x for x in log_lines() if x["message"] == "redriven"]
    assert [x["correlation_id"] for x in moved] == ["S3REQ"]
    assert all(x["correlation_id"] for x in log_lines())


# ------------------------------------------------------------------- dry-run


@pytest.mark.parametrize("strategy", ["move-task", "manual"])
def test_dry_run_so_conta(sqs, urls, strategy):
    sqs.put(urls["dlq_url"], "m1")
    sqs.put(urls["dlq_url"], "m2")

    result = redrive.redrive(sqs, **urls, strategy=strategy, dry_run=True)

    assert (result.found, result.moved, result.dry_run) == (2, 0, True)
    assert sqs.calls == ["get_queue_attributes"]


# ----------------------------------------------------------------------- CLI


def test_cli_imprime_resultado_json_e_retorna_zero(sqs, urls, capsys, monkeypatch):
    sqs.put(urls["dlq_url"], "m1")
    built = {}

    def fake_client(endpoint, region):
        built.update(endpoint=endpoint, region=region)
        return sqs

    monkeypatch.setattr(redrive, "_sqs_client", fake_client)
    monkeypatch.delenv("LOCALSTACK_ENDPOINT", raising=False)

    code = redrive.main(
        [
            "--dlq-url",
            urls["dlq_url"],
            "--queue-url",
            urls["queue_url"],
            "--strategy",
            "manual",
            "--endpoint",
            "http://localhost:4573",
        ]
    )

    assert code == 0
    assert built == {"endpoint": "http://localhost:4573", "region": "us-east-1"}
    out = json.loads(capsys.readouterr().out)
    assert out["moved"] == 1
    assert out["strategy"] == "manual"


def test_cli_retorna_um_quando_ha_falhas(sqs, urls, monkeypatch, capsys):
    sqs.put(urls["dlq_url"], "falha")
    sqs.fail_bodies = {"falha"}
    monkeypatch.setattr(redrive, "_sqs_client", lambda endpoint, region: sqs)

    code = redrive.main(
        ["--dlq-url", urls["dlq_url"], "--queue-url", urls["queue_url"], "--strategy", "manual"]
    )

    assert code == 1


def test_cli_retorna_um_em_erro_de_redrive(sqs, urls, monkeypatch, capsys):
    sqs.put(urls["dlq_url"], "m1")
    sqs.move_task_statuses = [{"Status": "FAILED", "FailureReason": "x"}]
    monkeypatch.setattr(redrive, "_sqs_client", lambda endpoint, region: sqs)

    code = redrive.main(["--dlq-url", urls["dlq_url"], "--queue-url", urls["queue_url"]])

    assert code == 1
    assert "FAILED" in capsys.readouterr().err
