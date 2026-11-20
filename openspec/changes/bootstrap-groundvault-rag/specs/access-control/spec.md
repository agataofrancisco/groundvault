# Spec Delta

## Purpose

Garantir que cada utilizador só vê, pesquisa e recebe respostas baseadas em documentos do seu tenant e dos seus grupos, e que a autorização é aplicada antes do modelo.

## ADDED Requirements

### Requirement: Identidade autenticada
Todos os endpoints, excepto `GET /health`, MUST exigir um token válido que identifique o utilizador, o `tenant_id`, os grupos e o papel (`member` ou `admin`). Pedidos sem token ou com token inválido MUST ser rejeitados.

#### Scenario: Pedido sem token
- **WHEN** um cliente chama `POST /ask` sem credenciais
- **THEN** o sistema devolve `401` e não executa pesquisa nem geração

#### Scenario: Token de demo válido
- **WHEN** a utilizadora demo da equipa `laboral` envia um token válido
- **THEN** o sistema reconhece o tenant `vm-advogados` e o grupo `laboral`

### Requirement: Isolamento entre tenants
Nenhuma operação SHALL devolver, contar ou revelar a existência de documentos ou chunks de outro tenant.

#### Scenario: Tentativa de leitura cross-tenant
- **WHEN** um utilizador de `norte-compliance` pede `GET /documents` ou pesquisa por um termo que só existe em `vm-advogados`
- **THEN** a resposta não contém nenhum documento, chunk, título ou contagem de `vm-advogados`

#### Scenario: Eliminar documento de outro tenant
- **WHEN** um admin de `norte-compliance` envia `DELETE` com o id de um documento de `vm-advogados`
- **THEN** o sistema devolve `404` (e não `403`), sem confirmar que o documento existe

### Requirement: Filtragem por grupos antes do modelo
Os chunks candidatos MUST ser filtrados por tenant e por intersecção de `acl_groups` com os grupos do utilizador **antes** do reranking e antes de qualquer texto ser enviado ao modelo de linguagem.

#### Scenario: Documento de outra equipa
- **WHEN** um membro de `laboral` pergunta algo que só está respondido num documento restrito a `fiscal`
- **THEN** o modelo não recebe esse chunk e a resposta é uma abstenção, sem citar nem resumir o documento restrito

#### Scenario: Documento partilhado
- **WHEN** um documento tem `acl_groups` igual a `["laboral","fiscal"]`
- **THEN** membros de qualquer um dos dois grupos podem recuperá-lo

### Requirement: Operações administrativas
Carregar e eliminar documentos MUST exigir o papel `admin` do tenant. Membros SHALL apenas listar, pesquisar e perguntar.

#### Scenario: Membro tenta carregar documento
- **WHEN** um utilizador com papel `member` chama `POST /documents`
- **THEN** o sistema devolve `403`
