import base64, io, os, sys, zipfile
os.environ["QR_DB_PATH"] = "/tmp/qr-test.db"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from PIL import Image
from app.main import app
from app.vietqr import crc16_ccitt, parse_vietqr, vietqr_payload

c = TestClient(app, raise_server_exceptions=False)
U = {"X-API-Key": "demo-user-key"}


def decode_png(png):
    d = c.post("/api/v1/qr/decode", headers=U,
               files={"file": ("qr.png", io.BytesIO(png), "image/png")})
    assert d.status_code == 200, d.text
    return d.json()["results"]


def test_crc16_known_value():
    assert crc16_ccitt("123456789") == "29B1"  # giá trị kiểm chuẩn CCITT-FALSE


def test_vietqr_real_payload_roundtrip():
    r = c.post("/api/v1/qr/generate", headers=U, json={
        "type": "vietqr",
        "payment": {"bank": "MB", "account": "0987654321", "amount": 150000,
                    "note": "Ban 5 thanh toan"}})
    assert r.status_code == 200, r.text
    payload = r.json()["content"]
    assert payload.startswith("000201010212") and "A000000727" in payload
    assert "970422" in payload and "5406150000" in payload  # BIN MB + số tiền
    info = parse_vietqr(payload)
    assert info["valid"] and info["bank_code"] == "MB" and info["amount"] == 150000
    assert info["account"] == "0987654321" and info["note"] == "Ban 5 thanh toan"
    # ảnh QR giải mã lại đúng payload
    assert decode_png(base64.b64decode(r.json()["image_base64"])) == [payload]


def test_vietqr_static_and_parse_endpoint_and_bad_crc():
    payload = vietqr_payload("970436", "0123456789")  # BIN thẳng, không số tiền
    assert payload.startswith("000201010211")  # 01 = "11" mã tĩnh
    r = c.post("/api/v1/qr/vietqr/parse", headers=U, json={"payload": payload})
    assert r.status_code == 200 and r.json()["dynamic"] is False
    assert r.json()["bank_name"] == "Vietcombank"
    bad = payload[:-1] + ("0" if payload[-1] != "0" else "1")
    assert c.post("/api/v1/qr/vietqr/parse", headers=U,
                  json={"payload": bad}).status_code == 422
    assert c.post("/api/v1/qr/generate", headers=U, json={
        "type": "vietqr", "payment": {"bank": "XXX", "account": "123456"}}
    ).status_code == 422


def test_banks_list():
    r = c.get("/api/v1/banks", headers=U)
    assert r.status_code == 200 and len(r.json()) >= 30
    assert any(b["code"] == "VCB" and b["bin"] == "970436" for b in r.json())


def test_wifi_and_vcard():
    r = c.post("/api/v1/qr/generate", headers=U, json={
        "type": "wifi", "wifi": {"ssid": "Orbix Cafe", "password": "xinchao123"}})
    assert r.json()["content"] == "WIFI:T:WPA;S:Orbix Cafe;P:xinchao123;;"
    assert decode_png(base64.b64decode(r.json()["image_base64"])) == [r.json()["content"]]
    r2 = c.post("/api/v1/qr/generate", headers=U, json={
        "type": "vcard", "vcard": {"name": "Orbix AI", "phone": "0901234567",
                                   "org": "Orbix", "email": "orbix.gloubal@gmail.com"}})
    assert r2.json()["content"].startswith("BEGIN:VCARD")
    assert "TEL;TYPE=CELL:0901234567" in r2.json()["content"]


def test_logo_center_still_decodable():
    logo = io.BytesIO()
    Image.new("RGB", (120, 120), (200, 30, 30)).save(logo, format="PNG")
    r = c.post("/api/v1/qr/generate", headers=U, json={
        "type": "url", "content": "https://example.com/logo-shop",
        "logo_base64": base64.b64encode(logo.getvalue()).decode()})
    assert r.status_code == 200, r.text
    assert decode_png(base64.b64decode(r.json()["image_base64"])) == [
        "https://example.com/logo-shop"]
    assert c.post("/api/v1/qr/generate", headers=U, json={
        "content": "x", "logo_base64": "khong-phai-anh!!"}).status_code == 422


def test_svg_output():
    r = c.post("/api/v1/qr/generate?format=svg", headers=U,
               json={"type": "url", "content": "https://example.com"})
    assert r.status_code == 200 and "image/svg+xml" in r.headers["content-type"]
    assert b"<svg" in r.content


def test_batch_csv_zip():
    csv_data = "name,content\nban-1,https://example.com/ban1\nban-2,https://example.com/ban2\n"
    r = c.post("/api/v1/qr/batch", headers=U,
               files={"file": ("ds.csv", io.BytesIO(csv_data.encode()), "text/csv")})
    assert r.status_code == 200 and r.headers["x-qr-count"] == "2"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "manifest.csv" in names and sum(n.endswith(".png") for n in names) == 2
    png = z.read([n for n in names if n.endswith(".png")][0])
    assert decode_png(png) == ["https://example.com/ban1"]
    assert c.post("/api/v1/qr/batch", headers=U, files={
        "file": ("x.csv", io.BytesIO(b"a,b\n1,2"), "text/csv")}).status_code == 422


def test_dynamic_max_scans_and_stats_breakdown():
    r = c.post("/api/v1/dynamic", headers=U, json={
        "target_url": "https://example.com/uu-dai", "name": "voucher", "max_scans": 2})
    assert r.status_code == 201, r.text
    code = r.json()["code"]
    ua = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605 Safari/604"}
    assert c.get(f"/r/{code}", headers=ua, follow_redirects=False).status_code == 302
    assert c.get(f"/r/{code}", headers=ua, follow_redirects=False).status_code == 302
    assert c.get(f"/r/{code}", headers=ua, follow_redirects=False).status_code == 410
    st = c.get(f"/api/v1/dynamic/{code}/stats", headers=U).json()
    assert st["scan_count"] == 2 and st["max_scans"] == 2
    assert st["by_device"] == {"mobile": 2} and st["by_browser"] == {"Safari": 2}
    assert st["by_day"] and st["by_day"][0]["scans"] == 2 and st["unique_ips"] >= 1


def test_payment_uses_real_vietqr_when_bank_known():
    r = c.post("/api/v1/payments/qr", headers=U, json={
        "amount": 99000, "bank": "TCB", "account": "19031234567890", "note": "don 9"})
    assert r.status_code == 201, r.text
    info = parse_vietqr(r.json()["qr_content"])
    assert info["bank_code"] == "TCB" and info["amount"] == 99000
