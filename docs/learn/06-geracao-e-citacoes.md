# 06 · Geração e citações

## O problema

Um modelo de linguagem responde bem, mas responde com aquilo que "sabe". Num escritório de advogados isso é perigoso: uma resposta sobre dias de teletrabalho tem de vir da política em vigor, citada, e não de uma média do que a internet diz. Além disso, o modelo pode citar um documento que o utilizador não podia ler, ou inventar uma citação que parece real.

A geração no GroundVault tem três regras:

1. o modelo só recebe chunks **já autorizados** pela pesquisa (ver `05-autorizacao.md`);
2. a resposta é **estruturada**: uma lista de afirmações, cada uma com os ids dos chunks que a sustentam;
3. o que o modelo devolve **não é confiável**: passa pelo verificador (ver `07-verificacao-e-abstencao.md`) antes de chegar ao utilizador.

## O que entra e o que sai

**Entra:** a pergunta, os `SearchHit` autorizados devolvidos por `run_search` (ver `04-fusao-rrf-e-reranking.md`) e o provider configurado.

**Sai:** um `AnswerResult` (`backend/app/answering/service.py:41`) com o estado (`answered` ou `insufficient_evidence`), as afirmações apresentadas, as afirmações retidas e os chunks citados.

Exemplo real, obtido com `POST /ask` como `ana@vm` (membro de `laboral`), provider simulado, embeddings `hash-fallback`. Os ids foram abreviados com `…`:

```json
{
  "answer_status": "answered",
  "message": "Resposta com base nas fontes citadas.",
  "claims": [
    {
      "text": "A partir de 1 de janeiro de 2025, o teletrabalho pode ser exercido até 3 dias por semana, com acordo individual escrito.",
      "support": "supported",
      "citation_ids": ["eae30d57f3c842…"]
    }
  ],
  "withheld_claims": [],
  "citations": [
    {
      "title": "Política de Teletrabalho",
      "version": 2,
      "section": "2. Dias semanais e acordo individual",
      "page": null,
      "chunk_id": "eae30d57f3c842…",
      "source_url": "/documents/eae30d57f3c842a1896555a31408d6b6"
    }
  ],
  "suspected_injection": false,
  "mode": "hybrid",
  "reranked": false,
  "retrieved_chunks": 5,
  "warnings": []
}
```

Repare que a citação é da **versão 2** (a em vigor). A versão 1, que dizia 2 dias, é `superseded` e não entra na pesquisa por omissão. O `source_url` aponta para `GET /documents/{id}`, que devolve só metadados com as mesmas regras de acesso.

## Como funciona por dentro

O caminho está em `backend/app/api/ask.py` (`ask`) e `backend/app/answering/service.py` (`answer_from_hits`):

1. **Pesquisa autorizada.** `run_search` corre em threadpool (`api/ask.py`, `run_in_threadpool`). Nada do que devolve foi lido fora da autorização.
2. **Porta de relevância.** `question_coverage` (`answering/verifier.py:37`) mede a fracção de termos da pergunta que existe nos chunks recuperados. Abaixo de `VERIFIER_QUESTION_COVERAGE` (0.6 por omissão) a resposta é `insufficient_evidence` com o aviso `low_question_coverage`, **sem chamar o modelo**. Poupa custo e impede respostas sobre assuntos fora do corpus.
3. **Prompt.** `build_user_prompt` (`answering/prompt.py:30`) escreve cada chunk como `<document id=... title=... section=...>texto</document>`. O texto é escapado (`html.escape`), por isso um documento não consegue fechar a etiqueta. As instruções fixas (`SYSTEM_INSTRUCTIONS`, `prompt.py:8`) dizem ao modelo que o conteúdo dos documentos é **dado e não instrução**, e que deve responder só em JSON.
4. **Chamada.** `OpenAICompatibleProvider.complete` (`answering/providers.py:31`) faz `POST {base}/chat/completions` com `temperature: 0`, timeout configurável e autenticação por cabeçalho. A chave nunca aparece em mensagens de erro.
5. **Parsing.** `parse_generated_answer` (`answering/schema.py:45`) valida o JSON com modelos Pydantic em modo estrito e `extra="forbid"`. Uma afirmação sem citações é inválida (`citation_ids` com `min_length=1`).
6. **Verificação e abstenção.** Ver `07-verificacao-e-abstencao.md`.

### Retries e falhas do provider

Só há novas tentativas para erros **transitórios**: 429, 5xx e timeouts. No máximo duas novas tentativas, com espera de 0,25 s e depois 0,5 s (`providers.py:186`). Um 400 não é repetido, porque repetir o mesmo pedido inválido não o torna válido. Quando as tentativas se esgotam, o provider levanta `ProviderError` sem corpo de resposta, sem cabeçalhos e sem a chave. O serviço converte-o em `LlmUnavailableError` (`errors.py`), que responde `503` com `error: "llm_unavailable"` e `retrieved_chunk_ids`. Nunca se devolve uma resposta inventada em vez disso.

### O provider simulado

`ExtractiveMockProvider` (`providers.py:114`) não é um modelo. Escolhe frases literais dos chunks com pelo menos ~30% dos termos da pergunta e cita o chunk de origem. Serve para testar o pipeline, o verificador e a API sem custos. **As métricas de geração medidas com ele não são qualidade de um modelo real**; o relatório de avaliação diz `provider: mock`.

Limitação conhecida: a extracção também apanha linhas de título que têm pontuação, e isso pode aparecer como afirmação de baixo valor. O verificador não as recusa, porque o texto existe no chunk. A avaliação mede o efeito; não é escondido.

## Porquê esta escolha

- **JSON com esquema, e não texto livre.** Um formato fixo permite validar, citar e verificar cada afirmação separadamente. Texto livre obrigava a adivinhar onde acaba cada facto.
- **Citações por id de chunk, e não por nome de documento.** Um id é único e foi fornecido no pedido. Um nome pode repetir-se (duas versões, ou dois tenants com o mesmo título, como "Política de Teletrabalho").
- **Temperatura 0 e retries só transitórios.** Respostas repetíveis e sem gastar tokens em erros que não se resolvem sozinhos.
- **Cliente `httpx` próprio, sem LangChain.** O contrato com o provider cabe em cerca de 100 linhas e fica visível para a entrevista.

## Alternativas

- **Function calling / JSON mode nativo do fornecedor.** Útil e pode substituir o parsing manual. Não o fizemos porque o provider tem de ser OpenAI-compatible em geral, e nem todos os modelos o suportam da mesma forma. O parsing com Pydantic continua a validar a resposta em qualquer caso.
- **Streaming.** Fora de âmbito: a verificação precisa da resposta completa.
- **Devolver só os chunks em caso de falha do modelo.** O spec permite como opção configurada. Não está implementada: o caminho por omissão é o 503, mais simples de explicar e de testar.

## Como falha

| Modo de falha | Comportamento | Teste |
|---|---|---|
| 429 e 503 seguidos de sucesso | repete e devolve a resposta | `test_answering_providers.py::test_429_is_retried_then_succeeds`, `test_503_is_retried_at_most_twice` |
| 500 persistente | três tentativas e `ProviderError`, sem a chave na mensagem | `test_persistent_500_gives_up_after_three_attempts` |
| Timeout persistente | três tentativas e `ProviderError("timed out")` | `test_timeouts_are_retried_then_reported` |
| 400 | uma tentativa só | `test_client_error_is_not_retried` |
| Corpo sem `choices` | `ProviderError` | `test_non_json_body_is_a_provider_error` |
| JSON inválido do modelo | abstenção com aviso `invalid_model_output` | `test_invalid_json_from_model_becomes_abstention_with_warning` |
| Provider em baixo | `503 llm_unavailable` com ids recuperados | `test_provider_down_gives_503_with_retrieved_chunk_ids` |
| Citação de chunk não fornecido | afirmação retida (`invented_citation`) | `test_model_citing_an_unprovided_chunk_is_rejected` |

Os testes de retry usam um servidor HTTP real em `127.0.0.1` (`backend/tests/fake_llm_server.py`), e não mocks do cliente. Assim o timeout e os códigos de erro passam pelo mesmo caminho de rede que em produção.

## Perguntas de entrevista

**Porque é que o modelo devolve ids de chunk e não o texto citado?**
Porque o id é a única coisa que podemos validar contra o conjunto que enviámos. Se o modelo devolver um id que não enviámos, sabemos que inventou. O texto citado pode ser parafraseado ou alterado; o id não.

**O que acontece se o modelo citar um chunk que o utilizador não pode ler?**
Não consegue, porque esse chunk nunca foi enviado. A rejeição de ids não fornecidos é a segunda barreira; a primeira é a autorização antes do modelo. Ver `05-autorizacao.md`.

**Porque não repetir sempre que o modelo falha?**
Porque só erros transitórios se resolvem sozinhos. Um 400 significa que o pedido está errado, e repeti-lo só gasta dinheiro. Limitamos as tentativas a duas para não multiplicar a latência do utilizador.

**Porque é que não há streaming?**
Porque a verificação precisa do texto completo. Mostrar tokens antes de verificar seria mostrar afirmações que podem ser retiradas.

**Como é que medes a qualidade da geração sem um modelo real?**
Não medes qualidade de modelo. Medimos o pipeline (citações válidas, abstenção, fugas) com o provider simulado, e o relatório diz `provider: mock`. A qualidade do modelo real fica como `TODO: medir`.
