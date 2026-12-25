# Imagem da API do assistente (e, opcionalmente, da suíte de testes).
#   docker build --target api   -t assistente-delivery-ia .
#   docker build --target teste -t assistente-testes .

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# As dependências vêm antes do código: assim o Docker reaproveita essa camada
# enquanto o requirements.txt não mudar.
COPY requirements.txt .
RUN pip install -r requirements.txt

# O contêiner roda com um usuário comum, não como root.
RUN useradd --create-home --uid 1000 app \
 && mkdir -p /app/dados \
 && chown app:app /app/dados

COPY --chown=app:app src ./src
COPY --chown=app:app data/knowledge ./data/knowledge

# O banco fictício fica numa pasta própria, que o usuário "app" pode escrever.
ENV DELIVERY_DB=/app/dados/delivery.db


# ---------- Testes: docker build --target teste ----------
FROM base AS teste

COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt

COPY --chown=app:app evals ./evals
COPY --chown=app:app tests ./tests
COPY --chown=app:app pytest.ini .

USER app
CMD ["python", "-m", "pytest"]


# ---------- API (a última etapa é a padrão do "docker build") ----------
FROM base AS api

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/saude', timeout=3)" || exit 1

# A cada início o banco fictício é recriado, então os pedidos "em andamento"
# sempre começam recentes. A chave do modelo (LLM_API_KEY) vem do ambiente.
CMD ["sh", "-c", "python -m src.database.seed && python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000"]