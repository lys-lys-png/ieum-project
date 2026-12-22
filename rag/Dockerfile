FROM python:3.12-slim

WORKDIR /app

RUN useradd -m -u 1000 appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY __init__.py auth.py config.py main.py metrics.py schemas.py service.py ./rag/
COPY aws_tools/ ./rag/aws_tools/
COPY providers/ ./rag/providers/
COPY retrieval/ ./rag/retrieval/
COPY scripts/ ./scripts/

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "rag.main:app", "--host", "0.0.0.0", "--port", "8000"]
