# Design

## Context

O repositório está vazio. Motivação e âmbito: ver `proposal.md`. Requisitos: ver `specs/`.

Restrições do ambiente: Windows, Python 3.12, Node, sem Docker local e sem GPU. O projecto tem de correr de ponta a ponta em `DEMO_MODE` sem rede, sem chaves e sem descarregar modelos. Os modelos reais (embeddings, reranker, LLM) são opcionais e activam-se por configuração.

Há também um objectivo pedagógico: cada componente tem de ser **legível e explicável numa entrevista**. Por isso evitamos frameworks que escondem o pipeline (LangChain, LlamaIndex). Escrevemos as partes centrais (chunking, fusão, verificação) e usamos bibliotecas apenas onde reimplementar não ensina nada (base vectorial, BM25, cliente HTTP).

## Goals / Non-Goals

**Goals:**
- Pipeline visível em etapas: `ingest → chunk → index → retrieve → authorize → rerank → generate → verify → respond`. Cada etapa tem entrada e saída tipadas e pode ser testada sozinha.
- Uma única fonte de verdade para documentos e chunks. Os índices são derivados e podem ser reconstruídos.
- Avaliação que corre em segundos com mocks e que pode ser repetida com modelos reais.

**Non-Goals:**
- Escala de produção (milhões de chunks, sharding, filas assíncronas de ingestão).
- OCR, streaming de tokens, SSO/OIDC real, multi-idioma além de PT.
- Fine-tuning de embeddings ou do reranker.

## Decisions

### D1 — Estrutura: monólito modular FastAPI
`backend/app/` com módulos `ingestion/`, `retrieval/`, `answering/`, `auth/`, `store/` e `api/`, além de `eval/` na raiz. Cada módulo expõe funções puras ou serviços pequenos, e a API só compõe.
- *Alternativa:* LangChain/LlamaIndex. Rejeitada porque escondem precisamente o que queremos demonstrar e explicar.
- *Alternativa:* microserviços. Rejeitada porque é complexidade operacional sem benefício nesta escala.

### D2 — Persistência: SQLite como fonte de verdade, índices derivados
SQLite guarda `documents` (id, tenant, título, versão, `logical_id`, checksum, estado, acl_groups) e `chunks` (texto, secção, página, offsets). O ChromaDB (cliente persistente local) guarda só vectores + metadados de filtro. O BM25 é construído em memória a partir do SQLite.
- *Porquê:* eliminar e reindexar ficam idempotentes, porque basta apagar e regenerar o derivado a partir da fonte. Também se evita depender de funcionalidades de BM25/sparse do Chroma que variam entre versões e entre Chroma local e Chroma Cloud.
- *Alternativa:* Postgres + pgvector, com um só sistema para tudo. É boa para produção, mas exige um servidor (e não temos Docker). Fica documentada como evolução.
- *Alternativa:* BM25 nativo do Chroma. Antes de implementar, verificamos na documentação da versão fixada. Se existir no cliente local, documentamos a comparação, mas mantemos `rank-bm25` como implementação de referência.

### D3 — Autorização em duas camadas
1. **Filtro na consulta:** o Chroma recebe `where` com `tenant_id` e grupos. Os grupos são guardados como chaves booleanas `grp_<nome>: true`, porque metadados em lista não são suportados de forma uniforme em todas as versões. Usa-se `$or` sobre os grupos do utilizador.
2. **Verificação pós-consulta:** antes do reranking, cada candidato é revalidado contra a tabela `documents` (tenant, grupos, estado). Isto é defesa em profundidade: um bug no filtro do índice não chega ao modelo.
- **BM25 por conjunto de permissões:** o índice é construído (e guardado em cache) por `(tenant_id, frozenset(grupos))`, apenas com chunks autorizados. Assim o IDF não é calculado com documentos que o utilizador não pode ver. Um índice global pós-filtrado deixaria um *side channel*, porque as estatísticas dependeriam de documentos proibidos. A cache é invalidada em qualquer upload ou eliminação no tenant.
- *Alternativa:* índice global com pós-filtro. É mais simples, mas tem o side channel acima e devolve menos de `k` resultados úteis quando muitos são filtrados.

### D4 — Embeddings
Em modo real usa-se sentence-transformers com um modelo multilingue pequeno (candidato: `intfloat/multilingual-e5-small`, que exige os prefixos `query:`/`passage:`; confirmar licença e prefixos na model card). Em demo usa-se **feature hashing determinístico** (tokens normalizados → vector de dimensão fixa → normalização L2).
- *Porquê o fallback:* testes e CI reprodutíveis, sem downloads. O hash não é semântico e o relatório tem de o dizer.
- *Alternativa:* APIs de embeddings pagas. Rejeitadas como default por custo, privacidade e dependência de rede.

### D5 — Fusão RRF
`score(d) = Σ 1 / (k + rank_m(d))` sobre os métodos `m` em que `d` aparece, com `k = 60` por omissão (valor do artigo original, configurável). Cada método traz `candidate_k` candidatos (por omissão 20) e devolve-se `top_k`.
- *Porquê RRF e não soma de scores:* os scores do BM25 e o cosseno não estão na mesma escala, e normalizá-los é frágil. O RRF só usa posições.

### D6 — Reranker opcional
Cross-encoder multilingue (candidato: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`; confirmar licença), aplicado apenas aos candidatos já autorizados. Se faltar, `reranked: false`.
- *Trade-off:* melhora a precisão do topo, mas custa latência proporcional ao número de candidatos. Isto é medido na avaliação.

### D7 — Geração
Um cliente `httpx` para `/chat/completions` compatível com OpenAI/OpenRouter, com timeout e no máximo 2 retries com backoff, e só para erros transitórios (429/5xx/timeout). O modelo recebe:
- instruções de sistema fixas (responder só com base nos documentos, devolver JSON);
- chunks delimitados como `<document id="c_123" title="..." section="...">…</document>`, com o aviso explícito de que o conteúdo é dado e não instrução;
- um schema de saída: `{"claims":[{"text": str, "citation_ids": [str]}], "abstain": bool}`.

O **provider mock** é extractivo e determinístico: escolhe as frases dos chunks de topo com maior sobreposição com a pergunta e cita-as. Serve para testar o pipeline, não para medir a qualidade do modelo.

### D8 — Verificador de citações (independente do LLM)
Para cada afirmação:
1. Remove citações que não estejam no conjunto fornecido (spec: citações apenas de chunks fornecidos).
2. **Consistência numérica:** todos os números, datas e percentagens da afirmação têm de aparecer no texto citado. Se não aparecerem, a afirmação é `unsupported`.
3. **Sobreposição lexical:** fracção de termos de conteúdo da afirmação presentes no texto citado (depois de normalizar e remover stopwords).
4. Opcional: semelhança de embeddings entre a afirmação e o chunk.

Os limiares configuráveis definem `supported`, `uncertain` e `unsupported`.
- *Alternativa:* modelo NLI (entailment) ou LLM-as-judge. O NLI fica como evolução medida. O LLM-judge seria circular e caro como verificador primário.
- *Limitação assumida:* paráfrases correctas podem ficar `uncertain`. Isto é medido e reportado.

### D9 — Autenticação demo
JWT HS256 com segredo de `.env`. `POST /auth/demo-login` só está activo em `DEMO_MODE` e emite tokens para utilizadores do seed (`ana@vm` laboral/member, `rui@vm` fiscal/member, `admin@vm` admin, `ines@norte` member). Os claims são `sub`, `tenant_id`, `groups`, `role`, `exp`.
- *Alternativa:* OIDC real. Fora de âmbito; a interface `get_current_user` está isolada para o trocar.

### D10 — Detecção de injecção
Heurísticas sobre os chunks recuperados (padrões como "ignora as instruções", "system prompt", pedidos de revelar dados) dão a flag `suspected_injection`, que é registada. A protecção real **não** depende desta detecção: é a autorização antes do modelo, o conteúdo delimitado e a verificação de citações. A heurística só serve para observabilidade.

### D11 — Frontend
Next.js (App Router) em `frontend/`, que chama o backend com o token guardado em memória de sessão. Tem as vistas: login demo (escolher persona), documentos (upload/lista/eliminar para admin), chat com afirmações + badges de suporte + citações clicáveis (painel com excerto e página) e comparador lado a lado `dense | bm25 | hybrid`. Não há segredos no bundle.

### D12 — Avaliação
`eval/run_eval.py` chama a camada de serviço directamente (sem HTTP), por velocidade e determinismo, e grava `eval/results/<timestamp>_<commit>.{json,csv}` mais `eval/reports/latest.md`. Recall@5 e MRR usam os `relevant_chunk_keys` do golden. As chaves são estáveis (`<doc_slug>#<section_slug>`), para não dependerem de ids aleatórios.

### D13 — Documentação pedagógica
`docs/learn/` tem um ficheiro por etapa (`00-visao-geral.md`, `01-ingestao-e-chunking.md`, `02-embeddings-e-chroma.md`, `03-bm25.md`, `04-fusao-rrf-e-reranking.md`, `05-autorizacao.md`, `06-geracao-e-citacoes.md`, `07-verificacao-e-abstencao.md`, `08-prompt-injection.md`, `09-avaliacao-e-metricas.md`, `10-perguntas-de-entrevista.md`). Cada ficheiro segue a mesma estrutura: *o problema → o que entra/sai (com exemplo real do código) → como funciona por dentro → porquê esta escolha → alternativas → como falha → perguntas de entrevista*. Cada ficheiro é escrito em conjunto com o código que explica, para não divergir dele.

## Risks / Trade-offs

- [O embedding hash em demo tem qualidade semântica fraca] → Os relatórios separam resultados `hash-fallback` dos resultados com modelo real. Os números do portefólio só vêm do modelo real.
- [O provider mock faz o pipeline parecer melhor do que é] → As métricas de geração em mock ficam marcadas `provider: mock`. A suite real é opcional e explicitamente identificada.
- [O verificador lexical rejeita paráfrases válidas] → A taxa de `uncertain` é medida. Há uma amostra manual de precisão de citações e o NLI fica como próximo passo.
- [Cache BM25 por conjunto de grupos cresce com combinações] → É aceitável para poucos grupos. Tem limite LRU e fica documentado como limite de escala.
- [Versões das bibliotecas (Chroma em especial) mudam a API] → Versões fixadas em `requirements`, confirmadas na documentação oficial no início da implementação e com testes de integração sobre o cliente real.
- [Sem Docker local] → O `docker-compose.yml` é escrito mas marcado "não testado localmente". O arranque principal é com `uvicorn`/`npm run dev`.
- [Os modelos reais demoram a descarregar ou não cabem na RAM] → Modelos pequenos por omissão, carregados de forma lazy e com fallback explícito.

## Migration Plan

Não há migração (projecto novo). Plano de deploy, apenas documentado: backend num serviço de containers com volume persistente para SQLite/Chroma (por exemplo Fly.io, Railway ou Render), frontend estático/edge em Vercel e variáveis de ambiente no fornecedor. Rollback por redeploy da imagem anterior. O volume tem backups com snapshots do fornecedor.

## Open Questions

- Que modelo de LLM usar na avaliação real (custo vs qualidade em PT)? Decide-se ao correr a suite real; não altera specs nem tarefas.
- Licenças finais dos modelos de embeddings e reranker: confirmar na model card antes de fixar.
