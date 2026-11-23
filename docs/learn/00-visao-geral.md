# 00 · Visão geral do pipeline

## O problema

Um escritório de advogados ou uma equipa de compliance perde horas a procurar em políticas internas, regulamentos e pareceres. Há várias versões do mesmo documento, e nem todas as equipas podem ver tudo. Um chatbot genérico inventa respostas e pode mostrar um documento a quem não o devia ver.

O GroundVault responde apenas com base em fontes que o utilizador tem permissão para ver, cita cada afirmação e diz "não há informação suficiente" quando não encontra evidência. O objectivo deste ficheiro é mostrar o caminho completo de um pedido e dizer, em cada etapa, o que já existe e o que ainda não.

## Mapa do pipeline

```mermaid
flowchart LR
    ingest["1 ingest<br/>validação e extração"] --> chunk["2 chunk<br/>divisão estrutural"]
    chunk --> index["3 index<br/>SQLite agora<br/>vectores e BM25 depois"]
    index --> retrieve["4 retrieve<br/>denso, BM25 e RRF"]
    retrieve --> authorize["5 authorize<br/>tenant e grupos"]
    authorize --> rerank["6 rerank<br/>cross-encoder opcional"]
    rerank --> generate["7 generate<br/>LLM com citações"]
    generate --> verify["8 verify<br/>suporte e abstenção"]
    verify --> respond["9 respond<br/>resposta com fontes"]

    classDef feito fill:#d7f0dd,stroke:#2e7d32,color:#1b1b1b
    classDef parcial fill:#fff3cd,stroke:#b58105,color:#1b1b1b
    classDef depois fill:#eeeeee,stroke:#9e9e9e,stroke-dasharray: 4 3,color:#424242
    class ingest,chunk feito
    class index,authorize parcial
    class retrieve,rerank,generate,verify,respond depois
```

Legenda: verde = existe e está testado. Amarelo = existe em parte. Cinzento tracejado = ainda não implementado (grupos 4 a 6 do `tasks.md`).

Em concreto, hoje:

- **ingest** e **chunk** existem. Validam o tipo, o tamanho e a assinatura do ficheiro, extraem o texto e dividem-no em chunks com offsets (ver `01-ingestao-e-chunking.md`).
- **index** existe só como SQLite, que é a fonte de verdade. O índice denso (ChromaDB) e o BM25 são derivados e chegam no grupo 5.
- **authorize** existe para documentos: a listagem e a eliminação respeitam tenant, grupos e papel (ver `05-autorizacao.md`). O filtro de **chunks** na pesquisa ainda não existe, porque a pesquisa ainda não existe.
- **retrieve**, **rerank**, **generate**, **verify** e **respond** são posteriores. Não há `POST /search` nem `POST /ask` nesta fase.

## Módulos e etapas

| Etapa | Módulo | Estado |
|---|---|---|
| ingest | `backend/app/ingestion/validation.py`, `backend/app/ingestion/extraction.py` | existe |
| chunk | `backend/app/ingestion/chunking.py` | existe |
| ingestão e versões | `backend/app/ingestion/service.py` | existe |
| index (fonte de verdade) | `backend/app/store/db.py`, `backend/app/store/repository.py` | existe |
| index denso e BM25 | `backend/app/retrieval/` (pacote vazio) | depois |
| authorize | `backend/app/auth/policy.py`, `backend/app/auth/dependencies.py` | parcial |
| retrieve, rerank | `backend/app/retrieval/` (pacote vazio) | depois |
| generate, verify | `backend/app/answering/` (pacote vazio) | depois |
| respond | `backend/app/api/` | parcial (só documentos e saúde) |
| configuração | `backend/app/config.py` | existe |

## O percurso de um pedido (hoje)

O pedido que existe de ponta a ponta é `POST /documents`. Este é o caminho real, do HTTP até ao SQLite:

```mermaid
sequenceDiagram
    participant C as Cliente
    participant API as api/documents.py
    participant AUTH as auth/dependencies.py
    participant ING as ingestion/service.py
    participant DB as store/repository.py
    C->>API: POST /documents com Bearer, ficheiro e acl_groups
    API->>AUTH: get_current_user
    AUTH-->>API: Principal com tenant, grupos e papel
    API->>AUTH: require_admin
    API->>ING: ingest_document
    ING->>DB: find_indexed_by_checksum
    ING->>DB: find_current_by_logical_id e transacção
    DB-->>ING: documento e chunks gravados
    ING-->>API: IngestResult
    API-->>C: 201 com document_id, chunks, status e duplicate
```

A ordem das verificações tem um efeito directo na segurança:

1. **Token** (`get_current_user`, `auth/dependencies.py:21`): sem token válido, 401. Nada mais é executado.
2. **Papel** (`require_admin`, `auth/dependencies.py:35`): um membro recebe 403 antes de o ficheiro ser lido.
3. **Ficheiro** (`ingest_document`, `ingestion/service.py:48`): tipo, tamanho e assinatura, por esta ordem. Um ficheiro inválido falha sem nada ser escrito.
4. **Dedup e versão**: a escrita é uma única transacção. Ou entram o documento e todos os chunks, ou não entra nada.

Quando existir `POST /ask`, o percurso ganha as etapas de pesquisa, filtragem, reranking, geração e verificação. A regra de autorização vai continuar a ser aplicada **antes** de qualquer texto chegar ao modelo.

## Porquê este desenho

- **Um monólito modular.** Cada etapa é uma função com entrada e saída tipadas, testável sozinha. Evitamos LangChain ou LlamaIndex porque escondem exactamente o que queremos explicar.
- **SQLite como fonte de verdade.** Os índices derivados podem ser apagados e reconstruídos a partir dos chunks. Eliminar e reindexar ficam idempotentes.
- **Autorização na consulta, não na apresentação.** Um chunk que o utilizador não pode ver não deve chegar ao reranker nem ao modelo.

## Como falha

- Um token adulterado ou expirado devolve 401 e nunca chega à lógica de documentos. Testes: `backend/tests/test_auth.py` (`test_expired_token_gets_401_token_expired`, `test_token_signed_with_other_secret_gets_401`).
- Um membro que tenta carregar um documento recebe 403 antes da leitura do ficheiro. Teste: `backend/tests/test_documents_api.py::test_member_upload_gets_403`.
- Uma falha a meio da ingestão não deixa documentos parciais. Teste: `backend/tests/test_ingestion_service.py::test_pdf_without_text_writes_nothing`.

## Perguntas de entrevista

**Porque é que a autorização vem antes do modelo e não na resposta final?**
Porque o modelo pode citar ou resumir qualquer texto que receba. Se o texto nunca chega ao modelo, não há forma de o expor, mesmo com um prompt injetado. Ver `05-autorizacao.md`.

**Porque é que os índices são derivados?**
Para que apagar e reindexar seja idempotente. A fonte é o SQLite; o índice denso e o BM25 são reconstruídos a partir dela.

**O que é que hoje não está implementado?**
Pesquisa, reranking, geração e verificação. O estado está indicado na tabela acima e no `tasks.md`.

## Estado atual (grupos 1 a 10)

As secções acima descrevem o estado do grupo 1, quando o pipeline ainda estava em construção. Hoje todas as etapas do diagrama existem e estão testadas: `retrieve` (`POST /search`), `rerank` (opcional), `generate` e `verify` (`POST /ask`), com abstenção e 503 quando o provider falha. Os números de desempenho estão em `09-avaliacao-e-metricas.md`. Os ficheiros de cada etapa são: `06-geracao-e-citacoes.md`, `07-verificacao-e-abstencao.md`, `08-prompt-injection.md`.
