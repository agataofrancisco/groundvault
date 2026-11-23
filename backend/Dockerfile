# NÃO TESTADO LOCALMENTE (sem Docker nesta máquina). Validar com `docker build` antes de usar.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data/runtime

WORKDIR /app
COPY backend/pyproject.toml ./backend/pyproject.toml
COPY backend/app ./backend/app
RUN pip install --no-cache-dir ./backend

# Volume persistente para SQLite e Chroma (índices derivados).
VOLUME ["/data/runtime"]
EXPOSE 8000

# O arranque em produção exige DEMO_MODE=false, LLM_API_KEY e JWT_SECRET no ambiente.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
