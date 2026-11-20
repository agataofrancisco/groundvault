"""Modelos estritos e parsing da resposta bruta do provider de LLM."""

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class GeneratedClaim(_StrictModel):
    """Afirmação gerada com pelo menos uma referência a um chunk."""

    text: str
    citation_ids: list[str] = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value

    @field_validator("citation_ids")
    @classmethod
    def citation_ids_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not citation_id.strip() for citation_id in value):
            raise ValueError("citation IDs must not be blank")
        return value


class GeneratedAnswer(_StrictModel):
    """Formato estruturado recebido do provider, ainda por verificar."""

    claims: list[GeneratedClaim]
    abstain: bool


class InvalidGeneratedAnswer(ValueError):
    """A resposta do provider não corresponde ao formato estruturado esperado."""

    def __init__(self) -> None:
        super().__init__("LLM provider returned an invalid answer")


def parse_generated_answer(raw: str) -> GeneratedAnswer:
    """Valida JSON do modelo sem expor conteúdo ou erros de validação no erro público."""
    if not isinstance(raw, str):
        raise InvalidGeneratedAnswer()

    try:
        return GeneratedAnswer.model_validate_json(raw)
    except ValidationError:
        raise InvalidGeneratedAnswer() from None
