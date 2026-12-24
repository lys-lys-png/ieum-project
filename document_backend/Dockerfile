FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 STORAGE_DIR=/data/pdf E5_DIR=/models/e5
WORKDIR /srv/ieum
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home ieum && mkdir -p /data/pdf && chown ieum /data/pdf
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY adapters/ adapters/
COPY worker/ worker/
COPY scripts/ scripts/
COPY migrations/ migrations/
COPY migrate.py .
USER 10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
