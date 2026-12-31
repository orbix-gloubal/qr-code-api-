# Gói bán hàng Orbix QR (đề xuất — chưa duyệt giá)

> Toàn bộ giá dưới đây là **đề xuất** để chủ dự án duyệt/chỉnh, chưa phải
> giá bán chính thức. Sửa giá/hạn mức trong `app/product.py` (PLANS) và
> trang chủ tự cập nhật theo `/api/v1/plans`.

## Bảng gói đề xuất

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
> quản trị, Docker sẵn để deploy. Có 24 test tự động chạy thật. Anh/chị xem
> giao diện demo và tài liệu API trước khi quyết định; em tùy chỉnh theo hệ
> thống của anh/chị (ngân hàng, thương hiệu, tích hợp thanh toán) trong
> thời gian thỏa thuận. Giá chào: [điền theo ngân sách job]. Bảo hành sửa
> lỗi [30] ngày.

Lưu ý: chỉ gửi kèm link demo giao diện; mã nguồn chỉ bàn giao theo thỏa
thuận, không gửi repo công khai nếu khách chưa chốt.

## Mẫu chào khách shop/quán nhỏ (Zalo/Facebook)

> Chào anh/chị, em làm dịch vụ mã QR cho quán/shop: một mã QR in trên bàn
> khách quét xem menu/khuyến mãi — đổi nội dung bất cứ lúc nào không cần in
> lại, xem được bao nhiêu lượt quét mỗi ngày; kèm QR VietQR nhận tiền đúng
> số tiền từng bàn/đơn và QR WiFi cho khách. Gói dùng thử miễn phí, gói
> quán nhỏ [49.000đ/tháng — giá đề xuất]. Em setup tận nơi/online và in thử
> một mã để anh/chị quét kiểm chứng trước khi quyết định ạ.

## Câu hỏi khó thường gặp

- *"VietQR này có an toàn không?"* — Mã tạo đúng chuẩn EMVCo/NAPAS, tiền
  chuyển thẳng vào tài khoản ngân hàng của khách, hệ thống không giữ tiền.
  Khuyến khích quét thử số tiền nhỏ trước khi in hàng loạt.
- *"Có tự xác nhận tiền về không?"* — Chưa; hiện đối soát thủ công qua sao
  kê. Tích hợp cổng thanh toán tự động là hạng mục riêng nếu khách cần.
- *"Đổi menu có phải in lại QR không?"* — Không, Dynamic QR đổi link đích
  trong dashboard, mã in giữ nguyên.
