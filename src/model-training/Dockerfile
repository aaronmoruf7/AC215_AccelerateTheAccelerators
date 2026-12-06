FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv pip install --system --no-cache -r pyproject.toml

COPY train.py .

ENV DATA_DIR=/data/processed \
    OUTPUT_DIR=/data/models

ENTRYPOINT ["python", "train.py"]
