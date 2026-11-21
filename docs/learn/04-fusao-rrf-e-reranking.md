# 04 · Fusão RRF e reranking

## O problema

Temos duas listas de candidatos: uma densa (por significado) e uma lexical (BM25). Têm escalas diferentes. O cosseno anda entre −1 e 1 e o BM25 pode ir a 5 ou mais, sem limite fixo. Somar os scores directamente dá mais peso ao método cujos números são maiores, e normalizar os scores (min-max, z-score) é frágil: depende do conjunto de candidatos de cada pergunta.

Queremos uma forma de combinar as duas listas que use **só a posição** de cada chunk em cada lista, e que dê vantagem a chunks que os dois métodos consideram relevantes.

Depois da fusão, um reranker (cross-encoder) pode reordenar o topo com mais precisão, ao custo de latência. Este documento cobre as duas etapas.

## O que entra e o que sai

**Entra:** duas listas ordenadas de `chunk_id` (uma por método) e a constante `k` (`RRF_K`, por omissão 60).

**Sai:** uma lista de pares `(chunk_id, score)` ordenada por score decrescente, sem duplicados (`backend/app/retrieval/fusion.py:25`).

No `POST /search`, depois da fusão há o reranking opcional, e o resultado traz `reranked` e `warnings`.

Saída real, `ana@vm`, `mode: hybrid`, pergunta `teletrabalho dias por semana`:

```text
[ana@vm] 'teletrabalho dias por semana' mode=hybrid reranked=False warnings=['reranker_unavailable']
   1. Política de Teletrabalho | 2. Dias semanais e acordo individual | v2 indexed | score=0.032522
   2. Tabela de Retribuições 2026 | 1. Escalões | v1 indexed | score=0.031778
   3. Regulamento de Férias | 1. Duração | v1 indexed | score=0.031498
   4. Política de Teletrabalho | 1. Âmbito | v2 indexed | score=0.031054
```

O primeiro chunk está em segundo lugar no denso (posição 2) e em primeiro no BM25 (posição 1). O score `0,032522` é exactamente `1/(60+2) + 1/(60+1)`, o que confirma a fórmula com dados reais. Não há reranker em demo, por isso `reranked` é `false` e o aviso `reranker_unavailable` aparece.

## A fórmula, com um exemplo calculado à mão

```text
RRF(d) = Σ_m  1 / (k + posição_m(d))         posições começam em 1, k = 60
```

Exemplo, com `k = 60`:

- denso: `[A, B, C]`
- BM25: `[B, D, A]`

| chunk | denso | BM25 | cálculo | score |
|---|---|---|---|---|
| A | 1 | 3 | 1/61 + 1/63 | 0,032266 |
| B | 2 | 1 | 1/62 + 1/61 | **0,032522** |
| D | — | 2 | 1/62 | 0,016129 |
| C | 3 | — | 1/63 | 0,015873 |

Ordem final: **B, A, D, C**. B ganha porque aparece bem colocado nos dois métodos, mesmo sem ser o primeiro em nenhum. Este exemplo é o teste `test_hand_computed_rrf_example_k60` (`backend/tests/test_fusion.py`), que compara os valores com `pytest.approx`.

## Como funciona por dentro

1. **Candidatos por método** (`run_search`, `backend/app/retrieval/search.py:49`). Cada método devolve `pool = max(CANDIDATE_K, top_k)` chunks. Por omissão `CANDIDATE_K = 20`, e `top_k` pode ir até 50.
2. **Revalidação** (`search.py:69` a `:73`). Os dois conjuntos passam por `allowed_chunk_ids`, que confirma no SQLite que o utilizador pode ler cada chunk. A fusão só recebe chunks autorizados.
3. **Fusão** (`rrf_scores`, `fusion.py:11`). Para cada ranking, cada chunk conta uma vez (um duplicado dentro do mesmo ranking é ignorado, `fusion.py:18`). Os scores somam-se entre rankings. Chunks com o mesmo score mantêm a ordem em que foram vistos pela primeira vez, porque o `sorted` do Python é estável.
4. **Modos** (`_rank`, `search.py:119`). `dense` e `bm25` usam o ranking do seu método, com o score original (cosseno ou BM25). `hybrid` usa a fusão, e o score passa a ser o RRF. Por isso os scores de `hybrid` (≈0,03) não são comparáveis com os de outros modos.
5. **Reranking opcional** (`_apply_reranker`, `search.py:134`).
   - Sem reranker configurado (`RERANKER_BACKEND=none`): `reranked: false`, sem aviso.
   - Configurado mas indisponível (o extra `[ml]` não está instalado, caso de demo): `reranked: false` com `reranker_unavailable`. Não é erro.
   - Activo: pontua cada par `(pergunta, texto)` dos candidatos do pool, reordena por essa pontuação e marca `reranked: true`. Se o reranker levantar uma excepção, a ordem de fusão mantém-se e aparece `reranker_failed`. Um reranker que falha não derruba a pesquisa.
6. **Corte** (`search.py:80`). Só depois do reranking se corta para `top_k`. Assim o reranker vê o pool inteiro e não só os `top_k` finais.
7. **Excerto** (`_excerpt`, `search.py:170`). Colapsa espaços e limita a 280 caracteres. Não altera o texto guardado.

## Porquê esta escolha

- **RRF em vez de soma ponderada.** Não exige normalização. Um método com scores grandes não domina por escala. O único parâmetro é `k`, e `k = 60` é o valor usado no artigo original (Cormack, Clarke e Buettcher, 2009). Não o ajustámos, porque a avaliação (grupo 8) é que deve decidir.
- **Pool maior do que `top_k`.** Dá ao reranker e à fusão mais candidatos para escolher, sem custo grande, porque os candidatos já estão em memória.
- **Reranking só sobre o que já está autorizado.** Um cross-encoder recebe o texto. Se recebesse candidatos não autorizados, o modelo veria conteúdo proibido. Por isso o reranking vem depois da revalidação, como exige a especificação.
- **Falha do reranker não é erro.** Uma pesquisa com resultados sem reranking é melhor do que nenhuma. O aviso mostra que a qualidade está reduzida.

## Alternativas

- **Soma de scores normalizados.** Frágil: a normalização depende dos candidatos de cada pergunta.
- **Borda count.** Também usa só posições, mas dá pontos lineares à posição. O RRF penaliza mais os primeiros lugares que os últimos, o que costuma ser mais útil.
- **Fusão aprendida** (um modelo que combina os scores). Melhor com dados rotulados, mas exige um conjunto de treino. Fica como evolução depois da avaliação.
- **Só reranking, sem fusão.** Exige que o primeiro estágio tenha bom recall. Com um embedding de fallback, o recall do denso é fraco, por isso a fusão protege o resultado.
- **Cross-encoder em vez de bi-encoder para tudo.** Mais preciso, mas lento: pontua cada par pergunta-texto. Por isso só se aplica ao pool pequeno.

## Como falha

| Situação | Comportamento | Teste |
|---|---|---|
| Chunk em ambos os métodos aparece uma vez | sem duplicados | `test_chunk_found_by_both_methods_is_listed_once` |
| Chunk em ambos outranca um só num método | soma de duas parcelas | `test_chunk_found_by_both_methods_outranks_single_method_at_same_position` |
| Duplicado dentro de um ranking | conta uma vez | `test_duplicate_inside_one_ranking_counts_once` |
| Posições começam em 1 | 1/(k+1), não 1/k | `test_positions_start_at_one` |
| `k` inválido | erro explícito | `test_k_must_be_positive` |
| Listas vazias | resultado vazio | `test_empty_rankings_give_empty_fusion` |
| Reranker desactivado | `reranked: false`, sem aviso | `test_reranker_is_none_when_backend_is_disabled` |
| Extra `[ml]` ausente | `reranked: false` + `reranker_unavailable` | `test_reranker_is_none_when_extra_is_missing` e `test_reranker_absence_is_reported_as_warning_not_error` |
| Reranker activo reordena | `reranked: true` e ordem do reranker | `test_active_reranker_reorders_and_is_reported` |
| Reranker lança excepção | ordem de fusão, `reranker_failed` | `test_failing_reranker_keeps_fusion_order_and_warns` |
| Utilizador sem grupo | lista vazia, nem no reranker | `test_pipeline_never_returns_a_chunk_without_an_authorized_group` |

**Limitação conhecida.** O reranker real (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, candidato) não foi instalado nem medido. Não temos números de latência nem de ganho de qualidade. Ficam como `TODO: medir`. O comportamento está coberto com um reranker falso.

## Perguntas de entrevista

**Porque é que o RRF usa posições e não scores?**
Porque os scores de métodos diferentes não estão na mesma escala. As posições estão sempre na mesma escala (1, 2, 3...), e a fórmula `1/(k+posição)` transforma-as num peso decrescente.

**O que faz o parâmetro k?**
Controla quanto os primeiros lugares dominam. Com `k` pequeno, o primeiro lugar pesa muito mais do que o segundo. Com `k` grande, a diferença entre posições fica suave. `k = 60` é o valor do artigo original.

**Porque é que um chunk em dois rankings ganha, mesmo sem estar em primeiro em nenhum?**
Porque a soma de dois termos positivos é maior do que um só termo, desde que as posições sejam semelhantes. O exemplo calculado: B está em 2 e 1 e tem 0,032522, A em 1 e 3 tem 0,032266.

**Porque é que o reranking vem depois da revalidação de permissões?**
Porque o cross-encoder recebe o texto, e qualquer texto que receba pode influenciar a resposta. Se a autorização fosse aplicada depois, o modelo teria visto conteúdo proibido.

**Quando é que não vale a pena um reranker?**
Quando a latência é mais importante do que a precisão do topo, ou quando o primeiro estágio já tem bom recall e boa ordenação. Só se justifica com medição: a avaliação do grupo 8 é que decide.
