FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra cloud --no-install-project --no-cache --no-python-downloads
ENV PATH="/app/.venv/bin:${PATH}"

COPY api.py schema.py scoring.py store.py interview_gateway.py interview_routes.py interview_auth.py interview_context.py interview_ui_links.py ./

# The model is baked into the image rather than fetched at startup. Simpler, and
# it makes the image self-describing: this image serves this model, and rolling
# back the image rolls back the model with it.
#
# `models/` is not in git. `build.sh` copies the trained model in first and fails
# if there is none, so use that rather than calling docker build directly.
ARG MODEL_VARIANT=form
COPY models/ /models/

ENV MODEL_DIR=/models \
    MODEL_VARIANT=${MODEL_VARIANT} \
    LOG_LEVEL=INFO \
    INTERVIEW_SERVICE_URL=http://app:8000 \
    PORT=8080

# Cloud Run tells the container which port to listen on, and it is not ours to
# choose. Default 8080 so `docker run` works the same way locally.
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT}"]
