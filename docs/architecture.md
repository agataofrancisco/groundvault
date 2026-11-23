# Arquitetura

## Componentes

```
frontend (Next.js, :13000)  --/api-->  backend (FastAPI, :18000)
                                          |
             +----------------------------+-----------------------------+
             |                            |                             |
   ingestion/ (PDF/TXT/MD,          retrieval/ (dense Chroma,      answering/ (prompt,
   chunking, versões)               BM25 por permissão, RRF,       provider OpenAI-compatible
             |                      reranker opcional)             ou simulado, verificador,
             v                            |                        abstenção)
   store/ (SQLite: fonte de verdade) <----+
             ^
   auth/ (JWT, política de acesso)      operations/ (logs JSON, métricas)
```

- **SQLite** guarda documentos e chunks. É a única fonte de verdade.
- **ChromaDB** e o **BM25** são índices derivados. Podem ser apagados e reconstruídos a partir do SQLite.
- **Frontend** só fala com `/api`. O Next reencaminha para o backend, por isso a API não precisa de CORS e `BACKEND_URL` nunca chega ao bundle.
- **Avaliação** (`eval/`) chama a camada de serviço diretamente, sem HTTP.

## Fluxo de um pedido `POST /ask`

1. **Autenticação.** `get_current_user` valida o JWT (tenant, grupos, papel). Sem token válido, 401.
2. **Pesquisa autorizada.** `run_search` pede candidatos ao Chroma com filtro `tenant` e `grp_*`, e ao BM25 construído só com chunks que a persona pode ler. Os candidatos são revalidados contra o SQLite (`retrieval/access.py`) antes de qualquer fusão.
3. **Fusão e reranking.** RRF sobre as posições. O reranker, se existir, só reordena candidatos já autorizados.
4. **Porta de relevância.** Se os chunks não cobrem a pergunta, abstenção sem chamar o modelo.
5. **Geração.** Os chunks entram delimitados como dados; o modelo devolve JSON validado com Pydantic.
6. **Verificação.** Cada afirmação é comparada com os chunks citados: citações válidas, números, negação e sobreposição lexical.
7. **Resposta.** `answered` com afirmações e citações, ou `insufficient_evidence`. Falha do provider: 503 `llm_unavailable` com os ids recuperados.

## Fronteiras de confiança

| Fronteira | O que a atravessa | Controlo |
|---|---|---|
| Browser → API | tokens, ficheiros | JWT, validação de tipo por extensão e assinatura, tamanho máximo |
| Documento → modelo | texto de terceiros | autorização antes do modelo, delimitação e escape, verificação de citações |
| Modelo → utilizador | JSON gerado | validação estrita, citações só dos chunks fornecidos, verificador independente |
| Processo → logs | eventos | formatador JSON com redacção; a pergunta nunca é registada |
| Repositório → ambiente | segredos | só variáveis de ambiente; nada de `.env` commitado |

## Limites conhecidos

- Escala de um único processo: Chroma local e SQLite. Sem filas, sem sharding.
- Sem SSO real: login demo por persona, só em `DEMO_MODE`.
- Sem streaming, sem OCR de PDFs digitalizados.
- Embeddings semânticos e reranker reais são opcionais (`[ml]`) e não foram medidos.
