"""Servidor HTTP falso, OpenAI-compatible, com respostas roteirizadas (grupo 6).

Usa um socket real em 127.0.0.1 para que o cliente httpx exerça timeouts e códigos de erro
verdadeiros, sem rede externa. Cada passo do roteiro é ("status", código, corpo) ou
("timeout", segundos).
"""

import json
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest


@dataclass
class ScriptedLlm:
    base_url: str
    script: list[tuple[Any, ...]] = field(default_factory=list)
    requests_seen: int = 0
    _server: ThreadingHTTPServer | None = None

    def queue(self, *steps: tuple[Any, ...]) -> None:
        self.script.extend(steps)


class _Handler(BaseHTTPRequestHandler):
    server: "_Server"

    def do_POST(self) -> None:  # noqa: N802 (nome exigido por BaseHTTPRequestHandler)
        length = int(self.headers.get("Content-Length", "0") or 0)
        self.rfile.read(length)
        state = self.server.state
        state.requests_seen += 1
        step = state.script.pop(0) if state.script else ("status", 500, {"error": "vazio"})
        try:
            if step[0] == "timeout":
                time.sleep(float(step[1]))
                return
            _, code, body = step
            payload = json.dumps(body).encode("utf-8")
            self.send_response(int(code))
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass  # o cliente já desistiu (timeout): é o cenário que estamos a testar

    def log_message(self, format: str, *args: object) -> None:  # silencia o stderr
        return


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, state: ScriptedLlm) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.state = state


def completion_body(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


@pytest.fixture
def scripted_llm() -> Iterator[ScriptedLlm]:
    state = ScriptedLlm(base_url="")
    server = _Server(state)
    host, port = server.server_address[:2]
    state.base_url = f"http://{host}:{port}/v1"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
