# Spec Delta

## Purpose

Transformar ficheiros carregados (PDF com texto, TXT, Markdown) em chunks pesquisáveis, com metadados completos, versões e ciclo de vida idempotente.

## ADDED Requirements

### Requirement: Formatos e limites aceites
O sistema SHALL aceitar apenas PDF com texto extraível, TXT e Markdown, até um tamanho máximo configurável. Qualquer outro tipo ou tamanho MUST ser rejeitado com um erro explicativo e nada fica indexado.

#### Scenario: Upload de Markdown válido
- **WHEN** um utilizador autorizado carrega um ficheiro `.md` dentro do limite de tamanho
- **THEN** o sistema devolve `201` com `document_id`, número de chunks e estado `indexed`

#### Scenario: Tipo não suportado
- **WHEN** um utilizador carrega um ficheiro `.docx` ou `.exe`
- **THEN** o sistema devolve `415` com uma mensagem a indicar os formatos aceites

#### Scenario: Ficheiro demasiado grande
- **WHEN** um ficheiro excede o tamanho máximo configurado
- **THEN** o sistema devolve `413` e não guarda o ficheiro

### Requirement: PDF sem texto extraível
O sistema MUST recusar um PDF sem camada de texto e explicar que é necessário OCR. Não SHALL indexar conteúdo vazio.

#### Scenario: PDF digitalizado
- **WHEN** um utilizador carrega um PDF composto apenas por imagens
- **THEN** o sistema devolve `422` com o código `pdf_no_text` e uma explicação de que OCR é uma extensão opt-in

### Requirement: Chunking estrutural com metadados
O sistema SHALL dividir cada documento segundo a sua estrutura (títulos/secções), com tamanho e sobreposição configuráveis. Cada chunk MUST guardar `chunk_id`, `document_id`, `tenant_id`, `acl_groups`, `checksum`, `version`, `section`, `page` (quando existir) e os offsets de início e fim no texto original.

#### Scenario: Metadados de um chunk de PDF
- **WHEN** um PDF de 3 páginas é indexado
- **THEN** cada chunk indica a página de origem, a secção e offsets que, aplicados ao texto da página, reproduzem exactamente o texto do chunk

#### Scenario: Secção longa
- **WHEN** uma secção excede o tamanho máximo de chunk
- **THEN** é dividida em vários chunks com a sobreposição configurada e todos mantêm o título da secção

### Requirement: Deduplicação por conteúdo
O sistema MUST detectar, por checksum, um ficheiro com conteúdo idêntico a um documento já indexado no mesmo tenant e não o SHALL duplicar.

#### Scenario: Upload repetido
- **WHEN** o mesmo ficheiro é carregado duas vezes no mesmo tenant
- **THEN** a segunda chamada devolve o `document_id` existente com `duplicate: true` e o número de chunks não muda

### Requirement: Versões de documentos
O sistema SHALL permitir carregar uma nova versão de um documento lógico, marcando a versão anterior como `superseded`. A pesquisa MUST usar por omissão apenas versões actuais, mas SHALL permitir consultar versões antigas explicitamente.

#### Scenario: Nova versão de uma política
- **WHEN** é carregada a versão 2 da "Política de Teletrabalho"
- **THEN** a versão 1 fica `superseded` e uma pergunta normal só recebe chunks da versão 2

#### Scenario: Pergunta sobre versão antiga
- **WHEN** o pedido de pesquisa inclui `include_superseded: true`
- **THEN** chunks da versão 1 podem ser devolvidos e vêm marcados como `superseded`

### Requirement: Eliminação e reindexação idempotentes
Eliminar um documento MUST remover todos os seus chunks de todos os índices (denso e lexical). Repetir a eliminação ou a reindexação MUST produzir o mesmo estado final.

#### Scenario: Eliminar documento
- **WHEN** um administrador do tenant elimina um documento
- **THEN** nenhuma pesquisa posterior devolve chunks desse documento, em nenhum modo

#### Scenario: Eliminação repetida
- **WHEN** o mesmo `DELETE /documents/{id}` é enviado duas vezes
- **THEN** a segunda chamada devolve `404` e o estado dos índices não se altera
