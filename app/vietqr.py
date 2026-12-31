"""VietQR theo chuẩn EMVCo (NAPAS) + các loại QR tiện ích cho cửa hàng.

Payload VietQR quét được bằng ứng dụng ngân hàng Việt Nam:
  00 Payload Format Indicator = "01"
  01 Point of Initiation Method = "11" (tĩnh) / "12" (động, có số tiền)
  38 Merchant Account Information:
       00 GUID = "A000000727" (NAPAS)
       01 { 00 = BIN ngân hàng, 01 = số tài khoản/thẻ }
       02 Service code = "QRIBFTTA" (tới tài khoản) / "QRIBFTTC" (tới thẻ)
  53 Transaction Currency = "704" (VND)
  54 Transaction Amount (nếu có)
  58 Country Code = "VN"
  62 Additional Data { 08 = nội dung chuyển khoản }
  63 CRC-16/CCITT-FALSE của toàn bộ payload trước đó + "6304"
"""

# Mã ngân hàng -> BIN (NAPAS). Chỉ gồm các ngân hàng phổ biến; người dùng
# cũng có thể truyền thẳng BIN 6 chữ số.
BANKS = {
    "VCB": ("970436", "Vietcombank"),
    "BIDV": ("970418", "BIDV"),
    "ICB": ("970415", "VietinBank"),
    "VTB": ("970415", "VietinBank"),
    "AGR": ("970405", "Agribank"),
    "TCB": ("970407", "Techcombank"),
    "MB": ("970422", "MB Bank"),
    "ACB": ("970416", "ACB"),
    "VPB": ("970432", "VPBank"),
    "TPB": ("970423", "TPBank"),
    "STB": ("970403", "Sacombank"),
    "HDB": ("970437", "HDBank"),
    "MSB": ("970426", "MSB"),
    "SHB": ("970443", "SHB"),
    "EIB": ("970431", "Eximbank"),
    "OCB": ("970448", "OCB"),
    "VIB": ("970441", "VIB"),
    "LPB": ("970449", "LPBank"),
    "SEAB": ("970440", "SeABank"),
    "ABB": ("970425", "ABBank"),
    "SCB": ("970429", "SCB"),
    "PVCB": ("970412", "PVcomBank"),
    "NAM": ("970428", "Nam A Bank"),
    "BAC": ("970409", "Bac A Bank"),
    "NCB": ("970419", "NCB"),
    "VAB": ("970427", "VietABank"),
    "PGB": ("970430", "PGBank"),
    "KLB": ("970452", "KienlongBank"),
    "BVB": ("970438", "BaoViet Bank"),
    "VCCB": ("970454", "Viet Capital Bank"),
    "COOP": ("970446", "Co-opBank"),
    "UOB": ("970458", "UOB Vietnam"),
    "HSBC": ("458761", "HSBC Vietnam"),
    "SCVN": ("970410", "Standard Chartered Vietnam"),
    "CIMB": ("422589", "CIMB Vietnam"),
    "WOORI": ("970457", "Woori Bank Vietnam"),
    "SHINHAN": ("970424", "Shinhan Bank Vietnam"),
}


def bank_bin(bank: str) -> str:
    """Nhận mã ngân hàng (VCB, MB...) hoặc BIN 6 số, trả BIN. ValueError nếu lạ."""
    b = (bank or "").strip().upper()
    if b in BANKS:
        return BANKS[b][0]
    if b.isdigit() and len(b) == 6:
        return b
    raise ValueError(f"Ngân hàng '{bank}' chưa hỗ trợ; xem GET /api/v1/banks hoặc truyền BIN 6 số")


def _tlv(tag: str, value: str) -> str:
    if len(value) > 99:
        raise ValueError(f"Trường {tag} dài quá 99 ký tự")
    return f"{tag}{len(value):02d}{value}"


def crc16_ccitt(data: str) -> str:
    crc = 0xFFFF
    for ch in data.encode("utf-8"):
        crc ^= ch << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def vietqr_payload(bank: str, account: str, amount: int | None = None,
                   note: str = "", to_card: bool = False) -> str:
    account = (account or "").strip()
    if not account.isdigit() or not (6 <= len(account) <= 19):
        raise ValueError("Số tài khoản phải là 6-19 chữ số")
    merchant = _tlv("00", "A000000727") + _tlv(
        "01", _tlv("00", bank_bin(bank)) + _tlv("01", account)
    ) + _tlv("02", "QRIBFTTC" if to_card else "QRIBFTTA")
    payload = _tlv("00", "01")
    payload += _tlv("01", "12" if amount else "11")
    payload += _tlv("38", merchant)
    payload += _tlv("53", "704")
    if amount:
        if int(amount) <= 0:
            raise ValueError("Số tiền phải lớn hơn 0")
        payload += _tlv("54", str(int(amount)))
    payload += _tlv("58", "VN")
    note = (note or "").strip()[:50]
    if note:
        payload += _tlv("62", _tlv("08", note))
    payload += "6304"
    return payload + crc16_ccitt(payload)


def _parse_tlv(s: str) -> dict:
    out, i = {}, 0
    while i + 4 <= len(s):
        tag, ln = s[i:i + 2], s[i + 2:i + 4]
        if not ln.isdigit():
            raise ValueError(f"Độ dài trường {tag} không hợp lệ")
        n = int(ln)
        value = s[i + 4:i + 4 + n]
        if len(value) != n:
            raise ValueError(f"Trường {tag} bị cắt ngắn")
        out[tag] = value
        i += 4 + n
    if i != len(s):
        raise ValueError("Payload thừa ký tự ở cuối")
    return out


def parse_vietqr(payload: str) -> dict:
    """Giải mã + kiểm tra CRC một payload VietQR/EMVCo. ValueError nếu sai."""
    payload = (payload or "").strip()
    if len(payload) < 8 or payload[-8:-4] != "6304":
        raise ValueError("Không phải payload EMVCo/VietQR (thiếu CRC 63)")
    expected = crc16_ccitt(payload[:-4])
    if expected != payload[-4:].upper():
        raise ValueError(f"CRC sai: payload ghi {payload[-4:]}, tính ra {expected}")
    fields = _parse_tlv(payload[:-8])
    result = {"valid": True, "crc": payload[-4:].upper(),
              "dynamic": fields.get("01") == "12",
              "currency": fields.get("53"), "country": fields.get("58"),
              "amount": int(fields["54"]) if fields.get("54", "").isdigit() else None}
    merchant = fields.get("38", "")
    if merchant:
        m = _parse_tlv(merchant)
        result["guid"] = m.get("00")
        result["service"] = m.get("02")
        if m.get("01"):
            acc = _parse_tlv(m["01"])
            result["bank_bin"] = acc.get("00")
            result["account"] = acc.get("01")
            for code, (bin_, name) in BANKS.items():
                if bin_ == result["bank_bin"]:
                    result["bank_code"], result["bank_name"] = code, name
                    break
    if fields.get("62"):
        result["note"] = _parse_tlv(fields["62"]).get("08", "")
    return result


# ---------- QR tiện ích cho cửa hàng ----------
def _esc_wifi(s: str) -> str:
    return "".join("\\" + c if c in '\\;,:\"' else c for c in s)


def wifi_payload(ssid: str, password: str = "", security: str = "WPA", hidden: bool = False) -> str:
    if not ssid:
        raise ValueError("wifi.ssid là bắt buộc")
    sec = (security or "WPA").upper()
    if sec not in ("WPA", "WEP", "NOPASS"):
        raise ValueError("wifi.security phải là WPA/WEP/nopass")
    if sec == "NOPASS":
        return f"WIFI:T:nopass;S:{_esc_wifi(ssid)};;"
    return (f"WIFI:T:{sec};S:{_esc_wifi(ssid)};P:{_esc_wifi(password)};"
            f"{'H:true;' if hidden else ''};")


def vcard_payload(name: str, phone: str = "", email: str = "", org: str = "",
                  title: str = "", url: str = "", address: str = "") -> str:
    if not name:
        raise ValueError("vcard.name là bắt buộc")
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{name}", f"N:{name};;;;"]
    if org:
        lines.append(f"ORG:{org}")
    if title:
        lines.append(f"TITLE:{title}")
    if phone:
        lines.append(f"TEL;TYPE=CELL:{phone}")
    if email:
        lines.append(f"EMAIL:{email}")
    if url:
        lines.append(f"URL:{url}")
    if address:
        lines.append(f"ADR:;;{address};;;;")
    lines.append("END:VCARD")
    return "\n".join(lines)
