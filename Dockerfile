FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FIELDLEDGER_DATA=/var/lib/fieldledger FIELDLEDGER_HTTPS=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN --mount=type=secret,id=ca_bundle \
    if [ -f /run/secrets/ca_bundle ]; then export PIP_CERT=/run/secrets/ca_bundle; fi && \
    pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 fieldledger && install -d -o fieldledger -g fieldledger /var/lib/fieldledger
COPY --chown=fieldledger:fieldledger *.py ./
COPY --chown=fieldledger:fieldledger static/ ./static/
USER fieldledger
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn server:app --host 0.0.0.0 --port \"${PORT:-8000}\" --workers 1 --no-access-log"]
