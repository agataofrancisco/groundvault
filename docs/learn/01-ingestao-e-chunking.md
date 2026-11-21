# 01 · Ingestão e chunking

## O problema

Um documento de 40 páginas não pode ir inteiro para o modelo, e não pode ser comparado inteiro com uma pergunta. Precisamos de o partir em pedaços **pequenos o suficiente para serem relevantes** e **grandes o suficiente para terem sentido**. Cada pedaço tem de dizer de onde veio: documento, versão, secção, página e posição exacta no texto. Sem isso, não há citações verificáveis.

Ao mesmo tempo, a ingestão recebe ficheiros de origem desconhecida. Tem de recusar o que não é o que diz ser, e não pode deixar documentos parciais na base de dados.

## O que entra e o que sai

**Entra:** um ficheiro (bytes), o nome, o tenant e o utilizador autenticado, e três campos opcionais de formulário: `title`, `logical_id` e `acl_groups` (lista separada por vírgulas, obrigatória).

**Sai:** um `IngestResult` (`backend/app/ingestion/service.py:41`) e, na base de dados, um registo em `documents` e N registos em `chunks`.

Exemplo real. O documento de entrada é `data/demo/documentos/teletrabalho-v2.md` (sintético, 969 bytes, 944 caracteres, sem páginas). Faz parte do corpus demo (`data/demo/corpus.yaml`) e foi indexado pelo seed com `acl_groups=laboral`, `title=Política de Teletrabalho`, `logical_id=politica-teletrabalho`, `version=2`. A saída real do seed, numa execução limpa e numa segunda execução:

```text
OK     politica-teletrabalho v2 (documentos/teletrabalho-v2.md): 5 chunks
SKIP   politica-teletrabalho v2 (documentos/teletrabalho-v2.md): já indexado
```

Os cinco chunks gerados com a configuração por omissão (`CHUNK_SIZE=1000`, `CHUNK_OVERLAP=150`), obtidos ao chamar `chunk_pages` sobre o ficheiro real:

```text
ord | secção                                | início | fim | tamanho | início do texto
0   | Política de Teletrabalho              |      0 | 198 |     198 | '# Política de Teletrabalho

Docume'
1   | 1. Âmbito                             |    200 | 333 |     133 | '## 1. Âmbito

Aplica-se a todos os'
2   | 2. Dias semanais e acordo individual  |    335 | 624 |     289 | '## 2. Dias semanais e acordo indiv'
3   | 3. Equipamento                        |    626 | 777 |     151 | '## 3. Equipamento

O escritório fo'
4   | Artigo 4.º Horário de disponibilidade |    779 | 943 |     164 | 'Artigo 4.º Horário de disponibilid'
```

Repare que o cabeçalho de cada secção fica dentro do seu próprio chunk, e que cada chunk guarda a secção a que pertence. O chunk 4 é reconhecido pelo padrão `Artigo N.º`, não por Markdown.

Com um tamanho menor (`size=200`, `overlap=40`), o mesmo ficheiro produz sete chunks. Aqui a sobreposição aparece, e a secção longa mantém o seu título em todos os pedaços:

```text
ord | secção                                | início | fim | tamanho | início do texto
0   | Política de Teletrabalho              |      0 | 198 |     198 | '# Política de Teletrabalho

Docume'
1   | 1. Âmbito                             |    200 | 333 |     133 | '## 1. Âmbito

Aplica-se a todos os'
2   | 2. Dias semanais e acordo individual  |    335 | 374 |      39 | '## 2. Dias semanais e acordo indiv'
3   | 2. Dias semanais e acordo individual  |    376 | 550 |     174 | 'A partir de 1 de janeiro de 2025, '
4   | 2. Dias semanais e acordo individual  |    513 | 624 |     111 | 'os dias fixos e é revisto anualmen'
5   | 3. Equipamento                        |    626 | 777 |     151 | '## 3. Equipamento

O escritório fo'
6   | Artigo 4.º Horário de disponibilidade |    779 | 943 |     164 | 'Artigo 4.º Horário de disponibilid'
```

Entre os chunks 2 e 3 não há sobreposição: a janela de 40 caracteres antes do fim do chunk 2 não tem fronteira de palavra, e `_overlap_start` (`backend/app/ingestion/chunking.py:161`) descarta a sobreposição nesse caso. Entre os chunks 3 e 4 há 37 caracteres de sobreposição (513 a 550): o parágrafo "A partir de 1 de janeiro..." é maior do que 200 caracteres e foi cortado em janelas por `_split_long` (`chunking.py:175`), que recua `overlap` caracteres a partir do fim de cada janela.

**Invariante verificável:** para todo o chunk, `texto_da_página[start_offset:end_offset] == texto`. Verificado sobre o chunk 3 do exemplo com `size=200` (`True`). Os testes verificam isto para Markdown, para PDF por página e para várias combinações de tamanho e sobreposição.

## Como funciona por dentro

O fluxo, da entrada à base de dados:

1. **Tipo pela extensão** (`kind_from_filename`, `backend/app/ingestion/validation.py:40`). `.pdf`, `.txt` e `.md`, sem distinção de maiúsculas. Qualquer outra coisa é 415.
2. **Tamanho** (`check_size`, `validation.py:53`). A rota lê no máximo `MAX_UPLOAD_BYTES + 1` bytes (`backend/app/api/documents.py`, função `upload_document`), por isso um ficheiro gigante é detectado sem ser carregado por inteiro. Acima do limite, 413.
3. **Assinatura** (`check_signature`, `validation.py:62`). Um PDF tem de começar por `%PDF-`. Um TXT ou MD tem de decodificar como UTF-8 e não pode conter bytes nulos. Um `.exe` renomeado para `.txt` falha aqui, mesmo com a extensão certa.
4. **Extracção** (`extract_pages`, `backend/app/ingestion/extraction.py:25`). PDF: `pypdf` lê página a página (`_extract_pdf`, `extraction.py:38`). Se nenhuma página tiver texto, 422 `pdf_no_text` (`extraction.py:64`). Texto simples: UTF-8, sem BOM, com quebras de linha normalizadas. O resultado é uma lista de `PageText(page, text)`.
5. **Detecção de títulos** (`detect_heading`, `chunking.py:47`). Três padrões: `#` a `######` (Markdown), `1.` e `1.1` (numeração) e `Artigo N` (sem distinção de maiúsculas). Uma linha com mais de 120 caracteres nunca é título.
6. **Blocos** (`_split_blocks`, `chunking.py:87`). Um bloco é um parágrafo (linhas seguidas sem linha em branco) ou um título sozinho. Cada bloco leva a secção em que está. A secção transporta-se de página para página.
7. **Empacotamento** (`_pack`, `chunking.py:122`). Blocos da mesma secção são juntos enquanto couberem em `size`. Um chunk nunca atravessa uma fronteira de página nem de secção.
8. **Sobreposição** (`_overlap_start`, `chunking.py:161`). Quando um chunk fica cheio, o seguinte começa `overlap` caracteres antes do fim do anterior, alinhado a uma fronteira de palavra. Se o chunk anterior for mais curto do que a sobreposição, ou se o bloco seguinte não couber com ela, a sobreposição é descartada.
9. **Blocos grandes** (`_split_long`, `chunking.py:175`). Um bloco maior que `size` é cortado em janelas, preferindo um espaço. A última janela fica como chunk corrente, para poder receber blocos seguintes da mesma secção.
10. **Aparagem e offsets** (`chunk_pages`, `chunking.py:60`; `chunking.py:81`). Os espaços das pontas são retirados antes de guardar. O texto do chunk é sempre `page.text[start:end]`, por construção, e não uma cópia reconstruída.
11. **Persistência** (`ingest_document`, `backend/app/ingestion/service.py:48`). Antes de extrair, calcula-se o SHA-256 e procura-se um documento **indexado** com o mesmo checksum no mesmo tenant (`service.py:66`). Se existir, devolve-se o existente com `duplicate: true`. Se não, procura-se a versão actual do `logical_id` e, na mesma transacção (`service.py:88`), marca-se a anterior como `superseded` (`service.py:92`) e inserem-se o documento e os chunks (`service.py:110`).

## Porquê esta escolha

- **Chunking estrutural em vez de janelas fixas.** Uma janela de 1000 caracteres corta uma regra a meio e separa o artigo do seu número. Uma secção é a unidade que um advogado cita, por isso o limite natural é o título.
- **Offsets relativos ao texto da página.** Um PDF não tem um texto contínuo com posições globais estáveis. Os offsets por página permitem mostrar a citação exacta no painel do frontend.
- **Sobreposição pequena (150 de 1000).** Uma frase que cai na fronteira entre dois chunks continua a aparecer inteira em pelo menos um deles.
- **Dedup só contra versões indexadas.** Se a versão 2 estiver em vigor, voltar a carregar a versão 1 deve criar uma versão 3, porque a versão 1 não é pesquisável. Teste: `test_reuploading_superseded_content_creates_a_new_version`.
- **Uma transacção por upload.** Um erro a meio da gravação não deixa um documento sem chunks, nem chunks sem documento.
- **Tamanho em caracteres, não em tokens.** É independente do modelo e reproduzível. O custo é não controlar o número exacto de tokens, o que fica como limitação.

## Alternativas

- **Janelas fixas de tokens** (ex.: 512 tokens com 64 de sobreposição). Mais simples, mas corta secções ao meio e depende do tokenizador do modelo. Rejeitada como estratégia principal.
- **Chunking semântico** (agrupar frases por semelhança de embeddings). Pode ser melhor, mas é mais caro, não determinístico entre modelos e mais difícil de explicar. Fica como evolução medida.
- **Pedir ao LLM para dividir o documento.** Não determinístico, caro, e não permite garantir os offsets. Rejeitada.
- **Guardar só o texto completo e dividir na consulta.** Evita armazenar chunks, mas perde a identidade estável de cada pedaço, que as citações e a avaliação precisam.

## Como falha

Cada modo de falha tem um teste:

| Situação | Resposta | Teste |
|---|---|---|
| Extensão `.docx` ou `.exe` | 415 `unsupported_media_type` | `test_documents_api.py::test_unsupported_extension_gets_415` |
| `.exe` renomeado para `.txt` | 415 | `test_documents_api.py::test_executable_renamed_to_text_gets_415` |
| `.pdf` com conteúdo de texto | 415 | `test_documents_api.py::test_pdf_extension_with_text_content_gets_415` |
| Ficheiro acima do limite | 413 `file_too_large` | `test_documents_api.py::test_oversized_upload_gets_413` |
| PDF digitalizado (só imagens) | 422 `pdf_no_text`, com menção a OCR | `test_extraction.py::test_blank_pdf_is_rejected_with_pdf_no_text` e `test_documents_api.py::test_blank_pdf_gets_422_pdf_no_text` |
| PDF corrompido | 422 `pdf_unreadable`, sem erro não tratado | `test_extraction.py::test_corrupt_pdf_is_rejected_without_crashing` |
| Offsets fora do texto | falha de teste | `test_chunking.py::test_offsets_reproduce_chunk_text_exactly_for_markdown` e `..._for_pdf_pages` |
| Secção longa sem título | título repetido em todos os chunks | `test_chunking.py::test_long_section_is_split_keeping_its_title_and_overlap` |
| Upload repetido | `duplicate: true`, mesmo id | `test_documents_api.py::test_repeated_upload_reports_duplicate_with_same_id` |
| Nova versão | versão anterior `superseded` | `test_documents_api.py::test_new_version_marks_previous_as_superseded` |
| Falha de validação a meio | nada gravado | `test_ingestion_service.py::test_invalid_groups_write_nothing` |

**Limitações conhecidas (não são bugs, são decisões a rever):**

- Uma linha como `1.1 O prazo é de 15 dias.` é reconhecida como título, porque o padrão numerado não distingue frases de cabeçalhos. O limite de 120 caracteres reduz o problema, mas não o elimina.
- A sobreposição é descartada quando o chunk anterior é mais curto do que ela (caso do chunk 2 no exemplo `size=200`).
- Um chunk nunca atravessa páginas. Um parágrafo partido por uma página produz dois chunks curtos.
- A deduplicação compara só o conteúdo. Se o mesmo ficheiro for carregado com outros `acl_groups`, devolve o documento existente com os grupos antigos.

**Um erro que os testes apanharam:** a eliminação não estava a ser confirmada (`commit`), e como a ligação fecha no fim do pedido, a alteração era revertida. Um segundo `DELETE` devolvia 204 em vez de 404. A correcção está em `backend/app/api/documents.py:90` (`with conn:`), e o teste `test_admin_deletes_document_then_second_delete_is_404` cobre a regressão.

## Perguntas de entrevista

**Porque é que o chunk tem offsets e não só o texto?**
Para poder provar a origem. Com os offsets, o frontend mostra o excerto exacto dentro da página, e um teste pode verificar que a citação existe no documento original.

**Porque é que a validação olha para a assinatura e não só para a extensão?**
A extensão é o que o cliente diz. A assinatura é o que o ficheiro é. Um executável renomeado para `.txt` passa na extensão e falha na assinatura.

**Porque é que a sobreposição existe?**
Para que uma frase na fronteira entre dois chunks apareça inteira em pelo menos um deles. Custa armazenamento extra e pode fazer aparecer o mesmo trecho em dois resultados, o que a fusão de rankings trata depois.

**Porque é que o chunking não atravessa páginas?**
Porque cada chunk tem de ter uma página e offsets válidos dentro dessa página. Atravessar páginas obrigaria a um mapeamento de offsets globais, mais frágil para citação em PDF.

**Como sabe que a deduplicação não deixa passar versões erradas?**
Compara só documentos indexados e só no mesmo tenant. Uma versão antiga volta a entrar como versão nova, e não como duplicado de algo que já não é pesquisável.
