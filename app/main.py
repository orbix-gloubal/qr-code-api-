"""QR Code API - Backend mẫu chào giá freelance.

Tính năng: tạo QR (text/URL/VietQR thật chuẩn EMVCo/WiFi/vCard/thanh toán
mô phỏng/custom JSON, kèm logo, xuất PNG/SVG), giải mã QR từ ảnh upload,
tạo hàng loạt từ CSV, Dynamic QR (đổi đích không tạo lại mã, giới hạn lượt
quét, thống kê theo ngày/thiết bị), API key + phân quyền, webhook, mô phỏng
thanh toán, lưu trữ ảnh QR, rate limit, xử lý đồng thời (async + threadpool).
"""
import asyncio, base64, csv, hashlib, hmac, io, ipaddress, json, os, re, secrets, socket, sqlite3, time, uuid, zipfile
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

from app.vietqr import BANKS, parse_vietqr, vcard_payload, vietqr_payload, wifi_payload
from pydantic import BaseModel, Field
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q

BASE = Path(__file__).resolve().parent.parent
STORAGE = BASE / "storage" / "qr"
STORAGE.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("QR_DB_PATH", BASE / "storage" / "qr.db"))
MAX_UPLOAD = 5 * 1024 * 1024
RATE_LIMIT = int(os.getenv("QR_RATE_LIMIT_PER_MINUTE", "120"))

def _keys():
    raw = os.getenv("QR_API_KEYS", "demo-user-key:user,demo-admin-key:admin")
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
init_db()

app = FastAPI(title="QR Code API", version="1.1.0",
              description="RESTful API tạo/giải mã QR, VietQR chuẩn EMVCo, QR WiFi/vCard/logo, tạo hàng loạt CSV, Dynamic QR + thống kê, webhook, mô phỏng thanh toán.")
app.add_middleware(CORSMiddleware,
                   allow_origins=os.getenv("QR_CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])

_hits = defaultdict(deque)
@app.middleware("http")
async def guard(request: Request, call_next):
    now = time.time(); key = request.headers.get("x-api-key", request.client.host if request.client else "?")
    q = _hits[key]
    while q and q[0] < now - 60: q.popleft()
    if len(q) >= RATE_LIMIT:
        return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
    q.append(now)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp

def auth(min_role="user"):
    def dep(x_api_key: str = Header(default="")):
        role = API_KEYS.get(x_api_key)
        if not role:
            raise HTTPException(401, "API key không hợp lệ (header X-API-Key)")
        if ROLE_RANK.get(role, 0) < ROLE_RANK[min_role]:
            raise HTTPException(403, f"Cần quyền {min_role}")
        return {"key": x_api_key, "role": role}
    return dep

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
def health(): return {"status": "ok", "time": now_iso()}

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
    with db() as c:
        c.execute("INSERT INTO dynamic_qr(code,name,target_url,owner,created_at,updated_at,"
                  "expires_at,scan_count,active,max_scans) VALUES (?,?,?,?,?,?,?,0,1,?)",
                  (code, body.name, body.target_url, x_user_id or user["role"],
                   now_iso(), now_iso(), body.expires_at, body.max_scans))
    base = str(request.base_url).rstrip("/")
    return {"code": code, "short_url": f"{base}/r/{code}",
            "qr_url": f"{base}/api/v1/dynamic/{code}/qr.png", "target_url": body.target_url}

@app.get("/api/v1/dynamic")
def list_dynamic(user=Depends(auth())):
    with db() as c:
        rows = c.execute("SELECT * FROM dynamic_qr ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]

@app.put("/api/v1/dynamic/{code}")
def update_dynamic(code: str, body: DynamicIn, user=Depends(auth())):
    check_url(body.target_url)
    with db() as c:
        cur = c.execute("UPDATE dynamic_qr SET target_url=?, name=?, expires_at=?, max_scans=?, updated_at=? WHERE code=?",
                        (body.target_url, body.name, body.expires_at, body.max_scans, now_iso(), code))
        if cur.rowcount == 0: raise HTTPException(404, "Không tìm thấy mã")
    return {"code": code, "target_url": body.target_url, "updated_at": now_iso()}

@app.delete("/api/v1/dynamic/{code}")
def delete_dynamic(code: str, user=Depends(auth("admin"))):
    with db() as c:
        cur = c.execute("UPDATE dynamic_qr SET active=0 WHERE code=?", (code,))
        if cur.rowcount == 0: raise HTTPException(404, "Không tìm thấy mã")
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
        row = c.execute("SELECT * FROM dynamic_qr WHERE code=?", (code,)).fetchone()
        if not row: raise HTTPException(404, "Không tìm thấy mã")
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
    if len(rows) > 200: raise HTTPException(422, "Tối đa 200 mã mỗi lần")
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

@app.get("/", response_class=HTMLResponse)
def demo():
    return """<!doctype html><html lang="vi"><meta charset="utf-8">
<title>QR Code API Demo</title>
<body style="font-family:system-ui;max-width:720px;margin:40px auto;padding:0 16px">
<h1>QR Code API — Demo</h1>
<p>API key demo: <code>demo-user-key</code> · Tài liệu: <a href="/docs">/docs</a></p>
<input id="t" value="https://example.com" style="width:70%;padding:8px">
<button onclick="gen()">Tạo QR</button><br><br><img id="i" width="260">
<script>
async function gen(){
 const r=await fetch('/api/v1/qr/generate',{method:'POST',
  headers:{'Content-Type':'application/json','X-API-Key':'demo-user-key'},
  body:JSON.stringify({type:'url',content:document.getElementById('t').value})});
 const d=await r.json();
 document.getElementById('i').src='data:image/png;base64,'+d.image_base64;
}
gen();
</script></body></html>"""
