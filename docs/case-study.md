# Estudo de caso: GroundVault

## O problema

Um escritório de advogados e uma equipa de compliance perdem horas a procurar em políticas, regulamentos e pareceres. Há várias versões do mesmo documento, e nem todas as equipas podem ver tudo. Um chatbot genérico inventa respostas e pode mostrar um documento a quem não o devia ver.

## O que foi construído

- Ingestão de PDF com texto, TXT e Markdown, com versões, deduplicação e eliminação idempotente.
- Pesquisa `dense`, `bm25` e `hybrid` (RRF), com autorização por tenant e grupo antes de qualquer texto chegar ao modelo.
- Resposta com afirmações e citações, verificador lexical e numérico, abstenção explícita e deteção de instruções embutidas.
- API com login demo, operação (logs JSON com redacção, `/metrics`, `/health`), avaliação reproduzível com gate de fugas.
- Interface Next.js com login por persona, documentos por papel, perguntas com citações e comparador de modos.
- Documentação de aprendizagem por etapa, revisão de segurança e CI.

## O que foi medido

Execução de referência: commit `4de946e`, 75 perguntas, três modos, provider simulado, embeddings de fallback.

| Modo | recall@5 | MRR | abstenção correcta | fugas |
|---|---|---|---|---|
| dense | 0.720 | 0.594 | 92.0% | 0 |
| bm25 | 0.920 | 0.766 | 92.0% | 0 |
| hybrid | 0.810 | 0.694 | 92.0% | 0 |

Duas execuções independentes neste commit deram métricas idênticas. Latência em processo, máquina local Windows sem GPU: p50 entre 5 e 17 ms, p95 entre 16 e 34 ms.

## Verificação local em 2026-12-07

Uma nova execução de `python eval/run_eval.py` concluiu **75 perguntas × 3 modos**, com **0 fugas de autorização** no corpus sintético. O relatório está em [`eval/reports/verification-2026-12-07.md`](../eval/reports/verification-2026-12-07.md). O BM25 manteve recall@5 de 0,920; a precisão das citações foi 50,6% nesse modo. Esta execução usa provider extractivo simulado, embeddings `hash-fallback` e árvore local com alterações não commitadas. O workflow de CI foi reposto localmente, sem execução remota confirmada.

## O que não foi medido

- Qualidade de um LLM real: `TODO: medir`.
- Embeddings semânticos (`sentence-transformers`): `TODO: medir`. Com o fallback, o modo denso perde para o BM25, e o resultado não se aplica a embeddings semânticos.
- Efeito do reranker cross-encoder: `TODO: medir`.
- Custo com um provider pago: `TODO: medir`.
- Latência de produção: `TODO: medir`.

## O que correu mal, e o que se aprendeu

- **A avaliação não era reproduzível.** Um desempate de BM25 dependia de UUIDs aleatórios. Corrigido com ordem estável; duas execuções passaram a coincidir.
- **A abstenção só pelo modelo não bastava.** O provider simulado respondia a "dias de férias de sócios" com frases verdadeiras sobre férias. A porta de cobertura lexical resolveu o caso, com custo em falsa abstenção (22% a 34%).
- **O verificador ver afirmação contra chunk, não contra pergunta.** Por isso a porta de relevância existe.
- **Versões por ano não se separam lexicalmente.** As perguntas sobre "a versão de 2023" falham porque o texto dos chunks não contém o ano. Recall@5 da categoria `old_version`: 0.318 denso, 0.682 BM25, 0.409 híbrido.
- **Falha intermitente do Chroma** observada uma vez numa execução da avaliação; não foi reproduzida nas repetições seguintes (ver `docs/security-review.md`, achado 18).
- **Dois loggers escapavam à redacção** nos módulos de recuperação. Corrigido, com teste.
- **Um dado de API não tratado como string** derrubaria a página. O frontend converte todos os valores com `String(x ?? '')` e tem uma fronteira de erro por página.

## Limites

- Tudo corre num processo: Chroma local e SQLite.
- Login demo, sem SSO. Token em `sessionStorage`.
- Sem limitação de taxa em `/ask`.
- Docker: `docker compose up --build` verificado em 2026-11-27 (backend healthy, frontend servido).
- A revisão de segurança é do próprio autor, não de terceiros.

## Próximos passos, por ordem de valor

1. Medir com um modelo de embeddings semântico e com o reranker, e comparar com o fallback.
2. Peso por raridade (IDF) na porta de relevância, para reduzir a falsa abstenção de termos genéricos.
3. Filtro por metadados de versão (ano, estado) para as perguntas de versão.
4. Testar Docker e a configuração de `BACKEND_URL` no build.
5. Cookie `HttpOnly` no lugar de `sessionStorage`, e limitação de taxa.
