#!/usr/bin/env python3
"""Sao lưu database SQLite an toàn (dùng backup API, chạy được khi app đang chạy).

Dùng:  QR_DB_PATH=/data/qr.db python scripts/backup.py [thư-mục-đích] [số-bản-giữ]
Cron hằng ngày 2h sáng trên VPS:
  0 2 * * * cd /opt/qr-code-api && QR_DB_PATH=/data/qr.db /usr/bin/python3 scripts/backup.py /data/backups 14
Khôi phục: dừng app, chép file backup đè lên QR_DB_PATH, chạy lại app.
"""
import os, sqlite3, sys
from datetime import datetime
from pathlib import Path

src = Path(os.getenv("QR_DB_PATH", "storage/qr.db"))
dest_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "backups")
keep = int(sys.argv[2]) if len(sys.argv) > 2 else 14
dest_dir.mkdir(parents=True, exist_ok=True)
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
dest = dest_dir / f"qr-backup-{stamp}.db"
with sqlite3.connect(src) as s, sqlite3.connect(dest) as d:
    s.backup(d)
print(f"Đã sao lưu {src} -> {dest} ({dest.stat().st_size} bytes)")
old = sorted(dest_dir.glob("qr-backup-*.db"))[:-keep] if keep > 0 else []
for f in old:
    f.unlink(); print(f"Đã xóa bản cũ {f.name}")
