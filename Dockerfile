FROM python:3.12-slim

# OpenCV headless cần libGL/glib tối thiểu
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY scripts ./scripts

RUN useradd -m appuser && mkdir -p /data && chown -R appuser /data /app
USER appuser

ENV QR_ENV=production \
    QR_DB_PATH=/data/qr.db \
    QR_STORAGE_DIR=/data/qr-files \
    QR_RATE_LIMIT_PER_MINUTE=120 \
    PORT=8000
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen(f\"http://127.0.0.1:{os.getenv('PORT','8000')}/health\",timeout=4)"

# BẮT BUỘC đặt khi chạy thật: QR_API_KEYS="key-admin-cua-ban:admin"
# và QR_SECRET_KEY (chuỗi ngẫu nhiên dài). Xem .env.example.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
