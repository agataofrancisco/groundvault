# 02 · Embeddings e ChromaDB

## O problema

Uma pergunta como "quantos dias por semana posso trabalhar de casa?" não partilha as palavras exactas com a regra, que diz "teletrabalho até 3 dias por semana". Uma pesquisa só por palavras falha aqui. Precisamos de uma representação em que textos com **significado parecido** fiquem perto, mesmo sem termos iguais.

Um embedding é uma lista de números (um vector) que representa um texto. Textos parecidos ficam com vectores próximos, medidos por cosseno. A base vectorial guarda estes vectores e devolve os mais próximos de uma pergunta.

**Aviso importante.** Neste projecto, o modo demo usa um embedding de **fallback determinístico** (`hash-fallback`). Ele **não é semântico**: só reage à sobreposição de tokens, e ainda por cima com colisões. Os resultados com este embedding não têm qualidade de portfólio. A qualidade semântica só existe com o modelo real (`intfloat/multilingual-e5-small`, extra `[ml]`), que não foi medido neste projecto (`TODO: medir`).

## O que entra e o que sai

**Entra:** um texto (um chunk na ingestão, ou a pergunta na pesquisa), em `embed_passages` e `embed_query` (`backend/app/retrieval/embeddings.py:54` e `:57`).

**Sai:** um vector de 384 floats com norma L2 igual a 1. Na base vectorial, cada vector fica com um id (o `chunk_id`) e metadados de filtro. A pesquisa devolve ids e distâncias.

Saída real, obtida ao chamar `HashEmbedding` sobre a pergunta `teletrabalho dias por semana` e ao tokenizar uma frase do corpus:

```text
TOKENS: ['politica', 'de', 'teletrabalho', 'ate', '3', 'dias', 'por', 'semana', 'artigo', '127', 'o']
DIM 384 NONZERO 4 NORM 1.0
VEC_HEAD [0.5, 0.5, 0.5, -0.5]
```

A frase tem quatro tokens distintos ("teletrabalho", "dias", "por", "semana"), por isso o vector tem quatro componentes não nulas, cada uma com valor 1/2 (o módulo é 1). A acentuação não altera o resultado: `ação` e `acao` dão o mesmo vector.

Saída real da pesquisa densa para `ana@vm`, com `POST /search` e `mode: dense`:

```text
[ana@vm] 'teletrabalho dias por semana' mode=dense
   1. Tabela de Retribuições 2026 | 1. Escalões | v1 indexed | score=0.381000
   2. Política de Teletrabalho | 2. Dias semanais e acordo individual | v2 indexed | score=0.370999
   3. Regulamento de Férias | 1. Duração | v1 indexed | score=0.338062
   4. Plano de Formação 2026 | 2. Formação técnica | v1 indexed | score=0.300000
```

O documento certo aparece em segundo, não em primeiro. Isto é o comportamento esperado de um embedding não semântico, e é a razão de a avaliação separar `hash-fallback` do modelo real. Porque é que a tabela ganha? Na frase da tabela, a palavra "por" aparece três vezes ("por mês", "por dia"). Como o vector de fallback usa a contagem bruta de termos, a repetição domina o vector normalizado, e a tabela fica com um cosseno de 0,381 apesar de partilhar só um token com a pergunta. Cada token ocupa uma posição fixa de 384, e as colisões entre tokens também contam.

## Como funciona por dentro

1. **Tokenização** (`backend/app/retrieval/tokenizer.py:21`). `normalize_text` (`tokenizer.py:14`) decompõe os caracteres (NFKD), remove as marcas diacríticas e passa a minúsculas. `[a-z0-9]+` separa os tokens. Um valor que não é string dá lista vazia.
2. **Hashing de tokens** (`HashEmbedding._embed`, `embeddings.py:60`). Cada token é convertido por `blake2b` (8 bytes) em inteiro. O índice é `valor % dimensão`, e o sinal vem do bit mais significativo: +1 ou −1. Usa-se `blake2b` e não o `hash()` do Python, porque o `hash()` muda entre processos e o resultado tem de ser reproduzível.
3. **Normalização L2** (`_l2_normalize`, `embeddings.py:122`). Divide-se cada componente pela norma. Texto sem tokens dá o vector nulo, que é tratado à parte na pesquisa (`search.py:95`).
4. **Escolha do backend** (`build_embedder`, `embeddings.py:111`). Com `EMBEDDING_BACKEND=sentence-transformers` e o extra `[ml]` instalado, usa-se o modelo real. Sem o extra, a configuração é ignorada com um aviso no log, e fica `hash-fallback`. O modelo só é importado quando é usado (`embeddings.py:96`). Isto está testado em `test_sentence_transformer_model_is_not_loaded_on_construction`.
5. **Prefixos e5** (`e5_prefixes`, `embeddings.py:104`). Os modelos e5 foram treinados com `query: ` na pergunta e `passage: ` no texto. Sem os prefixos, a qualidade desce.
6. **Chroma** (`DenseIndex`, `backend/app/retrieval/dense.py:66`).
   - Um `PersistentClient` por aplicação, no directório `DATA_DIR/chroma` (`dense.py:69`). A telemetria está desligada.
   - Uma colecção por tenant (`collection_name_for_tenant`, `dense.py:31`). O nome é um hash, porque o Chroma aceita só um conjunto restrito de caracteres, e o `tenant_id` vem de um token.
   - A métrica é cosseno (`hnsw:space`, `dense.py:140`).
   - Cada vector leva metadados: `tenant_id`, `document_id`, `status`, `version` e `grp_<grupo>: True` (`document_metadata`, `dense.py:41`).
   - `index_document` faz `upsert` (`dense.py:75`). `set_document_status` lê os vectores existentes e reescreve só os metadados de estado (`dense.py:88`). `delete_document` remove por `document_id` (`dense.py:103`).
7. **Filtro de consulta** (`build_where`, `dense.py:53`). Gera `{"$and": [tenant, status, grupos]}`. Os grupos são um `$or` sobre os `grp_*` do utilizador, ou uma condição simples se houver só um grupo. Verificámos na instalação do Chroma 1.5.9 que `$and` e `$or` exigem pelo menos duas expressões, por isso o código não os usa com uma só.
8. **Revalidação** (`allowed_chunk_ids`, `backend/app/retrieval/access.py:16`). Depois de o Chroma responder, cada id é confirmado contra o SQLite com `can_read_document`. Ver `docs/learn/05-autorizacao.md`.

## Porquê esta escolha

- **Chroma com cliente persistente local.** Corre sem servidor, sem Docker e sem rede. A API `PersistentClient`, `get_or_create_collection`, `upsert`, `query`, `delete` e `get` foi confirmada no código instalado (`chromadb 1.5.9`), não de memória.
- **Índice derivado do SQLite.** O SQLite é a fonte de verdade. Se o índice se corromper, reconstrói-se a partir dele. Por isso o `set_document_status` existe: uma nova versão não apaga o índice antigo, só muda o estado.
- **Embedding de fallback para demo.** Permite testes reprodutíveis sem descarregar modelos, e um `GET /health` honesto que diz `hash-fallback`.
- **Metadados `grp_*` em vez de uma lista de grupos.** Uma lista de grupos num metadado não tem operador de interseção uniforme entre versões do Chroma. Uma chave booleana por grupo tem `$eq`, que funciona sempre.

## Alternativas

- **Embeddings de API paga** (OpenAI, Voyage). Melhor qualidade em PT, mas custo por pergunta, dependência de rede e envio de documentos de clientes a um terceiro. Rejeitada como default.
- **pgvector.** Um só sistema para dados e vectores, com filtros SQL nativos. Melhor para produção. Exige um servidor Postgres, e não temos Docker. Fica como evolução documentada.
- **FAISS ou hnswlib directamente.** Mais rápidos, mas sem metadados nem persistência e com filtros por nossa conta.
- **Índice por grupo, físico.** Isolamento mais forte, mas explode em número de índices. Ver `05-autorizacao.md`.

## Como falha

| Situação | Comportamento | Teste |
|---|---|---|
| Texto sem tokens (`!!!`) | vector nulo, sem erro | `test_empty_text_gives_zero_vector_without_error` |
| Pergunta sem tokens | dense não é consultado | `search.py:95` (sem teste directo; coberto pela lógica de `_dense_candidates`) |
| Embedding muda de dimensão | o Chroma recusa a colecção antiga | não testado; ver nota abaixo |
| Pedido `sentence-transformers` sem o extra | fallback para hash, com aviso | `test_sentence_transformers_request_falls_back_when_extra_is_missing` |
| Filtro de grupo falha | a revalidação trava o chunk | `test_revalidation_rejects_forbidden_candidate_even_if_index_returned_it` |
| Filtro de grupo removido por completo | nenhum chunk proibido chega ao resultado | `test_search_without_filter_still_cannot_leak_forbidden_chunks` |
| Nova versão | vectores antigos ficam `superseded` | `test_new_version_marks_previous_chunks_superseded` |
| Documento eliminado | vectores removidos | `test_forgetting_a_document_removes_its_vectors` |
| Tenant sem colecção | colecção criada na consulta, resultado vazio | `test_other_tenant_never_sees_chunks` |

**Limitação conhecida.** Se a ingestão gravar no SQLite e falhar a escrita no Chroma, o documento fica sem vectores até nova indexação. Não há reconciliação automática. O `seed` é idempotente e volta a indexar o que falta só se o conteúdo for reintroduzido. Fica como trabalho futuro.

**Limitação conhecida 2.** Trocar de modelo de embeddings muda a dimensão. A colecção existente fica incompatível e tem de ser apagada e reindexada (`DATA_DIR/chroma`). Não há migração automática.

## Perguntas de entrevista

**O que é um embedding e porque é que a similaridade funciona?**
É um vector que representa o significado de um texto aprendido por um modelo. Textos com significado parecido ficam com direcções parecidas, e o cosseno mede o ângulo entre elas.

**Porque é que o hash não é semântico?**
Cada token cai numa posição fixa por hash, sem qualquer noção de significado. "Dias" e "dia" são posições diferentes, e um token repetido pesa mais. Só capta sobreposição lexical, com ruído das colisões.

**Porque é que normalizas o vector?**
Com norma 1, o produto interno é igual ao cosseno, e a magnitude (que depende do tamanho do texto) deixa de influenciar a comparação.

**Porque é que a colecção é por tenant?**
Isola os dados por construção, e uma consulta de um tenant nunca toca os vectores de outro. Mesmo assim, o filtro `tenant_id` continua na consulta e na revalidação.

**O que acontece se mudares de modelo de embeddings?**
A dimensão pode mudar e os vectores antigos deixam de ser comparáveis. É preciso reindexar tudo. Por isso o índice é derivado: reconstrói-se a partir do SQLite.
