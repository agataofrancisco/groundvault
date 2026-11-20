# Spec Delta

## Purpose

Tornar o serviço observável, configurável e seguro de operar: health checks, métricas, logs sem dados sensíveis e um modo demo sem custos.

## ADDED Requirements

### Requirement: Health check
`GET /health` SHALL responder sem autenticação, indicando o estado dos índices, o backend de embeddings, o estado do reranker e o modo do provider de LLM, sem revelar segredos nem conteúdos.

#### Scenario: Serviço saudável
- **WHEN** o serviço está pronto
- **THEN** `/health` devolve `200` com `status: "ok"` e os componentes activos

### Requirement: Métricas
`GET /metrics` SHALL expor contadores e histogramas de pedidos, erros por tipo, latência por etapa (retrieval, rerank, geração, verificação), abstenções e tokens/custo estimado. MUST exigir autenticação de admin.

#### Scenario: Métricas após perguntas
- **WHEN** foram feitas 3 perguntas
- **THEN** `/metrics` mostra o contador `ask_requests_total` igual a 3

### Requirement: Logs sem conteúdo sensível
Os logs MUST ser estruturados (JSON) com `request_id`, e NÃO SHALL conter tokens, chaves de API, texto completo de documentos nem o texto das perguntas em produção.

#### Scenario: Log de uma pergunta
- **WHEN** um utilizador faz uma pergunta
- **THEN** o log regista `request_id`, tenant, latência e número de chunks, mas não a pergunta nem os excertos

### Requirement: Configuração e modo demo
Toda a configuração MUST vir de variáveis de ambiente documentadas em `.env.example`. Com `DEMO_MODE=true` o sistema SHALL funcionar sem chaves externas, sem custos e com dados sintéticos.

#### Scenario: Arranque sem chave de LLM
- **WHEN** `DEMO_MODE=true` e não existe `LLM_API_KEY`
- **THEN** o serviço arranca com o provider simulado e o `/health` indica `llm_provider: "mock"`

#### Scenario: Modo real sem chave
- **WHEN** `DEMO_MODE=false` e falta `LLM_API_KEY`
- **THEN** o serviço recusa arrancar com uma mensagem de configuração clara
