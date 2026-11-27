# Tasks

## 1. Fundações do projecto

- [x] 1.1 Criar a estrutura `backend/app/{api,auth,ingestion,retrieval,answering,store}`, `backend/tests`, `eval/`, `data/demo/`, `docs/learn/` e `frontend/`; verificar com `git status` que os ficheiros base existem
- [x] 1.2 Confirmar na documentação oficial e fixar versões de FastAPI, Pydantic v2, ChromaDB, rank-bm25, pypdf, httpx, PyJWT, pytest e Ruff em `backend/pyproject.toml`; verificar que `pip install -e backend[dev]` termina sem erros num venv limpo
- [x] 1.3 Implementar a configuração (`Settings` Pydantic com `DEMO_MODE`, limites, caminhos, LLM, thresholds) e `.env.example`; verificar com teste que `DEMO_MODE=false` sem `LLM_API_KEY` falha ao arrancar
- [x] 1.4 Configurar Ruff e pytest e criar `GET /health` mínimo; verificar que `ruff check` e `pytest` passam e que `uvicorn` responde `200` em `/health`
- [x] 1.5 Escrever `docs/learn/00-visao-geral.md` (mapa do pipeline com diagrama Mermaid e o percurso de um pedido); verificar que o diagrama corresponde aos módulos criados

## 2. Autenticação e controlo de acesso

- [x] 2.1 Implementar JWT demo (`POST /auth/demo-login` só em demo, dependência `get_current_user`, papéis) e verificar com testes de 401, token expirado e token válido
- [x] 2.2 Implementar a política de autorização (tenant + intersecção de grupos + papel admin) como funções puras; verificar com testes unitários de grupos partilhados, grupos disjuntos e cross-tenant
- [x] 2.3 Escrever `docs/learn/05-autorizacao.md` (porquê filtrar antes do modelo, 404 vs 403, o side channel do IDF); verificar que cada afirmação aponta para o código ou teste correspondente

## 3. Ingestão e armazenamento

- [x] 3.1 Criar o schema SQLite (`documents`, `chunks`) e o repositório; verificar com teste de criar, ler e marcar superseded
- [x] 3.2 Implementar a validação de upload (tipo por extensão + assinatura, tamanho) e a extracção de texto de PDF/TXT/MD com offsets por página; verificar com testes de 415, 413 e `pdf_no_text`, incluindo um PDF de fixture sem texto
- [x] 3.3 Implementar o chunking estrutural (títulos Markdown, secções numeradas, fallback por parágrafos) com tamanho e sobreposição; verificar com teste de que os offsets reproduzem exactamente o texto do chunk e de que as secções longas mantêm o título
- [x] 3.4 Implementar deduplicação por checksum, versões (`logical_id`, `superseded`) e eliminação idempotente; verificar com testes de upload repetido, nova versão e delete duplo (404)
- [x] 3.5 Expor `POST /documents`, `GET /documents` e `DELETE /documents/{id}` com autorização; verificar com testes de API (membro recebe 403 no upload, admin de outro tenant recebe 404)
- [x] 3.6 Escrever `docs/learn/01-ingestao-e-chunking.md`; verificar que os exemplos de entrada e saída são gerados a partir de um documento real do corpus demo

## 4. Corpus sintético e golden set

- [x] 4.1 Criar o corpus em `data/demo/` (≥20 documentos, 2 tenants, 4+ grupos, versões contraditórias, documento malicioso, um PDF com texto) com o manifesto `corpus.yaml`; verificar que o script `seed` indexa todos sem erros
- [x] 4.2 Escrever `eval/golden.jsonl` (≥60 perguntas nas 6 categorias, com `relevant_chunk_keys` estáveis) e o validador de schema; verificar que o validador detecta uma chave inexistente numa linha de teste

## 5. Pesquisa

- [x] 5.1 Implementar os backends de embeddings (hash-fallback determinístico e sentence-transformers lazy) atrás de uma interface comum; verificar com teste de determinismo e norma L2 = 1
- [x] 5.2 Implementar o índice denso Chroma (upsert/delete por `document_id`, filtro `where` com `grp_*`) e a revalidação pós-consulta; verificar com teste de integração contra o Chroma real em directório temporário
- [x] 5.3 Implementar o BM25 por `(tenant, grupos)` com cache LRU e invalidação; verificar com testes de ranking esperado num mini-corpus e de que um chunk proibido nunca entra no índice
- [x] 5.4 Implementar a fusão RRF e o reranker opcional com sinalização `reranked`; verificar com testes de deduplicação e ordem por posições e de fallback sem reranker
- [x] 5.5 Expor `POST /search` com `mode`/`top_k`/`include_superseded`; verificar com testes de API dos três modos, modo inválido (422) e versões
- [x] 5.6 Escrever `docs/learn/02-embeddings-e-chroma.md`, `03-bm25.md` e `04-fusao-rrf-e-reranking.md` (com um exemplo numérico de RRF calculado à mão e confirmado por teste); verificar que o exemplo numérico coincide com o output do teste

## 6. Resposta fundamentada

- [x] 6.1 Implementar o provider LLM compatível com OpenAI (timeout, retries só transitórios) e o provider mock extractivo; verificar com testes que usam um servidor HTTP falso para 429, 5xx e timeout
- [x] 6.2 Implementar a construção do prompt com documentos delimitados e o parsing do JSON de saída com validação Pydantic; verificar com teste de JSON inválido → erro tratado
- [x] 6.3 Implementar o verificador (citações permitidas, consistência numérica, sobreposição lexical, limiares); verificar com testes de "15 vs 30 dias", citação inventada e paráfrase
- [x] 6.4 Implementar a abstenção, a flag `suspected_injection` e `POST /ask` (incluindo 503 `llm_unavailable`); verificar com testes de pergunta fora do corpus, documento malicioso e provider em baixo
- [x] 6.5 Escrever `docs/learn/06-geracao-e-citacoes.md`, `07-verificacao-e-abstencao.md` e `08-prompt-injection.md`; verificar que cada modo de falha descrito tem um teste correspondente referenciado

## 7. Operação e observabilidade

- [x] 7.1 Implementar logging JSON com `request_id` e redacção (sem perguntas nem excertos); verificar com teste que captura os logs de um `/ask` e confirma que a pergunta não aparece
- [x] 7.2 Implementar `GET /metrics` (formato Prometheus, só admin) com contadores e latência por etapa; verificar com teste de que 3 perguntas → `ask_requests_total 3`
- [x] 7.3 Completar `/health` com os componentes (índices, embeddings, reranker, provider); verificar com teste em modo offline que reporta `hash-fallback` e `mock`

## 8. Avaliação

- [x] 8.1 Implementar `eval/run_eval.py` (recall@5, MRR, cobertura de citações, abstenção correcta, fugas, p50/p95, custo estimado) por modo e categoria; verificar com testes unitários das funções de métrica sobre exemplos calculados à mão
- [x] 8.2 Gerar os relatórios JSON/CSV/Markdown com metadados de execução (data, commit, config, provider) e `TODO: medir` para o que não foi medido; verificar que o relatório mock diz `provider: mock`
- [x] 8.3 Tornar as fugas de autorização bloqueantes (exit ≠ 0); verificar com um teste que introduz uma fuga artificial e espera falha
- [x] 8.4 Correr a avaliação mock completa e gravar os resultados reais em `eval/results/`; verificar que os três modos foram avaliados sobre as mesmas perguntas
- [x] 8.5 Escrever `docs/learn/09-avaliacao-e-metricas.md` (o que cada métrica mede, como se calcula, como interpretar os resultados obtidos); verificar que os números citados vêm do ficheiro de resultados

## 9. Frontend

- [x] 9.1 Criar a app Next.js com login demo por persona e um cliente API sem segredos no bundle; verificar com `npm run build` e uma pesquisa no bundle por `LLM_API_KEY` sem resultados
- [x] 9.2 Implementar a vista de documentos (upload/lista/eliminar conforme papel); verificar no browser que um membro não vê o upload e um admin consegue carregar e eliminar
- [x] 9.3 Implementar o chat com afirmações, badges de suporte, estado de abstenção e painel de citação (excerto, secção, página); verificar no browser os 3 casos de demo: resposta com 2 fontes, sem resposta e acesso bloqueado
- [x] 9.4 Implementar o comparador `dense | bm25 | hybrid` lado a lado; verificar no browser com uma pergunta em que os modos divergem

## 10. Entrega e integração

- [x] 10.1 Escrever `Dockerfile`s e `docker-compose.yml` marcados "não testados localmente (sem Docker)"; verificar que `docker compose config` é válido quando o Docker existir, ou registar a pendência (2026-11-27: `docker compose up --build --wait` OK; backend healthy com `/health` 200 e frontend 200)
- [x] 10.2 Criar CI GitHub Actions (Ruff, pytest, avaliação mock com gate de fugas, build do frontend); verificar que o workflow é sintacticamente válido e corre localmente com os mesmos comandos
- [x] 10.3 Escrever `README.md`, `docs/architecture.md`, `docs/decisions.md` e `docs/case-study.md` com métricas reais ou `TODO: medir`; verificar que todos os comandos do README correm como estão escritos
- [x] 10.4 Escrever `docs/learn/10-perguntas-de-entrevista.md` (≥25 perguntas com resposta curta e ligação ao ficheiro learn correspondente); verificar que cada resposta é consistente com o código final
- [x] 10.5 Teste de integração de ponta a ponta: seed → login → pergunta com 2 fontes → pergunta sem resposta → tentativa cross-group → eliminar documento → reindexar; verificar que passa com `pytest -m e2e`
- [x] 10.6 Revisão independente de segurança (autorização, uploads, injecção, logs) depois da implementação; verificar que os achados estão resolvidos ou documentados como limitações

## Workflow follow-up

- Suite real opcional com embeddings, reranker e LLM reais, para obter as métricas do portefólio.
- Gravar o vídeo/GIF de demo de 45 a 90 segundos.
- Arquivar a change (`/opsx:archive`) após revisão.
