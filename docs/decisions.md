# Decisões

Cada decisão tem o motivo, a alternativa que não foi escolhida e onde está no código. As decisões de desenho originais estão em `openspec/changes/bootstrap-groundvault-rag/design.md`; aqui ficam as que surgiram durante a implementação.

## D1 · Monólito modular em FastAPI, sem LangChain

**Escolha:** pacotes `ingestion`, `retrieval`, `answering`, `auth`, `store`, `api`, cada um com funções pequenas e testáveis.
**Porquê:** o objetivo é explicar cada etapa numa entrevista. Um framework de RAG esconde exatamente o que se quer mostrar.
**Alternativa rejeitada:** LangChain/LlamaIndex, por esconderem o pipeline; microserviços, por complexidade operacional sem ganho nesta escala.

## D2 · SQLite como fonte de verdade, índices derivados

**Escolha:** documentos e chunks em SQLite; Chroma e BM25 são reconstruíveis.
**Porquê:** apagar e reindexar fica idempotente. Não depende de BM25 nativo de uma versão específica do Chroma.
**Alternativa rejeitada:** Postgres com pgvector (exige servidor, e não há Docker local).

## D3 · Autorização antes do modelo, e revalidação depois da pesquisa

**Escolha:** o filtro do Chroma inclui tenant e grupos; cada candidato é revalidado contra o SQLite antes da fusão. O BM25 é construído por `(tenant, grupos)`, não global com pós-filtro.
**Porquê:** um índice global com pós-filtro vaza informação pelo IDF: as estatísticas dependem de documentos que o utilizador não pode ver.
**Código:** `backend/app/retrieval/access.py`, `backend/app/retrieval/bm25.py`.

## D4 · Papel admin não dá acesso ao conteúdo

**Escolha:** ler conteúdo exige partilhar um grupo com o documento. O papel admin só dá gestão (carregar, eliminar, metadados).
**Porquê:** um administrador de um cliente não deve ler documentos de outro grupo do mesmo cliente.
**Código:** `backend/app/auth/policy.py`. Teste: `test_admin_without_the_group_gets_no_content`.

## D5 · Abstenção por três portas, e não só pelo modelo

**Escolha:** (1) sem chunks autorizados; (2) cobertura lexical da pergunta abaixo de 0.6, antes de chamar o modelo; (3) nenhuma afirmação `supported` depois da verificação.
**Porquê:** o verificador compara afirmação com chunk, não com a pergunta. Sem a porta 2, o provider simulado responderia com frases verdadeiras sobre outro assunto.
**Custo medido:** falsa abstenção de 22% (BM25 e híbrido) e 34% (denso). Ver `docs/learn/09`.

## D6 · Verificador lexical e determinístico

**Escolha:** números, negação e sobreposição de termos. Limiares 0.6 e 0.3, configuráveis.
**Alternativa rejeitada:** LLM como juiz (caro, não repetível, mesmos pontos cegos do gerador). NLI fica como evolução medida.

## D7 · Provider simulado extractivo para a avaliação

**Escolha:** o provider de demo escolhe frases literais dos chunks e cita-as.
**Porquê:** testes e avaliação reproduzíveis, sem custo nem rede. As métricas de geração são marcadas `provider: mock`.
**Limitação assumida:** títulos com pontuação viram afirmações de baixo valor.

## D8 · Gate de fugas sem limiar

**Escolha:** qualquer fuga torna o processo de avaliação terminado com código 1.
**Porquê:** não existe taxa aceitável de exposição de um documento confidencial. A verificação reavalia a política sobre o SQLite, independente da pesquisa.
**Código:** `eval/run_eval.py` (`find_leaks`, `main`). Teste: `test_artificial_authorization_leak_fails_the_gate`.

## D9 · Ordem estável para desempates de BM25

**Escolha:** `ORDER BY d.logical_id, d.version, c.ordinal` na construção do índice (antes era `document_id`, um UUID aleatório).
**Porquê:** com empates de score, a ordem dependia de UUIDs e a avaliação não era reproduzível. Duas execuções no mesmo commit passaram a dar resultados idênticos.
**Código:** `backend/app/store/repository.py`.

## D10 · Frontend com reencaminhamento `/api`, sem CORS

**Escolha:** o Next.js reencaminha `/api/*` para o backend (`next.config.mjs`).
**Porquê:** o browser só fala com um origem; a API não precisa de CORS; `BACKEND_URL` fica no servidor.
**Limitação:** os rewrites são gravados no build. Em Docker, `BACKEND_URL` tem de ser passado como argumento de build.

## D11 · Sessão do frontend em `sessionStorage`

**Escolha:** token no `sessionStorage` do separador.
**Porquê:** é um demo sem SSO. **Solução de produção:** cookie `HttpOnly`, com proteção CSRF. Ver `docs/security-review.md`.

## D12 · Porta de relevância com cobertura lexical, e não por peso de raridade

**Escolha:** cobertura simples dos termos da pergunta nos chunks recuperados.
**Porquê:** é explicável e testável. **Alternativa não medida:** peso IDF, que distinguiria termos genéricos ("política") de termos específicos. Duas respostas erradas da avaliação vêm desse caso.

## D13 · Portas de desenvolvimento não padrão

**Escolha:** backend em 18000, frontend em 13000.
**Porquê:** evitar colisões com outros projetos locais.

## D14 · Docker escrito mas não testado

**Escolha:** `Dockerfile`s e `docker-compose.yml` com aviso "não testado localmente".
**Porquê:** o Docker não está instalado. Escrever sem testar é diferente de declarar pronto; o aviso fica no próprio ficheiro e no README.
