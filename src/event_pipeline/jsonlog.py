"""Logs estruturados: uma linha JSON por registro, com correlation id.

Só biblioteca padrão (nada de dependência extra no pacote da Lambda). O
correlation id e o request id da Lambda ficam em ``contextvars`` e entram em
todas as linhas emitidas dentro do escopo.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)
_request_id: ContextVar[str | None] = ContextVar("aws_request_id", default=None)

_FIELDS_ATTR = "structured_fields"


@contextmanager
def _scope(var: ContextVar[str | None], value: str | None) -> Iterator[None]:
    token = var.set(value)
    try:
        yield
    finally:
        var.reset(token)


def correlation_scope(correlation_id: str | None) -> Any:
    """Aplica ``correlation_id`` às linhas emitidas dentro do bloco."""
    return _scope(_correlation_id, correlation_id)


def request_scope(aws_request_id: str | None) -> Any:
    """Aplica o request id da invocação da Lambda às linhas do bloco."""
    return _scope(_request_id, aws_request_id)


def current_correlation_id() -> str | None:
    """Correlation id do escopo atual (``None`` fora de ``correlation_scope``)."""
    return _correlation_id.get()


class JsonFormatter(logging.Formatter):
    """Formata cada registro como um objeto JSON numa única linha."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=UTC)
        payload: dict[str, Any] = {
            "timestamp": timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", _correlation_id.get()),
            "aws_request_id": getattr(record, "aws_request_id", _request_id.get()),
        }
        payload.update(getattr(record, _FIELDS_ATTR, {}))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    exc_info: bool = False,
    **fields: Any,
) -> None:
    """Registra ``event`` como mensagem e ``fields`` como chaves de primeiro nível.

    Os ids do contexto são capturados no momento da chamada, não da formatação.
    """
    logger.log(
        level,
        event,
        exc_info=exc_info,
        extra={
            _FIELDS_ATTR: fields,
            "correlation_id": _correlation_id.get(),
            "aws_request_id": _request_id.get(),
        },
    )


def configure(logger: logging.Logger | None = None) -> None:
    """Põe o ``JsonFormatter`` nos handlers do logger (raiz por padrão).

    O runtime da Lambda já instala um handler no logger raiz; aqui só trocamos o
    formatter. Sem handlers (execução local), cria um ``StreamHandler``.
    Chamar mais de uma vez não duplica nada. O nível do logger não é alterado:
    os loggers do pacote já emitem INFO, e bibliotecas (botocore) seguem caladas.
    """
    target = logger if logger is not None else logging.getLogger()
    if not target.handlers:
        target.addHandler(logging.StreamHandler())
    for existing in target.handlers:
        if not isinstance(existing.formatter, JsonFormatter):
            existing.setFormatter(JsonFormatter())
