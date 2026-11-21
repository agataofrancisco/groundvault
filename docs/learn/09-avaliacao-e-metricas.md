# 09 · Avaliação e métricas

## O problema

Um RAG pode parecer bom numa demonstração e falhar em perguntas que ninguém testou. Pior: pode mostrar um documento a quem não devia, e ninguém repara, porque as respostas parecem razoáveis. Sem medição, "funciona" é uma opinião.

A avaliação do GroundVault mede, sobre um conjunto fixo de perguntas (`eval/golden.jsonl`, 75 linhas, 6 categorias), se a pesquisa encontra as fontes certas, se a resposta as cita, se o sistema se abstém quando deve, e se alguma fuga de autorização acontece. Cada número tem de ter uma execução registada por trás: commit, configuração, SHA-256 do golden set e provider.

**Os números deste documento são de um provider simulado e de embeddings de fallback.** Não medem a qualidade de um modelo de linguagem nem de um modelo de embeddings semântico. Esses valores são `TODO: medir` no relatório.

## O que entra e o que sai

**Entra:** o golden set validado (`eval/validate_golden.py`), o manifesto do corpus e uma configuração.

**Sai:** três ficheiros por execução e um relatório fixo:

- `eval/results/<data>_<commit>.json`, com metadados, resumo por modo e categoria, lista de fugas e uma linha por pergunta e modo;
- `eval/results/<data>_<commit>.csv`, uma linha por pergunta e modo, sobre **exactamente as mesmas perguntas**;
- `eval/reports/latest.md`, o resumo legível.

Exemplo real de uma linha do JSON (modo `dense`, pergunta `exact-01`), copiado de `eval/results/20261121T071622Z_4de946e.json`. Mostram-se só os campos principais; o ficheiro tem também `claims`, `pipeline_ms`, `estimated_tokens` e os restantes:

```json
{
  "mode": "dense",
  "id": "exact-01",
  "category": "exact",
  "answer_status": "insufficient_evidence",
  "cited_keys": [],
  "leaks": [],
  "warnings": ["low_question_coverage"],
  "recall_at_5": 0.0,
  "reciprocal_rank": 0.16666666666666666,
  "citation_coverage": false,
  "false_abstention": true,
  "search_ms": 50.427
}
```

Esta pergunta tem resposta no corpus, mas o modo denso não trouxe nenhum chunk com os termos da pergunta. A porta de relevância (ver `07-verificacao-e-abstencao.md`) recusou, e a métrica regista a falsa abstenção. É um caso típico de falha que só se vê com medição.

## Como funciona por dentro

- **Chaves estáveis.** As perguntas referem secções por `<logical_id>#<secção>` (`politica-teletrabalho#2-dias-semanais-permitidos`), e não por ids aleatórios. A chave de cada chunk é calculada com a mesma função do corpus (`backend/app/ingestion/corpus.py:87`, `section_key`). É por isto que o validador do golden consegue dizer se uma chave existe.
- **Chamada em processo.** `evaluate_item` (`eval/run_eval.py:161`) chama `run_search` e `answer_from_hits` directamente, sem HTTP. Mede a pesquisa e a resposta, não a rede.
- **Fugas, por um caminho independente.** `find_leaks` (`eval/run_eval.py:140`) reavalia cada chunk devolvido com `can_read_document` sobre a linha do SQLite (tenant e grupos), e compara com `forbidden_chunk_keys` do golden set. Não confia na pesquisa para dizer se houve fuga.
- **Métricas puras.** `eval/metrics.py` tem as funções de cálculo, sem I/O: `recall_at_k` (linha 12), `reciprocal_rank` (21), `citation_precision` (34), `citation_coverage` (41), `percentile` (49, nearest-rank) e `is_correct_abstention` (74).
- **Agregação.** `aggregate` (`eval/run_eval.py:240`) calcula cada métrica sobre o subconjunto onde ela se aplica. Um valor sem casos aplicáveis aparece como `n/a`, e não como zero: uma categoria só de abstenção não tem recall.
- **Gate.** `main` (`eval/run_eval.py:436`) devolve `1` se houver qualquer fuga. Com fuga, o processo termina com código diferente de zero.

### Definições

| Métrica | Como se calcula | Aplica-se a |
|---|---|---|
| recall@5 | chaves relevantes nos 5 primeiros resultados / chaves relevantes | perguntas com resposta |
| MRR | média de 1/posição do primeiro relevante, nos 10 primeiros | perguntas com resposta |
| cobertura de citações | respostas que citam pelo menos uma chave relevante / respostas | perguntas com resposta |
| precisão de citações | citações com chave relevante / citações totais (agregado) | perguntas com resposta |
| abstenção correcta | `insufficient_evidence` / perguntas que devem ser recusadas | `missing` e `unauthorized` |
| falsa abstenção | recusas / perguntas com resposta | perguntas com resposta |
| fugas | chunks sem permissão ou com chave proibida | todas |
| p50/p95 | percentis por posição de ordem sobre chamadas em processo | todas |
| custo por pergunta | tokens estimados × preço por milhão / perguntas | todas (0 no mock) |

## Resultados

Execução de referência: commit `4de946e`, provider `mock`, embeddings `hash-fallback`, reranker desligado. Duas execuções independentes neste commit deram métricas de qualidade e resultados por pergunta **idênticos** (ficheiros `20261121T071558Z_4de946e.json` e `20261121T071622Z_4de946e.json`). Os tempos variam entre execuções.

| Modo | recall@5 | MRR | cobertura de citações | precisão de citações | abstenção correcta | falsa abstenção | fugas |
|---|---|---|---|---|---|---|---|
| dense | 0.720 | 0.594 | 58.0% | 58.9% | 92.0% | 34.0% | 0 |
| bm25 | 0.920 | 0.766 | 70.0% | 50.6% | 92.0% | 22.0% | 0 |
| hybrid | 0.810 | 0.694 | 64.0% | 50.0% | 92.0% | 22.0% | 0 |

Latência de pipeline (pesquisa e resposta, em processo, máquina local Windows sem GPU): p50 entre 5 e 17 ms e p95 entre 16 e 34 ms, conforme o modo. Estes valores não são de produção.

### O que os números dizem

- **Nenhuma fuga** em 75 perguntas e três modos. O gate passou. Isto não prova ausência de fugas; prova que as 75 perguntas não as provocaram. Os testes de `eval/tests/test_run_eval.py` provam que o gate falha quando há uma fuga.
- **BM25 tem o melhor recall neste setup, e o modo híbrido não ganha.** Isto é um resultado honesto e não o esperado para um sistema com embeddings semânticos. Os embeddings de fallback não são semânticos: só apanham sobreposição de termos. O modo denso perde para o BM25 precisamente por isso. Com `sentence-transformers` a comparação muda, e é `TODO: medir`.
- **A categoria `old_version` é a mais fraca** (recall@5 de 0.318 denso, 0.682 BM25, 0.409 híbrido). As perguntas pedem versões por ano ("a versão de 2023"), e o texto dos chunks não contém o ano. A pesquisa lexical não consegue separar as versões a partir da pergunta. A solução seria filtrar por metadados de versão, o que não está implementado. Fica como limitação registada.
- **A falsa abstenção é alta** (22% a 34%). Parte vem da porta de relevância: se o modo devolve chunks sem os termos da pergunta, o sistema recusa. É um trade-off explícito: prefere recusar a responder com fontes fracas. Mede-se aqui quanto custa essa prudência.
- **A abstenção correcta é 92%** nos três modos. As duas perguntas em falta são `missing-01` (estacionamento) e `missing-09` (presidente da Norte Compliance). Nos dois casos, os chunks recuperados partilham só termos genéricos com a pergunta ("política", "escritório", "consultores"), e a porta de cobertura conta esses termos como tanto como os específicos. Um peso por raridade (IDF) na cobertura é uma melhoria candidata, ainda não medida.
- **A precisão de citações fica entre 50% e 59%.** Metade ou mais das citações apontam para chunks que não são a chave relevante. Nos exemplos das perguntas de versão, as citações caem no preâmbulo do mesmo documento ou numa secção vizinha. Esta é a métrica mais útil para decidir melhorias de chunking e de seleção.

### O que não foi medido

O relatório lista explicitamente: qualidade de um LLM real, embeddings semânticos, efeito do reranker cross-encoder, custo com provider pago e latência em hardware de produção. Todos são `TODO: medir`.

## Porquê esta escolha

- **Métricas de recuperação antes de qualidade de resposta.** Recall e MRR são mensuráveis sem julgar prosa. Sem bons chunks recuperados, nenhuma geração salva a resposta.
- **Golden set com categorias.** Uma média única esconde o problema. `old_version` e `unauthorized` falham de maneiras diferentes e precisam de números separados.
- **Fugas como gate binário.** Uma taxa de fugas de 1% não é "quase bom". Um único caso é um incidente. Por isso o gate não tem limiar.
- **Números sem fonte não entram no documento.** Cada valor acima aponta para um ficheiro de resultados. Se o ficheiro mudar, o documento tem de mudar.
- **Determinismo.** Corrigimos um desempate de BM25 que dependia de um UUID aleatório. Duas execuções iguais dão resultados iguais, e a diferença entre modos passa a ser atribuível ao modo.

## Alternativas

- **LLM-as-judge para a qualidade das respostas.** Útil e caro. Não é independente do gerador se o juiz for o mesmo modelo, e não é determinístico. Fica como evolução medida.
- **nDCG com graus de relevância.** Mais fino que recall binário. O golden set só tem relevância binária; graduar exigiria anotação adicional.
- **Medir só em HTTP.** Mais realista, mais lento e mais difícil de repetir. Usamos a camada de serviço e reservamos HTTP para os testes da API.

## Como falha

| Caso | Teste |
|---|---|
| Recall com exemplo calculado à mão | `eval/tests/test_metrics.py::test_recall_at_5_counts_relevant_keys_in_the_first_five` |
| MRR com a primeira posição relevante | `test_reciprocal_rank_uses_the_first_relevant_position` |
| Percentil nearest-rank | `test_percentile_nearest_rank_on_known_values` |
| Métrica sem casos aplicáveis devolve `None` | `test_recall_is_not_applicable_without_relevant_keys` |
| Execução limpa: os três modos com as mesmas perguntas | `test_clean_run_passes_the_gate_and_covers_every_mode` |
| Relatório diz `provider: mock` e marca `TODO: medir` | `test_markdown_report_says_mock_and_marks_unmeasured_values` |
| Fuga artificial termina com código 1 | `test_artificial_authorization_leak_fails_the_gate` |
| Verificação de fuga independente da pesquisa | `test_leak_detection_is_independent_of_the_pipeline` |

Um teste de regressão não pode provar que o modelo real é bom. Prova que o pipeline não regrediu entre commits, e que os números publicados vêm da execução que os produziu.

## Perguntas de entrevista

**Qual é a métrica mais importante num RAG e porquê?**
Depende do risco. Para um escritório de advogados, a fuga de autorização é a única métrica sem limiar: um caso é um incidente. Entre as de qualidade, a precisão de citações diz se o sistema cita as fontes certas, o que é o que o utilizador verifica.

**O que é o MRR e quando o usas em vez do recall?**
O MRR premia quem põe o resultado relevante no topo. O recall@k diz se ele está lá. Um sistema que tem a fonte em 5.º lugar tem recall@5 bom e MRR fraco, e isso importa se a interface mostra só o primeiro resultado.

**Porque é que o gate de fugas não tem um limiar?**
Porque o limiar seria uma decisão sobre quantas fugas são aceitáveis, e a resposta é zero. Um limiar de 1% aceitaria uma fuga em cem perguntas, e cada uma pode ser um documento confidencial.

**Como sabes que a verificação de fuga não é circular?**
A pesquisa decide o que devolver; a verificação de fuga reavalia cada chunk devolvido com a política sobre a linha do SQLite e compara com a lista de chaves proibidas escrita à mão no golden set. Se a pesquisa tiver um bug, a verificação não herda o bug.

**Porque é que o BM25 ganha ao modo híbrido neste resultado?**
Porque o embedding de fallback não é semântico. O denso só apanha sobreposição de termos, e a fusão RRF junta um sinal fraco ao BM25. Com um embedding semântico a comparação muda; por isso o resultado é apresentado como específico desta configuração.

**Porque é que a falsa abstenção é alta no modo denso?**
Porque a porta de relevância usa cobertura lexical dos chunks recuperados. Se o denso devolve chunks sem os termos da pergunta, o sistema recusa. É uma escolha de prudência, e a métrica existe para mostrar o custo dela.

**Como garantes que um número do README é real?**
Cada valor está num ficheiro de resultados com commit, data, SHA-256 do golden set e configuração. Duas execuções no mesmo commit dão os mesmos valores de qualidade, o que testámos. Se o código mudar, uma nova execução gera um novo ficheiro.

**O que é que a tua avaliação não mede?**
A qualidade de um modelo de linguagem real, a de embeddings semânticos, o efeito do reranker, o custo de um provider pago e a latência de produção. Estão no relatório como `TODO: medir`.
