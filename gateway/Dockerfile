# Build from the repository root.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY gateway/requirements.txt /app/gateway/requirements.txt
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt \
    python -m pip install --no-compile --no-cache-dir -r gateway/requirements.txt
COPY --chmod=0644 gateway/__init__.py gateway/auth.py gateway/config.py gateway/dlp.py gateway/document_routes.py gateway/main.py gateway/policy.py gateway/router.py gateway/schemas.py gateway/service_auth.py gateway/audit.py gateway/chat_store.py gateway/secure_chat.py gateway/pdf_check.py gateway/pdf_redact.py /app/gateway/
RUN mkdir -p /var/lib/ieum && chown 10001:10001 /var/lib/ieum
ENV DOCUMENT_STATE_DB=/var/lib/ieum/documents.sqlite3
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "gateway.main:production", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
