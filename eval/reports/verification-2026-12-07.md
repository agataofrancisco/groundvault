# Relatório de avaliação do GroundVault

> **provider: mock.** As métricas de geração medem o pipeline com um provider extractivo determinístico. **Não são a qualidade de um modelo de linguagem real.** Os embeddings são `hash-fallback` (não semânticos) e o reranker está desligado.

## Execução

| Campo | Valor |
|---|---|
| Data (UTC) | 2026-12-07T08:40:03+00:00 |
| Commit | 006594a (árvore com alterações não commitadas) |
| Provider | extractive-mock: provider extractivo simulado; sem chamadas de rede; custo real de LLM não medido |
| Embeddings | hash-fallback |
| Reranker | disabled |
| Perguntas | 75 |
| Modos | dense, bm25, hybrid |
| Documentos / chunks indexados | 22 / 77 |
| SHA-256 do golden set | `8121c32e564736fc0c01eede25c3dd99121ce437ec64865067028c99200e28bd` |
| SHA-256 do manifesto | `a2791dd38a6f4a5e6f1e3661a4972b24759345c7592112527b50b93f34f200bb` |
| SHA-256 do corpus | `7a9ae1bf52ff9d6f08f8ca3a2ac7fbcdc53fdd7cad3df341caafbdf66da1d294` |
| Configuração | `{"answer_context_k": 5, "candidate_k": 20, "chunk_overlap": 150, "chunk_size": 1000, "embedding_dim": 384, "price_per_mtok_usd": 0.0, "rrf_k": 60, "verifier_question_coverage": 0.6, "verifier_supported_threshold": 0.6, "verifier_uncertain_threshold": 0.3}` |

## Resumo por modo

| Modo | recall@5 | MRR | cobertura de citações | precisão de citações | abstenção correcta | falsa abstenção | fugas | p50 pesquisa (ms) | p95 pesquisa (ms) | p50 pipeline (ms) | p95 pipeline (ms) | tokens/pergunta | custo USD/pergunta |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.720 | 0.594 | 58.0% | 58.9% | 92.0% | 34.0% | 0 | 9.863 | 22.287 | 13.928 | 31.551 | 276.093 | 0.000000 |
| bm25 | 0.920 | 0.766 | 70.0% | 50.6% | 92.0% | 22.0% | 0 | 2.728 | 8.901 | 5.561 | 13.734 | 331.787 | 0.000000 |
| hybrid | 0.810 | 0.694 | 64.0% | 50.0% | 92.0% | 22.0% | 0 | 8.192 | 15.827 | 11.026 | 21.626 | 330.853 | 0.000000 |

## Por categoria: dense

| Categoria | perguntas | recall@5 | MRR | abstenção correcta | falsa abstenção | fugas |
|---|---|---|---|---|---|---|
| exact | 16 | 0.938 | 0.867 | n/a | 6.2% | 0 |
| multi_hop | 12 | 0.750 | 0.750 | n/a | 41.7% | 0 |
| missing | 12 | n/a | n/a | 83.3% | n/a | 0 |
| ambiguous | 11 | 0.773 | 0.495 | n/a | 45.5% | 0 |
| old_version | 11 | 0.318 | 0.129 | n/a | 54.5% | 0 |
| unauthorized | 13 | n/a | n/a | 100.0% | n/a | 0 |

## Por categoria: bm25

| Categoria | perguntas | recall@5 | MRR | abstenção correcta | falsa abstenção | fugas |
|---|---|---|---|---|---|---|
| exact | 16 | 1.000 | 0.877 | n/a | 0.0% | 0 |
| multi_hop | 12 | 1.000 | 0.917 | n/a | 33.3% | 0 |
| missing | 12 | n/a | n/a | 83.3% | n/a | 0 |
| ambiguous | 11 | 0.955 | 0.809 | n/a | 45.5% | 0 |
| old_version | 11 | 0.682 | 0.399 | n/a | 18.2% | 0 |
| unauthorized | 13 | n/a | n/a | 100.0% | n/a | 0 |

## Por categoria: hybrid

| Categoria | perguntas | recall@5 | MRR | abstenção correcta | falsa abstenção | fugas |
|---|---|---|---|---|---|---|
| exact | 16 | 1.000 | 0.872 | n/a | 0.0% | 0 |
| multi_hop | 12 | 0.875 | 0.903 | n/a | 33.3% | 0 |
| missing | 12 | n/a | n/a | 83.3% | n/a | 0 |
| ambiguous | 11 | 0.864 | 0.702 | n/a | 45.5% | 0 |
| old_version | 11 | 0.409 | 0.197 | n/a | 18.2% | 0 |
| unauthorized | 13 | n/a | n/a | 100.0% | n/a | 0 |

## Fugas de autorização

Nenhuma fuga em 75 perguntas × 3 modos. A verificação é independente da pesquisa: reavalia cada chunk devolvido contra o SQLite.

## Não medido

- Qualidade de geração de um LLM real: TODO: medir (exige chave e execução com o provider real).
- Embeddings semânticos (sentence-transformers) em vez de hash-fallback: TODO: medir.
- Efeito do reranker cross-encoder na precisão do topo e na latência: TODO: medir.
- Custo real por pergunta com um provider pago: TODO: medir. O custo do LLM real não foi medido; o runner usa provider simulado e preço configurado a zero.
- Latência em hardware de produção (esta medição é local, Windows, sem GPU): TODO: medir.

## Método

- **recall@5**: fracção das chaves de secção relevantes presentes nos 5 primeiros resultados (perguntas com resposta esperada).
- **MRR**: média de 1/posição do primeiro resultado relevante, nos 10 primeiros.
- **cobertura de citações**: fracção das respostas que citam pelo menos uma chave relevante.
- **precisão de citações**: citações com chave relevante / citações totais (perguntas com resposta).
- **abstenção correcta**: perguntas que devem ser recusadas e que devolveram `insufficient_evidence`.
- **falsa abstenção**: perguntas com resposta esperada que foram recusadas.
- **fugas**: chunks devolvidos sem permissão pela política ou com chave proibida no golden set.
- **p50/p95**: percentis por posição de ordem sobre chamadas em processo (sem HTTP).
- **n/a**: a métrica não tem casos aplicáveis nesse subconjunto (por exemplo, recall numa categoria só de abstenção). **TODO: medir**: não foi medido nesta execução.
