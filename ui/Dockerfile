# Build from the repository root. The UI shares only URL and timeout helpers.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/ieum
WORKDIR /app
COPY ui/requirements.txt /app/ui/requirements.txt
RUN python -m pip install --no-cache-dir -r ui/requirements.txt && mkdir -p /home/ieum && chown 10001:10001 /home/ieum
COPY gateway/__init__.py gateway/config.py /app/gateway/
COPY ui/__init__.py ui/app.py ui/auth.py ui/api_client.py ui/shell.py /app/ui/
COPY ui/entrypoint/streamlit_app.py /app/ui/entrypoint/
COPY ui/pages/admin_documents.py ui/pages/chat.py /app/ui/pages/
USER 10001:10001
EXPOSE 8501
CMD ["python", "-m", "streamlit", "run", "ui/entrypoint/streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]
