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
from PIL import Image, ImageDraw

from app import product
from app.pages import DASHBOARD, LANDING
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
_COUNTED = ("/api/v1/qr/", "/api/v1/dynamic", "/api/v1/payments", "/api/v1/banks")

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

def decode_image(data: bytes):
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

# ---------- Dynamic QR ----------
class DynamicIn(BaseModel):
    target_url: str
    name: str = ""
    expires_at: str | None = None
    max_scans: int | None = Field(default=None, gt=0)  # hết lượt quét thì mã tự tắt

def check_url(u):
    if urlparse(u).scheme not in ("http", "https"):
        raise HTTPException(422, "target_url phải là http/https")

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
def update_dynamic(code: str, body: DynamicIn, user=Depends(auth())):
    check_url(body.target_url)
    with db() as c:
        own_or_404(c.execute("SELECT * FROM dynamic_qr WHERE code=?",
                             (code,)).fetchone(), user)
        c.execute("UPDATE dynamic_qr SET target_url=?, name=?, expires_at=?, max_scans=?, updated_at=? WHERE code=?",
                  (body.target_url, body.name, body.expires_at, body.max_scans, now_iso(), code))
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
    return {"code": code, "active": False}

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
    async with httpx.AsyncClient(timeout=5) as client:
        for h in hooks:
            if event not in json.loads(h["events"]): continue
            sig = hmac.new(h["secret"].encode(), body, hashlib.sha256).hexdigest()
            status, detail = "failed", ""
            try:
                r = await client.post(h["url"], content=body, headers={
                    "Content-Type": "application/json", "X-QR-Signature": sig, "X-QR-Event": event})
                status, detail = ("ok" if r.status_code < 300 else "failed"), str(r.status_code)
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
def login(body: LoginIn):
    with db() as c:
        u = product.get_user_by_email(c, body.email)
        if not u or not u.get("active") \
                or not product.verify_password(body.password, u["password_hash"]):
            raise HTTPException(401, "Email hoặc mật khẩu không đúng")
        token = product.make_session_token(c, u["id"])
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
        return product.create_api_key(c, u["id"], body.name or "Mặc định")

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
    log.info("Admin đổi gói %s -> %s", user_id, body.plan)
    return product.public_user(u)

@app.get("/", response_class=HTMLResponse)
def landing():
    return LANDING

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    return DASHBOARD
