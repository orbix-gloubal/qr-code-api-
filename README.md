# QR Code API (Backend Python / FastAPI)

Dự án mẫu Backend xử lý QR Code: tạo QR, giải mã QR từ ảnh, Dynamic QR,
webhook, mô phỏng thanh toán, xác thực API key + phân quyền.

## Cài đặt & chạy

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

- Trang demo: http://localhost:8000/
- Tài liệu API tự động (Swagger): http://localhost:8000/docs
- API key demo: `demo-user-key` (quyền user), `demo-admin-key` (quyền admin).
  Đổi bằng biến môi trường: `QR_API_KEYS="key1:user,key2:admin"`.

## Endpoint chính

| Method | Đường dẫn | Mô tả | Quyền |
|---|---|---|---|
| GET | `/health` | Kiểm tra server | công khai |
| POST | `/api/v1/qr/generate` | Tạo QR từ text/URL/thanh toán/custom JSON; `?format=png` trả ảnh, mặc định JSON base64; `save:true` lưu ảnh | user |
| GET | `/api/v1/qr/files/{name}` | Lấy ảnh QR đã lưu | user |
| POST | `/api/v1/qr/decode` | Upload ảnh, đọc/giải mã QR (hỗ trợ nhiều mã trong 1 ảnh, tối đa 5MB) | user |
| POST | `/api/v1/dynamic` | Tạo Dynamic QR (link ngắn `/r/{code}`) | user |
| GET | `/api/v1/dynamic` | Danh sách Dynamic QR | user |
| PUT | `/api/v1/dynamic/{code}` | Đổi nội dung đích, không tạo lại mã | user |
| DELETE | `/api/v1/dynamic/{code}` | Tắt mã | admin |
| GET | `/api/v1/dynamic/{code}/qr.png` | Ảnh QR của link ngắn | công khai |
| GET | `/r/{code}` | Chuyển hướng tới đích + ghi lượt quét + bắn webhook | công khai |
| GET | `/api/v1/dynamic/{code}/stats` | Thống kê lượt quét | user |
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

# Tạo QR thanh toán
curl -X POST http://localhost:8000/api/v1/qr/generate \
  -H "X-API-Key: demo-user-key" -H "Content-Type: application/json" \
  -d '{"type":"payment","payment":{"bank":"VCB","account":"0123456789","amount":50000,"note":"Thanh toan don 1"}}'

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
.venv/bin/python -m pytest tests -q   # 8 test: tạo/giải mã vòng tròn, Dynamic QR, phân quyền, thanh toán, SSRF
```

## Lưu ý

Chuỗi QR thanh toán trong bản mẫu là định dạng mô phỏng (`VIETQR-SIM|...`).
Khi tích hợp thật, thay bằng chuẩn EMVCo/VietQR của ngân hàng/cổng thanh toán
và xác thực callback theo tài liệu của đối tác.

## Giấy phép / License

© 2026 Đinh Văn Ngọc (Orbix AI). Bảo lưu mọi quyền.
Mã nguồn được công khai chỉ để xem và đánh giá năng lực. Không được sao chép,
phân phối, sửa đổi hoặc sử dụng cho mục đích thương mại khi chưa có sự đồng ý
bằng văn bản của tác giả.

All rights reserved. This source code is publicly visible for viewing and
evaluation purposes only. No permission is granted to copy, distribute, modify,
or use it commercially without prior written consent from the author.
