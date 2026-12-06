FROM python:3.12-slim

# uv manages the environment, as the repo rules require
COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv pip install --system --no-cache -r pyproject.toml

COPY collect.py .

# Defaults can be overridden with -e or in docker-compose
ENV GCS_BUCKET=ac215-accelerator-data \
    GCS_OBJECT=raw/gali/GALI_External_DataRelease_2020.xlsx \
    OUTPUT_DIR=/data/raw

ENTRYPOINT ["python", "collect.py"]
