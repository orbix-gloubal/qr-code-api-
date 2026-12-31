FROM python:3.12-slim

# OpenCV headless cần libGL/glib tối thiểu
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

ENV QR_DB_PATH=/data/qr.db \
    QR_RATE_LIMIT_PER_MINUTE=120
VOLUME ["/data"]
EXPOSE 8000

# Đặt API key thật khi chạy: -e QR_API_KEYS="key-cua-ban:user,key-admin:admin"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
