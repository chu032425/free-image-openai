FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install --no-cache-dir --default-timeout=120 --retries 5 \
        flask==3.1.3 \
        gevent==26.9.0 \
        python-dotenv==1.2.4 \
        requests==2.32.4 \
        pillow==11.3.0

COPY app/ /app

RUN useradd --create-home --uid 10001 appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 5050

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5050/health', timeout=3)" || exit 1

CMD ["python", "/app/server.py"]
