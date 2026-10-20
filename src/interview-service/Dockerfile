FROM ghcr.io/astral-sh/uv:0.13.1 AS uv
FROM python:3.12-slim
COPY --from=uv /uv /uvx /bin/
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" INTERVIEWER_ROOT=/app
WORKDIR /app
ARG WITH_GOOGLE=false
COPY pyproject.toml uv.lock ./
RUN if [ "$WITH_GOOGLE" = "true" ]; then \
      uv sync --frozen --no-dev --extra postgres --extra embeddings --extra google --no-install-project; \
    else uv sync --frozen --no-dev --extra postgres --extra embeddings --no-install-project; fi
COPY src ./src
COPY config ./config
COPY prompts ./prompts
COPY scripts ./scripts
COPY data/sources.yaml ./data/sources.yaml
COPY data/cards ./data/cards
RUN if [ "$WITH_GOOGLE" = "true" ]; then \
      uv sync --frozen --no-dev --extra postgres --extra embeddings --extra google; \
    else uv sync --frozen --no-dev --extra postgres --extra embeddings; fi
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn interviewer.api:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
