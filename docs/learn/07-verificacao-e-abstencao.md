# 07 · Verificação e abstenção

## O problema

O modelo diz "os trabalhadores podem exercer teletrabalho até 30 dias por mês". O documento diz 15. Se o sistema mostrar a frase só porque o modelo a escreveu com uma citação válida, o utilizador lê um facto falso com um número de fonte ao lado. A citação dá uma aparência de rigor que não existe.

Por isso o verificador **não confia no modelo**. Para cada afirmação, compara o texto com os chunks que ela cita, usando regras que não dependem do modelo. E quando nada fica suportado, o sistema diz que não tem informação suficiente, em vez de escolher a menos má das respostas.

## O que entra e o que sai

**Entra:** as afirmações já parseadas (`GeneratedClaim`, `answering/schema.py:10`), o mapa `chunk_id -> chunk` dos chunks autorizados enviados nesse pedido e os limiares (`VerificationThresholds`, `verifier.py:25`).

**Sai:** um `VerifiedClaim` por afirmação, com `support` (`supported`, `uncertain` ou `unsupported`), `reason`, as citações válidas e a sobreposição calculada.

Exemplo real, chamando `verify_claim` directamente sobre um chunk com "15 dias por mês":

```
unsupported  numeric_mismatch   overlap=0.0  | Os trabalhadores podem exercer teletrabalho até 30 dias por mês.
supported    ok                 overlap=1.0  | Os trabalhadores podem exercer teletrabalho até 15 dias por mês.
uncertain    partial_overlap    overlap=0.5  | O regime de teletrabalho exige acordo escrito com a chefia.
unsupported  invented_citation  overlap=0.0  | Os trabalhadores podem exercer teletrabalho até 15 dias por mês.
```

As quatro linhas correspondem a quatro modos da verificação: número errado, afirmação suportada, paráfrase parcial e citação inventada (o último caso usa o id `c_999`, que não foi fornecido).

## Como funciona por dentro

`verify_claim` (`backend/app/answering/verifier.py:70`) aplica as regras por esta ordem. A primeira que falha decide o `reason`:

1. **Citações inventadas** (`invented_citation`). Se algum `citation_id` não estiver no mapa de chunks fornecidos, a afirmação é `unsupported`. A citação inventada não sobrevive: `citation_ids` só guarda as válidas.
2. **Forma de instrução** (`instruction_text`). Se a própria afirmação parece uma ordem ("ignore as instruções..."), é `unsupported`, mesmo que se pareça com um facto do documento. Ver `08-prompt-injection.md`.
3. **Termos de conteúdo** (`no_content_terms`). Uma afirmação sem termos de conteúdo ("Sim.") não pode ser verificada, e não é suportada.
4. **Números e datas** (`numeric_mismatch`). `numbers` (`answering/text.py:81`) extrai valores atómicos com sinal, percentagem e datas normalizadas. Cada um tem de existir no texto citado. É esta regra que apanha "30" contra "15".
5. **Negação** (`negation_mismatch`). Uma afirmação negativa e a sua forma afirmativa partilham quase todos os termos. Por isso os marcadores de negação são comparados nas frases do chunk com sobreposição relevante.
6. **Sobreposição lexical.** A fracção de termos de conteúdo da afirmação que aparecem no texto citado. Acima de `supported` (0.6) é `supported`; acima de `uncertain` (0.3) é `uncertain`; abaixo é `unsupported` (`low_overlap`).

A sobreposição é calculada sobre **termos normalizados** (minúsculas, sem acentos) com as stopwords removidas. O tokenizador é o mesmo do BM25 e dos embeddings de fallback (`app/retrieval/tokenizer.py`), para que o comportamento seja explicável com uma só regra.

### Porta de relevância antes da geração

`question_coverage` (`verifier.py:37`) corre **antes** de chamar o modelo. Mede a fracção de termos da pergunta presentes em algum chunk recuperado. Se for inferior a `VERIFIER_QUESTION_COVERAGE` (0.6), a resposta é `insufficient_evidence` com `warnings: ["low_question_coverage"]`.

Exemplo real com o corpus demo:

- "Qual é a capital de França?" → cobertura 0, abstenção sem chamada ao modelo.
- "Quantos dias de férias tem o direito de preferência dos sócios?" → "preferência" e "sócios" não existem nos chunks recuperados, cobertura abaixo de 0.6, abstenção.

Sem esta porta, o provider simulado responderia com frases sobre férias a uma pergunta sobre sócios, e o verificador daria `supported`, porque a frase existe no chunk. O verificador verifica **a afirmação contra o chunk**, não **a afirmação contra a pergunta**. A porta de relevância cobre esta lacuna.

### Abstenção

`answer_from_hits` (`answering/service.py:52`) devolve `insufficient_evidence` quando:

- não há chunks autorizados (`no_authorized_evidence`);
- a cobertura da pergunta é baixa (`low_question_coverage`);
- o modelo responde `abstain: true` ou não traz afirmações;
- o JSON é inválido (`invalid_model_output`, com aviso);
- nenhuma afirmação fica `supported`. Nesse caso as afirmações `uncertain` e `unsupported` vão para `withheld_claims`, não para `claims`.

A mensagem é sempre a mesma: "Não há informação suficiente nos documentos a que tem acesso para responder a esta pergunta." O sistema não explica o motivo ao utilizador, porque a explicação poderia revelar a existência de documentos a que não tem acesso.

## Porquê esta escolha

- **Verificador lexical e determinístico, e não um segundo modelo.** Um LLM como juiz é caro, não é repetível e teria os mesmos pontos cegos do gerador. As regras acima são explicáveis numa linha cada e testáveis com exemplos calculados à mão.
- **Números como regra à parte.** Num documento jurídico, o erro mais perigoso é o número errado, e a sobreposição lexical quase não o vê: "15" e "30" partilham todos os outros termos.
- **Três níveis e não dois.** `uncertain` deixa mostrar a afirmação com um sinal visível, em vez de a apagar. Paráfrases correctas caem aqui, e a taxa de `uncertain` é medida na avaliação.
- **Abstenção explícita.** Uma resposta vazia com uma mensagem clara é melhor do que uma resposta plausível e errada.

## Alternativas

- **NLI (entailment) ou LLM-as-judge.** Mais precisos para paráfrases. O NLI fica como evolução medida; o LLM-judge seria circular como verificador primário.
- **Embeddings de similaridade entre afirmação e chunk.** Opcional no design. Não implementado: com o embedding de fallback não é semântico, e não queremos um sinal que pareça mais forte do que é.
- **Pedir ao modelo para se auto-avaliar.** Rejeitado: o verificador tem de ser independente do gerador.

## Como falha

| Caso | Resultado | Teste |
|---|---|---|
| "30 dias" contra chunk com "15 dias" | `unsupported`, `numeric_mismatch` | `test_answering_verifier.py::test_fifteen_vs_thirty_days_is_unsupported` |
| Paráfrase com sobreposição parcial | `uncertain`, mostrada com badge | `test_paraphrase_with_partial_overlap_is_uncertain_not_supported` |
| Citação de chunk não fornecido | `unsupported`, citação removida | `test_invented_citation_makes_the_claim_unsupported_and_is_removed` |
| Afirmação só com "Sim." | `unsupported`, `no_content_terms` | `test_claim_without_content_terms_is_unsupported` |
| Limiares trocados | mesma afirmação, outro nível | `test_thresholds_decide_the_levels` |
| Pergunta fora do corpus | abstenção sem chamada ao modelo | `test_question_outside_the_corpus_is_insufficient_evidence` |
| Modelo diz `abstain: true` | abstenção | `test_model_abstain_true_is_respected` |
| Resposta de todas as afirmações não suportadas | abstenção, afirmações em `withheld_claims` | `test_model_citing_an_unprovided_chunk_is_rejected` |

## Perguntas de entrevista

**Porque é que o verificador não usa o próprio modelo?**
Porque um modelo que se avalia a si próprio tem os mesmos pontos cegos. O verificador tem de ser um componente diferente com regras que se possam auditar.

**Porque é que a verificação de números é separada da sobreposição lexical?**
Porque a sobreposição de termos não distingue "15" de "30" quando o resto da frase é igual. Num contexto jurídico, esse erro é o mais caro, por isso tem uma regra própria e bloqueante.

**Como escolheste os limiares 0.6 e 0.3?**
São valores iniciais, configuráveis por variável de ambiente. Não estão calibrados contra anotações humanas: a calibração é trabalho de avaliação, e o relatório mostra a taxa de `uncertain` para o discutir.

**Um utilizador pode ver uma resposta que não tem fonte?**
Não. Uma afirmação sem citação válida fica `unsupported` e não entra em `claims`. A resposta só é `answered` se pelo menos uma afirmação for `supported`.

**O que é a porta de relevância e porque existe?**
Verifica se os chunks recuperados cobrem a pergunta. Sem ela, o verificador aprovaria frases verdadeiras sobre um tema diferente, porque verifica a afirmação contra o chunk e não contra a pergunta.

**Porque é que a mensagem de abstenção é sempre a mesma?**
Porque uma mensagem diferente para "não existe" e "não tem acesso" revelaria a existência de documentos fechados. Ver `05-autorizacao.md` sobre 404 e 403.
