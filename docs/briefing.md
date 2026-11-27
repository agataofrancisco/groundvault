# PROMPT 01 — GroundVault: Production RAG com citações verificáveis

## Missão e produto
Implementa um sistema de perguntas e respostas sobre documentos internos de uma empresa fictícia de transporte/logística, acessível a funcionários de várias equipas. A resposta deve ser fundamentada em fontes que o utilizador tem permissão para consultar, com ficheiro, página/secção, trecho e link para a fonte. Ao faltar evidência, responde que não há informação suficiente. NÃO prometas verdade garantida: mede suporte factual e citações com um conjunto de testes.

## Arquitectura técnica obrigatória
- Backend Python/FastAPI; ChromaDB como armazenamento denso persistente (configurável) e pipeline lexical BM25; se a versão Chroma escolhida suportar BM25/sparse com a API relevante, usa-a; caso contrário usa `rank-bm25` e um índice lexical sincronizado. Sem pseudo-implementações de BM25.
- Ingestão PDF com texto extraível, TXT e Markdown; recusar PDF sem texto de forma explicativa ou oferecer OCR opt-in como extensão. Preservar metadados: `document_id`, `tenant_id`, `acl_groups`, checksum, página, offsets, secção, versão.
- Segmentação por heading/estrutura com overlap parametrizável; embeddings de modelo aberto configurável (e.g. sentence-transformers multilingue), fallback de mocks sem downloads; deduplicação por hash e actualização/deleção idempotente.
- Retrieval densos top-k + BM25 top-k, fusion RRF, reranker cross-encoder configurável sobre candidatos; medir dense-only, BM25-only e híbrido, todos com o mesmo conjunto de avaliação.
- Geração via interface compatível OpenAI/OpenRouter com modo simulado; cada afirmação factual precisa de `citation_ids` associados aos chunks permitidos. Inclui verificador de citações por trecho, sinaliza `unsupported`/`uncertain` e esconde afirmações não suportadas ou força abstenção; não confiar apenas no próprio LLM.
- Filtro de autorização de tenant/equipa ANTES de disponibilizar contexto ao modelo. Trata documentos como dados não confiáveis para mitigar prompt injection; limita tipos/tamanhos; não exponhas logs de documentos privados.

## API e experiência
Implementa `POST /documents`, `GET /documents`, `DELETE /documents/{id}`, `POST /search`, `POST /ask`, `GET /health`, `GET /metrics`. UI React/Next.js (ou Streamlit se necessário) com upload, indexação, caixa de chat, chunks recuperados e citações clicáveis que abrem o excerto e a página. Oferece comparação visual de modos dense/BM25/híbrido e separação de grupos de acesso.

## Avaliação e aceitação
Cria corpus sintético de pelo menos 20 documentos em português, com conteúdos deliberadamente contraditórios entre versões e permissões. Cria `eval/golden.jsonl` com >=60 perguntas curadas: exact-match, multi-hop, informação ausente, ambígua, versão antiga e tentativa de acesso não autorizado. Calcula `recall@5`, `MRR`, cobertura de citações, precisão de citações verificada manualmente numa amostra, taxa de abstenção correcta, latência p50/p95 e custo por pergunta. Compara variantes em CSV/JSON e produz um relatório sem números fabricados. Testes: cross-tenant leak, deletar/reindexar, documentos maliciosos, citações inválidas, PDF sem texto, fallback do LLM, links de fontes e abstenção.

## Diferencial para o portefólio
Demonstra ao vivo uma pergunta respondida com duas fontes, uma pergunta sem resposta e uma tentativa de acesso bloqueada. Publica um relatório before/after de recuperação híbrida e uma matriz de erros, além de diagrama de componentes e GIF/video curto de demo. Usa documentação oficial do Chroma, Ragas e OWASP.

## Regras de execução (obrigatórias)
És um agente sénior de software engineering e AI engineering. A tua missão é IMPLEMENTAR código funcional neste repositório, não apenas escrever um plano ou pseudocódigo. Primeiro inspecciona o repositório; depois propõe em `IMPLEMENTATION_PLAN.md` um plano curto e segue-o por fases até teres uma versão executável. Não pares após criar ficheiros vazios. Usa documentação oficial actual das bibliotecas e fixa versões compatíveis; não inventes APIs nem dependências. Caso não tenhas acesso a rede/credenciais, implementa adaptadores, mocks determinísticos e testes locais, mas distingue explicitamente o que foi testado de verdade do que foi apenas preparado.

Normas comuns: Python 3.11+ (salvo indicação explícita), tipagem, Pydantic v2, configuração por `.env.example`, FastAPI com OpenAPI, Ruff, pytest, logging estruturado sem secrets/PII, Dockerfile, `docker-compose.yml` quando fizer sentido, healthcheck e README claro (arranque, decisões de arquitectura, ameaças, limitações, custos, credenciais e deploy). Não coloques chaves no cliente ou no Git; valida entradas, implementa timeouts/retries limitados e autenticacao para operações administrativas. Inclui modo DEMO com dados sintéticos e sem pagamento; implementa testes unitários e testes de integração determinísticos em CI, mais uma suite de integração real opcional. Escreve `docs/architecture.md`, `docs/decisions.md`, `docs/case-study.md` com métricas REAIS ou campos `TODO: medir` (nunca inventes resultados). Entrega exactamente os comandos de execução e testes e lista limitações.

Para deployment, prepara backend persistente numa VM/serviço de containers e frontend estático quando possível; não assumes que Vercel Functions suporta Redis, workers long-running, volumes persistentes ou treino GPU. Se houver persistência, usa serviço gerido/volume externo e documenta credenciais, migrações e backups. Antes de concluir, executa testes, corrige falhas, regista o output e documenta o que não foi possível executar.
