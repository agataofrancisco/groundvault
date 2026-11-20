# Spec Delta

## Purpose

Encontrar os chunks mais relevantes para uma pergunta combinando pesquisa semântica e lexical, com modos comparáveis para medir o ganho de cada técnica.

## ADDED Requirements

### Requirement: Modos de pesquisa
`POST /search` SHALL aceitar `mode` com os valores `dense`, `bm25` ou `hybrid` (por omissão `hybrid`) e `top_k` configurável. Todos os modos MUST operar sobre o mesmo conjunto de chunks autorizados.

#### Scenario: Pesquisa em modo BM25
- **WHEN** um utilizador pesquisa "artigo 127.º" em modo `bm25`
- **THEN** o sistema devolve chunks ordenados por score lexical, cada um com `chunk_id`, `document_id`, título, secção, página, excerto e score

#### Scenario: Modo inválido
- **WHEN** o pedido traz `mode: "magic"`
- **THEN** o sistema devolve `422` com os valores permitidos

### Requirement: Fusão híbrida por rank
No modo `hybrid` o sistema SHALL obter candidatos dos dois métodos e combiná-los por Reciprocal Rank Fusion (constante `k` configurável). Um chunk encontrado pelos dois métodos MUST aparecer apenas uma vez.

#### Scenario: Chunk encontrado pelos dois métodos
- **WHEN** o mesmo chunk está no top de `dense` e de `bm25`
- **THEN** aparece uma única vez no resultado híbrido, com score de fusão superior ao de um chunk encontrado por só um método na mesma posição

### Requirement: Reranking opcional
Quando o reranking está activo, o sistema SHALL reordenar os candidatos já autorizados com um modelo cross-encoder e indicar no resultado se o reranking foi aplicado. Se o reranker não estiver disponível, MUST continuar sem ele e sinalizar isso.

#### Scenario: Reranker indisponível em modo demo
- **WHEN** o modelo de reranking não está instalado
- **THEN** a pesquisa devolve resultados com `reranked: false` e um aviso, sem erro

### Requirement: Pesquisa sem downloads em demo
Em `DEMO_MODE` o sistema MUST funcionar sem descarregar modelos, usando embeddings determinísticos de fallback, e MUST indicar no `GET /health` qual o modelo de embeddings activo.

#### Scenario: Arranque offline
- **WHEN** o serviço arranca sem acesso à internet e com `DEMO_MODE=true`
- **THEN** a pesquisa funciona e `/health` reporta `embedding_backend: "hash-fallback"`
