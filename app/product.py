"""Lớp sản phẩm cho QR Code API v2.0.0.

Biến bản demo thành dịch vụ bán được: tài khoản người dùng (mật khẩu hash
PBKDF2), API key theo khách hàng (chỉ lưu hash, thu hồi được), gói dịch vụ
với hạn mức tháng/tốc độ/số Dynamic QR, đo lượng dùng, phiên đăng nhập cho
dashboard (token ký HMAC), nâng gói thủ công bởi admin (sau khi khách chuyển
khoản — chưa tích hợp cổng thanh toán tự động).
"""
import base64, hashlib, hmac, json, os, secrets, time
from datetime import datetime, timezone

# Gói dịch vụ ĐỀ XUẤT (chưa được chủ dự án duyệt giá) — sửa tại đây hoặc qua
# biến môi trường QR_QUOTA_FREE / QR_QUOTA_BASIC / QR_QUOTA_PRO.
PLANS = {
    "free": {
        "name": "Miễn phí", "price_vnd_month": 0,
        "monthly_quota": int(os.getenv("QR_QUOTA_FREE", "1000")),
        "rate_per_minute": 30, "max_dynamic": 5, "batch_max": 20,
        "features": ["Tạo QR text/URL/VietQR/WiFi/vCard", "5 Dynamic QR",
                     "Thống kê lượt quét cơ bản", "1.000 lượt gọi API/tháng"],
    },
    "basic": {
        "name": "Cơ bản", "price_vnd_month": 49000,
        "monthly_quota": int(os.getenv("QR_QUOTA_BASIC", "20000")),
        "rate_per_minute": 120, "max_dynamic": 100, "batch_max": 200,
        "features": ["Mọi tính năng gói Miễn phí", "100 Dynamic QR",
                     "QR kèm logo, xuất SVG, tạo hàng loạt CSV",
                     "20.000 lượt gọi API/tháng", "Hỗ trợ qua Zalo/email"],
    },
    "pro": {
        "name": "Pro", "price_vnd_month": 149000,
        "monthly_quota": int(os.getenv("QR_QUOTA_PRO", "200000")),
        "rate_per_minute": 600, "max_dynamic": 2000, "batch_max": 200,
        "features": ["Mọi tính năng gói Cơ bản", "2.000 Dynamic QR",
                     "Webhook sự kiện quét/thanh toán",
                     "200.000 lượt gọi API/tháng", "Ưu tiên hỗ trợ"],
    },
}
DEFAULT_PLAN = "free"
SESSION_TTL = 7 * 24 * 3600  # 7 ngày


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def month_prefix():
    return datetime.now(timezone.utc).strftime("%Y-%m")


# ---------- Mật khẩu: PBKDF2-HMAC-SHA256, salt riêng từng người ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2$200000${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt_b64, dk_b64 = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False


# ---------- Bảng dữ liệu sản phẩm ----------
def init_product_db(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT,
      password_hash TEXT NOT NULL, plan TEXT DEFAULT 'free',
      is_admin INTEGER DEFAULT 0, active INTEGER DEFAULT 1,
      created_at TEXT);
    CREATE TABLE IF NOT EXISTS api_keys(
      id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT,
      key_prefix TEXT, key_hash TEXT UNIQUE NOT NULL,
      active INTEGER DEFAULT 1, created_at TEXT, last_used_at TEXT,
      revoked_at TEXT);
    CREATE TABLE IF NOT EXISTS usage_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, api_key_id TEXT,
      endpoint TEXT, created_at TEXT);
    CREATE INDEX IF NOT EXISTS idx_usage_user_month
      ON usage_events(user_id, created_at);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS audit_log(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, action TEXT,
      detail TEXT, ip TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS notifications(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, title TEXT,
      body TEXT, is_read INTEGER DEFAULT 0, created_at TEXT);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
    if "totp_secret" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN totp_secret TEXT")
    if "totp_enabled" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN totp_enabled INTEGER DEFAULT 0")


def get_secret(c) -> bytes:
    """Khóa ký phiên đăng nhập: ưu tiên biến môi trường QR_SECRET_KEY,
    nếu không có thì sinh một lần và lưu trong DB để restart không mất phiên."""
    env = os.getenv("QR_SECRET_KEY")
    if env:
        return env.encode()
    row = c.execute("SELECT value FROM settings WHERE key='secret_key'").fetchone()
    if row:
        return row[0].encode()
    secret = secrets.token_hex(32)
    c.execute("INSERT INTO settings(key,value) VALUES('secret_key',?)", (secret,))
    return secret.encode()


# ---------- Phiên đăng nhập dashboard (token ký HMAC, không lưu server) ----------
def make_session_token(c, user_id: str) -> str:
    payload = {"uid": user_id, "exp": int(time.time()) + SESSION_TTL}
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(get_secret(c), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def parse_session_token(c, token: str):
    try:
        body, sig = token.split(".", 1)
        expect = hmac.new(get_secret(c), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expect):
            return None
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if payload.get("exp", 0) < time.time():
            return None
        return payload.get("uid")
    except Exception:
        return None


# ---------- Người dùng ----------
def create_user(c, email: str, password: str, name: str = ""):
    uid = "usr_" + secrets.token_hex(8)
    c.execute("INSERT INTO users(id,email,name,password_hash,plan,created_at) "
              "VALUES (?,?,?,?,?,?)",
              (uid, email.lower().strip(), name, hash_password(password),
               DEFAULT_PLAN, now_iso()))
    return get_user(c, uid)


def get_user(c, user_id: str):
    row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(row) if row else None


def get_user_by_email(c, email: str):
    row = c.execute("SELECT * FROM users WHERE email=?",
                    (email.lower().strip(),)).fetchone()
    return dict(row) if row else None


def public_user(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "name": u.get("name") or "",
            "plan": u.get("plan") or DEFAULT_PLAN,
            "is_admin": bool(u.get("is_admin")), "created_at": u.get("created_at"),
            "totp_enabled": bool(u.get("totp_enabled"))}


# ---------- API key theo khách hàng (chỉ lưu hash SHA-256) ----------
def _key_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def create_api_key(c, user_id: str, name: str = "Mặc định"):
    raw = "qr_live_" + secrets.token_hex(24)
    kid = "key_" + secrets.token_hex(8)
    c.execute("INSERT INTO api_keys(id,user_id,name,key_prefix,key_hash,created_at) "
              "VALUES (?,?,?,?,?,?)",
              (kid, user_id, name, raw[:16] + "…", _key_hash(raw), now_iso()))
    return {"id": kid, "name": name, "api_key": raw,
            "note": "Lưu key này ngay, hệ thống không hiển thị lại được"}


def list_api_keys(c, user_id: str):
    rows = c.execute("SELECT id,name,key_prefix,active,created_at,last_used_at "
                     "FROM api_keys WHERE user_id=? ORDER BY created_at DESC",
                     (user_id,)).fetchall()
    return [dict(r) for r in rows]


def revoke_api_key(c, user_id: str, key_id: str) -> bool:
    cur = c.execute("UPDATE api_keys SET active=0, revoked_at=? "
                    "WHERE id=? AND user_id=? AND active=1",
                    (now_iso(), key_id, user_id))
    return cur.rowcount > 0


def resolve_api_key(c, raw: str):
    """Trả về principal cho API key của khách, hoặc None nếu không hợp lệ."""
    if not raw or not raw.startswith("qr_live_"):
        return None
    row = c.execute(
        "SELECT k.id AS key_id, k.user_id, u.plan, u.is_admin, u.active AS user_active "
        "FROM api_keys k JOIN users u ON u.id=k.user_id "
        "WHERE k.key_hash=? AND k.active=1", (_key_hash(raw),)).fetchone()
    if not row or not row["user_active"]:
        return None
    c.execute("UPDATE api_keys SET last_used_at=? WHERE id=?",
              (now_iso(), row["key_id"]))
    plan = row["plan"] if row["plan"] in PLANS else DEFAULT_PLAN
    return {"key": raw, "role": "admin" if row["is_admin"] else "user",
            "user_id": row["user_id"], "api_key_id": row["key_id"], "plan": plan}


# ---------- Đo lượng dùng & hạn mức gói ----------
def record_usage(c, user_id: str, api_key_id: str, endpoint: str):
    c.execute("INSERT INTO usage_events(user_id,api_key_id,endpoint,created_at) "
              "VALUES (?,?,?,?)", (user_id, api_key_id, endpoint, now_iso()))


def monthly_usage(c, user_id: str) -> int:
    return c.execute("SELECT COUNT(*) FROM usage_events "
                     "WHERE user_id=? AND substr(created_at,1,7)=?",
                     (user_id, month_prefix())).fetchone()[0]


def usage_summary(c, user: dict) -> dict:
    plan = PLANS.get(user.get("plan") or DEFAULT_PLAN, PLANS[DEFAULT_PLAN])
    used = monthly_usage(c, user["id"])
    return {"plan": user.get("plan") or DEFAULT_PLAN, "plan_name": plan["name"],
            "month": month_prefix(), "used": used,
            "quota": plan["monthly_quota"],
            "remaining": max(0, plan["monthly_quota"] - used),
            "rate_per_minute": plan["rate_per_minute"],
            "max_dynamic": plan["max_dynamic"], "batch_max": plan["batch_max"]}


# ---------- Xác thực 2 lớp TOTP (RFC 6238, chỉ dùng thư viện chuẩn) ----------
# Chống chiếm tài khoản rồi tráo đích QR / tài khoản nhận tiền (góp ý Claude).
# Secret TOTP được mã hóa khi lưu DB bằng khóa ký hệ thống (QR_SECRET_KEY),
# không lưu dạng rõ.
def _totp_keystream(secret: bytes, nonce: bytes, n: int) -> bytes:
    out, counter = b"", 0
    while len(out) < n:
        out += hmac.new(secret, nonce + counter.to_bytes(4, "big"),
                        hashlib.sha256).digest()
        counter += 1
    return out[:n]


def encrypt_totp_secret(c, raw_b32: str) -> str:
    nonce = secrets.token_bytes(12)
    data = raw_b32.encode()
    ks = _totp_keystream(get_secret(c), nonce, len(data))
    cipher = bytes(a ^ b for a, b in zip(data, ks))
    return "enc:" + base64.b64encode(nonce + cipher).decode()


def decrypt_totp_secret(c, stored: str) -> str:
    if not stored:
        return ""
    if not stored.startswith("enc:"):
        return stored  # dữ liệu cũ (nếu có)
    blob = base64.b64decode(stored[4:])
    nonce, cipher = blob[:12], blob[12:]
    ks = _totp_keystream(get_secret(c), nonce, len(cipher))
    return bytes(a ^ b for a, b in zip(cipher, ks)).decode()


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp_code(secret_b32: str, at: float | None = None, digits: int = 6) -> str:
    counter = int((at if at is not None else time.time()) // 30)
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def verify_totp(secret_b32: str, code: str) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6 or not secret_b32:
        return False
    now = time.time()
    # Chấp nhận lệch một bước 30 giây (đồng hồ điện thoại lệch nhẹ)
    return any(hmac.compare_digest(totp_code(secret_b32, now + delta), code)
               for delta in (-30, 0, 30))


def totp_status(u: dict) -> dict:
    return {"totp_enabled": bool(u.get("totp_enabled"))}


# ---------- Nhật ký thay đổi + cảnh báo chủ quán ----------
# Mọi thay đổi nhạy cảm (đổi đích QR động, đổi gói, bật/tắt 2FA, tạo/thu hồi
# API key) đều ghi audit log; thay đổi đích QR/gói/2FA còn tạo cảnh báo
# (notification) cho chủ tài khoản xem trong trang chủ quán/dashboard.
def audit(c, user_id, action: str, detail: str = "", ip: str = ""):
    c.execute("INSERT INTO audit_log(user_id,action,detail,ip,created_at) "
              "VALUES (?,?,?,?,?)",
              (user_id, action, (detail or "")[:500], ip or "", now_iso()))


def notify(c, user_id, title: str, body: str = ""):
    if not user_id:
        return
    c.execute("INSERT INTO notifications(user_id,title,body,created_at) "
              "VALUES (?,?,?,?)", (user_id, title[:200], (body or "")[:500], now_iso()))


def audit_and_notify(c, user_id, action: str, detail: str = "", ip: str = "",
                     title: str = ""):
    audit(c, user_id, action, detail, ip)
    if title:
        notify(c, user_id, title, detail)


def list_audit(c, user_id: str, limit: int = 100):
    rows = c.execute("SELECT id,action,detail,ip,created_at FROM audit_log "
                     "WHERE user_id=? ORDER BY id DESC LIMIT ?",
                     (user_id, limit)).fetchall()
    return [dict(r) for r in rows]


def list_notifications(c, user_id: str, limit: int = 50):
    rows = c.execute("SELECT id,title,body,is_read,created_at FROM notifications "
                     "WHERE user_id=? ORDER BY id DESC LIMIT ?",
                     (user_id, limit)).fetchall()
    return [dict(r) for r in rows]


def mark_notification_read(c, user_id: str, notif_id: int) -> bool:
    cur = c.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?",
                    (notif_id, user_id))
    return cur.rowcount > 0
