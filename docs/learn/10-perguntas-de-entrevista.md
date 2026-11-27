# 10 · Perguntas de entrevista

Cada resposta é curta e aponta para o ficheiro de aprendizagem e para o código. Se o código mudar, a resposta tem de mudar.

## Arquitetura e dados

**1. Porque é que a autorização vem antes do modelo?**
Porque o modelo pode citar ou resumir tudo o que recebe. Se o texto nunca chega ao prompt, não há forma de o expor, nem com injeção. → `05-autorizacao.md`, `backend/app/retrieval/search.py`.

**2. Porque é que o SQLite é a fonte de verdade e os índices são derivados?**
Para que apagar e reindexar seja idempotente. Reconstruímos o Chroma e o BM25 a partir dos chunks. → `01-ingestao-e-chunking.md`, `backend/app/store/`.

**3. Porque é que não usaste LangChain?**
Porque esconde o pipeline, e o objetivo é explicá-lo. Escrevemos o chunking, a fusão e o verificador; usamos bibliotecas só onde reimplementar não ensinaria nada. → `00-visao-geral.md`.

**4. O que é que um tenant e um grupo significam aqui?**
Tenant é o cliente (escritório). Grupo é a equipa dentro do cliente. Ler conteúdo exige o mesmo tenant e um grupo em comum. → `05-autorizacao.md`, `backend/app/auth/policy.py`.

**5. Porque é que o papel admin não dá acesso ao conteúdo?**
Porque um administrador de um cliente não deve ler documentos de uma equipa a que não pertence. O papel dá gestão, não leitura. → `backend/app/auth/policy.py`, teste `test_admin_without_the_group_gets_no_content`.

**6. Porque é que a resposta 404 e não 403 quando o documento é de outro tenant?**
Um 403 confirmaria que o documento existe. Um 404 não revela nada. → `05-autorizacao.md`, `backend/app/api/documents.py`.

**7. O que é o side channel do IDF?**
Se o BM25 fosse global e filtrado depois, as estatísticas (quantos documentos contêm um termo) dependeriam de documentos proibidos. Por isso o índice é construído por permissão. → `03-bm25.md`, `backend/app/retrieval/bm25.py`.

## Pesquisa

**8. O que faz a fusão RRF e porque não somar scores?**
Combina posições: cada candidato ganha 1/(k+posição) em cada lista. Scores de BM25 e de cosseno não estão na mesma escala, e normalizá-los é frágil. → `04-fusao-rrf-e-reranking.md`, `backend/app/retrieval/fusion.py`.

**9. Porque é que o reranker só reordena candidatos já autorizados?**
Porque é mais caro e recebe texto. Se recebesse candidatos não autorizados, a fuga aconteceria antes da revalidação. → `04-fusao-rrf-e-reranking.md`, `backend/app/retrieval/search.py`.

**10. O que faz o embedding de fallback e porque não é semântico?**
Feature hashing: cada token cai num índice fixo com sinal. Só apanha sobreposição de termos. Serve para testes reproduzíveis; o relatório marca `hash-fallback`. → `02-embeddings-e-chroma.md`, `backend/app/retrieval/embeddings.py`.

**11. Porque é que o BM25 ganhou ao híbrido na avaliação?**
Porque o embedding de fallback não é semântico, e a fusão junta um sinal fraco ao BM25. Com um embedding semântico, a comparação muda: é `TODO: medir`. → `09-avaliacao-e-metricas.md`.

**12. O que é o chunking estrutural e porque guardas offsets?**
Dividimos por títulos e secções, com fallback por parágrafos. Os offsets permitem mostrar exatamente de onde veio cada excerto. → `01-ingestao-e-chunking.md`, `backend/app/ingestion/chunking.py`.

## Geração e verificação

**13. Como é que impedes o modelo de inventar uma citação?**
Só aceitamos ids dos chunks enviados nesse pedido. Um id inventado torna a afirmação `unsupported` com `invented_citation`. → `07-verificacao-e-abstencao.md`, `backend/app/answering/verifier.py`.

**14. Porque é que o verificador não é outro LLM?**
Um juiz LLM tem os mesmos pontos cegos do gerador, não é repetível e custa mais. Usamos regras que se podem auditar. → `07-verificacao-e-abstencao.md`.

**15. Porque é que verificas números separadamente?**
Porque "15" e "30" partilham quase todos os termos. Num documento jurídico, o número errado é o erro mais caro. → `verifier.py`, `text.py` (`numbers`).

**16. Como funciona a porta de relevância?**
Antes de chamar o modelo, medimos a fração dos termos da pergunta que existem nos chunks recuperados. Abaixo de 0.6, abstenção. Sem ela, o verificador aprovaria frases verdadeiras sobre outro assunto. → `verifier.py` (`question_coverage`).

**17. O que acontece quando o modelo devolve JSON inválido?**
Abstenção com o aviso `invalid_model_output`. Nunca devolvemos uma resposta que não passou pelo parsing. → `schema.py`, `service.py`, teste `test_invalid_json_from_model_becomes_abstention_with_warning`.

**18. Que erros são repetidos, e porquê só esses?**
Só 429, 5xx e timeouts, no máximo duas vezes. Um 400 repetido é o mesmo pedido inválido com mais custo. → `providers.py`, testes com servidor HTTP falso.

**19. Porque é que o erro de provider devolve 503 e não uma resposta parcial?**
Porque não podemos dizer que a resposta foi verificada se o modelo não respondeu. O 503 indica que os chunks foram recuperados e a geração falhou. → `errors.py` (`LlmUnavailableError`), `api/ask.py`.

**20. Porque é que a mensagem de abstenção é sempre a mesma?**
Uma mensagem diferente para "não existe" e "não tem acesso" revelaria que o documento existe. → `service.py`, `MESSAGE_INSUFFICIENT`.

## Segurança e injeção

**21. Como se defende um RAG de prompt injection?**
Com camadas: autorização antes do modelo, delimitação e escape dos documentos, verificação das afirmações. A deteção por regex só observa. → `08-prompt-injection.md`.

**22. Porque é que a deteção por regex não é a protecção principal?**
Porque é fácil de contornar com uma reformulação. A defesa tem de funcionar quando o ataque passa. → `08-prompt-injection.md`, `backend/app/answering/injection.py`.

**23. Porque é que o escape do texto dos documentos importa?**
Sem escape, um documento com `</document>` pode fechar a delimitação. `html.escape` mantém o texto como texto. → `backend/app/answering/prompt.py`.

**24. Quais são as limitações de segurança conhecidas?**
Token em `sessionStorage`, sem limitação de taxa, sem revogação de tokens, PDF sem isolamento de processo. Estão em `docs/security-review.md` com o estado de cada uma.

**25. O que fizeste na revisão de segurança que mudou o código?**
Corrigi dois loggers que contornavam a redacção e desliguei `/docs` e `/openapi.json` fora do modo demo. Ambos têm testes de regressão em `backend/tests/test_security.py`.

## Operação e avaliação

**26. Que métricas recolhes e porquê estas?**
Contadores de pedidos, respostas por estado, abstenções, afirmações por suporte e latência por etapa. A pergunta nunca entra nas métricas. → `backend/app/operations/metrics.py`, teste `test_metrics_never_contain_question_text`.

**27. Porque é que os logs não contêm a pergunta?**
Porque a pergunta pode conter dados pessoais ou confidenciais do cliente. O formatador também remove campos com nomes sensíveis e padrões de segredos. → `backend/app/operations/logging.py`, `test_ask_logs_have_request_id_and_never_the_question`.

**28. Como garantes que um número do README é real?**
Cada valor está num ficheiro de resultados com commit, SHA-256 do golden set e configuração. Duas execuções no mesmo commit deram resultados iguais. → `eval/results/`, `09-avaliacao-e-metricas.md`.

**29. Qual é a métrica mais importante e porquê?**
As fugas de autorização. Não têm limiar: um caso é um incidente. O gate termina a avaliação com código 1. → `eval/run_eval.py` (`main`).

**30. O que é que a tua avaliação não mede?**
Qualidade de um LLM real, embeddings semânticos, reranker, custo pago e latência de produção. Estão no relatório como `TODO: medir`.

**31. Porque é que a avaliação chama o serviço em processo e não por HTTP?**
Por velocidade e determinismo. A camada de HTTP é testada à parte. → `eval/run_eval.py` (`evaluate_item`).

**32. Como tornaste a avaliação reproduzível?**
Ordem estável no índice BM25 (antes dependia de UUIDs aleatórios). → `backend/app/store/repository.py`, decisão D9 em `docs/decisions.md`.

## Engenharia e entrega

**33. Porque é que o frontend fala com `/api` e não diretamente com o backend?**
Para evitar CORS e manter `BACKEND_URL` fora do bundle. O Next reencaminha as chamadas. → `frontend/next.config.mjs`.

**34. Porque é que `BACKEND_URL` tem de ser passado no build no Docker?**
Porque o Next grava os rewrites no build. Em execução, a variável sozinha não muda o destino. → `frontend/Dockerfile`, decisão D10.

**35. Como validas que o bundle não tem segredos?**
Pesquisa por `LLM_API_KEY`, `BACKEND_URL` e padrões `sk-` em `.next/static`, localmente, depois de `npm run build`. Sem resultados. (O passo equivalente do CI foi removido com o workflow em 2026-11-27.)

**36. Porque é que o Docker não está testado e como o assinalas?**
Porque o Docker não está instalado nesta máquina. Os ficheiros têm o aviso "NÃO TESTADO LOCALMENTE" e o README repete-o. → `docker-compose.yml`, `README.md`.

**37. Porque é que o frontend trata cada valor da API com `String(x ?? '')`?**
Porque um campo ausente ou com outro tipo faria rebentar um método de string e a página inteira. A fronteira de erro isola o que sobra. → `frontend/lib/text.js`, `frontend/components/ErrorBoundary.js`.

**38. O que faz o e2e e o que não faz?**
Seed, login, pergunta com duas fontes, pergunta sem resposta, tentativa cross-group, eliminação e reindexação, com a aplicação real e o corpus demo. Não testa o browser nem o modelo real. → `backend/tests/test_e2e.py`.

**39. Qual é o risco de disponibilidade mais sério que encontraste?**
Um erro intermitente do Chroma (`hnsw segment reader: Nothing found on disk`) numa execução da avaliação. Não foi reproduzido, mas afetaria `/search` e `/ask`. → `docs/security-review.md`, achado 18.

**40. O que farias a seguir para produção?**
Cookie `HttpOnly` com CSRF, limitação de taxa e quota por tenant, medição com embeddings semânticos e reranker, filtro por metadados de versão, e Docker testado. → `docs/case-study.md`, secção "Próximos passos".
