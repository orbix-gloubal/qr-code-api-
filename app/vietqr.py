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

# Danh sách 78 ngân hàng/ví: mã -> BIN, lấy từ nguồn công khai
# https://api.vietqr.io/v3/banks (trang https://www.vietqr.io/api-bank),
# truy cập 31/12/2026. Orbix QR không phải đối tác của VietQR/NAPAS;
# danh sách chỉ dùng để tra BIN khi tạo payload EMVCo. Người dùng cũng
# có thể truyền thẳng BIN 6 chữ số.
BANKS_SOURCE = "https://api.vietqr.io/v3/banks (truy cập 31/12/2026)"
BANKS = {
    "ICB": ("970415", "VietinBank"),
    "VCB": ("970436", "Vietcombank"),
    "BIDV": ("970418", "BIDV"),
    "VBA": ("970405", "Agribank"),
    "OCB": ("970448", "OCB"),
    "MB": ("970422", "MBBank"),
    "TCB": ("970407", "Techcombank"),
    "ACB": ("970416", "ACB"),
    "VPB": ("970432", "VPBank"),
    "TPB": ("970423", "TPBank"),
    "STB": ("970403", "Sacombank"),
    "HDB": ("970437", "HDBank"),
    "VCCB": ("970454", "VietCapitalBank"),
    "SCB": ("970429", "SCB"),
    "VIB": ("970441", "VIB"),
    "SHB": ("970443", "SHB"),
    "EIB": ("970431", "Eximbank"),
    "MSB": ("970426", "MSB"),
    "CAKE": ("546034", "CAKE"),
    "UBANK": ("546035", "Ubank"),
    "VTLMONEY": ("971005", "ViettelMoney"),
    "TIMO": ("963388", "Timo"),
    "VNPTMONEY": ("971011", "VNPTMoney"),
    "SGICB": ("970400", "SaigonBank"),
    "BAB": ("970409", "BacABank"),
    "PVCB": ("970412", "PVcomBank"),
    "PVDB": ("971133", "PVcomBank Pay"),
    "MOMO": ("971025", "MoMo"),
    "MBV": ("970414", "MBV"),
    "NCB": ("970419", "NCB"),
    "SHBVN": ("970424", "ShinhanBank"),
    "ABB": ("970425", "ABBANK"),
    "VAB": ("970427", "VietABank"),
    "NAB": ("970428", "NamABank"),
    "PGB": ("970430", "PGBank"),
    "VIETBANK": ("970433", "VietBank"),
    "BVB": ("970438", "BaoVietBank"),
    "SEAB": ("970440", "SeABank"),
    "COOPBANK": ("970446", "COOPBANK"),
    "LPB": ("970449", "LPBank"),
    "KLB": ("970452", "KienLongBank"),
    "KBANK": ("668888", "KBank"),
    "CBB": ("970444", "CBBank"),
    "CIMB": ("422589", "CIMB"),
    "DBS": ("796500", "DBSBank"),
    "VIKKI": ("970406", "Vikki"),
    "GPB": ("970408", "GPBank"),
    "HLBVN": ("970442", "HongLeong"),
    "HSBC": ("458761", "HSBC"),
    "IBK-HN": ("970455", "IBKHN"),
    "IBK-HCM": ("970456", "IBKHCM"),
    "IVB": ("970434", "IndovinaBank"),
    "NHB-HN": ("801011", "Nonghyup"),
    "PBVN": ("970439", "PublicBank"),
    "SCVN": ("970410", "StandardChartered"),
    "UOB": ("970458", "UnitedOverseas"),
    "VRB": ("970421", "VRB"),
    "WVN": ("970457", "Woori"),
    "KBHN": ("970462", "KookminHN"),
    "KBHCM": ("970463", "KookminHCM"),
    "CITIBANK": ("533948", "Citibank"),
    "KEBHANAHCM": ("970466", "KEBHanaHCM"),
    "KEBHANAHN": ("970467", "KEBHanaHN"),
    "MAFC": ("977777", "MAFC"),
    "VBSP": ("999888", "VBSP"),
    "BIDC": ("555666", "BIDC"),
    "BNP-HCM": ("963666", "BNP HCM"),
    "BNP-HN": ("963668", "BNP HN"),
    "BOCHK": ("963688", "BOCHK"),
    "BSP": ("970465", "SinoPac"),
    "CUBHCM": ("168999", "Cathay United"),
    "ESUN": ("963686", "ESUN"),
    "ICBC": ("963669", "ICBC"),
    "MVAS": ("971032", "MVAS"),
    "TNEX": ("963326", "TNEX"),
    "ZALOPAY": ("971101", "ZaloPay"),
    "BAOKIM": ("971022", "BaoKim"),
    "VICASSO": ("971022", "ViCasso"),
}
# Mã cũ quen dùng (giữ tương thích ngược)
BANKS.update({
    "AGR": BANKS["VBA"], "VTB": BANKS["ICB"], "NAM": BANKS["NAB"],
    "BAC": BANKS["BAB"], "COOP": BANKS["COOPBANK"], "WOORI": BANKS["WVN"],
    "SHINHAN": BANKS["SHBVN"],
})


def bank_bin(bank: str) -> str:
    """Nhận mã ngân hàng (VCB, MB...) hoặc BIN 6 số, trả BIN. ValueError nếu lạ."""
    b = (bank or "").strip().upper().replace(" ", "-")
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
