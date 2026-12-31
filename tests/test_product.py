import io, os, sqlite3, sys, uuid
os.environ.setdefault("QR_DB_PATH", "/tmp/qr-test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app
from app import product

c = TestClient(app, raise_server_exceptions=False)
A = {"X-API-Key": "demo-admin-key"}


def _register():
    email = f"khach-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/v1/auth/register",
               json={"email": email, "password": "matkhau123", "name": "Khách Test"})
    assert r.status_code == 201, r.text
    return email, r.json()


def test_plans_and_pages():
    r = c.get("/api/v1/plans")
    assert r.status_code == 200
    ids = [p["id"] for p in r.json()["plans"]]
    assert ids == ["free", "basic", "pro"]
    assert c.get("/").status_code == 200
    assert "Bảng giá" in c.get("/").text
    assert c.get("/dashboard").status_code == 200
    h = c.get("/health").json()
    assert h["version"] == "2.0.0" and h["db"] is True


def test_register_login_and_key_lifecycle():
    email, d = _register()
    assert d["user"]["plan"] == "free"
    assert d["api_key"].startswith("qr_live_")
    # trùng email -> 409, sai mật khẩu -> 401, mật khẩu ngắn -> 422
    assert c.post("/api/v1/auth/register",
                  json={"email": email, "password": "matkhau123"}).status_code == 409
    assert c.post("/api/v1/auth/login",
                  json={"email": email, "password": "sai-mat-khau"}).status_code == 401
    assert c.post("/api/v1/auth/register",
                  json={"email": "x@example.com", "password": "ngan"}).status_code == 422
    login = c.post("/api/v1/auth/login",
                   json={"email": email, "password": "matkhau123"})
    assert login.status_code == 200
    bearer = {"Authorization": f"Bearer {login.json()['token']}"}
    assert c.get("/api/v1/auth/me", headers=bearer).json()["email"] == email
    # API key khách gọi được API thật và tính hạn mức
    kh = {"X-API-Key": d["api_key"]}
    r = c.post("/api/v1/qr/generate", headers=kh,
               json={"type": "url", "content": "https://example.com/shop"})
    assert r.status_code == 200, r.text
    u = c.get("/api/v1/usage", headers=bearer).json()
    assert u["used"] >= 1 and u["quota"] == product.PLANS["free"]["monthly_quota"]
    # tạo thêm key rồi thu hồi -> key cũ bị 401
    k2 = c.post("/api/v1/keys", headers=bearer, json={"name": "Web"}).json()
    assert c.get("/api/v1/keys", headers=bearer).status_code == 200
    assert c.delete(f"/api/v1/keys/{k2['id']}", headers=bearer).status_code == 200
    assert c.post("/api/v1/qr/generate", headers={"X-API-Key": k2["api_key"]},
                  json={"content": "x"}).status_code == 401


def test_dynamic_ownership_isolation():
    _, d1 = _register()
    _, d2 = _register()
    h1 = {"X-API-Key": d1["api_key"]}
    h2 = {"X-API-Key": d2["api_key"]}
    code = c.post("/api/v1/dynamic", headers=h1,
                  json={"target_url": "https://example.com/menu",
                        "name": "Menu"}).json()["code"]
    # khách khác không thấy, không sửa, không xem thống kê, không tắt được
    assert all(x["code"] != code for x in c.get("/api/v1/dynamic", headers=h2).json())
    assert c.put(f"/api/v1/dynamic/{code}", headers=h2,
                 json={"target_url": "https://evil.example.com"}).status_code == 404
    assert c.get(f"/api/v1/dynamic/{code}/stats", headers=h2).status_code == 404
    assert c.delete(f"/api/v1/dynamic/{code}", headers=h2).status_code == 404
    # chủ mã sửa và tắt được
    assert c.put(f"/api/v1/dynamic/{code}", headers=h1,
                 json={"target_url": "https://example.com/menu-2"}).status_code == 200
    assert c.delete(f"/api/v1/dynamic/{code}", headers=h1).status_code == 200


def test_plan_limits_dynamic_and_batch():
    _, d = _register()
    h = {"X-API-Key": d["api_key"]}
    limit = product.PLANS["free"]["max_dynamic"]
    for i in range(limit):
        r = c.post("/api/v1/dynamic", headers=h,
                   json={"target_url": f"https://example.com/{i}"})
        assert r.status_code == 201, r.text
    r = c.post("/api/v1/dynamic", headers=h,
               json={"target_url": "https://example.com/qua-gioi-han"})
    assert r.status_code == 429
    # batch vượt giới hạn gói free -> 422
    rows = "content\n" + "\n".join(f"https://example.com/{i}"
                                    for i in range(product.PLANS["free"]["batch_max"] + 1))
    r = c.post("/api/v1/qr/batch", headers=h,
               files={"file": ("a.csv", io.BytesIO(rows.encode()), "text/csv")})
    assert r.status_code == 422


def test_monthly_quota_and_admin_upgrade():
    _, d = _register()
    h = {"X-API-Key": d["api_key"]}
    uid = d["user"]["id"]
    # bơm lượng dùng chạm hạn mức gói free
    conn = sqlite3.connect(os.environ["QR_DB_PATH"])
    conn.executemany(
        "INSERT INTO usage_events(user_id,api_key_id,endpoint,created_at) "
        "VALUES (?,?,?,?)",
        [(uid, None, "/api/v1/qr/generate", product.now_iso())]
        * product.PLANS["free"]["monthly_quota"])
    conn.commit(); conn.close()
    r = c.post("/api/v1/qr/generate", headers=h, json={"content": "x"})
    assert r.status_code == 429 and "hạn mức" in r.json()["detail"]
    # khách thường không tự nâng gói được; admin nâng lên basic thì dùng tiếp
    assert c.put(f"/api/v1/admin/users/{uid}/plan", headers=h,
                 json={"plan": "basic"}).status_code == 403
    r = c.put(f"/api/v1/admin/users/{uid}/plan", headers=A, json={"plan": "basic"})
    assert r.status_code == 200 and r.json()["plan"] == "basic"
    assert c.post("/api/v1/qr/generate", headers=h,
                  json={"content": "x"}).status_code == 200
    users = c.get("/api/v1/admin/users", headers=A).json()
    assert any(u["id"] == uid and u["plan"] == "basic" for u in users)


def test_password_hashing():
    stored = product.hash_password("matkhau123")
    assert "matkhau123" not in stored
    assert product.verify_password("matkhau123", stored)
    assert not product.verify_password("sai", stored)
