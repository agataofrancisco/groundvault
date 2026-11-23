# GroundVault

RAG para equipas que precisam de respostas com fonte e sem fugas entre equipas ou clientes. A resposta só usa documentos que o utilizador pode ler, cita cada afirmação, e diz "não há informação suficiente" quando não encontra evidência.

Todos os documentos são **sintéticos**. Os tenants (`vm-advogados`, `norte-compliance`) são fictícios.

## Estado

- Backend, frontend, avaliação e documentação implementados e testados localmente.
- **Qualidade medida só com provider simulado e embeddings de fallback.** Os números de `eval/reports/latest.md` não são qualidade de um modelo real. O que não foi medido aparece como `TODO: medir`.
- **Docker não foi testado** (não está instalado nesta máquina). `Dockerfile`s e `docker-compose.yml` estão escritos e marcados como não testados.
- Revisão de segurança feita pelo autor, não por terceiros: ver [`docs/security-review.md`](docs/security-review.md).

## Arranque rápido (Windows, PowerShell)

Pré-requisitos: Python 3.12 e Node 24.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e "backend[dev]"

# Indexar o corpus demo (idempotente)
$env:DEMO_MODE="true"; $env:PYTHONPATH="backend"; python -m app.scripts.seed

# Backend em http://127.0.0.1:18000
$env:DEMO_MODE="true"; uvicorn app.main:create_app --factory --app-dir backend --port 18000
```

Noutro terminal, a interface:

```powershell
cd frontend
npm ci
npm run dev        # http://localhost:13000 (o /api é reencaminhado para BACKEND_URL, por omissão http://127.0.0.1:18000)
```

Personas do modo demo: `ana@vm` (laboral), `rui@vm` (fiscal), `admin@vm` (administrador com os quatro grupos), `ines@norte` (outro tenant).

## Validar

Os mesmos comandos correm no CI (`.github/workflows/ci.yml`).

```powershell
ruff check backend eval                     # lint
pytest -q                                   # testes (inclui o e2e)
pytest -m e2e                              # só o fluxo ponta a ponta
python eval/run_eval.py                     # avaliação mock; sai com 1 se houver fuga
cd frontend; npm run build                  # build do frontend
```

## Usar a API

Em PowerShell, `curl` é um alias de `Invoke-WebRequest`: use sempre `curl.exe`. Com texto acentuado, grave o corpo num ficheiro UTF-8 e envie-o com `--data-binary`.

```powershell
# Login demo (guarde o access_token da resposta)
'{"email":"ana@vm"}' | Out-File -Encoding utf8 login.json
curl.exe -X POST http://127.0.0.1:18000/auth/demo-login -H "Content-Type: application/json" --data-binary "@login.json"

# Pergunta com fontes. Substitua TOKEN pelo access_token.
'{"query":"Quantos dias por semana de teletrabalho são permitidos?"}' | Out-File -Encoding utf8 pergunta.json
curl.exe -X POST http://127.0.0.1:18000/ask -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" --data-binary "@pergunta.json"
```

| Rota | Quem | Função |
|---|---|---|
| `POST /auth/demo-login` | público (só `DEMO_MODE`) | token de demonstração |
| `GET /documents`, `GET /documents/{id}` | autenticado | metadados visíveis |
| `POST /documents`, `DELETE /documents/{id}` | administrador do tenant | carregar e eliminar |
| `POST /search` | autenticado | pesquisa `dense`, `bm25` ou `hybrid` |
| `POST /ask` | autenticado | resposta com afirmações, citações e abstenção |
| `GET /health` | público | estado dos componentes |
| `GET /metrics` | administrador | formato Prometheus |

## Configuração

Todas as variáveis estão descritas em `backend/app/config.py`. Os principais: `DEMO_MODE`, `JWT_SECRET`, `LLM_API_KEY` (obrigatória fora do modo demo), `LLM_BASE_URL`, `LLM_MODEL`, `EMBEDDING_BACKEND`, `RERANKER_BACKEND`, `ANSWER_CONTEXT_K`, `VERIFIER_SUPPORTED_THRESHOLD`, `VERIFIER_UNCERTAIN_THRESHOLD`, `VERIFIER_QUESTION_COVERAGE`. Um `.env` local nunca é commitado.

## Resultados (provider simulado, 75 perguntas, commit 4de946e)

| Modo | recall@5 | MRR | abstenção correcta | fugas |
|---|---|---|---|---|
| dense | 0.720 | 0.594 | 92.0% | 0 |
| bm25 | 0.920 | 0.766 | 92.0% | 0 |
| hybrid | 0.810 | 0.694 | 92.0% | 0 |

Não são qualidade de um modelo real. O relatório completo, com metadados e categorias, está em [`eval/reports/latest.md`](eval/reports/latest.md). Interpretação em [`docs/learn/09-avaliacao-e-metricas.md`](docs/learn/09-avaliacao-e-metricas.md).

## Documentação

- [`docs/architecture.md`](docs/architecture.md): componentes, fluxo de um pedido e fronteiras de confiança.
- [`docs/decisions.md`](docs/decisions.md): decisões e alternativas.
- [`docs/case-study.md`](docs/case-study.md): o que foi construído, o que foi medido e o que falta.
- [`docs/learn/`](docs/learn/): explicação por etapa, com saídas reais e perguntas de entrevista.
- [`openspec/changes/bootstrap-groundvault-rag/`](openspec/changes/bootstrap-groundvault-rag/): proposta, design, especificações e tarefas.
