import base64, io, os, sys
os.environ["QR_DB_PATH"] = "/tmp/qr-test.db"
if os.path.exists("/tmp/qr-test.db"): os.remove("/tmp/qr-test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app, raise_server_exceptions=False)
U = {"X-API-Key": "demo-user-key"}
A = {"X-API-Key": "demo-admin-key"}

def test_health(): assert c.get("/health").status_code == 200
def test_no_key(): assert c.post("/api/v1/qr/generate", json={"content": "x"}).status_code == 401

def test_generate_and_decode_roundtrip():
    r = c.post("/api/v1/qr/generate", headers=U, json={"type": "url", "content": "https://example.com/abc"})
    assert r.status_code == 200, r.text
    png = base64.b64decode(r.json()["image_base64"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    d = c.post("/api/v1/qr/decode", headers=U,
               files={"file": ("qr.png", io.BytesIO(png), "image/png")})
    assert d.status_code == 200 and d.json()["results"] == ["https://example.com/abc"]

def test_generate_payment_and_custom_and_save():
    r = c.post("/api/v1/qr/generate", headers=U, json={
        "type": "payment", "save": True,
        "payment": {"bank": "VCB", "account": "123", "amount": 50000, "note": "test"}})
    assert r.status_code == 200 and "amount=50000" in r.json()["content"]
    assert c.get(r.json()["saved_url"], headers=U).status_code == 200
    r2 = c.post("/api/v1/qr/generate", headers=U,
                json={"type": "custom", "custom": {"order": 1}})
    assert r2.json()["content"] == '{"order": 1}'

def test_dynamic_qr_change_target():
    r = c.post("/api/v1/dynamic", headers=U,
               json={"target_url": "https://example.com/old", "name": "demo"})
    assert r.status_code == 201, r.text
    code = r.json()["code"]
    red = c.get(f"/r/{code}", follow_redirects=False)
    assert red.status_code == 302 and red.headers["location"] == "https://example.com/old"
    u = c.put(f"/api/v1/dynamic/{code}", headers=U,
              json={"target_url": "https://example.com/new"})
    assert u.status_code == 200
    red2 = c.get(f"/r/{code}", follow_redirects=False)
    assert red2.headers["location"] == "https://example.com/new"
    assert c.get(f"/api/v1/dynamic/{code}/qr.png").status_code == 200
    st = c.get(f"/api/v1/dynamic/{code}/stats", headers=U).json()
    assert st["scan_count"] == 2
    # user không được xóa, admin được
    assert c.delete(f"/api/v1/dynamic/{code}", headers=U).status_code == 403
    assert c.delete(f"/api/v1/dynamic/{code}", headers=A).status_code == 200
    assert c.get(f"/r/{code}", follow_redirects=False).status_code == 404

def test_payment_simulation():
    r = c.post("/api/v1/payments/qr", headers=U, json={"amount": 99000, "note": "don 1"})
    assert r.status_code == 201 and r.json()["status"] == "pending"
    pid = r.json()["id"]
    assert c.post(f"/api/v1/payments/{pid}/simulate-paid", headers=U).status_code == 403
    p = c.post(f"/api/v1/payments/{pid}/simulate-paid", headers=A)
    assert p.status_code == 200 and p.json()["status"] == "paid"

def test_webhook_ssrf_blocked():
    r = c.post("/api/v1/webhooks", headers=A, json={"url": "http://127.0.0.1:9000/hook"})
    assert r.status_code == 422

def test_decode_invalid_image():
    r = c.post("/api/v1/qr/decode", headers=U,
               files={"file": ("x.png", io.BytesIO(b"not an image"), "image/png")})
    assert r.status_code == 422
