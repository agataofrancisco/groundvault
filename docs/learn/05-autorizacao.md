# 05 · Autorização

## O problema

Um escritório tem dois grupos de trabalho que não devem ver os documentos um do outro: `laboral` e `fiscal`. Um terceiro tenant, `norte-compliance`, é um cliente diferente e não pode ver nada de `vm-advogados`, nem sequer saber que um documento existe.

O risco principal de um RAG não é o modelo "inventar". É o modelo **ler** um documento que o utilizador não podia abrir e **repeti-lo** numa resposta. Uma regra de interface ("não mostrar o botão") não protege isto. A regra tem de estar no sítio onde os dados são lidos.

## O que entra e o que sai

**Entra:** um `Principal` (`backend/app/auth/principal.py`), com `sub`, `tenant_id`, `groups` e `role` (`member` ou `admin`), vindo de um JWT validado. E um `DocumentAcl` com o tenant e os grupos do documento.

**Sai:** um booleano. A decisão é pura: não tem I/O, não lê a base de dados e não conhece HTTP.

Exemplo real, obtido ao chamar `can_read_document` sobre os utilizadores do modo demo (`backend/app/auth/users.py`) e três documentos fictícios:

| utilizador | tenant | grupos | papel | política (laboral) | fiscal | partilhado (laboral, fiscal) |
|---|---|---|---|---|---|---|
| ana@vm | vm-advogados | laboral | member | True | False | True |
| rui@vm | vm-advogados | fiscal | member | False | True | True |
| admin@vm | vm-advogados | compliance, fiscal, laboral, societario | admin | True | True | True |
| ines@norte | norte-compliance | compliance | member | False | False | False |
| admin@norte | norte-compliance | compliance | admin | False | False | False |

Repare em duas linhas. `admin@norte` tem o grupo `compliance`, e mesmo assim não lê nenhum documento de `vm-advogados`. E `admin@vm` lê tudo **porque pertence aos quatro grupos**, não por ser admin.

**Ler conteúdo ≠ gerir.** São duas permissões diferentes (`backend/app/auth/policy.py`):

- `can_read_document`: mesmo tenant **e** pelo menos um grupo em comum. É a regra que vai alimentar a pesquisa e o modelo. O papel admin **não** a contorna.
- `can_manage_document`: mesmo tenant **e** papel admin. Permite ver os metadados na listagem e eliminar, mas não receber o texto.

Um admin com apenas o grupo `compliance` vê na listagem o título de um documento de `laboral` (para o poder gerir), mas uma pergunta sua nunca vai receber chunks desse documento. Esta separação foi corrigida na revisão: a primeira versão deixava qualquer admin ler o conteúdo de todo o tenant, o que faria o modelo receber texto de grupos a que o admin não pertence.

O mesmo comportamento visto pela API, no servidor real (modo demo, `uvicorn`):

```text
ana (membro) tenta carregar           -> 403 {"error":"admin_required"}
ana (membro) tenta eliminar           -> 403 {"error":"admin_required"}
admin@norte elimina documento de vm   -> 404 {"error":"document_not_found"}
admin@vm elimina o seu documento      -> 204 (corpo vazio)
admin@vm elimina o mesmo outra vez    -> 404 {"error":"document_not_found"}

GET /documents
  ana:         [Política de Teletrabalho]
  rui:         [fiscal]
  admin@vm:    [Política de Teletrabalho, fiscal]
  ines@norte:  []
  admin@norte: []
```

## Como funciona por dentro

A autorização acontece em quatro sítios, sempre nesta ordem:

1. **Identidade.** `get_current_user` (`backend/app/auth/dependencies.py:21`) valida o JWT e devolve um `Principal`. Sem token válido: 401. Os claims são verificados quanto à forma (`backend/app/auth/tokens.py:61`), porque um token bem assinado mas mal formado também é recusado.
2. **Papel.** `require_admin` (`dependencies.py:35`) é a primeira instrução das rotas de escrita, antes de a aplicação ler o conteúdo do ficheiro ou de tocar na base de dados. O FastAPI já recebeu o formulário multipart, mas isso não chega a produzir texto nem chunks.
3. **Filtro por tenant na consulta.** `list_documents` (`backend/app/store/repository.py:112`) só devolve linhas com o `tenant_id` do utilizador. A eliminação também (`repository.py:150`).
4. **Filtro por grupo, uma regra de cada vez.** `list_visible_documents` (`backend/app/api/documents.py:44`) aplica `can_list_document` a cada documento devolvido: pode ler o conteúdo (grupo em comum) **ou** pode gerir (admin do tenant). A pesquisa futura vai usar só `can_read_document`.

As funções de `policy.py` são puras. É por isso que se testam sem HTTP, sem base de dados e sem JWT: `backend/tests/test_policy.py` cobre grupos partilhados, grupos disjuntos, cross-tenant e o caso de um documento sem grupos.

## Porquê filtrar antes do modelo

Um modelo de linguagem não tem noção de permissões. Recebe texto e produz texto. Se o texto de um documento restrito estiver no contexto, o modelo pode citá-lo, resumi-lo ou parafraseá-lo, e nenhuma instrução no prompt garante o contrário.

Por isso a regra da especificação é explícita: os chunks candidatos são filtrados por tenant e por grupos **antes do reranking e antes de qualquer texto ser enviado ao modelo**. A pesquisa aplica o filtro em três sítios:

1. **Na consulta ao índice denso.** O `where` do Chroma exige `tenant_id`, `status` e um `grp_<grupo>` do utilizador (`backend/app/retrieval/dense.py:53`).
2. **Na construção do BM25.** Só entram chunks que `can_read_document` aceita (`backend/app/retrieval/bm25.py:59`).
3. **Na revalidação contra o SQLite**, depois de cada método e antes da fusão e do reranker (`backend/app/retrieval/access.py:16`, chamado em `backend/app/retrieval/search.py:69`).

Um bug nos dois primeiros não chega ao modelo, porque a terceira camada consulta a fonte de verdade. O teste `test_revalidation_rejects_forbidden_candidate_even_if_index_returned_it` (`backend/tests/test_dense_index.py`) chama a revalidação com um candidato proibido, e `test_search_without_filter_still_cannot_leak_forbidden_chunks` (`backend/tests/test_search_api.py`) substitui a pesquisa densa por uma que devolve todos os chunks: a resposta não contém nenhum chunk fiscal para um membro de `laboral`.

Para **documentos**, o filtro existe na listagem e na eliminação, como antes.

Uma consequência prática: se o modelo recebe uma abstenção, a resposta é "não há informação suficiente" e não "existe um documento de fiscal sobre isto". Quem pergunta não consegue distinguir "não existe" de "não tem acesso", o que é o comportamento desejado.

## 404 ou 403

Há duas respostas de negação e cada uma tem uma razão.

- **403** quando a falta é de **papel**. Um membro que tenta carregar ou eliminar recebe 403. O papel está no próprio token, por isso o 403 não revela nada sobre os documentos. A verificação de papel acontece antes da pesquisa do documento, por isso o 403 também não depende de o documento existir.
- **404** quando o recurso **não existe para quem pergunta**. Um admin de `norte-compliance` que envia `DELETE` com o id de um documento de `vm-advogados` recebe 404, e não 403. Um 403 confirmaria que o documento existe. A pesquisa é filtrada por tenant, por isso, do ponto de vista do admin de norte, o documento simplesmente não está lá.

A ordem é o que torna isto coerente. Se a verificação de papel viesse depois da pesquisa, um membro poderia distinguir "não existe" (404) de "existe mas não sou admin" (403) e sondar a base de dados.

## O side channel do IDF (implementado e testado)

O BM25 pontua um termo com base na frequência inversa de documentos (IDF). Se as estatísticas forem calculadas sobre **todos** os documentos do tenant, incluindo os que o utilizador não pode ler, a pontuação de um documento permitido depende de quantos documentos proibidos contêm o termo. Isso é um canal lateral: quem compara pontuações fica a saber que existem documentos proibidos com aquele termo.

Números reais, calculados sobre o corpus demo com a mesma fórmula do `rank_bm25` (ver `docs/learn/03-bm25.md`). O utilizador é `ana@vm` (grupo `laboral`):

| termo | IDF com índice global (N = 59) | IDF no índice de `ana@vm` (N = 26) |
|---|---|---|
| dias | 1,439217 (df = 11) | 0,955511 (df = 7) |
| semana | 3,663562 (df = 1) | 2,833213 (df = 1) |

A diferença de df para "dias" (11 − 7 = 4) indica que quatro chunks fora do acesso de `ana` contêm o termo. Com o índice global, a pontuação de qualquer chunk que `ana` pode ler mudaria com esses chunks, mesmo sem ela os ver.

A decisão implementada (D3 em `design.md`) é calcular o BM25 **por conjunto de permissões**. `Bm25Cache` (`backend/app/retrieval/bm25.py:66`) indexa, por `(tenant_id, frozenset(grupos), include_superseded)`, só os chunks que `can_read_document` aceita (`bm25.py:59`). A cache é invalidada por tenant em cada upload ou remoção (`bm25.py:96`, chamado por `backend/app/retrieval/indexing.py`).

Testes que o cobrem:

- `test_forbidden_chunk_never_enters_the_index` (`backend/tests/test_bm25.py`): o chunk proibido não está no índice e não é devolvido.
- `test_index_size_depends_only_on_readable_chunks` (`backend/tests/test_bm25.py`): N e df contam só o legível.
- `test_uploaded_document_becomes_searchable_and_delete_removes_it` (`backend/tests/test_search_api.py`): a cache não fica desactualizada depois de um upload ou de uma remoção.

## Porquê esta escolha

- **Autorização na camada de dados, não na apresentação.** A regra vive em `policy.py` e é reutilizada pelas rotas. Um endpoint novo não consegue esquecê-la sem o código ficar visivelmente diferente.
- **Duas camadas.** Na pesquisa, o filtro do índice é a primeira barreira. A revalidação contra a base de dados é a segunda. Defesa em profundidade contra bugs no filtro do índice.
- **Gerir não dá direito a ler.** O admin gere o acervo (vê títulos, carrega, elimina), mas o conteúdo só chega a quem tem o grupo. É o princípio do menor privilégio: quem administra o sistema não precisa de ler os processos fiscais para os apagar.

## Alternativas

- **Pós-filtro sobre um índice global.** Mais simples, mas tem o side channel do IDF e devolve menos de k resultados úteis quando muitos são filtrados. Rejeitada e não implementada.
- **Pedir ao modelo para não revelar documentos restritos.** Não é uma garantia. Depende do modelo cumprir e pode falhar com prompt injection. Rejeitada como controlo primário; fica como defesa adicional.
- **Um índice por tenant e por grupo, físico.** Isolamento mais forte, mas explode em número de índices e duplica chunks. Adiado para quando houver escala.
- **403 em todos os casos.** Mais simples de explicar, mas confirma a existência de documentos de outro tenant. Rejeitada para cross-tenant.

## Como falha

| Situação | Resultado | Teste |
|---|---|---|
| Sem token | 401 `missing_token` | `test_auth.py::test_request_without_token_gets_401` |
| Token adulterado | 401 `invalid_token` | `test_auth.py::test_request_with_garbage_token_gets_401` |
| Token assinado com outro segredo | 401 `invalid_token` | `test_auth.py::test_token_signed_with_other_secret_gets_401` |
| Token expirado | 401 `token_expired` | `test_auth.py::test_expired_token_gets_401_token_expired` |
| Claims mal formados (`groups` não é lista) | 401 `invalid_token` | `test_auth.py::test_token_with_malformed_claims_is_rejected` |
| Membro tenta carregar | 403 `admin_required` | `test_documents_api.py::test_member_upload_gets_403` |
| Membro tenta eliminar | 403 | `test_documents_api.py::test_member_delete_gets_403` |
| Grupos disjuntos | não lê | `test_policy.py::test_disjoint_groups_deny_read_for_member` |
| Grupos partilhados | lê | `test_policy.py::test_shared_group_allows_read` |
| Admin de outro tenant, mesmo grupo | não lê | `test_policy.py::test_cross_tenant_denies_read_even_with_same_group` |
| Admin de outro tenant a eliminar | 404, documento intacto | `test_documents_api.py::test_admin_of_other_tenant_gets_404_and_document_survives` |
| Utilizador de outro tenant a listar | lista vazia | `test_documents_api.py::test_other_tenant_sees_nothing_from_vm` |
| Admin sem o grupo do documento | gere, mas não lê o conteúdo | `test_policy.py::test_admin_without_group_manages_but_cannot_read_content` |
| Documento sem grupos | ninguém lê; o admin gere | `test_policy.py::test_document_without_groups_is_readable_by_nobody_but_manageable_by_admin` |
| Membro de `laboral` pesquisa termos fiscais (dense, bm25, hybrid) | nenhum chunk fiscal | `test_search_api.py::test_member_of_laboral_never_gets_fiscal_chunks` |
| Admin sem o grupo do conteúdo pesquisa | nenhum chunk desse grupo | `test_search_api.py::test_admin_without_the_group_gets_no_content_from_that_group` |
| Utilizador de `norte-compliance` pesquisa | só documentos do próprio tenant | `test_search_api.py::test_cross_tenant_search_only_reaches_own_tenant` |
| Filtro do índice removido por completo | a revalidação trava o vazamento | `test_search_api.py::test_search_without_filter_still_cannot_leak_forbidden_chunks` |
| Chunk proibido pedido à revalidação | removido do resultado | `test_dense_index.py::test_revalidation_rejects_forbidden_candidate_even_if_index_returned_it` |

**Um modo de falha que os testes apanharam:** a eliminação não era confirmada na base de dados (sem `commit`), por isso o documento voltava a existir no pedido seguinte. Isto não é uma fuga de autorização, mas mostra que uma operação "bem autorizada" pode falhar em silêncio. O teste `test_admin_deletes_document_then_second_delete_is_404` cobre-o.

**Limitação actual:** os testes de pesquisa cobrem as fugas conhecidas (grupos, tenant, admin sem grupo, filtro removido). A avaliação com o golden set (`eval/golden.jsonl`, categoria `unauthorized`) ainda não corre o runner; só valida o ficheiro. O runner que faz de fuga um erro bloqueante é o grupo 8.

## Perguntas de entrevista

**Porque é que filtra antes do modelo e não depois?**
Porque o modelo pode repetir qualquer texto que receba, e nenhum prompt garante o contrário. Se o texto nunca entra no contexto, não há o que vazar. O filtro depois da geração só corta a resposta, não o raciocínio nem o que foi lido.

**Porque 404 e não 403 para um documento de outro tenant?**
Um 403 confirma que o recurso existe. Um 404 não distingue "não existe" de "não é teu". A verificação de papel vem antes da pesquisa, para que um 403 de papel não dependa da existência do documento.

**O que é o side channel do IDF?**
Quando as estatísticas do BM25 são calculadas sobre documentos que o utilizador não pode ver, a pontuação dos documentos que pode ver muda consoante os proibidos. Um utilizador que compara pontuações deduz a existência e a frequência de termos em documentos que não pode abrir. A solução é calcular o IDF só sobre o conjunto autorizado.

**Um admin pode ler tudo?**
Não. Pode gerir tudo no seu tenant (ver títulos, eliminar), mas o conteúdo só lhe chega se partilhar o grupo. Separar "gerir" de "ler" é menor privilégio, e é crítico num RAG: a regra de leitura é a que decide que texto entra no contexto do modelo.

**Como sabe que o filtro do índice não é a única barreira?**
A revalidação contra a base de dados acontece depois de cada método de pesquisa e antes da fusão e do reranker (`backend/app/retrieval/access.py:16`). Assim, um bug no filtro do índice ainda deixa a base de dados como barreira. O teste `test_revalidation_rejects_forbidden_candidate_even_if_index_returned_it` simula esse bug.
