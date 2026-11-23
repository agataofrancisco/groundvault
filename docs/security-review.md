# Revisão de segurança

Esta revisão foi feita sobre o código do próprio projeto, depois da implementação, pelo autor. **Não é uma auditoria independente por terceiros.** Serve para identificar os riscos, o que está resolvido e o que fica como limitação conhecida. Uma auditoria externa é um passo separado antes de qualquer uso real.

Escopo: autorização, uploads, prompt injection, logs e métricas, API pública, frontend e configuração.

## Resumo

| # | Área | Achado | Gravidade | Estado |
|---|---|---|---|---|
| 1 | Logs | Loggers de recuperação fora do namespace `groundvault` contornavam o formatador com redacção | média | **corrigido** (`backend/app/retrieval/embeddings.py`, `reranking.py`; `search.py` já usava o logger correcto) · teste `test_retrieval_logs_use_the_redacting_formatter` |
| 2 | API | `/docs`, `/openapi.json` publicados sem autenticação fora do modo demo | baixa | **corrigido** (`backend/app/main.py`) · testes em `test_security.py` |
| 3 | Autorização | Leitura de conteúdo por grupo, nunca por papel | — | verificado · `test_policy.py`, `test_answering_api.py::test_admin_without_the_group_gets_no_content`, e2e |
| 4 | Autorização | Documento de outro tenant responde 404, nunca 403 | — | verificado · `test_documents_api.py`, e2e (passo 4) |
| 5 | Uploads | Tipo por extensão **e** assinatura; tamanho limitado antes de carregar tudo | — | verificado · `test_ingestion_service.py`, `test_documents_api.py` (415, 413) |
| 6 | Uploads | PDF processado por `pypdf` sem limite de descompressão nem sandbox | média | **limitação** (ver abaixo) |
| 7 | Injection | Documento malicioso recuperado não se torna facto nem altera permissões | — | verificado · `test_answering_api.py::test_malicious_document_*`, `test_answering_injection.py` |
| 8 | Injection | Detecção por regex é observabilidade, não protecção | informativa | documentado (`docs/learn/08`) |
| 9 | Logs | A pergunta do utilizador nunca aparece em logs nem em métricas | — | verificado · `test_operations.py::test_ask_logs_have_request_id_and_never_the_question`, `test_metrics_never_contain_question_text` |
| 10 | Segredos | Chave LLM só em `Authorization`; erros do provider sem corpo nem cabeçalhos | — | verificado · `test_answering_providers.py::test_persistent_500_gives_up_after_three_attempts` (verifica que a chave não aparece) |
| 11 | Frontend | Token em `sessionStorage` (legível por script na mesma origem) | média | **limitação** (ver abaixo) |
| 12 | Frontend | Sem `dangerouslySetInnerHTML`; texto da API sempre convertido com `String(x ?? '')` | — | verificado por pesquisa no código |
| 13 | Frontend | Bundle sem segredos nem URL do backend | — | verificado · `grep` em `frontend/.next/static` sem resultados |
| 14 | API | Sem CORS: a API não aceita pedidos cross-origin do browser | — | o frontend usa reencaminhamento `/api` no mesmo origem |
| 15 | Autenticação | JWT HS256 com segredo de ≥32 caracteres; em demo, segredo efémero | — | verificado · `test_config_and_health.py`, `test_auth.py` |
| 16 | Autenticação | Sem revogação de tokens (apenas expiração de 60 minutos) | baixa | **limitação** |
| 17 | Abuso | Sem limitação de taxa em `/ask`, `/auth/demo-login` e uploads | média | **limitação** |
| 18 | Disponibilidade | Erro intermitente do Chroma (`hnsw segment reader: Nothing found on disk`) observado uma vez numa execução da avaliação | média | **limitação aberta** (ver abaixo) |
| 19 | Saúde | `/health` público revela modo do provider e estado dos componentes, sem segredos | baixa | aceite pelo spec · verificado que não há segredos |

## Achados detalhados

### 1. Loggers de recuperação fora do formatador (corrigido)

`logging.getLogger(__name__)` em `embeddings.py` e `reranking.py` cria loggers `app.retrieval.*`. O formatador JSON com redacção está ligado ao logger `groundvault`, por isso estas mensagens iam para o handler por omissão do Python, em texto simples. O risco concreto está em `logger.exception`: a mensagem de uma excepção de reranker pode conter texto de chunks. A correção põe os três módulos em `groundvault.retrieval`. O teste confirma o nome do logger.

### 2. Documentação da API fora do modo demo (corrigido)

Em modo real, `/docs` e `/openapi.json` ficam desligados. O teste confirma também que `/auth/demo-login` não existe fora do modo demo e que `/health` continua público.

### 6. Uploads de PDF (limitação)

O limite de tamanho é de 10 MB e a assinatura `%PDF-` é verificada, mas o conteúdo é interpretado por `pypdf` sem limite de descompressão nem isolamento de processo. Um PDF construído para explorar o analisador pode consumir memória ou CPU. **Mitigação que falta:** processar PDFs num subprocesso com limite de tempo e memória, ou limitar o número de páginas e o tamanho descomprimido. Fica como limitação; o corpus demo não usa PDFs de fontes desconhecidas.

### 11. Token no `sessionStorage` (limitação)

O token JWT fica em `sessionStorage` para o separador atual. Um script injetado na mesma origem poderia lê-lo. Mitigações atuais: o React escapa o texto, não há `innerHTML`, e o token expira em 60 minutos. **Solução de produção:** cookie `HttpOnly`, `Secure`, `SameSite=Strict`, com proteção CSRF nas rotas que mudam estado. Não foi implementada porque o modo demo não tem sessão real.

### 16. Sem revogação de tokens (limitação)

Um token válido funciona até expirar. Não há lista de revogação, por isso a remoção de um utilizador só tem efeito após o TTL. Aceitável para a demo; em produção seria necessário um mecanismo de revogação.

### 17. Sem limitação de taxa (limitação)

`/ask` chama um modelo pago e não tem quota por utilizador. Um cliente pode gerar custo. **Mitigação que falta:** limite por utilizador e por tenant, e um orçamento diário. As métricas de custo estimado (`ask_llm_cost_estimated_usd_total`) só dão visibilidade depois do facto.

### 18. Erro intermitente do Chroma (limitação aberta)

Durante uma execução da avaliação, uma consulta densa falhou com `Error creating hnsw segment reader: Nothing found on disk`. Uma repetição da mesma execução funcionou, e duas execuções seguintes deram resultados idênticos. A causa não ficou identificada. O risco é de disponibilidade: o mesmo erro poderia afetar `/search` e `/ask` num índice recém-criado. **Próximo passo:** reproduzir com um índice vazio e ver se o erro depende do momento do primeiro `persist`.

## Verificações feitas sem achados

- **Autorização na consulta e depois dela.** O filtro do Chroma inclui tenant e grupos, e a revalidação no SQLite é feita antes do reranker (`backend/app/retrieval/access.py`). A avaliação reavalia cada chunk de forma independente e não encontrou fugas em 75 perguntas × 3 modos.
- **SQL.** Todas as consultas usam parâmetros. A única construção dinâmica é a lista de `?` para `IN`, e os valores são sempre parâmetros.
- **Chaves de grupo.** Os nomes de grupo são validados por expressão regular antes de virarem chaves de metadados `grp_<nome>`, por isso não há injeção no filtro do Chroma.
- **Caminhos.** O corpus é lido a partir de um manifesto fixo. Os nomes de ficheiro de upload não são usados como caminhos.
- **Erros.** Respostas de erro usam códigos estáveis e mensagens curtas. Os erros do provider não incluem corpo nem cabeçalhos.
- **Segredos no repositório.** `git ls-files` só lista `.env.example`; não há `.env`. O conteúdo de `.env.example` não foi revisto nesta análise, porque as regras de acesso a ficheiros `.env*` o bloqueiam. Deve ser revisto por uma pessoa antes de publicar.

## Testes desta revisão

`backend/tests/test_security.py` (4 testes) e `backend/tests/test_e2e.py` (fluxo completo, incluindo a tentativa cross-group e a eliminação com reindexação).

## Revisão independente do supervisor (2026-11-23)

- O `/ask` só recebe chunks devolvidos por `run_search` (`backend/app/api/ask.py:102`), que usa o `can_read_document` (mesmo tenant **e** grupo em comum). O papel admin não dá acesso ao conteúdo. Isto ficou corrigido na revisão do grupo 2 e foi confirmado de novo.
- O BM25 é construído só com chunks legíveis pelo utilizador (`retrieval/bm25.py:58`), por isso não há canal lateral pelo IDF. O índice denso filtra por tenant e grupo e depois revalida contra o SQLite.
- Verificado no browser (portas 18000/13000, dados temporários): a Ana não vê os controlos de upload; o admin carrega um documento (201) e elimina-o (204) pela interface.
- Suite completa: 276 testes passam; Ruff limpo.
- **Pendente:** o conteúdo do `.env.example` (1.3), que não posso ler por uma regra de permissões, e o Docker (10.1).
