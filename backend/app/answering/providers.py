"""Providers de geração: cliente OpenAI-compatible (com retries limitados) e provider simulado.

Erros do provider são sempre `ProviderError` sem corpo de resposta, cabeçalhos ou credenciais.
"""

import asyncio
import json
from collections.abc import Sequence
from typing import Any, Protocol

import httpx
from pydantic import SecretStr

from app.answering.injection import is_instruction_like
from app.answering.prompt import SYSTEM_INSTRUCTIONS, ChunkLike, build_user_prompt
from app.answering.text import content_terms, sentences
from app.config import Settings

_MAX_RETRIES = 2  # no máximo 2 novas tentativas, só para erros transitórios


class AnswerProvider(Protocol):
    async def complete(self, question: str, chunks: Sequence[ChunkLike]) -> str:
        """Gera o texto bruto (JSON) da resposta para a pergunta e os chunks fornecidos."""


class ProviderError(RuntimeError):
    """Erro de provider sem detalhes remotos, credenciais ou conteúdo do pedido."""


class OpenAICompatibleProvider:
    """Cliente async para endpoints OpenAI-compatible de chat completions."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: SecretStr,
        timeout: float,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not base_url.strip():
            raise ValueError("base_url não pode estar vazia")
        if not model.strip():
            raise ValueError("model não pode estar vazio")
        if timeout <= 0:
            raise ValueError("timeout tem de ser maior que zero")
        if not api_key.get_secret_value().strip():
            raise ValueError("api_key não pode estar vazia")

        normalized_url = base_url.rstrip("/")
        self._endpoint = (
            normalized_url
            if normalized_url.endswith("/chat/completions")
            else f"{normalized_url}/chat/completions"
        )
        self._model = model
        self._api_key = api_key
        self._timeout = httpx.Timeout(timeout)
        self._client = client or httpx.AsyncClient(timeout=self._timeout)
        self._owns_client = client is None

    async def complete(self, question: str, chunks: Sequence[ChunkLike]) -> str:
        payload = {
            "model": self._model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTIONS},
                {"role": "user", "content": build_user_prompt(question, chunks)},
            ],
        }

        for attempt in range(_MAX_RETRIES + 1):
            is_last = attempt == _MAX_RETRIES
            try:
                response = await self._client.post(
                    self._endpoint,
                    headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
                    json=payload,
                    timeout=self._timeout,
                )
            except httpx.TimeoutException:
                if not is_last:
                    await asyncio.sleep(_retry_delay(attempt))
                    continue
                raise ProviderError("LLM provider timed out") from None
            except httpx.RequestError:
                raise ProviderError("LLM provider request failed") from None

            if _is_retryable_status(response.status_code) and not is_last:
                await asyncio.sleep(_retry_delay(attempt))
                continue
            if response.is_error:
                raise ProviderError("LLM provider returned an error")

            try:
                body: Any = response.json()
            except ValueError:
                raise ProviderError("LLM provider returned an invalid response") from None
            content = _extract_content(body)
            if content is None:
                raise ProviderError("LLM provider returned an invalid response")
            return content

        raise ProviderError("LLM provider request failed")

    async def aclose(self) -> None:
        """Fecha o cliente HTTP se foi criado por este provider."""
        if self._owns_client:
            await self._client.aclose()


class ExtractiveMockProvider:
    """Provider determinístico que cita apenas frases literais dos chunks.

    Serve para testar o pipeline sem custos. NÃO mede a qualidade de um modelo real.
    Só escolhe frases que cobrem pelo menos ~30% dos termos da pergunta, e nunca frases
    com forma de instrução (essas são ignoradas, como faria um modelo bem comportado).
    """

    def __init__(self, *, max_claims: int = 5, min_coverage: float = 0.3) -> None:
        if max_claims < 1:
            raise ValueError("max_claims tem de ser >= 1")
        if not 0 < min_coverage <= 1:
            raise ValueError("min_coverage tem de estar em (0, 1]")
        self._max_claims = max_claims
        self._min_coverage = min_coverage

    async def complete(self, question: str, chunks: Sequence[ChunkLike]) -> str:
        question_terms = content_terms(question)
        minimum = max(1, int(len(question_terms) * self._min_coverage + 0.999))
        ranked: list[tuple[int, int, int, str, str]] = []
        for chunk_position, chunk in enumerate(chunks):
            for sentence_position, sentence in enumerate(sentences(chunk.text)):
                if is_instruction_like(sentence):
                    continue
                overlap = len(question_terms & content_terms(sentence))
                if overlap >= minimum:
                    ranked.append(
                        (overlap, chunk_position, sentence_position, sentence, chunk.chunk_id)
                    )

        ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
        claims = [
            {"text": sentence, "citation_ids": [chunk_id]}
            for _, _, _, sentence, chunk_id in ranked[: self._max_claims]
        ]
        return json.dumps(
            {"claims": claims, "abstain": not claims},
            ensure_ascii=False,
            separators=(",", ":"),
        )


def build_answer_provider(settings: Settings) -> AnswerProvider:
    if settings.llm_provider == "mock":
        return ExtractiveMockProvider()
    if settings.llm_api_key is None:  # garantido por Settings quando DEMO_MODE=false
        raise RuntimeError("LLM_API_KEY não configurada")
    return OpenAICompatibleProvider(
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout_seconds,
    )


def _extract_content(body: Any) -> str | None:
    if not isinstance(body, dict):
        return None
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return None
    message = choices[0].get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    return content if isinstance(content, str) else None


def _is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or 500 <= status_code <= 599


def _retry_delay(attempt: int) -> float:
    return min(0.25 * (2**attempt), 1.0)
