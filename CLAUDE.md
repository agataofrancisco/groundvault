# GroundVault

RAG com citações de fonte, isolamento por equipa/cliente e abstenção ("sem informação") quando não há suporte.

## Stack
Python (sem pyproject; `pytest.ini`, `ruff.toml`) · Frontend Next 15.5.

## Directórios
`backend/` · `eval/` · `frontend/` · `openspec/{changes,specs,config.yaml}`

## Comandos
- Testes: `pytest`
- Lint: `ruff check .` (ver `ruff.toml`)
- Stack: `docker compose up` (backend, frontend, groundvault-data)
- Frontend: `cd frontend && npm run dev` (porta 13000) | `build` | `start`

## Regras
- Toda a resposta cita fontes; sem suporte, abster-se.
- Isolamento por equipa/cliente no retrieval, nunca só no prompt.
- Specs em `openspec/`; sem segredos no repo.
- Trabalhar neste repositório. Consultar apenas a spec relevante em `openspec/specs/` ou na mudança activa em `openspec/changes/`. Abrir `docs/briefing.md` quando for necessário recuperar os objectivos originais.
