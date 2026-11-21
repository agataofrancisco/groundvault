"""Logs estruturados (JSON) com `request_id` e redacção de conteúdo sensível.

Regras (ver specs/service-operations):
- campos com nomes sensíveis (pergunta, excerto, texto, token, chave...) são removidos antes
  de sair do processo, mesmo que alguém os passe por engano em `log_event`;
- valores de texto são filtrados por padrões de segredos (Bearer, chaves `sk-`, JWT);
- o logger é `groundvault`, para que bibliotecas externas não herdem o formato.
"""

import json
import logging
import re
from collections.abc import Mapping
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

APP_LOGGER_NAME = "groundvault"
REQUEST_ID: ContextVar[str | None] = ContextVar("request_id", default=None)

SENSITIVE_FIELDS = frozenset(
    {
        "question",
        "query",
        "text",
        "excerpt",
        "content",
        "claims",
        "answer",
        "body",
        "token",
        "access_token",
        "api_key",
        "authorization",
        "password",
        "secret",
        "sub",
        "email",
        "prompt",
        "request",
        "response",
        "input",
        "output",
        "messages",
        "headers",
    }
)
_MAX_REDACTION_DEPTH = 8
_EXTRA_KEY = "gv_fields"
_SECRET_PATTERNS = (
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE),
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
)


def redact_text(value: str) -> str:
    redacted = value
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub("[redacted]", redacted)
    return redacted


def redact_fields(fields: dict[str, Any]) -> dict[str, Any]:
    safe = _redact_value(fields, seen=set(), depth=0)
    return safe if isinstance(safe, dict) else {}


def _redact_value(value: Any, *, seen: set[int], depth: int) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if depth >= _MAX_REDACTION_DEPTH or not isinstance(value, (Mapping, list, tuple)):
        return "[omitted]"

    identity = id(value)
    if identity in seen:
        return "[omitted]"
    seen.add(identity)
    try:
        if isinstance(value, Mapping):
            redacted: dict[str, Any] = {}
            for key, item in value.items():
                if not isinstance(key, str) or key.lower() in SENSITIVE_FIELDS:
                    continue
                redacted[redact_text(key)] = _redact_value(item, seen=seen, depth=depth + 1)
            return redacted
        return [_redact_value(item, seen=seen, depth=depth + 1) for item in value]
    finally:
        seen.remove(identity)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": redact_text(record.getMessage()),
            "request_id": REQUEST_ID.get(),
        }
        fields = record.__dict__.get(_EXTRA_KEY)
        if isinstance(fields, dict):
            payload.update(redact_fields(fields))
        if record.exc_info and record.exc_info[0] is not None:
            # Só o tipo da excepção: a mensagem pode conter dados do pedido.
            payload["exc_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False)


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    logger.info(event, extra={_EXTRA_KEY: fields})


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Liga um handler JSON ao logger da aplicação. Idempotente."""
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(level.upper())
    if not any(getattr(handler, "_gv_json", False) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        handler._gv_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return logger
