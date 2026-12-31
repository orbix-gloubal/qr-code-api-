# Orbix QR — QR Code API (Backend Python / FastAPI)

Dịch vụ QR/VietQR bán được: tạo QR, giải mã QR từ ảnh, Dynamic QR, webhook,
mô phỏng thanh toán, tài khoản khách hàng + API key theo gói dịch vụ,
dashboard quản trị, trang giới thiệu/bảng giá.

**Bản 2.0.0** biến bản demo thành sản phẩm thật: đăng ký/đăng nhập khách
hàng (mật khẩu hash PBKDF2), API key riêng từng khách (chỉ lưu hash, thu
hồi được), gói Miễn phí/Cơ bản/Pro với hạn mức tháng + tốc độ + số Dynamic
QR (giá đề xuất, chưa duyệt — xem `BAN-HANG.md`), đo lượng dùng, khách chỉ
thấy Dynamic QR của mình, dashboard tại `/dashboard`, trang chủ/bảng giá
tại `/`, nâng gói thủ công bởi admin, cấu hình production qua biến môi
trường (`.env.example`, key demo tự tắt ở `QR_ENV=production`), logging,
sao lưu (`scripts/backup.py`), cấu hình deploy VPS/Render/Railway
(`HUONG-DAN-TRIEN-KHAI.md`). API v1.1.0 giữ tương thích ngược.

**Bản 1.1.0** thêm: **VietQR thật chuẩn EMVCo/NAPAS** (quét được bằng app ngân
hàng, có CRC, 36 ngân hàng), QR WiFi, QR danh thiếp vCard, QR kèm logo ở giữa,
xuất SVG cho in ấn, tạo hàng loạt từ CSV ra ZIP, Dynamic QR giới hạn lượt quét
+ thống kê theo ngày/thiết bị/trình duyệt, Dockerfile để deploy.

## Cài đặt & chạy

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

- Trang chủ/bảng giá: http://localhost:8000/ · Dashboard khách hàng:
  http://localhost:8000/dashboard (đăng ký miễn phí, lấy API key riêng)
- Tài liệu API tự động (Swagger): http://localhost:8000/docs
- API key demo (chỉ ở môi trường dev): `demo-user-key`, `demo-admin-key`.
  Chạy thật đặt `QR_ENV=production` và `QR_API_KEYS="<key-admin>:admin"`
  (key demo tự tắt), `QR_SECRET_KEY` — xem `.env.example`.

## Endpoint chính

| Method | Đường dẫn | Mô tả | Quyền |
|---|---|---|---|
| GET | `/` · `/dashboard` | Trang chủ/bảng giá · dashboard khách hàng | công khai |
| GET | `/health` | Kiểm tra server + DB + phiên bản | công khai |
| GET | `/api/v1/plans` | Bảng gói dịch vụ (giá đề xuất) | công khai |
| POST | `/api/v1/auth/register` · `/api/v1/auth/login` | Đăng ký/đăng nhập khách hàng | công khai |
| GET | `/api/v1/auth/me` · `/api/v1/usage` | Tài khoản · hạn mức đã dùng tháng này | khách |
| POST/GET/DELETE | `/api/v1/keys[/{id}]` | Tạo/xem/thu hồi API key của mình | khách |
| GET/PUT | `/api/v1/admin/users[/{id}/plan]` | Danh sách khách · nâng/hạ gói thủ công | admin |
| POST | `/api/v1/qr/generate` | Tạo QR: `type` = text/url/**vietqr**/**wifi**/**vcard**/payment/custom; `?format=png` hoặc `?format=svg`, mặc định JSON base64; `save:true` lưu ảnh; `logo_base64` chèn logo giữa mã | user |
| GET | `/api/v1/banks` | Danh sách 36 ngân hàng hỗ trợ VietQR (mã + BIN) | user |
| POST | `/api/v1/qr/vietqr/parse` | Giải mã + kiểm tra CRC payload VietQR/EMVCo | user |
| POST | `/api/v1/qr/batch` | Upload CSV cột `content[,name]` (tối đa 200 dòng) → ZIP PNG + manifest | user |
| GET | `/api/v1/qr/files/{name}` | Lấy ảnh QR đã lưu | user |
| POST | `/api/v1/qr/decode` | Upload ảnh, đọc/giải mã QR (hỗ trợ nhiều mã trong 1 ảnh, tối đa 5MB) | user |
| POST | `/api/v1/dynamic` | Tạo Dynamic QR (link ngắn `/r/{code}`); `max_scans` giới hạn lượt quét, `expires_at` hết hạn | user |
| GET | `/api/v1/dynamic` | Danh sách Dynamic QR | user |
| PUT | `/api/v1/dynamic/{code}` | Đổi nội dung đích, không tạo lại mã | user |
| DELETE | `/api/v1/dynamic/{code}` | Tắt mã | admin |
| GET | `/api/v1/dynamic/{code}/qr.png` | Ảnh QR của link ngắn | công khai |
| GET | `/r/{code}` | Chuyển hướng tới đích + ghi lượt quét + bắn webhook | công khai |
| GET | `/api/v1/dynamic/{code}/stats` | Thống kê: tổng lượt, theo ngày (30 ngày), thiết bị, trình duyệt, IP duy nhất | user |
| POST | `/api/v1/webhooks` | Đăng ký webhook (`qr.scanned`, `payment.paid`), ký HMAC-SHA256, chặn SSRF | admin |
| POST | `/api/v1/payments/qr` | Tạo giao dịch + QR thanh toán (mô phỏng) | user |
| GET | `/api/v1/payments/{id}` | Trạng thái giao dịch | user |
| POST | `/api/v1/payments/{id}/simulate-paid` | Mô phỏng đã thanh toán + bắn webhook | admin |

## Ví dụ curl

```bash
# Tạo QR URL (trả ảnh PNG)
curl -X POST "http://localhost:8000/api/v1/qr/generate?format=png" \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"type":"url","content":"https://example.com"}' -o qr.png

# Tạo VietQR thật (quét bằng app ngân hàng, chuẩn EMVCo + CRC)
curl -X POST http://localhost:8000/api/v1/qr/generate \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"type":"vietqr","payment":{"bank":"VCB","account":"0123456789","amount":50000,"note":"Ban 1 thanh toan"}}'
# bank nhận mã (VCB, MB, TCB...) hoặc BIN 6 số; bỏ amount = mã tĩnh không số tiền;
# "to_card":true nếu chuyển tới thẻ. Kiểm tra payload: POST /api/v1/qr/vietqr/parse

# QR WiFi cho quán / QR danh thiếp
curl -X POST http://localhost:8000/api/v1/qr/generate \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"type":"wifi","wifi":{"ssid":"Orbix Cafe","password":"xinchao123"}}'
curl -X POST http://localhost:8000/api/v1/qr/generate \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"type":"vcard","vcard":{"name":"Orbix AI","phone":"0901234567","org":"Orbix"}}'

# QR kèm logo + xuất SVG in ấn
curl -X POST "http://localhost:8000/api/v1/qr/generate?format=svg" \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"type":"url","content":"https://example.com"}' -o qr.svg
# logo: thêm "logo_base64":"<base64 PNG/JPG>" vào body (tự nâng sửa lỗi mức H)

# Tạo hàng loạt từ CSV (in QR bàn/menu): cột name,content
curl -X POST http://localhost:8000/api/v1/qr/batch \
  -H "X-API-Key: demo-user-key" -F file=@danh-sach.csv -o qr-batch.zip

# Giải mã QR từ ảnh
curl -X POST http://localhost:8000/api/v1/qr/decode \
  -H "X-API-Key: demo-user-key" -F file=@qr.png

# Dynamic QR: tạo rồi đổi đích
curl -X POST http://localhost:8000/api/v1/dynamic \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"target_url":"https://example.com/khuyen-mai","name":"KM thang 1"}'
curl -X PUT http://localhost:8000/api/v1/dynamic/<code> \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"target_url":"https://example.com/khuyen-mai-2"}'
```

## Deploy chạy thật

Hướng dẫn từng bước VPS (Docker + Caddy HTTPS tự động), Render, Railway,
gắn tên miền, sao lưu, vận hành: xem **`HUONG-DAN-TRIEN-KHAI.md`**.
Gói dịch vụ + mẫu chào giá/chào khách: xem **`BAN-HANG.md`** (giá đề xuất).

```bash
cp .env.example .env   # sửa QR_API_KEYS, QR_SECRET_KEY
docker compose up -d --build   # app + Caddy, sửa deploy/Caddyfile trước
```

## Bảo mật & hiệu năng

- Xác thực API key qua header `X-API-Key`, phân quyền user/admin.
- Rate limit mặc định 120 request/phút/key (`QR_RATE_LIMIT_PER_MINUTE`).
- Giới hạn upload 5MB, kiểm tra URL http/https, webhook chặn địa chỉ nội bộ (SSRF),
  chữ ký HMAC-SHA256 ở header `X-QR-Signature`, security headers, CORS cấu hình qua `QR_CORS_ORIGINS`.
- Async FastAPI + tạo/giải mã QR chạy trong threadpool nên không chặn event loop;
  SQLite WAL cho Dynamic QR/thống kê/webhook/thanh toán (đổi PostgreSQL khi triển khai lớn).

## Test

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest tests -q   # 24 test: vòng tròn tạo/giải mã, VietQR+CRC, WiFi/vCard, logo, SVG, batch CSV, Dynamic QR + giới hạn lượt + thống kê, phân quyền, thanh toán, SSRF
```

## Lưu ý

`type:"vietqr"` tạo payload đúng chuẩn EMVCo/NAPAS (GUID A000000727, BIN ngân
hàng, CRC-16/CCITT) nên quét/chuyển khoản được bằng app ngân hàng Việt Nam.
Riêng `type:"payment"` và giao dịch mô phỏng vẫn là luồng demo: xác nhận tiền
về thật cần đối soát qua ngân hàng/cổng thanh toán và xác thực callback theo
tài liệu của đối tác — hệ thống này chưa tự xác nhận tiền vào tài khoản.

## Giấy phép / License

© 2026 Đinh Văn Ngọc (Orbix AI). Bảo lưu mọi quyền.
Mã nguồn được công khai chỉ để xem và đánh giá năng lực. Không được sao chép,
phân phối, sửa đổi hoặc sử dụng cho mục đích thương mại khi chưa có sự đồng ý
bằng văn bản của tác giả.

All rights reserved. This source code is publicly visible for viewing and
evaluation purposes only. No permission is granted to copy, distribute, modify,
or use it commercially without prior written consent from the author.
