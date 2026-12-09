"""Ponta a ponta na LocalStack: apply, upload, espera do resultado com timeout."""

from __future__ import annotations

import re
import uuid

import pytest

from .conftest import find_summary, wait_until

pytestmark = pytest.mark.integration

VALID_CSV = (
    "timestamp,host,latency_ms\n"
    "2026-12-01T10:00:00Z,web-01.example.com,10\n"
    "2026-12-01T10:01:00Z,web-01.example.com,20\n"
    "2026-12-01T10:02:00Z,web-01.example.com,30\n"
    "2026-12-01T10:03:00Z,192.0.2.10,5.5\n"
)

MIXED_CSV = (
    "timestamp,host,latency_ms\n"
    "2026-12-01T10:00:00Z,web-01.example.com,10\n"
    "2026-12-01T10:01:00Z,web-02.example.com,abc\n"
    "2026-12-01T10:02:00Z,web-02.example.com,40\n"
)


@pytest.fixture
def run_id() -> str:
    return uuid.uuid4().hex[:8]


def test_csv_valido_vira_resumo_particionado_por_data(stack, s3, wait_for_summary, run_id):
    s3.put_object(Bucket=stack["input_bucket"], Key=f"incoming/{run_id}/ok.csv", Body=VALID_CSV)

    key, summary = wait_for_summary(stack["output_bucket"], f"{run_id}/ok")

    assert re.fullmatch(rf"summaries/\d{{4}}/\d{{2}}/\d{{2}}/{run_id}/ok\.json", key)

    assert summary["source"]["key"] == f"incoming/{run_id}/ok.csv"
    assert summary["rows_valid"] == 4
    assert summary["rows_invalid"] == 0
    assert summary["hosts"]["web-01.example.com"]["avg_ms"] == 20.0
    assert summary["hosts"]["192.0.2.10"]["count"] == 1


def test_linhas_invalidas_vao_para_relatorio_de_erros(
    stack, s3, wait_for_json, wait_for_summary, run_id
):
    s3.put_object(Bucket=stack["input_bucket"], Key=f"incoming/{run_id}/mix.csv", Body=MIXED_CSV)

    report = wait_for_json(stack["output_bucket"], f"errors/{run_id}/mix.json")
    _, summary = wait_for_summary(stack["output_bucket"], f"{run_id}/mix")

    assert [e["line"] for e in report["errors"]] == [3]
    assert summary["rows_valid"] == 2
    assert summary["rows_invalid"] == 1


def test_cabecalho_invalido_gera_so_relatorio(stack, s3, wait_for_json, run_id):
    s3.put_object(
        Bucket=stack["input_bucket"], Key=f"incoming/{run_id}/ruim.csv", Body="host;ms\na;1\n"
    )

    report = wait_for_json(stack["output_bucket"], f"errors/{run_id}/ruim.json")

    assert report["header_error"].startswith("cabecalho invalido")
    assert find_summary(s3, stack["output_bucket"], f"{run_id}/ruim") is None


def test_arquivo_fora_do_filtro_nao_e_processado(stack, s3, wait_for_summary, run_id):
    s3.put_object(Bucket=stack["input_bucket"], Key=f"outros/{run_id}/x.csv", Body=VALID_CSV)
    s3.put_object(Bucket=stack["input_bucket"], Key=f"incoming/{run_id}/marco.csv", Body=VALID_CSV)

    # Quando o arquivo dentro do filtro já foi processado, o de fora teria tido tempo também.
    wait_for_summary(stack["output_bucket"], f"{run_id}/marco")
    assert find_summary(s3, stack["output_bucket"], f"outros/{run_id}/x") is None


def test_mensagem_que_sempre_falha_vai_para_a_dlq(stack, sqs, run_id):
    marker = f"mensagem-envenenada-{run_id}"
    sqs.send_message(QueueUrl=stack["queue_url"], MessageBody=marker)

    def found_in_dlq() -> bool:
        response = sqs.receive_message(
            QueueUrl=stack["dlq_url"], MaxNumberOfMessages=10, WaitTimeSeconds=1
        )
        for message in response.get("Messages", []):
            if message["Body"] == marker:
                sqs.delete_message(
                    QueueUrl=stack["dlq_url"], ReceiptHandle=message["ReceiptHandle"]
                )
                return True
        return False

    assert wait_until(found_in_dlq, timeout=180, what="mensagem na DLQ")
