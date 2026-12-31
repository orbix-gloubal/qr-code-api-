# Hướng dẫn đưa Orbix QR lên chạy thật

Hệ thống đã sẵn sàng về kỹ thuật. Để chạy công khai bạn cần tự chuẩn bị:
**một server (VPS hoặc Render/Railway), một tên miền, và tài khoản ngân hàng
nhận tiền**. Tài liệu này hướng dẫn từng bước; không bước nào tự đăng ký hay
chi tiền thay bạn.

## 0. Chuẩn bị biến môi trường (bắt buộc)

Xem `.env.example`. Quan trọng nhất:

- `QR_ENV=production` — tắt API key demo.
- `QR_API_KEYS=<chuỗi ngẫu nhiên dài>:admin` — key quản trị của riêng bạn.
  Sinh chuỗi ngẫu nhiên: `python3 -c "import secrets;print(secrets.token_hex(24))"`.
- `QR_SECRET_KEY=<chuỗi ngẫu nhiên dài>` — ký phiên đăng nhập dashboard.
- `QR_CORS_ORIGINS=https://ten-mien-cua-ban` nếu có web khác gọi API từ trình duyệt.

Không đưa các giá trị thật này lên GitHub.

## Cách 1: VPS + Docker + Caddy (khuyến nghị, rẻ, HTTPS tự động)

1. Thuê VPS Linux (1–2 GB RAM đủ cho khởi đầu), cài Docker + Docker Compose.
2. Trỏ DNS: tạo bản ghi **A** `qr` → IP của VPS (ví dụ `qr.orbix.vn`).
3. Trên VPS:
   ```bash
   git clone https://github.com/orbix-gloubal/qr-code-api-.git
   cd qr-code-api-
   cp .env.example .env   # sửa QR_API_KEYS, QR_SECRET_KEY, QR_CORS_ORIGINS
   # sửa deploy/Caddyfile: thay qr.example.com bằng tên miền thật
   docker compose up -d --build
   docker compose logs -f app
   ```
4. Mở `https://qr.ten-mien-cua-ban/health` — thấy `"status":"ok"` là xong.
   Caddy tự xin chứng chỉ HTTPS Let's Encrypt khi DNS đã trỏ đúng.
5. Đăng ký tài khoản của bạn tại `/dashboard`, rồi cấp quyền admin:
   ```bash
   docker compose exec app python scripts/make_admin.py email@cua-ban.vn
   ```
6. Sao lưu hằng ngày (cron trên VPS):
   ```bash
   0 2 * * * cd /opt/qr-code-api- && docker compose exec -T app python scripts/backup.py /data/backups 14
   ```
   Thỉnh thoảng tải thư mục backup về máy cá nhân/Drive. Khôi phục: dừng app,
   chép file `qr-backup-*.db` đè lên `/data/qr.db` trong volume, chạy lại.

Cập nhật phiên bản mới: `git pull && docker compose up -d --build`
(dữ liệu nằm trong volume `qr-data`, không mất khi build lại).

## Cách 2: Render.com

1. Render → New → **Blueprint** → chọn repo (đã có sẵn `render.yaml`).
2. Khi được hỏi, nhập `QR_API_KEYS` (key admin của bạn).
3. Lưu ý: cần gói có **Persistent Disk** (starter trở lên) để giữ database;
   gói free không có disk, dữ liệu khách sẽ mất khi restart — chỉ hợp demo.
4. Gắn tên miền: Settings → Custom Domains, trỏ CNAME theo hướng dẫn Render.

## Cách 3: Railway.app

1. Railway → New Project → Deploy from GitHub repo (đã có `railway.json`).
2. Thêm **Volume** gắn vào `/data`, đặt biến môi trường như mục 0
   (`QR_DB_PATH=/data/qr.db`, `QR_STORAGE_DIR=/data/qr-files`).
3. Settings → Networking → Generate Domain hoặc gắn tên miền riêng.

## Vận hành hằng ngày

- **Nâng gói cho khách** (sau khi khách chuyển khoản, xem `BAN-HANG.md`):
  ```bash
  curl -X PUT https://qr.ten-mien-cua-ban/api/v1/admin/users/<user_id>/plan \
    -H "X-API-Key: <key-admin>" -H "Content-Type: application/json" \
    -d '{"plan":"basic"}'
  ```
  Lấy `user_id` từ `GET /api/v1/admin/users` (key admin) hoặc dashboard admin.
- **Xem log**: `docker compose logs -f app` (mỗi request có mã `[request-id]`).
- **Kiểm tra sức khỏe**: `GET /health` (trạng thái DB + phiên bản).
- **Giới hạn**: upload tối đa 5MB, body tối đa 6MB (`QR_MAX_BODY_BYTES`),
  tốc độ theo gói (free 30/phút, basic 120/phút, pro 600/phút),
  hạn mức tháng theo gói (chỉnh bằng `QR_QUOTA_FREE/BASIC/PRO`).

## Giới hạn trung thực

- Chưa có server/tên miền của bạn nên hệ thống **chưa chạy công khai**;
  các bước trên là việc bạn cần làm (hoặc nhờ hỗ trợ từng bước).
- Xác nhận tiền về **chưa tự động**: VietQR tạo đúng chuẩn để khách chuyển
  khoản, nhưng hệ thống không tự biết tiền đã vào. Hiện tại nâng gói thủ
  công sau khi bạn kiểm tra sao kê. Muốn tự động cần tích hợp cổng thanh
  toán/đối soát ngân hàng (SePay, PayOS, Casso...) — giai đoạn sau.
- SQLite phù hợp khởi đầu (vài trăm khách). Khi lớn hơn, chuyển PostgreSQL.
- Dockerfile chưa được build thử trên máy phát triển (không có Docker);
  lần deploy đầu hãy xem log build, lỗi thường gặp là thiếu biến môi trường.
