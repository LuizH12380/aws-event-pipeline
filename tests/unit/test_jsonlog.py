import io
import json
import logging

import pytest

from event_pipeline import jsonlog


@pytest.fixture
def capture():
    """Logger isolado com um handler em memória e o JsonFormatter."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(jsonlog.JsonFormatter())
    logger = logging.getLogger("teste.jsonlog")
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    def lines() -> list[dict]:
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    yield logger, lines
    logger.handlers = []


def test_cada_linha_e_um_objeto_json_com_campos_basicos(capture):
    logger, lines = capture

    jsonlog.log_event(logger, "summarized", key="incoming/a.csv", rows_valid=3)

    [line] = lines()
    assert line["message"] == "summarized"
    assert line["level"] == "INFO"
    assert line["logger"] == "teste.jsonlog"
    assert line["timestamp"].endswith("Z")
    assert line["key"] == "incoming/a.csv"
    assert line["rows_valid"] == 3
    assert line["correlation_id"] is None


def test_correlation_scope_aplica_o_id_e_restaura_o_anterior(capture):
    logger, lines = capture

    with jsonlog.correlation_scope("req-1"):
        jsonlog.log_event(logger, "dentro")
        with jsonlog.correlation_scope("req-2"):
            jsonlog.log_event(logger, "aninhado")
        jsonlog.log_event(logger, "de-volta")
    jsonlog.log_event(logger, "fora")

    assert [(x["message"], x["correlation_id"]) for x in lines()] == [
        ("dentro", "req-1"),
        ("aninhado", "req-2"),
        ("de-volta", "req-1"),
        ("fora", None),
    ]


def test_request_id_da_lambda_entra_em_todas_as_linhas(capture):
    logger, lines = capture

    with jsonlog.request_scope("lambda-req-9"):
        jsonlog.log_event(logger, "um")

    assert lines()[0]["aws_request_id"] == "lambda-req-9"


def test_excecao_vai_para_o_campo_exception(capture):
    logger, lines = capture

    try:
        raise ValueError("quebrou")
    except ValueError:
        jsonlog.log_event(logger, "failed", level=logging.ERROR, exc_info=True)

    [line] = lines()
    assert line["level"] == "ERROR"
    assert "ValueError: quebrou" in line["exception"]


def test_mensagem_comum_sem_campos_extras_tambem_vira_json(capture):
    logger, lines = capture

    logger.warning("aviso %s", "simples")

    assert lines()[0]["message"] == "aviso simples"


def test_valores_nao_serializaveis_viram_texto(capture):
    logger, lines = capture

    jsonlog.log_event(logger, "obj", value={1, 2} and object())

    assert isinstance(lines()[0]["value"], str)


def test_configure_troca_formatter_dos_handlers_existentes_e_e_idempotente():
    root = logging.getLogger("teste.configure")
    existing = logging.StreamHandler(io.StringIO())
    root.handlers = [existing]

    jsonlog.configure(root)
    jsonlog.configure(root)

    assert root.handlers == [existing]
    assert isinstance(existing.formatter, jsonlog.JsonFormatter)
    root.handlers = []


def test_configure_cria_handler_quando_nao_ha_nenhum():
    root = logging.getLogger("teste.configure.vazio")
    root.handlers = []

    jsonlog.configure(root)

    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, jsonlog.JsonFormatter)
    root.handlers = []
