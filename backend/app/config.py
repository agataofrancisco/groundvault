"""Configuração do serviço, lida de variáveis de ambiente (e de `.env` na raiz).

Ver `.env.example` para a lista completa e os valores por omissão.
"""

from functools import lru_cache
from pathlib import Path
from secrets import token_urlsafe
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_JWT_SECRET_LENGTH = 32
DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    demo_mode: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    jwt_secret: SecretStr | None = None
    jwt_ttl_minutes: int = Field(default=60, ge=1, le=24 * 60)
    llm_api_key: SecretStr | None = None
    max_upload_bytes: int = Field(default=DEFAULT_MAX_UPLOAD_BYTES, ge=1)
    data_dir: Path = Path("data/runtime")
    chunk_size: int = Field(default=1000, ge=50)
    chunk_overlap: int = Field(default=150, ge=0)
    embedding_backend: Literal["hash", "sentence-transformers"] = "hash"
    embedding_model: str = Field(
        default="intfloat/multilingual-e5-small", min_length=1, max_length=200
    )
    embedding_dim: int = Field(default=384, ge=8, le=4096)
    rrf_k: int = Field(default=60, ge=1, le=10_000)
    candidate_k: int = Field(default=20, ge=1, le=200)
    reranker_backend: Literal["none", "cross-encoder"] = "cross-encoder"
    reranker_model: str = Field(
        default="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", min_length=1, max_length=200
    )
    bm25_cache_size: int = Field(default=32, ge=1, le=1024)
    llm_base_url: str = Field(default="https://openrouter.ai/api/v1", min_length=1, max_length=300)
    llm_model: str = Field(default="openai/gpt-4o-mini", min_length=1, max_length=200)
    llm_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    # Preço estimado por milhão de tokens (entrada + saída). Só usado em estimativas de custo
    # de providers reais; o provider simulado não tem custo.
    llm_price_per_mtok_usd: float = Field(default=0.0, ge=0)
    answer_context_k: int = Field(default=5, ge=1, le=10)
    verifier_supported_threshold: float = Field(default=0.6, gt=0, le=1)
    verifier_uncertain_threshold: float = Field(default=0.3, ge=0, lt=1)
    verifier_question_coverage: float = Field(default=0.6, ge=0, le=1)

    @model_validator(mode="after")
    def _check_consistency(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP tem de ser menor que CHUNK_SIZE")
        if self.verifier_uncertain_threshold >= self.verifier_supported_threshold:
            raise ValueError(
                "VERIFIER_UNCERTAIN_THRESHOLD tem de ser menor que VERIFIER_SUPPORTED_THRESHOLD"
            )

        if not self.demo_mode and not _has_secret(self.llm_api_key):
            raise ValueError(
                "LLM_API_KEY é obrigatória quando DEMO_MODE=false. "
                "Para correr sem chaves externas, defina DEMO_MODE=true."
            )

        if _has_secret(self.jwt_secret):
            if len(self.jwt_secret.get_secret_value()) < MIN_JWT_SECRET_LENGTH:
                raise ValueError(
                    f"JWT_SECRET tem de ter pelo menos {MIN_JWT_SECRET_LENGTH} caracteres"
                )
        elif self.demo_mode:
            # Em demo gera-se um segredo efémero: os tokens deixam de ser válidos ao reiniciar.
            self.jwt_secret = SecretStr(token_urlsafe(48))
        else:
            raise ValueError("JWT_SECRET é obrigatório quando DEMO_MODE=false")
        return self

    @property
    def database_path(self) -> Path:
        return self.data_dir / "groundvault.sqlite"

    @property
    def chroma_path(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def llm_provider(self) -> str:
        return "mock" if self.demo_mode else "openai-compatible"


def _has_secret(value: SecretStr | None) -> bool:
    return value is not None and bool(value.get_secret_value().strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
