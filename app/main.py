"""QR Code API v2.0.0 — sản phẩm dịch vụ QR/VietQR bán được.

Tính năng: tạo QR (text/URL/VietQR thật chuẩn EMVCo/WiFi/vCard/thanh toán
mô phỏng/custom JSON, kèm logo, xuất PNG/SVG), giải mã QR từ ảnh upload,
tạo hàng loạt từ CSV, Dynamic QR (đổi đích không tạo lại mã, giới hạn lượt
quét, thống kê theo ngày/thiết bị), webhook, mô phỏng thanh toán, lưu trữ
ảnh QR, rate limit, xử lý đồng thời (async + threadpool).

Lớp sản phẩm (app/product.py): tài khoản người dùng, API key theo khách
hàng, gói dịch vụ + hạn mức tháng, đo lượng dùng, dashboard quản trị,
nâng gói thủ công bởi admin. Tương thích ngược API v1.1.0 (key môi trường
QR_API_KEYS vẫn dùng được; ở QR_ENV=production key demo bị tắt).
"""
import asyncio, base64, csv, hashlib, hmac, io, ipaddress, json, logging, os, re, secrets, socket, sqlite3, time, uuid, zipfile
from collections import defaultdict, deque
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import cv2
import httpx
import numpy as np
import qrcode
from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from PIL import Image, ImageDraw, ImageFont

from app import product
from app.pages import DASHBOARD, LANDING, SHOP
from app.vietqr import BANKS, parse_vietqr, vcard_payload, vietqr_payload, wifi_payload
from pydantic import BaseModel, Field
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q

logging.basicConfig(level=os.getenv("QR_LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("qr-api")

BASE = Path(__file__).resolve().parent.parent
STORAGE = Path(os.getenv("QR_STORAGE_DIR", BASE / "storage" / "qr"))
STORAGE.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("QR_DB_PATH", BASE / "storage" / "qr.db"))
MAX_UPLOAD = 5 * 1024 * 1024
MAX_BODY = int(os.getenv("QR_MAX_BODY_BYTES", str(6 * 1024 * 1024)))
RATE_LIMIT = int(os.getenv("QR_RATE_LIMIT_PER_MINUTE", "120"))
ENV = os.getenv("QR_ENV", "development")

def _keys():
    raw = os.getenv("QR_API_KEYS")
    if raw is None:
        if ENV == "production":
            log.warning("QR_ENV=production nhưng chưa đặt QR_API_KEYS: "
                        "key demo bị tắt, chỉ dùng API key khách hàng/admin tạo qua hệ thống")
            return {}
        raw = "demo-user-key:user,demo-admin-key:admin"
    out = {}
    for part in raw.split(","):
        if ":" in part:
            k, r = part.strip().rsplit(":", 1); out[k] = r
    return out
API_KEYS = _keys()
ROLE_RANK = {"user": 1, "admin": 2}

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn; conn.commit()
    finally:
        conn.close()

def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS dynamic_qr(
          code TEXT PRIMARY KEY, name TEXT, target_url TEXT NOT NULL,
          owner TEXT, created_at TEXT, updated_at TEXT, expires_at TEXT,
          scan_count INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS scans(
          id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, scanned_at TEXT,
          user_agent TEXT, ip TEXT);
        CREATE TABLE IF NOT EXISTS webhooks(
          id TEXT PRIMARY KEY, url TEXT NOT NULL, events TEXT, secret TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS webhook_logs(
          id INTEGER PRIMARY KEY AUTOINCREMENT, webhook_id TEXT, event TEXT,
          status TEXT, detail TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS payments(
          id TEXT PRIMARY KEY, amount INTEGER, currency TEXT, note TEXT,
          status TEXT, qr_content TEXT, created_at TEXT, paid_at TEXT);
        """)
        cols = [r[1] for r in c.execute("PRAGMA table_info(dynamic_qr)")]
        if "max_scans" not in cols:
            c.execute("ALTER TABLE dynamic_qr ADD COLUMN max_scans INTEGER")
        product.init_product_db(c)
init_db()

app = FastAPI(title="Orbix QR — QR Code API", version="2.0.0",
              description="Dịch vụ tạo/giải mã QR, VietQR chuẩn EMVCo, QR WiFi/vCard/logo, tạo hàng loạt CSV, Dynamic QR + thống kê, webhook, tài khoản khách hàng + API key theo gói dịch vụ.")
app.add_middleware(CORSMiddleware,
                   allow_origins=os.getenv("QR_CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])

_hits = defaultdict(deque)
_rate_cache = {}  # hash(key khách) -> (giới hạn/phút theo gói, hết hạn cache)

def _plan_rate(raw_key: str) -> int:
    if not raw_key.startswith("qr_live_"):
        return RATE_LIMIT
    h = hashlib.sha256(raw_key.encode()).hexdigest()
    cached = _rate_cache.get(h)
    if cached and cached[1] > time.time():
        return cached[0]
    rate = RATE_LIMIT
    try:
        with db() as c:
            p = product.resolve_api_key(c, raw_key)
        if p:
            rate = product.PLANS[p["plan"]]["rate_per_minute"]
    except Exception:
        log.exception("Không tra được gói cho rate limit")
    _rate_cache[h] = (rate, time.time() + 60)
    return rate

@app.middleware("http")
async def guard(request: Request, call_next):
    started = time.time()
    request_id = secrets.token_hex(6)
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY:
        return JSONResponse({"detail": "Dữ liệu gửi lên quá lớn"}, status_code=413)
    now = time.time()
    raw_key = request.headers.get("x-api-key", "")
    bucket = raw_key or (request.client.host if request.client else "?")
    limit = _plan_rate(raw_key) if raw_key else RATE_LIMIT
    q = _hits[bucket]
    while q and q[0] < now - 60: q.popleft()
    if len(q) >= limit:
        return JSONResponse(
            {"detail": "Vượt giới hạn tốc độ của gói, thử lại sau ít phút"},
            status_code=429, headers={"Retry-After": "60"})
    q.append(now)
    try:
        resp = await call_next(request)
    except Exception:
        log.exception("Lỗi không xử lý được %s %s [%s]",
                      request.method, request.url.path, request_id)
        resp = JSONResponse({"detail": "Lỗi hệ thống, vui lòng thử lại"},
                            status_code=500)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Request-ID"] = request_id
    if ENV == "production":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    log.info("%s %s -> %s %.0fms [%s]", request.method, request.url.path,
             resp.status_code, (time.time() - started) * 1000, request_id)
    return resp

# Endpoint tính vào hạn mức tháng của gói (đăng nhập/xem hạn mức không tính)
_COUNTED = ("/api/v1/qr/", "/api/v1/dynamic", "/api/v1/payments", "/api/v1/banks",
            "/api/v1/print", "/v2/generate")

def _principal(x_api_key: str, authorization: str):
    """Nhận diện người gọi: key môi trường (chủ hệ thống), API key khách
    hàng (qr_live_...) hoặc phiên dashboard (Bearer token)."""
    role = API_KEYS.get(x_api_key)
    if role:
        return {"key": x_api_key, "role": role, "user_id": None, "plan": None}
    with db() as c:
        if x_api_key:
            p = product.resolve_api_key(c, x_api_key)
            if p:
                return p
        if authorization.lower().startswith("bearer "):
            uid = product.parse_session_token(c, authorization[7:].strip())
            if uid:
                u = product.get_user(c, uid)
                if u and u.get("active"):
                    return {"key": "", "role": "admin" if u.get("is_admin") else "user",
                            "user_id": uid, "api_key_id": None,
                            "plan": u.get("plan") if u.get("plan") in product.PLANS
                            else product.DEFAULT_PLAN}
    return None

def auth(min_role="user"):
    def dep(request: Request, x_api_key: str = Header(default=""),
            authorization: str = Header(default="")):
        p = _principal(x_api_key, authorization)
        if not p:
            raise HTTPException(401, "Chưa đăng nhập hoặc API key không hợp lệ "
                                     "(header X-API-Key hoặc Authorization: Bearer)")
        if ROLE_RANK.get(p["role"], 0) < ROLE_RANK[min_role]:
            raise HTTPException(403, f"Cần quyền {min_role}")
        # Hạn mức gói cho khách hàng (key môi trường/chủ hệ thống không giới hạn)
        if p.get("user_id") and p["role"] != "admin" \
                and request.url.path.startswith(_COUNTED):
            plan = product.PLANS[p["plan"]]
            with db() as c:
                used = product.monthly_usage(c, p["user_id"])
                if used >= plan["monthly_quota"]:
                    raise HTTPException(
                        429, f"Đã hết hạn mức gói {plan['name']} tháng này "
                             f"({used}/{plan['monthly_quota']} lượt). "
                             "Nâng gói để tiếp tục.")
                product.record_usage(c, p["user_id"], p.get("api_key_id"),
                                     request.url.path)
        return p
    return dep

def own_or_404(row, user):
    """Khách hàng chỉ thấy/sửa Dynamic QR của mình (trả 404 để không lộ
    sự tồn tại của mã người khác). Key môi trường giữ quyền như bản cũ."""
    if not row:
        raise HTTPException(404, "Không tìm thấy mã")
    if user.get("user_id") and user["role"] != "admin" \
            and row["owner"] != user["user_id"]:
        raise HTTPException(404, "Không tìm thấy mã")
    return row

EC = {"L": ERROR_CORRECT_L, "M": ERROR_CORRECT_M, "Q": ERROR_CORRECT_Q, "H": ERROR_CORRECT_H}

def make_qr_png(content: str, box_size=10, border=4, ec="M", fg="#000000", bg="#ffffff",
                logo_bytes: bytes | None = None) -> bytes:
    if logo_bytes:
        ec = "H"  # logo che một phần mã, cần mức sửa lỗi cao nhất
    qr = qrcode.QRCode(error_correction=EC[ec], box_size=box_size, border=border)
    qr.add_data(content); qr.make(fit=True)
    img = qr.make_image(fill_color=fg, back_color=bg).convert("RGB")
    if logo_bytes:
        logo = Image.open(io.BytesIO(logo_bytes)).convert("RGBA")
        side = max(24, img.width // 4)  # logo chiếm tối đa ~25% chiều ngang
        logo.thumbnail((side, side))
        pad = max(4, side // 12)
        box_w, box_h = logo.width + pad * 2, logo.height + pad * 2
        x, y = (img.width - box_w) // 2, (img.height - box_h) // 2
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([x, y, x + box_w, y + box_h], radius=pad * 2, fill=bg)
        img.paste(logo, (x + pad, y + pad), logo)
    buf = io.BytesIO(); img.save(buf, format="PNG"); return buf.getvalue()

def make_qr_svg(content: str, box_size=10, border=4, ec="M") -> bytes:
    from qrcode.image.svg import SvgPathImage
    qr = qrcode.QRCode(error_correction=EC[ec], box_size=box_size, border=border,
                       image_factory=SvgPathImage)
    qr.add_data(content); qr.make(fit=True)
    buf = io.BytesIO(); qr.make_image().save(buf); return buf.getvalue()

def now_iso(): return datetime.now(timezone.utc).isoformat()

class GenerateIn(BaseModel):
    content: str | None = Field(default=None, max_length=4000)
    type: str = "text"  # text | url | vietqr | wifi | vcard | payment | custom
    payment: dict | None = None
    wifi: dict | None = None
    vcard: dict | None = None
    custom: dict | None = None
    logo_base64: str | None = Field(default=None, max_length=2_800_000)  # PNG/JPG ~2MB
    box_size: int = Field(default=10, ge=1, le=40)
    border: int = Field(default=4, ge=0, le=16)
    error_correction: str = "M"
    foreground: str = "#000000"
    background: str = "#ffffff"
    save: bool = False

def build_content(body: GenerateIn) -> str:
    try:
        if body.type == "vietqr":
            p = body.payment or {}
            for f in ("bank", "account"):
                if f not in p: raise HTTPException(422, f"payment.{f} là bắt buộc")
            return vietqr_payload(p["bank"], str(p["account"]),
                                  int(p["amount"]) if p.get("amount") else None,
                                  p.get("note", ""), bool(p.get("to_card")))
        if body.type == "wifi":
            w = body.wifi or {}
            return wifi_payload(w.get("ssid", ""), w.get("password", ""),
                                w.get("security", "WPA"), bool(w.get("hidden")))
        if body.type == "vcard":
            v = body.vcard or {}
            return vcard_payload(v.get("name", ""), v.get("phone", ""), v.get("email", ""),
                                 v.get("org", ""), v.get("title", ""), v.get("url", ""),
                                 v.get("address", ""))
    except ValueError as e:
        raise HTTPException(422, str(e))
    if body.type == "payment":
        p = body.payment or {}
        for f in ("bank", "account", "amount"):
            if f not in p: raise HTTPException(422, f"payment.{f} là bắt buộc")
        # Chuỗi mô phỏng kiểu VietQR/EMVCo rút gọn cho demo; khi tích hợp thật thay bằng chuẩn ngân hàng.
        return (f"VIETQR-SIM|bank={p['bank']}|account={p['account']}|amount={p['amount']}"
                f"|currency={p.get('currency','VND')}|note={p.get('note','')}")
    if body.type == "custom":
        if body.custom is None: raise HTTPException(422, "custom là bắt buộc")
        return json.dumps(body.custom, ensure_ascii=False)
    if not body.content: raise HTTPException(422, "content là bắt buộc")
    if body.type == "url" and urlparse(body.content).scheme not in ("http", "https"):
        raise HTTPException(422, "URL phải bắt đầu bằng http:// hoặc https://")
    return body.content

@app.get("/health")
def health():
    try:
        with db() as c:
            c.execute("SELECT 1")
        db_ok = True
    except Exception:
        log.exception("Health check: DB lỗi")
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "version": "2.0.0",
            "env": ENV, "db": db_ok, "time": now_iso()}

@app.get("/api/v1/plans")
def list_plans():
    """Bảng gói dịch vụ (giá đề xuất, chưa duyệt)."""
    return {"plans": [{"id": pid, **p} for pid, p in product.PLANS.items()],
            "note": "Giá đề xuất, chưa phải giá bán chính thức. Nâng gói bằng "
                    "chuyển khoản rồi liên hệ quản trị kích hoạt."}

@app.post("/api/v1/qr/generate")
async def generate(body: GenerateIn, format: str = "json", user=Depends(auth())):
    if body.error_correction not in EC: raise HTTPException(422, "error_correction phải là L/M/Q/H")
    content = build_content(body)
    if format == "svg":
        if body.logo_base64: raise HTTPException(422, "Logo chỉ hỗ trợ format=png/json")
        svg = await run_in_threadpool(make_qr_svg, content, body.box_size, body.border,
                                      body.error_correction)
        return Response(svg, media_type="image/svg+xml")
    logo = None
    if body.logo_base64:
        try:
            logo = base64.b64decode(body.logo_base64, validate=True)
            Image.open(io.BytesIO(logo)).verify()
        except Exception:
            raise HTTPException(422, "logo_base64 không phải ảnh hợp lệ")
    png = await run_in_threadpool(make_qr_png, content, body.box_size, body.border,
                                  body.error_correction, body.foreground, body.background, logo)
    saved = None
    if body.save:
        name = hashlib.sha256(png).hexdigest()[:24] + ".png"
        (STORAGE / name).write_bytes(png); saved = f"/api/v1/qr/files/{name}"
    if format == "png":
        return Response(png, media_type="image/png")
    return {"content": content, "image_base64": base64.b64encode(png).decode(),
            "saved_url": saved, "bytes": len(png)}

@app.get("/api/v1/qr/files/{name}")
def qr_file(name: str, user=Depends(auth())):
    path = (STORAGE / Path(name).name).resolve()
    if STORAGE.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "Không tìm thấy file")
    return Response(path.read_bytes(), media_type="image/png")

MAX_IMAGE_PIXELS = 40_000_000  # chống ảnh "bom" làm sập bộ giải mã

def decode_image(data: bytes):
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ("PNG", "JPEG", "WEBP", "BMP"):
                raise ValueError("Chỉ nhận ảnh PNG/JPEG/WEBP/BMP")
            if probe.width * probe.height > MAX_IMAGE_PIXELS \
                    or probe.width > 10000 or probe.height > 10000:
                raise ValueError("Ảnh quá lớn (tối đa 10000x10000, 40 triệu điểm ảnh)")
            probe.verify()
    except ValueError:
        raise
    except Exception:
        raise ValueError("File không phải ảnh hợp lệ")
    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None: raise ValueError("File không phải ảnh hợp lệ")
    detector = cv2.QRCodeDetector()
    ok, texts, points, _ = detector.detectAndDecodeMulti(img)
    results = [t for t in (texts or []) if t]
    if not results:
        text, pts, _ = detector.detectAndDecode(img)
        if text: results = [text]
    return results

@app.post("/api/v1/qr/decode")
async def decode(file: UploadFile = File(...), user=Depends(auth())):
    data = await file.read()
    if len(data) > MAX_UPLOAD: raise HTTPException(413, "Ảnh tối đa 5MB")
    try:
        results = await run_in_threadpool(decode_image, data)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"count": len(results), "results": results}

def _ip(request: Request) -> str:
    return request.client.host if request.client else ""

def _audit(user, action, detail="", request=None, title="", owner_id=None):
    """Ghi nhật ký + cảnh báo chủ quán cho thay đổi nhạy cảm."""
    uid = owner_id or user.get("user_id")
    with db() as c:
        product.audit_and_notify(c, uid, action, detail,
                                 _ip(request) if request else "", title)

# ---------- Dynamic QR ----------
class DynamicIn(BaseModel):
    target_url: str
    name: str = ""
    expires_at: str | None = None
    max_scans: int | None = Field(default=None, gt=0)  # hết lượt quét thì mã tự tắt

def check_url(u):
    """Chống lạm dụng redirect: chỉ http/https, không nhúng thông tin đăng
    nhập, không trỏ về localhost/địa chỉ nội bộ, giới hạn độ dài."""
    if not u or len(u) > 2048:
        raise HTTPException(422, "target_url không hợp lệ hoặc quá dài")
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HTTPException(422, "target_url phải là http/https")
    if p.username or p.password:
        raise HTTPException(422, "target_url không được chứa thông tin đăng nhập")
    host = p.hostname.lower()
    if host in ("localhost",) or host.endswith(".local") or host.endswith(".internal"):
        raise HTTPException(422, "target_url không được trỏ về địa chỉ nội bộ")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise HTTPException(422, "target_url không được trỏ về địa chỉ nội bộ")
    except ValueError:
        pass  # tên miền thường, không phải IP literal

@app.post("/api/v1/dynamic", status_code=201)
def create_dynamic(body: DynamicIn, request: Request, user=Depends(auth()),
                   x_user_id: str = Header(default="")):
    check_url(body.target_url)
    code = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]
    owner = user.get("user_id") or x_user_id or user["role"]
    with db() as c:
        if user.get("user_id") and user["role"] != "admin":
            plan = product.PLANS[user["plan"]]
            count = c.execute("SELECT COUNT(*) FROM dynamic_qr "
                              "WHERE owner=? AND active=1", (owner,)).fetchone()[0]
            if count >= plan["max_dynamic"]:
                raise HTTPException(
                    429, f"Gói {plan['name']} tối đa {plan['max_dynamic']} "
                         "Dynamic QR đang hoạt động. Nâng gói để tạo thêm.")
        c.execute("INSERT INTO dynamic_qr(code,name,target_url,owner,created_at,updated_at,"
                  "expires_at,scan_count,active,max_scans) VALUES (?,?,?,?,?,?,?,0,1,?)",
                  (code, body.name, body.target_url, owner,
                   now_iso(), now_iso(), body.expires_at, body.max_scans))
    _audit(user, "dynamic.create", f"Tạo mã {code} -> {body.target_url}", request)
    base = str(request.base_url).rstrip("/")
    return {"code": code, "short_url": f"{base}/r/{code}",
            "qr_url": f"{base}/api/v1/dynamic/{code}/qr.png", "target_url": body.target_url}

@app.get("/api/v1/dynamic")
def list_dynamic(user=Depends(auth())):
    with db() as c:
        if user.get("user_id") and user["role"] != "admin":
            rows = c.execute("SELECT * FROM dynamic_qr WHERE owner=? "
                             "ORDER BY created_at DESC LIMIT 500",
                             (user["user_id"],)).fetchall()
        else:
            rows = c.execute("SELECT * FROM dynamic_qr ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]

@app.put("/api/v1/dynamic/{code}")
def update_dynamic(code: str, body: DynamicIn, request: Request, user=Depends(auth())):
    check_url(body.target_url)
    with db() as c:
        row = own_or_404(c.execute("SELECT * FROM dynamic_qr WHERE code=?",
                                   (code,)).fetchone(), user)
        old_url = row["target_url"]
        c.execute("UPDATE dynamic_qr SET target_url=?, name=?, expires_at=?, max_scans=?, updated_at=? WHERE code=?",
                  (body.target_url, body.name, body.expires_at, body.max_scans, now_iso(), code))
    if old_url != body.target_url:
        _audit(user, "dynamic.target_changed",
               f"Mã {code}: {old_url} -> {body.target_url}", request,
               title="Link đích QR đã thay đổi",
               owner_id=row["owner"] if str(row["owner"]).startswith("usr_") else None)
    return {"code": code, "target_url": body.target_url, "updated_at": now_iso()}

@app.delete("/api/v1/dynamic/{code}")
def delete_dynamic(code: str, user=Depends(auth())):
    # Khách tắt mã của mình; tắt mã người khác cần quyền admin (như bản cũ
    # key môi trường user không xóa được — giữ tương thích).
    with db() as c:
        row = own_or_404(c.execute("SELECT * FROM dynamic_qr WHERE code=?",
                                   (code,)).fetchone(), user)
        if not user.get("user_id") and user["role"] != "admin":
            raise HTTPException(403, "Cần quyền admin")
        c.execute("UPDATE dynamic_qr SET active=0 WHERE code=?", (code,))
    _audit(user, "dynamic.deactivate", f"Tắt mã {code}", None,
           title="Một mã QR đã bị tắt",
           owner_id=row["owner"] if str(row["owner"]).startswith("usr_") else None)
    return {"code": code, "active": False}

@app.post("/api/v1/dynamic/{code}/activate")
def activate_dynamic(code: str, user=Depends(auth())):
    with db() as c:
        row = own_or_404(c.execute("SELECT * FROM dynamic_qr WHERE code=?",
                                   (code,)).fetchone(), user)
        c.execute("UPDATE dynamic_qr SET active=1, updated_at=? WHERE code=?",
                  (now_iso(), code))
    _audit(user, "dynamic.activate", f"Bật lại mã {code}", None,
           owner_id=row["owner"] if str(row["owner"]).startswith("usr_") else None)
    return {"code": code, "active": True}

@app.get("/api/v1/dynamic/{code}/qr.png")
async def dynamic_qr(code: str, request: Request):
    with db() as c:
        row = c.execute("SELECT * FROM dynamic_qr WHERE code=? AND active=1", (code,)).fetchone()
    if not row: raise HTTPException(404, "Không tìm thấy mã")
    short = f"{str(request.base_url).rstrip('/')}/r/{code}"
    png = await run_in_threadpool(make_qr_png, short)
    return Response(png, media_type="image/png")

@app.get("/r/{code}")
def redirect_dynamic(code: str, request: Request, background: BackgroundTasks):
    with db() as c:
        row = c.execute("SELECT * FROM dynamic_qr WHERE code=? AND active=1", (code,)).fetchone()
        if not row: raise HTTPException(404, "Mã QR không tồn tại hoặc đã tắt")
        if row["expires_at"] and row["expires_at"] < now_iso():
            raise HTTPException(410, "Mã QR đã hết hạn")
        if row["max_scans"] and row["scan_count"] >= row["max_scans"]:
            raise HTTPException(410, "Mã QR đã hết lượt quét")
        c.execute("UPDATE dynamic_qr SET scan_count=scan_count+1 WHERE code=?", (code,))
        c.execute("INSERT INTO scans(code,scanned_at,user_agent,ip) VALUES (?,?,?,?)",
                  (code, now_iso(), request.headers.get("user-agent", ""),
                   request.client.host if request.client else ""))
    background.add_task(fire_webhooks, "qr.scanned",
                        {"code": code, "target_url": row["target_url"], "scanned_at": now_iso()})
    return RedirectResponse(row["target_url"], status_code=302)

@app.get("/api/v1/dynamic/{code}/stats")
def dynamic_stats(code: str, user=Depends(auth())):
    with db() as c:
        row = own_or_404(c.execute("SELECT * FROM dynamic_qr WHERE code=?",
                                   (code,)).fetchone(), user)
        scans = c.execute("SELECT scanned_at,user_agent FROM scans WHERE code=? ORDER BY id DESC LIMIT 50",
                          (code,)).fetchall()
        by_day = c.execute("SELECT substr(scanned_at,1,10) AS day, COUNT(*) AS scans FROM scans "
                           "WHERE code=? GROUP BY day ORDER BY day DESC LIMIT 30", (code,)).fetchall()
        uas = [r[0] or "" for r in c.execute("SELECT user_agent FROM scans WHERE code=?", (code,))]
        unique_ips = c.execute("SELECT COUNT(DISTINCT ip) FROM scans WHERE code=?", (code,)).fetchone()[0]
    devices, browsers = defaultdict(int), defaultdict(int)
    for ua in uas:
        devices[device_of(ua)] += 1; browsers[browser_of(ua)] += 1
    return {**dict(row), "recent_scans": [dict(s) for s in scans],
            "by_day": [dict(d) for d in by_day], "by_device": dict(devices),
            "by_browser": dict(browsers), "unique_ips": unique_ips}

def device_of(ua: str) -> str:
    u = ua.lower()
    if any(k in u for k in ("ipad", "tablet")): return "tablet"
    if any(k in u for k in ("mobile", "iphone", "android")): return "mobile"
    return "desktop" if u else "unknown"

def browser_of(ua: str) -> str:
    for name, key in (("Edge", "edg/"), ("Chrome", "chrome/"), ("Firefox", "firefox/"),
                      ("Safari", "safari/")):
        if key in ua.lower(): return name
    return "other" if ua else "unknown"

# ---------- Webhook ----------
class WebhookIn(BaseModel):
    url: str
    events: list[str] = ["qr.scanned", "payment.paid"]

def check_webhook_url(u):
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HTTPException(422, "URL webhook không hợp lệ")
    if os.getenv("QR_ALLOW_PRIVATE_WEBHOOKS") != "1":
        try:
            for info in socket.getaddrinfo(p.hostname, None):
                ip = ipaddress.ip_address(info[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local:
                    raise HTTPException(422, "Webhook tới địa chỉ nội bộ bị chặn (chống SSRF)")
        except socket.gaierror:
            raise HTTPException(422, "Không phân giải được tên miền webhook")

@app.post("/api/v1/webhooks", status_code=201)
def create_webhook(body: WebhookIn, user=Depends(auth("admin"))):
    check_webhook_url(body.url)
    wid, secret = uuid.uuid4().hex[:12], secrets.token_hex(16)
    with db() as c:
        c.execute("INSERT INTO webhooks VALUES (?,?,?,?,?)",
                  (wid, body.url, json.dumps(body.events), secret, now_iso()))
    return {"id": wid, "url": body.url, "events": body.events, "secret": secret,
            "note": "Lưu secret để kiểm tra header X-QR-Signature (HMAC-SHA256 của body)"}

async def fire_webhooks(event: str, payload: dict):
    with db() as c:
        hooks = c.execute("SELECT * FROM webhooks").fetchall()
    body = json.dumps({"event": event, "data": payload}).encode()
    async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
        for h in hooks:
            if event not in json.loads(h["events"]): continue
            sig = hmac.new(h["secret"].encode(), body, hashlib.sha256).hexdigest()
            status, detail = "failed", ""
            try:
                check_webhook_url(h["url"])  # DNS có thể đã đổi từ lúc tạo
                r = await client.post(h["url"], content=body, headers={
                    "Content-Type": "application/json", "X-QR-Signature": sig, "X-QR-Event": event})
                status, detail = ("ok" if r.status_code < 300 else "failed"), str(r.status_code)
            except HTTPException as e:
                detail = f"blocked: {e.detail}"
            except Exception as e:
                detail = type(e).__name__
            with db() as c:
                c.execute("INSERT INTO webhook_logs(webhook_id,event,status,detail,created_at) VALUES (?,?,?,?,?)",
                          (h["id"], event, status, detail, now_iso()))

# ---------- Thanh toán mô phỏng ----------
class PaymentIn(BaseModel):
    amount: int = Field(gt=0)
    currency: str = "VND"
    note: str = ""
    bank: str = "DEMO"
    account: str = "0000000000"

@app.post("/api/v1/payments/qr", status_code=201)
async def create_payment(body: PaymentIn, user=Depends(auth())):
    pid = "pay_" + uuid.uuid4().hex[:12]
    try:
        content = vietqr_payload(body.bank, body.account, body.amount,
                                 (body.note or pid)[:50])
    except ValueError:
        content = (f"VIETQR-SIM|bank={body.bank}|account={body.account}|amount={body.amount}"
                   f"|currency={body.currency}|note={body.note}|ref={pid}")
    with db() as c:
        c.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,NULL)",
                  (pid, body.amount, body.currency, body.note, "pending", content, now_iso()))
    png = await run_in_threadpool(make_qr_png, content)
    return {"id": pid, "status": "pending", "amount": body.amount, "currency": body.currency,
            "qr_content": content, "image_base64": base64.b64encode(png).decode()}

@app.get("/api/v1/payments/{pid}")
def get_payment(pid: str, user=Depends(auth())):
    with db() as c:
        row = c.execute("SELECT * FROM payments WHERE id=?", (pid,)).fetchone()
    if not row: raise HTTPException(404, "Không tìm thấy giao dịch")
    return dict(row)

@app.post("/api/v1/payments/{pid}/simulate-paid")
def simulate_paid(pid: str, background: BackgroundTasks, user=Depends(auth("admin"))):
    with db() as c:
        cur = c.execute("UPDATE payments SET status='paid', paid_at=? WHERE id=? AND status='pending'",
                        (now_iso(), pid))
        if cur.rowcount == 0: raise HTTPException(404, "Không tìm thấy giao dịch pending")
        row = c.execute("SELECT * FROM payments WHERE id=?", (pid,)).fetchone()
    background.add_task(fire_webhooks, "payment.paid", dict(row))
    return dict(row)

# ---------- Ngân hàng, kiểm tra VietQR, tạo hàng loạt ----------
@app.get("/api/v1/banks")
def list_banks(user=Depends(auth())):
    # Giữ định dạng danh sách như bản cũ; nguồn danh sách ghi ở BANKS_SOURCE
    # trong app/vietqr.py và README. Không phải đối tác VietQR/NAPAS.
    return [{"code": c, "bin": b, "name": n} for c, (b, n) in sorted(BANKS.items())]

class ParseIn(BaseModel):
    payload: str = Field(max_length=4000)

@app.post("/api/v1/qr/vietqr/parse")
def vietqr_parse(body: ParseIn, user=Depends(auth())):
    try:
        return parse_vietqr(body.payload)
    except ValueError as e:
        raise HTTPException(422, str(e))

@app.post("/api/v1/qr/batch")
async def batch_csv(file: UploadFile = File(...), user=Depends(auth())):
    """Upload CSV (cột: content[,name]) -> ZIP chứa PNG từng mã + manifest.csv.
    Tối đa 200 dòng, hợp để in QR bàn/menu/sản phẩm hàng loạt cho cửa hàng."""
    raw = await file.read()
    if len(raw) > MAX_UPLOAD: raise HTTPException(413, "File CSV tối đa 5MB")
    try:
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    except Exception:
        raise HTTPException(422, "File không phải CSV UTF-8 hợp lệ")
    if not rows or "content" not in (rows[0] or {}):
        raise HTTPException(422, "CSV cần cột 'content' (và tùy chọn cột 'name')")
    batch_max = 200
    if user.get("user_id") and user["role"] != "admin":
        batch_max = product.PLANS[user["plan"]]["batch_max"]
    if len(rows) > batch_max:
        raise HTTPException(422, f"Tối đa {batch_max} mã mỗi lần theo gói hiện tại")
    def build_zip():
        buf = io.BytesIO(); manifest = []
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for i, row in enumerate(rows, 1):
                content = (row.get("content") or "").strip()
                if not content: continue
                name = re.sub(r"[^A-Za-z0-9._-]+", "-", (row.get("name") or f"qr-{i}").strip())[:60]
                fname = f"{i:03d}-{name}.png"
                z.writestr(fname, make_qr_png(content))
                manifest.append({"file": fname, "content": content})
            m = io.StringIO(); w = csv.DictWriter(m, fieldnames=["file", "content"])
            w.writeheader(); w.writerows(manifest)
            z.writestr("manifest.csv", m.getvalue())
        return buf.getvalue(), len(manifest)
    data, count = await run_in_threadpool(build_zip)
    if count == 0: raise HTTPException(422, "CSV không có dòng content nào")
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="qr-batch.zip"',
        "X-QR-Count": str(count)})

# ---------- Tài khoản khách hàng, API key, hạn mức, admin ----------
class RegisterIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=120)

class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    totp_code: str | None = Field(default=None, max_length=12)

class KeyIn(BaseModel):
    name: str = Field(default="Mặc định", max_length=80)

class PlanIn(BaseModel):
    plan: str

def _check_email(email: str):
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email or ""):
        raise HTTPException(422, "Email không hợp lệ")

@app.post("/api/v1/auth/register", status_code=201)
def register(body: RegisterIn):
    _check_email(body.email)
    with db() as c:
        if product.get_user_by_email(c, body.email):
            raise HTTPException(409, "Email đã được đăng ký, hãy đăng nhập")
        u = product.create_user(c, body.email, body.password, body.name)
        key = product.create_api_key(c, u["id"], "Mặc định")
        token = product.make_session_token(c, u["id"])
    log.info("Đăng ký tài khoản mới %s", u["id"])
    return {"user": product.public_user(u), "token": token,
            "api_key": key["api_key"],
            "note": "Lưu API key ngay, hệ thống không hiển thị lại được"}

@app.post("/api/v1/auth/login")
def login(body: LoginIn, request: Request):
    with db() as c:
        u = product.get_user_by_email(c, body.email)
        if not u or not u.get("active") \
                or not product.verify_password(body.password, u["password_hash"]):
            raise HTTPException(401, "Email hoặc mật khẩu không đúng")
        if u.get("totp_enabled"):
            secret = product.decrypt_totp_secret(c, u.get("totp_secret") or "")
            if not product.verify_totp(secret, body.totp_code or ""):
                product.audit(c, u["id"], "auth.totp_failed",
                              "Đăng nhập sai mã xác thực 2 lớp", _ip(request))
                raise HTTPException(401, "Cần mã xác thực 2 lớp (6 số) đúng "
                                         "từ ứng dụng Authenticator")
        token = product.make_session_token(c, u["id"])
        product.audit(c, u["id"], "auth.login", "Đăng nhập", _ip(request))
    return {"user": product.public_user(u), "token": token}

def _require_customer(user):
    if not user.get("user_id"):
        raise HTTPException(403, "Endpoint này dành cho tài khoản khách hàng "
                                 "(đăng nhập dashboard hoặc dùng API key qr_live_...)")
    with db() as c:
        u = product.get_user(c, user["user_id"])
    if not u:
        raise HTTPException(401, "Tài khoản không còn tồn tại")
    return u

@app.get("/api/v1/auth/me")
def me(user=Depends(auth())):
    return product.public_user(_require_customer(user))

@app.post("/api/v1/keys", status_code=201)
def create_key(body: KeyIn, user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        created = product.create_api_key(c, u["id"], body.name or "Mặc định")
        product.audit_and_notify(c, u["id"], "api_key.create",
                                 f"Tạo API key '{body.name}'", "",
                                 "API key mới đã được tạo")
    return created

@app.get("/api/v1/keys")
def list_keys(user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        return product.list_api_keys(c, u["id"])

@app.delete("/api/v1/keys/{key_id}")
def revoke_key(key_id: str, user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        if not product.revoke_api_key(c, u["id"], key_id):
            raise HTTPException(404, "Không tìm thấy API key đang hoạt động")
        product.audit_and_notify(c, u["id"], "api_key.revoke",
                                 f"Thu hồi API key {key_id}", "",
                                 "Một API key đã bị thu hồi")
    return {"id": key_id, "active": False}

@app.get("/api/v1/usage")
def usage(user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        return product.usage_summary(c, u)

@app.get("/api/v1/admin/users")
def admin_users(user=Depends(auth("admin"))):
    with db() as c:
        rows = c.execute("SELECT * FROM users ORDER BY created_at DESC LIMIT 500").fetchall()
        out = []
        for r in rows:
            u = dict(r)
            out.append({**product.public_user(u),
                        "usage": product.usage_summary(c, u)})
    return out

@app.put("/api/v1/admin/users/{user_id}/plan")
def admin_set_plan(user_id: str, body: PlanIn, user=Depends(auth("admin"))):
    """Nâng/hạ gói thủ công sau khi khách chuyển khoản (chưa có cổng
    thanh toán tự động — xem BAN-HANG.md)."""
    if body.plan not in product.PLANS:
        raise HTTPException(422, f"plan phải là một trong: {', '.join(product.PLANS)}")
    with db() as c:
        cur = c.execute("UPDATE users SET plan=? WHERE id=?", (body.plan, user_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "Không tìm thấy người dùng")
        u = product.get_user(c, user_id)
        product.audit_and_notify(c, user_id, "plan.changed",
                                 f"Gói dịch vụ đổi thành {body.plan}", "",
                                 "Gói dịch vụ của bạn đã thay đổi")
    log.info("Admin đổi gói %s -> %s", user_id, body.plan)
    return product.public_user(u)


# ---------- Xác thực 2 lớp, nhật ký, cảnh báo ----------
class TotpEnableIn(BaseModel):
    code: str = Field(max_length=12)

class TotpDisableIn(BaseModel):
    password: str = Field(max_length=128)
    code: str = Field(max_length=12)

@app.post("/api/v1/auth/totp/setup")
def totp_setup(user=Depends(auth())):
    """Sinh secret TOTP (chưa bật). Quét bằng Google/Microsoft Authenticator
    rồi gọi /enable kèm mã 6 số để xác nhận."""
    u = _require_customer(user)
    secret = product.new_totp_secret()
    with db() as c:
        c.execute("UPDATE users SET totp_secret=? WHERE id=?",
                  (product.encrypt_totp_secret(c, secret), u["id"]))
    label = f"OrbixQR:{u['email']}"
    return {"secret": secret,
            "otpauth_url": f"otpauth://totp/{label}?secret={secret}&issuer=OrbixQR&digits=6&period=30",
            "note": "Lưu secret nơi an toàn; bật bằng POST /api/v1/auth/totp/enable"}

@app.post("/api/v1/auth/totp/enable")
def totp_enable(body: TotpEnableIn, request: Request, user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        fresh = product.get_user(c, u["id"])
        secret = product.decrypt_totp_secret(c, fresh.get("totp_secret") or "")
        if not secret or not product.verify_totp(secret, body.code):
            raise HTTPException(422, "Mã xác thực không đúng; gọi /setup rồi thử lại")
        c.execute("UPDATE users SET totp_enabled=1 WHERE id=?", (u["id"],))
        product.audit_and_notify(c, u["id"], "auth.totp_enabled",
                                 "Đã bật xác thực 2 lớp", _ip(request),
                                 "Xác thực 2 lớp đã được bật")
    return {"totp_enabled": True}

@app.post("/api/v1/auth/totp/disable")
def totp_disable(body: TotpDisableIn, request: Request, user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        fresh = product.get_user(c, u["id"])
        if not product.verify_password(body.password, fresh["password_hash"]):
            raise HTTPException(401, "Mật khẩu không đúng")
        secret = product.decrypt_totp_secret(c, fresh.get("totp_secret") or "")
        if fresh.get("totp_enabled") and not product.verify_totp(secret, body.code):
            raise HTTPException(422, "Mã xác thực không đúng")
        c.execute("UPDATE users SET totp_enabled=0, totp_secret=NULL WHERE id=?",
                  (u["id"],))
        product.audit_and_notify(c, u["id"], "auth.totp_disabled",
                                 "Đã tắt xác thực 2 lớp", _ip(request),
                                 "Xác thực 2 lớp đã bị tắt")
    return {"totp_enabled": False}

@app.get("/api/v1/audit")
def my_audit(user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        return product.list_audit(c, u["id"])

@app.get("/api/v1/notifications")
def my_notifications(user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        return product.list_notifications(c, u["id"])

@app.post("/api/v1/notifications/{notif_id}/read")
def read_notification(notif_id: int, user=Depends(auth())):
    u = _require_customer(user)
    with db() as c:
        if not product.mark_notification_read(c, u["id"], notif_id):
            raise HTTPException(404, "Không tìm thấy cảnh báo")
    return {"id": notif_id, "is_read": True}

# ---------- Bảng QR in sẵn A6/A5 (bán cho quán) ----------
# Mẫu thanh toán: VietQR TĨNH mã hóa thẳng tài khoản nhận, không qua
# redirect — server sập bảng vẫn dùng được. Tạo mã không xác nhận đã
# nhận tiền; Orbix QR không giữ/thu hộ tiền, không phải đối tác VietQR/NAPAS.
PRINT_SIZES = {"A6": (1240, 1748), "A5": (1748, 2480)}  # 300 dpi
_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
_FONT_REGULAR = [
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

def _font(size: int, bold: bool = True):
    for path in (_FONT_CANDIDATES if bold else _FONT_REGULAR):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

class PrintBoardIn(BaseModel):
    template: str = "payment"  # payment | menu | review
    size: str = "A6"           # A6 | A5
    shop_name: str = Field(default="Quán của bạn", max_length=60)
    subtitle: str = Field(default="", max_length=120)
    content: str | None = Field(default=None, max_length=2048)  # menu/review: URL đích
    bank: str | None = None
    account: str | None = None
    account_name: str = Field(default="", max_length=60)
    amount: int | None = Field(default=None, gt=0)
    note: str = Field(default="", max_length=50)
    logo_base64: str | None = Field(default=None, max_length=2_800_000)

_PRINT_TITLES = {"payment": "Quét mã để thanh toán",
                 "menu": "Quét mã xem menu",
                 "review": "Quét mã đánh giá quán"}

def render_print_board(body: PrintBoardIn) -> bytes:
    if body.template not in _PRINT_TITLES:
        raise HTTPException(422, "template phải là payment/menu/review")
    if body.size not in PRINT_SIZES:
        raise HTTPException(422, "size phải là A6 hoặc A5")
    if body.template == "payment":
        if not body.bank or not body.account:
            raise HTTPException(422, "Mẫu thanh toán cần bank và account")
        try:
            content = vietqr_payload(body.bank, body.account, body.amount, body.note)
        except ValueError as e:
            raise HTTPException(422, str(e))
        lines = [body.account_name, f"{body.bank} · {body.account}"]
        if body.amount:
            lines.append(f"Số tiền: {body.amount:,}đ".replace(",", "."))
    else:
        if not body.content:
            raise HTTPException(422, "Mẫu menu/đánh giá cần content là link đích")
        check_url(body.content)
        content = body.content
        lines = [body.subtitle] if body.subtitle else []
    logo = None
    if body.logo_base64:
        try:
            logo = base64.b64decode(body.logo_base64, validate=True)
            Image.open(io.BytesIO(logo)).verify()
        except Exception:
            raise HTTPException(422, "logo_base64 không phải ảnh hợp lệ")
    w, h = PRINT_SIZES[body.size]
    img = Image.new("RGB", (w, h), "#0a1f3d")
    draw = ImageDraw.Draw(img)
    margin = w // 14
    card = [margin, margin, w - margin, h - margin]
    draw.rounded_rectangle(card, radius=64, fill="#ffffff")
    cx = w // 2
    def center(text, y, font, fill="#14243a"):
        if not text:
            return y
        tw = draw.textlength(text, font=font)
        draw.text((cx - tw / 2, y), text, font=font, fill=fill)
        return y + font.size + 18
    y = margin + 70
    y = center(body.shop_name, y, _font(w // 16))
    y = center(_PRINT_TITLES[body.template], y, _font(w // 22, bold=False), "#5b6d84")
    qr_side = int(w * 0.72)
    qr_png = make_qr_png(content, box_size=20, border=2, ec="M", logo_bytes=logo)
    qr_img = Image.open(io.BytesIO(qr_png)).resize((qr_side, qr_side), Image.NEAREST)
    img.paste(qr_img, (cx - qr_side // 2, y + 30))
    y = y + 30 + qr_side + 50
    for line in lines:
        y = center(line, y, _font(w // 24, bold=False))
    center("Orbix QR · Tạo mã không xác nhận đã nhận tiền", h - margin - 90,
           _font(w // 34, bold=False), "#8aa0b8")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

@app.post("/api/v1/print/board")
async def print_board(body: PrintBoardIn, format: str = "pdf",
                      user=Depends(auth())):
    """Xuất bảng QR in sẵn A6/A5 (300 dpi) dạng PDF hoặc PNG, có logo quán."""
    if format not in ("pdf", "png"):
        raise HTTPException(422, "format phải là pdf hoặc png")
    png = await run_in_threadpool(render_print_board, body)
    if format == "png":
        return Response(png, media_type="image/png", headers={
            "Content-Disposition": f'attachment; filename="bang-qr-{body.template}-{body.size}.png"'})
    def to_pdf():
        img = Image.open(io.BytesIO(png)).convert("RGB")
        out = io.BytesIO()
        img.save(out, format="PDF", resolution=300.0)
        return out.getvalue()
    pdf = await run_in_threadpool(to_pdf)
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="bang-qr-{body.template}-{body.size}.pdf"'})

# ---------- Tương thích POST /v2/generate kiểu vietqr.io ----------
# Endpoint cũ của vietqr.io ngừng từ 01/01/2027 (kiểm chứng 31/12/2026).
# Khách đổi URL sang máy chủ Orbix QR và thay x-api-key bằng API key Orbix
# (qr_live_... hoặc key hệ thống); x-client-id được nhận nhưng không dùng.
# Orbix QR không phải đối tác của VietQR/NAPAS.
class V2GenerateIn(BaseModel):
    accountNo: str | None = None
    accountName: str | None = None
    acqId: str | int | None = None
    amount: str | int | None = None
    addInfo: str | None = None
    format: str | None = None
    template: str | None = None

_V2_TEMPLATES = {"qr_only": (480, 480), "compact": (540, 540),
                 "compact2": (540, 640), "print": (600, 776)}

def _v2_error(code: str, desc: str):
    return JSONResponse({"code": code, "desc": desc}, status_code=200)

@app.post("/v2/generate")
async def v2_generate(body: V2GenerateIn, request: Request,
                      x_api_key: str = Header(default=""),
                      x_client_id: str = Header(default="")):
    principal = _principal(x_api_key, "")
    if not principal and os.getenv("QR_V2_COMPAT_PUBLIC") != "1":
        return JSONResponse(
            {"code": "01", "desc": "Thiếu hoặc sai x-api-key (dùng API key Orbix QR)"},
            status_code=401)
    if principal and principal.get("user_id") and principal["role"] != "admin":
        plan = product.PLANS[principal["plan"]]
        with db() as c:
            if product.monthly_usage(c, principal["user_id"]) >= plan["monthly_quota"]:
                return JSONResponse({"code": "01", "desc": "Đã hết hạn mức gói tháng này"},
                                    status_code=429)
            product.record_usage(c, principal["user_id"],
                                 principal.get("api_key_id"), "/v2/generate")
    if not body.accountNo:
        return _v2_error("11", "Thiếu tham số Mã tài khoản")
    if body.acqId in (None, ""):
        return _v2_error("12", "Thiếu tham số Mã ngân hàng")
    account = str(body.accountNo).strip()
    if not account.isdigit() or not (6 <= len(account) <= 19):
        return _v2_error("21", "Mã tài khoản không hợp lệ")
    acq = str(body.acqId).strip()
    if not (acq.isdigit() and len(acq) == 6):
        return _v2_error("22", "Mã ngân hàng không hợp lệ")
    amount = None
    if body.amount not in (None, ""):
        if not str(body.amount).isdigit() or int(body.amount) <= 0:
            return _v2_error("24", "Số tiền không hợp lệ")
        amount = int(body.amount)
    add_info = (body.addInfo or "").strip()
    if len(add_info) > 50:
        return _v2_error("25", "Nội dung chuyển tiền không hợp lệ")
    try:
        qr_code = vietqr_payload(acq, account, amount, add_info)
    except ValueError as e:
        return _v2_error("21", str(e))
    template = (body.template or "qr_only").lower()
    if template not in _V2_TEMPLATES:
        template = "qr_only"
    def render():
        tw, th = _V2_TEMPLATES[template]
        if template == "qr_only":
            png = make_qr_png(qr_code, box_size=12, border=2)
            return Image.open(io.BytesIO(png)).resize((tw, th), Image.NEAREST)
        img = Image.new("RGB", (tw, th), "#ffffff")
        draw = ImageDraw.Draw(img)
        side = tw - 80
        png = make_qr_png(qr_code, box_size=12, border=2)
        qr_img = Image.open(io.BytesIO(png)).resize((side, side), Image.NEAREST)
        img.paste(qr_img, (40, 30))
        y = 30 + side + 16
        for text in ([body.accountName or "", f"{acq} · {account}"] if template != "compact" else []):
            if text:
                f = _font(24, bold=False)
                draw.text(((tw - draw.textlength(text, font=f)) / 2, y), text,
                          font=f, fill="#14243a")
                y += 34
        return img
    img = await run_in_threadpool(render)
    buf = io.BytesIO(); img.save(buf, format="PNG")
    return {"code": "00", "desc": "Gen VietQR successful!",
            "data": {"acqId": int(acq), "accountName": body.accountName or "",
                     "qrCode": qr_code,
                     "qrDataURL": "data:image/png;base64,"
                                  + base64.b64encode(buf.getvalue()).decode()},
            "note": "Orbix QR không phải đối tác của VietQR/NAPAS. "
                    "Tạo mã không xác nhận đã nhận tiền."}

@app.get("/shop", response_class=HTMLResponse)
def shop_page():
    """Trang chủ quán trên điện thoại: đổi link QR động, xem lượt quét."""
    return SHOP

@app.get("/", response_class=HTMLResponse)
def landing():
    return LANDING

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    return DASHBOARD
