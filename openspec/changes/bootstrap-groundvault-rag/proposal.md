# Proposal

## Why

Os escritórios de advogados e as equipas de compliance perdem horas a procurar em políticas internas, regulamentos e pareceres. Muitas vezes há várias versões do mesmo documento, e nem todas as equipas podem ver tudo. Um chatbot genérico "inventa" respostas e pode mostrar um documento a quem não o devia ver. O GroundVault é o primeiro projecto do portefólio. Mostra um sistema RAG que só responde com base em fontes **que o utilizador tem permissão para ver**, cita cada afirmação e diz "não há informação suficiente" quando não encontra evidência. A qualidade é **medida** com um conjunto de avaliação, não prometida.

Domínio fictício: **Vasconcelos & Matos Advogados** (tenant `vm-advogados`), com as equipas `laboral`, `fiscal`, `societario` e `compliance`. Há um segundo tenant, **Norte Compliance Consultores** (`norte-compliance`), que existe para provar que não há fugas de dados entre clientes. Todos os documentos são sintéticos.

## What Changes

- Projecto novo em `projects/groundvault`: backend Python/FastAPI, frontend Next.js e scripts de avaliação.
- Ingestão de PDF (com texto extraível), TXT e Markdown. Os documentos são divididos por estrutura (títulos e secções) e guardam metadados completos (tenant, grupos ACL, checksum, página, offsets, secção e versão).
- Pesquisa híbrida: vectores densos (ChromaDB) + BM25 (`rank-bm25`) combinados com Reciprocal Rank Fusion, seguidos de um reranker cross-encoder configurável. Os modos `dense`, `bm25` e `hybrid` podem ser comparados entre si.
- Geração de respostas por uma interface compatível com OpenAI/OpenRouter, com um provider simulado e determinístico. Cada afirmação tem de ter `citation_ids`. Um verificador independente marca as afirmações como `supported`, `uncertain` ou `unsupported` e força a abstenção quando falta suporte.
- Controlo de acesso por tenant e por grupo, aplicado **antes** de qualquer chunk chegar ao modelo. Os documentos são tratados como dados não confiáveis, para mitigar prompt injection.
- API: `POST /documents`, `GET /documents`, `DELETE /documents/{id}`, `POST /search`, `POST /ask`, `GET /health`, `GET /metrics`.
- Avaliação: um corpus sintético com 20 ou mais documentos e um ficheiro `eval/golden.jsonl` com 60 ou mais perguntas. Mede recall@5, MRR, cobertura e precisão de citações, abstenção correcta, latência p50/p95 e custo por pergunta. Os resultados são reais ou ficam marcados com `TODO: medir`.
- Documentação de aprendizagem em `docs/learn/`, que explica cada componente: o que entra, o que sai, porquê, alternativas, como falha e perguntas prováveis de entrevista.
- `DEMO_MODE=true`: corre sem chaves, sem downloads obrigatórios de modelos e sem custos.

## Capabilities

### New Capabilities
- `document-ingestion`: upload, validação, extracção de texto, divisão em chunks, deduplicação, versionamento e eliminação/reindexação idempotente de documentos.
- `access-control`: autenticação demo, identidade do utilizador (tenant + grupos) e filtragem de documentos e chunks por permissão.
- `hybrid-retrieval`: pesquisa densa, lexical (BM25), fusão RRF e reranking, com modos comparáveis.
- `grounded-answering`: geração de respostas com citações obrigatórias, verificação de suporte, abstenção e defesa contra instruções injectadas nos documentos.
- `rag-evaluation`: corpus sintético, conjunto golden, runner de avaliação, métricas e relatórios comparativos sem números inventados.
- `service-operations`: health checks, métricas, logging estruturado sem PII, configuração por ambiente e modo demo.

### Modified Capabilities
<!-- Nenhuma: projecto novo, sem specs existentes. -->

## Impact

- **Código novo**: `backend/` (FastAPI), `frontend/` (Next.js), `eval/`, `data/demo/`, `docs/`.
- **Dependências** (versões a fixar na implementação, confirmadas na documentação oficial): FastAPI, Pydantic v2, ChromaDB, rank-bm25, sentence-transformers, pypdf, httpx, pytest, Ruff; Next.js/React no frontend.
- **Ambiente**: Python 3.12 e Node existem localmente. O Docker **não** está instalado, por isso o `docker-compose.yml` será escrito mas não testado localmente até o Docker existir. Isto fica documentado.
- **Fora do âmbito desta change**: OCR de PDFs digitalizados (fica como extensão opt-in), streaming de respostas, SSO real, deploy em cloud (fica apenas documentado).
