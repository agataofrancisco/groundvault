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

Por isso a regra da especificação é explícita: os chunks candidatos são filtrados por tenant e por grupos **antes do reranking e antes de qualquer texto ser enviado ao modelo**. Quando a pesquisa existir (grupo 5), o filtro aplica-se na consulta ao índice denso e de novo sobre os candidatos, antes do reranker. Um bug no índice não chega ao modelo, porque há uma segunda verificação contra a base de dados.

Hoje o filtro existe para **documentos**, na listagem e na eliminação. Para **chunks**, o filtro ainda não existe, porque não há pesquisa. Este ponto fica registado como pendente e não como concluído.

Uma consequência prática: se o modelo recebe uma abstenção, a resposta é "não há informação suficiente" e não "existe um documento de fiscal sobre isto". Quem pergunta não consegue distinguir "não existe" de "não tem acesso", o que é o comportamento desejado.

## 404 ou 403

Há duas respostas de negação e cada uma tem uma razão.

- **403** quando a falta é de **papel**. Um membro que tenta carregar ou eliminar recebe 403. O papel está no próprio token, por isso o 403 não revela nada sobre os documentos. A verificação de papel acontece antes da pesquisa do documento, por isso o 403 também não depende de o documento existir.
- **404** quando o recurso **não existe para quem pergunta**. Um admin de `norte-compliance` que envia `DELETE` com o id de um documento de `vm-advogados` recebe 404, e não 403. Um 403 confirmaria que o documento existe. A pesquisa é filtrada por tenant, por isso, do ponto de vista do admin de norte, o documento simplesmente não está lá.

A ordem é o que torna isto coerente. Se a verificação de papel viesse depois da pesquisa, um membro poderia distinguir "não existe" (404) de "existe mas não sou admin" (403) e sondar a base de dados.

## O side channel do IDF (desenho planeado, não implementado)

Esta secção descreve um risco do **desenho de pesquisa BM25** que ainda não existe no código. Está aqui porque é uma decisão de arquitectura, e porque o teste que a cobre está previsto no grupo 5.3.

O BM25 pontua um termo com base na frequência inversa de documentos (IDF). Num índice **global** pós-filtrado, as estatísticas são calculadas sobre todos os documentos, incluindo os que o utilizador não pode ver. Isso cria um canal lateral: a pontuação de um documento permitido depende de quantos documentos proibidos contêm o termo.

Exemplo ilustrativo, com cálculo feito fora do código:

- Índice global com N = 10 documentos. O termo `rescisão` aparece só no documento que o utilizador pode ver (df = 1). IDF = ln(1 + (10 − 1 + 0,5) / (1 + 0,5)) ≈ **1,99**.
- Dois documentos de outro grupo passam a conter `rescisão` (df = 3). IDF = ln(1 + (10 − 3 + 0,5) / (3 + 0,5)) ≈ **1,15**.

O documento permitido não mudou, mas a sua pontuação desceu. Um utilizador que faça pesquisas repetidas e compare pontuações fica a saber que existem documentos proibidos com aquele termo. Isto é uma fuga de informação sobre conteúdo a que não tem acesso.

A decisão de desenho (D3 em `design.md`) é calcular o BM25 **por conjunto de permissões**: um índice por `(tenant_id, frozenset(grupos))`, construído só com chunks autorizados. Assim o IDF só depende de documentos que o utilizador pode ver. A cache é invalidada em qualquer upload ou eliminação no tenant.

O teste previsto é `chunk proibido nunca entra no índice` (tarefa 5.3). Ainda não existe.

## Porquê esta escolha

- **Autorização na camada de dados, não na apresentação.** A regra vive em `policy.py` e é reutilizada pelas rotas. Um endpoint novo não consegue esquecê-la sem o código ficar visivelmente diferente.
- **Duas camadas.** Na pesquisa, o filtro do índice é a primeira barreira. A revalidação contra a base de dados é a segunda. Defesa em profundidade contra bugs no filtro do índice.
- **Gerir não dá direito a ler.** O admin gere o acervo (vê títulos, carrega, elimina), mas o conteúdo só chega a quem tem o grupo. É o princípio do menor privilégio: quem administra o sistema não precisa de ler os processos fiscais para os apagar.

## Alternativas

- **Pós-filtro sobre um índice global.** Mais simples, mas tem o side channel do IDF e devolve menos de k resultados úteis quando muitos são filtrados. Rejeitada.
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

**Um modo de falha que os testes apanharam:** a eliminação não era confirmada na base de dados (sem `commit`), por isso o documento voltava a existir no pedido seguinte. Isto não é uma fuga de autorização, mas mostra que uma operação "bem autorizada" pode falhar em silêncio. O teste `test_admin_deletes_document_then_second_delete_is_404` cobre-o.

**Limitação actual:** a pesquisa ainda não existe, por isso não há teste de chunks cross-group. Os testes de fuga de autorização da avaliação (`eval/run_eval.py`, grupo 8) é que vão cobrir isso.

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
A especificação prevê uma revalidação contra a base de dados, depois da consulta e antes do reranker. Assim, um bug no filtro do índice ainda deixa a base de dados como barreira. Esta segunda camada faz parte do grupo 5.2 e ainda não está implementada.
