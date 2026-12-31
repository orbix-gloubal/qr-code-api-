"""Test tính năng theo góp ý Claude: trang chủ quán, bảng in A6/A5,
endpoint tương thích /v2/generate, 78 ngân hàng, TOTP, audit/cảnh báo,
chống lạm dụng redirect/ảnh lớn."""
import base64, io, os, sys, uuid
os.environ.setdefault("QR_DB_PATH", "/tmp/qr-test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from PIL import Image
from app.main import app
from app import product
from app.vietqr import BANKS, parse_vietqr

c = TestClient(app, raise_server_exceptions=False)
A = {"X-API-Key": "demo-admin-key"}
U = {"X-API-Key": "demo-user-key"}


def _register():
    email = f"quan-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/v1/auth/register",
               json={"email": email, "password": "matkhau123", "name": "Quán Test"})
    assert r.status_code == 201, r.text
    return email, r.json()


def test_shop_page_mobile():
    r = c.get("/shop")
    assert r.status_code == 200
    assert "Trang chủ quán" in r.text and "lượt quét" in r.text
    assert "không xác nhận đã nhận tiền" in r.text


def test_banks_78_from_vietqr_source():
    r = c.get("/api/v1/banks", headers=U)
    assert r.status_code == 200
    codes = {b["code"] for b in r.json()}
    assert len(codes) >= 78
    for code in ("VCB", "MOMO", "ZALOPAY", "CAKE", "VBA", "AGR"):
        assert code in codes
    assert BANKS["MOMO"][0] == "971025"


def test_v2_generate_compat():
    body = {"accountNo": "113366668888", "accountName": "QUAN TEST",
            "acqId": "970415", "addInfo": "Ung Ho", "amount": "79000",
            "template": "compact2"}
    r = c.post("/v2/generate", headers={"x-api-key": "demo-user-key",
                                        "x-client-id": "cu"}, json=body)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["code"] == "00" and d["data"]["acqId"] == 970415
    parsed = parse_vietqr(d["data"]["qrCode"])
    assert parsed["valid"] and parsed["amount"] == 79000
    assert parsed["account"] == "113366668888"
    assert d["data"]["qrDataURL"].startswith("data:image/png;base64,")
    # thiếu/sai tham số -> mã lỗi kiểu cũ; thiếu key -> 401
    assert c.post("/v2/generate", headers=U, json={}).json()["code"] == "11"
    assert c.post("/v2/generate", headers=U,
                  json={"accountNo": "123456"}).json()["code"] == "12"
    assert c.post("/v2/generate", headers=U, json={
        "accountNo": "abc", "acqId": "970415"}).json()["code"] == "21"
    assert c.post("/v2/generate", json=body).status_code == 401


def test_print_board_pdf_png():
    r = c.post("/api/v1/print/board", headers=U, json={
        "template": "payment", "size": "A6", "shop_name": "Cà phê Orbix",
        "bank": "VCB", "account": "0123456789", "account_name": "DINH VAN NGOC"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"
    r2 = c.post("/api/v1/print/board?format=png", headers=U, json={
        "template": "menu", "size": "A5", "shop_name": "Cà phê Orbix",
        "content": "https://example.com/menu"})
    assert r2.status_code == 200
    img = Image.open(io.BytesIO(r2.content))
    assert img.size == (1748, 2480)  # A5 300dpi
    # logo quán chèn vào mã vẫn xuất được
    logo = io.BytesIO(); Image.new("RGB", (80, 80), "#ffb020").save(logo, "PNG")
    r3 = c.post("/api/v1/print/board?format=png", headers=U, json={
        "template": "review", "size": "A6", "shop_name": "Quán",
        "content": "https://example.com/review",
        "logo_base64": base64.b64encode(logo.getvalue()).decode()})
    assert r3.status_code == 200
    assert c.post("/api/v1/print/board", headers=U, json={
        "template": "payment", "shop_name": "Quán"}).status_code == 422


def test_totp_flow_and_audit_notify():
    email, d = _register()
    bearer = {"Authorization": f"Bearer {d['token']}"}
    setup = c.post("/api/v1/auth/totp/setup", headers=bearer)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    code = product.totp_code(secret)
    assert c.post("/api/v1/auth/totp/enable", headers=bearer,
                  json={"code": "000000"}).status_code in (200, 422)
    if c.get("/api/v1/auth/me", headers=bearer).json()["totp_enabled"] is False:
        assert c.post("/api/v1/auth/totp/enable", headers=bearer,
                      json={"code": code}).status_code == 200
    assert c.get("/api/v1/auth/me", headers=bearer).json()["totp_enabled"] is True
    # đăng nhập thiếu mã 2FA -> 401; đủ mã -> 200
    assert c.post("/api/v1/auth/login", json={
        "email": email, "password": "matkhau123"}).status_code == 401
    ok = c.post("/api/v1/auth/login", json={
        "email": email, "password": "matkhau123",
        "totp_code": product.totp_code(secret)})
    assert ok.status_code == 200, ok.text
    # đổi đích QR động -> audit + cảnh báo cho chủ quán
    kh = {"X-API-Key": d["api_key"]}
    dyn = c.post("/api/v1/dynamic", headers=kh, json={
        "target_url": "https://example.com/menu", "name": "Menu"}).json()
    assert c.put(f"/api/v1/dynamic/{dyn['code']}", headers=kh, json={
        "target_url": "https://example.com/menu-moi"}).status_code == 200
    audit = c.get("/api/v1/audit", headers=bearer).json()
    actions = [a["action"] for a in audit]
    assert "dynamic.target_changed" in actions
    assert "auth.totp_enabled" in actions
    notifs = c.get("/api/v1/notifications", headers=bearer).json()
    assert any("Link đích" in n["title"] for n in notifs)
    nid = notifs[0]["id"]
    assert c.post(f"/api/v1/notifications/{nid}/read",
                  headers=bearer).status_code == 200
    # tắt 2FA cần mật khẩu + mã đúng
    assert c.post("/api/v1/auth/totp/disable", headers=bearer, json={
        "password": "sai", "code": product.totp_code(secret)}).status_code == 401
    assert c.post("/api/v1/auth/totp/disable", headers=bearer, json={
        "password": "matkhau123",
        "code": product.totp_code(secret)}).status_code == 200


def test_abuse_guards():
    # redirect về địa chỉ nội bộ / nhúng thông tin đăng nhập bị chặn
    for url in ("http://localhost/admin", "http://127.0.0.1/x",
                "http://192.168.1.1/x", "https://user:pass@example.com/"):
        r = c.post("/api/v1/dynamic", headers=U, json={"target_url": url})
        assert r.status_code == 422, url
    # ảnh không phải ảnh / quá khổ bị chặn ở giải mã
    r = c.post("/api/v1/qr/decode", headers=U,
               files={"file": ("x.png", b"khong-phai-anh", "image/png")})
    assert r.status_code == 422
    big = io.BytesIO()
    Image.new("RGB", (10001, 10), "white").save(big, "PNG")
    r = c.post("/api/v1/qr/decode", headers=U,
               files={"file": ("big.png", big.getvalue(), "image/png")})
    assert r.status_code == 422
