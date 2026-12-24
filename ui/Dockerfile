# Build from the repository root. The UI shares only URL and timeout helpers.
FROM scratch AS source
COPY --chmod=u=rwX,go=rX gateway/__init__.py gateway/config.py /app/gateway/
COPY --chmod=u=rwX,go=rX ui/__init__.py ui/app.py ui/auth.py ui/api_client.py ui/shell.py ui/start.py /app/ui/
COPY --chmod=u=rwX,go=rX ui/entrypoint/streamlit_app.py /app/ui/entrypoint/
COPY --chmod=u=rwX,go=rX ui/pages/admin_documents.py ui/pages/chat.py /app/ui/pages/

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/ieum
WORKDIR /app
COPY ui/requirements.txt /app/ui/requirements.txt
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt \
    python -m pip install --no-compile --no-cache-dir -r ui/requirements.txt && mkdir -p /home/ieum && chown 10001:10001 /home/ieum
COPY --from=source /app/ /app/
USER 10001:10001
EXPOSE 8501
CMD ["python", "-m", "ui.start", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]
