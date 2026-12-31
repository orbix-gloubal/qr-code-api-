# Gói bán hàng Orbix QR (đề xuất — chưa duyệt giá)

> Toàn bộ giá dưới đây là **đề xuất** để chủ dự án duyệt/chỉnh, chưa phải
> giá bán chính thức. Sửa giá/hạn mức trong `app/product.py` (PLANS) và
> trang chủ tự cập nhật theo `/api/v1/plans`.

## Gói chính cho quán: Bảng QR Quán (một gói, một giá đề xuất)

**299.000đ trọn gói năm đầu (đề xuất chưa duyệt)** — bán kết quả, không bán API:
- 1 bảng QR thanh toán VietQR **tĩnh** in sẵn A6/A5 có logo/tên quán
  (tiền vào thẳng tài khoản quán, không qua redirect, server sập vẫn dùng được)
- 1 QR động menu hoặc đánh giá Google; chủ quán tự đổi link trên điện thoại
  tại `/shop`, xem lượt quét, nhận cảnh báo khi link bị đổi
- Cài đặt tận nơi tại Đà Nẵng, hướng dẫn 10 phút, bật xác thực 2 lớp cho chủ quán
- Gia hạn QR động từ năm thứ hai: 300.000đ/năm (đề xuất); bảng thêm báo giá riêng

Không chào "API" cho chủ quán. Gói API thuê bao dưới đây chỉ chào cho
lập trình viên/chủ web, gồm endpoint tương thích `POST /v2/generate`
(endpoint cũ của vietqr.io ngừng từ 01/01/2027) để khách đổi URL là chạy.

> Orbix QR không phải đối tác của VietQR/NAPAS. Tạo mã không xác nhận đã
> nhận tiền; hệ thống không giữ/thu hộ tiền.

## Bảng gói API đề xuất (cho lập trình viên/chủ web)

| Gói | Giá đề xuất | Lượt gọi API/tháng | Dynamic QR | Tốc độ | Điểm bán |
|---|---|---|---|---|---|
| Miễn phí | 0đ | 1.000 | 5 | 30/phút | Cho khách dùng thử, tạo VietQR/WiFi/vCard |
| Cơ bản | 49.000đ/tháng | 20.000 | 100 | 120/phút | Shop/quán nhỏ: QR logo, SVG in ấn, tạo hàng loạt CSV |
| Pro | 149.000đ/tháng | 200.000 | 2.000 | 600/phút | Chuỗi cửa hàng/dev: webhook, hạn mức lớn |

Gợi ý bán kèm dịch vụ một lần (đề xuất): cài đặt + in QR bàn/menu cho quán
199.000–499.000đ; tích hợp API vào web/app của khách theo báo giá riêng.

## Quy trình bán hiện tại (thủ công, chưa cổng thanh toán)

1. Khách đăng ký miễn phí tại `/dashboard`, dùng thử gói Miễn phí.
2. Khách muốn nâng gói: chuyển khoản VietQR (tạo mã ngay trong dashboard
   bằng tài khoản ngân hàng của bạn) ghi nội dung `ORBIXQR <email> <gói>`.
3. Bạn kiểm tra sao kê, nâng gói bằng lệnh admin (xem
   `HUONG-DAN-TRIEN-KHAI.md` mục Vận hành). Ghi lại ngày hết hạn trong sổ
   theo dõi riêng — hệ thống chưa tự hạ gói khi hết tháng.
4. Nhắc gia hạn trước 3 ngày qua Zalo/email.

## Mẫu chào giá vLance (job QR Code API)

> Chào anh/chị, em đã xây sẵn hệ thống Backend QR Code API đúng mô tả job:
> tạo QR (text/URL/VietQR chuẩn EMVCo quét được bằng app ngân hàng/WiFi/
> danh thiếp/kèm logo, PNG+SVG), giải mã QR từ ảnh, Dynamic QR đổi nội dung
> đích không in lại mã kèm thống kê lượt quét và giới hạn lượt, webhook ký
> HMAC, xác thực API key theo khách + phân quyền + hạn mức gói, dashboard
> quản trị, Docker sẵn để deploy. Có 30 test tự động chạy thật. Anh/chị xem
> giao diện demo và tài liệu API trước khi quyết định; em tùy chỉnh theo hệ
> thống của anh/chị (ngân hàng, thương hiệu, tích hợp thanh toán) trong
> thời gian thỏa thuận. Giá chào: [điền theo ngân sách job]. Bảo hành sửa
> lỗi [30] ngày.

Lưu ý: chỉ gửi kèm link demo giao diện; mã nguồn chỉ bàn giao theo thỏa
thuận, không gửi repo công khai nếu khách chưa chốt.

## Mẫu chào khách shop/quán nhỏ (Zalo/Facebook)

> Chào anh/chị, em làm bảng QR in sẵn cho quán: một bảng thanh toán VietQR
> tiền vào thẳng tài khoản của quán, kèm mã menu/đánh giá đổi link trên
> điện thoại không cần in lại, xem được lượt quét. Trọn gói năm đầu
> [299.000đ — giá đề xuất], em cài tận nơi, in thử một bảng để anh/chị
> quét kiểm chứng trước khi quyết định ạ.

## Câu hỏi khó thường gặp

- *"VietQR này có an toàn không?"* — Mã tạo đúng chuẩn EMVCo/NAPAS, tiền
  chuyển thẳng vào tài khoản ngân hàng của khách, hệ thống không giữ tiền.
  Khuyến khích quét thử số tiền nhỏ trước khi in hàng loạt.
- *"Có tự xác nhận tiền về không?"* — Chưa; hiện đối soát thủ công qua sao
  kê. Tích hợp cổng thanh toán tự động là hạng mục riêng nếu khách cần.
- *"Đổi menu có phải in lại QR không?"* — Không, Dynamic QR đổi link đích
  trong dashboard, mã in giữ nguyên.
