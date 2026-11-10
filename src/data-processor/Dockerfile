FROM python:3.12-slim

# uv manages the environment, as the repo rules require
COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv pip install --system --no-cache -r pyproject.toml

COPY process.py .

# Defaults can be overridden with -e or in docker-compose
ENV INPUT_PATH=/data/raw/GALI_External_DataRelease_2020.xlsx \
    OUTPUT_DIR=/data/processed

ENTRYPOINT ["python", "process.py"]
