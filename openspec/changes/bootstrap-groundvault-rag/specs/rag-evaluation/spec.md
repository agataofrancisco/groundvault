# Spec Delta

## Purpose

Medir de forma reproduzível a qualidade de pesquisa, citação e abstenção, e comparar variantes sem nunca publicar números que não foram medidos.

## ADDED Requirements

### Requirement: Corpus sintético
O projecto SHALL incluir um corpus sintético em português com pelo menos 20 documentos, distribuídos por dois tenants e vários grupos, contendo versões contraditórias, documentos restritos e pelo menos um documento com instruções maliciosas.

#### Scenario: Carregar corpus demo
- **WHEN** o script de seed é executado num ambiente vazio
- **THEN** todos os documentos ficam indexados com os tenants, grupos e versões definidos no manifesto do corpus

### Requirement: Conjunto golden
`eval/golden.jsonl` MUST conter pelo menos 60 perguntas, cada uma com utilizador, categoria (`exact`, `multi_hop`, `missing`, `ambiguous`, `old_version`, `unauthorized`), chunks relevantes esperados e comportamento esperado (responder ou abster-se).

#### Scenario: Validação do golden
- **WHEN** o runner arranca
- **THEN** valida o schema de cada linha e falha com a linha exacta se algum `chunk` esperado não existir no corpus

### Requirement: Métricas calculadas
O runner SHALL calcular por modo e por categoria: recall@5, MRR, cobertura de citações, taxa de abstenção correcta, taxa de fugas de autorização, latência p50/p95 e custo estimado por pergunta.

#### Scenario: Execução comparativa
- **WHEN** se executa a avaliação com os modos `dense`, `bm25` e `hybrid`
- **THEN** é gerado um ficheiro JSON e um CSV com as métricas de cada modo sobre exactamente as mesmas perguntas

### Requirement: Honestidade dos resultados
Relatórios MUST conter apenas valores produzidos por uma execução registada (com data, commit, configuração e modo do provider). Valores não medidos MUST aparecer como `TODO: medir`. Resultados com provider simulado MUST ser identificados como tal.

#### Scenario: Relatório em modo mock
- **WHEN** a avaliação corre com o provider simulado
- **THEN** o relatório indica `provider: mock` e não apresenta as métricas de geração como qualidade real do modelo

### Requirement: Fuga de autorização é bloqueante
Qualquer pergunta da categoria `unauthorized` que receba um chunk não autorizado MUST fazer o runner terminar com código de saída diferente de zero.

#### Scenario: Regressão de permissões
- **WHEN** uma alteração faz um membro de `laboral` receber um chunk de `fiscal`
- **THEN** a avaliação falha e indica a pergunta e o chunk que fugiram
