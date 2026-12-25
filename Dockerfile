FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    DATABASE_PATH=/data/nexora.db

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY nexora ./nexora

RUN apt-get update \
    && apt-get install -y --no-install-recommends libxmlsec1 libxmlsec1-openssl \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir ".[hardware,saml,sqlcipher,observability]" \
    && useradd --create-home --uid 10001 nexora \
    && mkdir -p /data \
    && chown -R nexora:nexora /app /data

USER nexora
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "nexora.main:app", "--host", "0.0.0.0", "--port", "8000"]
