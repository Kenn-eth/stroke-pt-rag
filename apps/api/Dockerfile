FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System deps for libpq (psycopg) and cryptography (python-jose)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 gcc libpq-dev libffi-dev && \
    rm -rf /var/lib/apt/lists/*

COPY apps/api/pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]"

COPY apps/api ./apps/api

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "host=0.0.0.0", "port=8000"]
