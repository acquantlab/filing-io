# filing.io: the web server (FastAPI + the analysis engine), one process.
# Jobs, the work queue and the per-IP limits live in the process: run exactly one worker.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 FILINGIO_DATA_DIR=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt \
    && python -c "from rapidocr import RapidOCR; RapidOCR(params={'Global.use_cls': False})"

COPY server.py auth.py usage.py ./
COPY analyst ./analyst
COPY web ./web

RUN useradd --system --uid 10001 --home /app filingio && mkdir -p /data && chown filingio /data
USER filingio
VOLUME /data
EXPOSE 8000

# --proxy-headers: the client's address comes from Caddy's X-Forwarded-For. Port 8000 must never be published:
# only Caddy reaches it (see compose.yaml), otherwise anyone could forge that header.
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
