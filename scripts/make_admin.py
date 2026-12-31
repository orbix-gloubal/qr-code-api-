#!/usr/bin/env python3
"""Cấp quyền admin cho một tài khoản đã đăng ký (theo email).

Dùng: QR_DB_PATH=/data/qr.db python scripts/make_admin.py email@cua-ban.vn
"""
import os, sqlite3, sys

if len(sys.argv) != 2:
    sys.exit("Dùng: python scripts/make_admin.py <email>")
db = os.getenv("QR_DB_PATH", "storage/qr.db")
with sqlite3.connect(db) as c:
    cur = c.execute("UPDATE users SET is_admin=1 WHERE email=?",
                    (sys.argv[1].lower(),))
    if cur.rowcount == 0:
        sys.exit(f"Không tìm thấy tài khoản {sys.argv[1]} (hãy đăng ký trước)")
print(f"Đã cấp admin cho {sys.argv[1]}")
