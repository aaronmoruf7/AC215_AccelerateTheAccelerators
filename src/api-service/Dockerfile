FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv pip install --system --no-cache -r pyproject.toml

COPY api.py schema.py scoring.py store.py ./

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
    PORT=8080

# Cloud Run tells the container which port to listen on, and it is not ours to
# choose. Default 8080 so `docker run` works the same way locally.
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT}"]
