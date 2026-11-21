"""Erros de domínio com código estável, convertidos em respostas HTTP em `app.main`."""


class AppError(Exception):
    """Erro esperado da aplicação. `code` é estável e pode ser usado por clientes.

    `details` são campos extra (sem segredos nem conteúdo de documentos) incluídos na resposta.
    """

    status_code: int = 400
    code: str = "bad_request"

    def __init__(
        self,
        message: str,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, object] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.details: dict[str, object] = dict(details or {})
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class AuthenticationError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class IngestionError(AppError):
    """Falha na validação ou extracção de um upload. Nada é indexado nestes casos."""


class LlmUnavailableError(AppError):
    """O provider de LLM falhou após as tentativas. Nunca se devolve resposta inventada."""

    status_code = 503
    code = "llm_unavailable"
