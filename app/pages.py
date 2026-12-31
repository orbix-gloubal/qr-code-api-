"""Trang giới thiệu + bảng giá và dashboard quản trị (HTML một file,
gọi API thật của chính hệ thống này). Giá gói là ĐỀ XUẤT, chưa duyệt.

Giao diện: hệ thiết kế Orbix QR — navy/xanh dương chủ đạo, điểm nhấn
vàng/cam ấm, bo góc lớn, bóng đổ mềm, hỗ trợ sáng/tối
(prefers-color-scheme + nút chuyển theme lưu localStorage).
Chỉ trình bày: mọi id, tên hàm JS, endpoint và hành vi giữ nguyên.
"""

_HEAD = """<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script>try{var _t=localStorage.getItem('orbix_theme');
if(_t)document.documentElement.dataset.theme=_t}catch(e){}
function toggleTheme(){var r=document.documentElement;
var dark=r.dataset.theme?r.dataset.theme==='dark':
window.matchMedia('(prefers-color-scheme: dark)').matches;
r.dataset.theme=dark?'light':'dark';
try{localStorage.setItem('orbix_theme',r.dataset.theme)}catch(e){}}</script>"""

_CSS = """
:root{
--navy:#0a1f3d;--navy-2:#0d2c56;--blue:#1463d8;--blue-2:#0d4fb3;
--amber:#ffb020;--amber-2:#ff8a1e;--ink:#14243a;--muted:#5b6d84;
--bg:#f4f7fc;--surface:#ffffff;--surface-2:#eef3fa;--border:#dde6f2;
--ok:#0f7a4d;--ok-bg:#e3f5ec;--err:#c0392b;--err-bg:#fdecea;
--shadow:0 10px 30px rgba(10,31,61,.10);--shadow-sm:0 4px 14px rgba(10,31,61,.08);
--radius:18px;--radius-sm:12px;
--hero:linear-gradient(125deg,#071630 0%,#0a2a5e 52%,#1463d8 100%);
color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
--ink:#e8eff9;--muted:#9db1c9;--bg:#081426;--surface:#0e213d;
--surface-2:#122a4d;--border:#1e3a5f;--ok:#4ade9e;--ok-bg:#0d2f24;
--err:#ff9a8a;--err-bg:#3a1d18;
--shadow:0 10px 30px rgba(0,0,0,.45);--shadow-sm:0 4px 14px rgba(0,0,0,.4);
color-scheme:dark}}
:root[data-theme="dark"]{
--ink:#e8eff9;--muted:#9db1c9;--bg:#081426;--surface:#0e213d;
--surface-2:#122a4d;--border:#1e3a5f;--ok:#4ade9e;--ok-bg:#0d2f24;
--err:#ff9a8a;--err-bg:#3a1d18;
--shadow:0 10px 30px rgba(0,0,0,.45);--shadow-sm:0 4px 14px rgba(0,0,0,.4);
color-scheme:dark}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
margin:0;color:var(--ink);background:var(--bg);line-height:1.6;
-webkit-font-smoothing:antialiased}
a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}
h1{font-size:clamp(28px,4.6vw,44px);line-height:1.15;margin:0 0 14px;letter-spacing:-.02em}
h2{font-size:clamp(22px,3vw,30px);margin:0 0 8px;letter-spacing:-.01em}
h3{margin:0 0 8px;font-size:18px}
p{margin:0 0 12px}.muted{color:var(--muted);font-size:14.5px}
.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
section{padding:56px 0 8px}
.eyebrow{display:inline-flex;align-items:center;gap:8px;font-size:13px;font-weight:700;
letter-spacing:.08em;text-transform:uppercase;color:var(--amber-2);margin-bottom:12px}
.eyebrow::before{content:"";width:26px;height:3px;border-radius:2px;
background:linear-gradient(90deg,var(--amber),var(--amber-2))}
.lead{font-size:18px;color:var(--muted);max-width:640px}
/* --- thanh điều hướng --- */
header.topbar{position:sticky;top:0;z-index:50;background:var(--navy);
background:linear-gradient(90deg,#071630,#0d2c56);color:#fff;
box-shadow:0 6px 24px rgba(7,22,48,.35)}
.topbar-in{max-width:1120px;margin:0 auto;padding:14px 20px;display:flex;
align-items:center;gap:14px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:11px;color:#fff;font-weight:800;
font-size:20px;letter-spacing:-.01em;margin-right:auto}
.brand:hover{text-decoration:none}
.brand small{display:block;font-size:11.5px;font-weight:600;color:#b9cdf0;
letter-spacing:.06em;text-transform:uppercase}
.brand-mark{flex:none;width:40px;height:40px;border-radius:11px;display:grid;
place-items:center;color:var(--navy);
background:linear-gradient(135deg,var(--amber),var(--amber-2));
box-shadow:0 6px 16px rgba(255,138,30,.4)}
nav.mainnav{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
nav.mainnav a{color:#d7e4f7;font-weight:600;font-size:15px;padding:8px 13px;
border-radius:10px}
nav.mainnav a:hover{background:rgba(255,255,255,.12);color:#fff;text-decoration:none}
nav.mainnav a.cta{background:linear-gradient(135deg,var(--amber),var(--amber-2));
color:#231300}
nav.mainnav a.cta:hover{filter:brightness(1.07)}
.theme-btn{flex:none;width:40px;height:40px;border-radius:11px;border:1px solid
rgba(255,255,255,.35);background:transparent;color:#ffd166;cursor:pointer;
display:grid;place-items:center;padding:0}
.theme-btn:hover{background:rgba(255,255,255,.12)}
/* --- hero --- */
.hero{background:var(--hero);color:#fff;position:relative;overflow:hidden}
.hero::after{content:"";position:absolute;right:-140px;top:-140px;width:460px;
height:460px;border-radius:50%;pointer-events:none;
background:radial-gradient(circle,rgba(255,176,32,.38),rgba(255,176,32,0) 65%)}
.hero-in{position:relative;z-index:1;display:grid;gap:36px;align-items:center;
grid-template-columns:1.15fr .85fr;padding:64px 20px 72px}
.hero .lead{color:#c6d8f2}
.hero h1 .hl{background:linear-gradient(90deg,var(--amber),var(--amber-2));
-webkit-background-clip:text;background-clip:text;color:transparent}
.hero-points{list-style:none;margin:22px 0 0;padding:0;display:grid;gap:10px}
.hero-points li{display:flex;gap:10px;align-items:flex-start;color:#e3edfb}
.hero-points svg{flex:none;margin-top:3px;color:var(--amber)}
.hero-actions{display:flex;gap:12px;flex-wrap:wrap;margin-top:28px}
.btn{display:inline-flex;align-items:center;gap:8px;border:0;cursor:pointer;
font:inherit;font-weight:700;font-size:15.5px;padding:12px 22px;border-radius:13px;
background:linear-gradient(135deg,var(--blue),var(--blue-2));color:#fff;
box-shadow:0 8px 20px rgba(20,99,216,.35);transition:transform .15s,filter .15s}
.btn:hover{filter:brightness(1.1);text-decoration:none;transform:translateY(-1px)}
.btn.amber{background:linear-gradient(135deg,var(--amber),var(--amber-2));
color:#231300;box-shadow:0 8px 20px rgba(255,138,30,.4)}
.btn.ghost{background:var(--surface-2);color:var(--ink);box-shadow:none;
border:1px solid var(--border)}
.btn.danger{background:linear-gradient(135deg,#d64541,#b03024);
box-shadow:0 6px 16px rgba(192,57,43,.3);padding:8px 14px;font-size:14px}
.btn.small{padding:9px 16px;font-size:14.5px}
button{font:inherit}
/* --- thẻ & lưới --- */
.card{background:var(--surface);border:1px solid var(--border);
border-radius:var(--radius);padding:24px;box-shadow:var(--shadow-sm)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:18px}
.feature{transition:transform .18s,box-shadow .18s}
.feature:hover{transform:translateY(-4px);box-shadow:var(--shadow)}
.icon-badge{width:52px;height:52px;border-radius:15px;display:grid;place-items:center;
color:#fff;background:linear-gradient(135deg,var(--blue),var(--navy-2));
margin-bottom:16px;box-shadow:0 8px 18px rgba(20,99,216,.3)}
.icon-badge.warm{background:linear-gradient(135deg,var(--amber),var(--amber-2));
color:#231300;box-shadow:0 8px 18px rgba(255,138,30,.35)}
/* --- thử QR --- */
.try-card{background:var(--surface);color:var(--ink);border-radius:22px;
padding:26px;box-shadow:0 24px 50px rgba(3,12,28,.45)}
.try-card h3{display:flex;align-items:center;gap:10px}
.qr-frame{background:#fff;border:1px solid var(--border);border-radius:16px;
padding:14px;display:grid;place-items:center;margin:14px auto;max-width:260px}
img.qr{width:220px;height:220px;max-width:100%;display:block}
img.qr:not([src]),img.qr[src=""]{display:none}
.field-row{display:flex;gap:10px;flex-wrap:wrap}
.field-row input{flex:1 1 200px}
/* --- form --- */
label{display:block;font-weight:600;font-size:14.5px;margin-bottom:14px}
input,select{width:100%;margin-top:6px;padding:11px 14px;font:inherit;font-size:15px;
color:var(--ink);background:var(--surface);border:1.5px solid var(--border);
border-radius:var(--radius-sm);outline:none;transition:border-color .15s,box-shadow .15s}
input:focus,select:focus{border-color:var(--blue);
box-shadow:0 0 0 4px rgba(20,99,216,.18)}
input::placeholder{color:var(--muted)}
code{background:var(--surface-2);border:1px solid var(--border);padding:2px 7px;
border-radius:7px;font-size:13.5px;word-break:break-all}
.err{color:var(--err)}.ok{color:var(--ok)}
.msg-box:empty{display:none}
/* --- bảng giá --- */
.plans{align-items:stretch;margin-top:26px}
.plan{display:flex;flex-direction:column;position:relative}
.plan ul{list-style:none;margin:16px 0 22px;padding:0;display:grid;gap:10px;flex:1}
.plan li{display:flex;gap:10px;align-items:flex-start;font-size:15px}
.plan li svg{flex:none;margin-top:4px;color:var(--ok)}
.price{font-size:32px;font-weight:800;letter-spacing:-.02em;color:var(--navy-2)}
:root[data-theme="dark"] .price{color:#8fc0ff}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .price{color:#8fc0ff}}
.price small{font-size:15px;font-weight:600;color:var(--muted)}
.plan.featured{border:2px solid var(--amber);transform:translateY(-10px);
box-shadow:0 24px 48px rgba(255,138,30,.22)}
.plan .badge{position:absolute;top:-15px;left:50%;transform:translateX(-50%);
background:linear-gradient(135deg,var(--amber),var(--amber-2));color:#231300;
font-weight:800;font-size:13px;padding:5px 16px;border-radius:999px;
white-space:nowrap;box-shadow:0 8px 18px rgba(255,138,30,.4)}
.plan .btn{justify-content:center;width:100%}
.note-box{display:flex;gap:12px;background:var(--surface-2);border:1px dashed
var(--border);border-radius:var(--radius-sm);padding:16px 18px;margin-top:24px}
.note-box svg{flex:none;color:var(--amber-2);margin-top:2px}
footer{margin-top:64px;background:var(--navy);color:#b9cdf0;padding:34px 0}
footer .wrap{display:flex;gap:16px;flex-wrap:wrap;align-items:center}
footer a{color:#ffd166}
/* --- dashboard --- */
.dash{display:grid;grid-template-columns:238px 1fr;gap:26px;max-width:1240px;
margin:0 auto;padding:28px 20px 70px;align-items:start}
.sidebar{position:sticky;top:92px;background:var(--surface);
border:1px solid var(--border);border-radius:var(--radius);padding:16px;
box-shadow:var(--shadow-sm)}
.sidebar h4{margin:4px 8px 12px;font-size:12.5px;letter-spacing:.08em;
text-transform:uppercase;color:var(--muted)}
.sidebar a{display:flex;align-items:center;gap:11px;padding:10px 12px;
border-radius:11px;color:var(--ink);font-weight:600;font-size:15px}
.sidebar a svg{color:var(--blue);flex:none}
.sidebar a:hover{background:var(--surface-2);text-decoration:none}
.dash-main{min-width:0}
.dash-main section{padding:0 0 34px;scroll-margin-top:96px}
.section-head{display:flex;align-items:center;gap:13px;margin-bottom:16px}
.section-head .icon-badge{width:44px;height:44px;border-radius:13px;margin:0}
.section-head h2{font-size:23px;margin:0}
.section-head p{margin:0}
.auth-wrap{max-width:460px;margin:56px auto 70px;padding:0 20px}
.auth-card{padding:32px 30px;box-shadow:var(--shadow)}
.auth-card .brand-mark{margin:0 auto 16px}
.auth-card h2{text-align:center}
.auth-card .sub{text-align:center;margin-bottom:24px}
.auth-actions{display:grid;gap:10px}
.auth-actions .btn{justify-content:center;width:100%}
.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
gap:14px;margin:16px 0}
.stat{background:var(--surface-2);border:1px solid var(--border);
border-radius:var(--radius-sm);padding:14px 16px}
.stat b{display:block;font-size:22px;letter-spacing:-.01em}
.stat span{font-size:13px;color:var(--muted);font-weight:600}
.plan-pill{display:inline-block;background:linear-gradient(135deg,var(--amber),
var(--amber-2));color:#231300;font-weight:800;font-size:13px;
padding:3px 12px;border-radius:999px;vertical-align:2px}
.bar{height:14px;background:var(--surface-2);border:1px solid var(--border);
border-radius:999px;overflow:hidden}
.bar>i{display:block;height:100%;border-radius:999px;
background:linear-gradient(90deg,var(--blue),var(--amber-2));
transition:width .5s ease}
.table-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch;
border:1px solid var(--border);border-radius:var(--radius-sm);margin-top:16px}
table{width:100%;border-collapse:collapse;background:var(--surface);min-width:560px}
th{background:var(--surface-2);color:var(--muted);font-size:12.5px;
letter-spacing:.06em;text-transform:uppercase}
td,th{border-bottom:1px solid var(--border);padding:12px 14px;text-align:left;
font-size:14.5px;vertical-align:middle}
tbody tr:last-child td,tr:last-child td{border-bottom:0}
td{word-break:break-word}
.pill{display:inline-block;font-weight:700;font-size:13px;padding:3px 11px;
border-radius:999px}
.pill.on{background:var(--ok-bg);color:var(--ok)}
.pill.off{background:var(--err-bg);color:var(--err)}
.empty-state{text-align:center;color:var(--muted);padding:34px 16px!important}
.empty-state svg{color:var(--muted);opacity:.55;margin-bottom:8px}
.empty-state b{display:block;color:var(--ink);font-size:16px;margin-bottom:4px}
.form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));
gap:0 16px}
.inline-form{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start}
.inline-form input{width:auto;flex:1 1 200px;margin-top:0}
.inline-form .btn{flex:none}
/* --- điện thoại --- */
@media (max-width:860px){
.hero-in{grid-template-columns:1fr;padding:44px 20px 54px}
.plan.featured{transform:none}
.dash{grid-template-columns:1fr;padding-top:18px}
.sidebar{position:static;display:flex;gap:6px;overflow-x:auto;padding:10px}
.sidebar h4{display:none}
.sidebar a{white-space:nowrap;padding:9px 12px}
section{padding-top:42px}
.card{padding:20px}
.topbar-in{padding:12px 16px}
nav.mainnav a{padding:7px 9px;font-size:14.5px}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important;
scroll-behavior:auto!important}}
"""

# Logo QR (SVG inline, không emoji)
_LOGO = """<span class="brand-mark" aria-hidden="true"><svg width="24" height="24"
viewBox="0 0 24 24" fill="currentColor"><path d="M3 3h8v8H3zM5 5v4h4V5zM13 3h8v8h-8z
M15 5v4h4V5zM3 13h8v8H3zM5 15v4h4v-4zM13 13h3v3h-3zM18 13h3v3h-3zM13 18h3v3h-3z
M18 18h3v3h-3z"/></svg></span>"""

_THEME_BTN = """<button class="theme-btn" type="button" onclick="toggleTheme()"
aria-label="Chuyển giao diện sáng/tối" title="Sáng / tối"><svg width="20" height="20"
viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2
M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4
M17.7 6.3l1.4-1.4"/></svg></button>"""

def _icon(paths, size=26):
    return ('<svg width="%d" height="%d" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true">%s</svg>' % (size, size, paths))

_I_BANK = _icon('<path d="M3 21h18M4 18h16M6 18v-7M10 18v-7M14 18v-7M18 18v-7'
                '<path d="M12 3 3 9h18z"/>')
_I_REFRESH = _icon('<path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/>')
_I_CODE = _icon('<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 4l-3 16"/>')
_I_WIFI = _icon('<path d="M2.5 9a15 15 0 0 1 19 0M5.5 12.5a10.5 10.5 0 0 1 13 0'
                'M8.6 16a6 6 0 0 1 6.8 0"/><circle cx="12" cy="19.5" r="1" fill="currentColor"/>')
_I_LAYERS = _icon('<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>')
_I_CHART = _icon('<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>')
_I_CHECK = _icon('<path d="M20 6 9 17l-5-5"/>', 18)
_I_QR = _icon('<rect x="3" y="3" width="7" height="7" rx="1.5"/>'
              '<rect x="14" y="3" width="7" height="7" rx="1.5"/>'
              '<rect x="3" y="14" width="7" height="7" rx="1.5"/>'
              '<path d="M14 14h3v3h-3zM21 14v.01M14 21v.01M18 18h3v3h-3z"/>')
_I_KEY = _icon('<circle cx="8" cy="15" r="4.5"/><path d="m11.2 11.8 8.3-8.3M17 6l3 3M14 9l2.5 2.5"/>', 22)
_I_USER = _icon('<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5"/>', 22)
_I_LINK = _icon('<path d="M10 14a5 5 0 0 0 7.1 0l2.4-2.4a5 5 0 0 0-7.1-7.1L11 5.9"/>'
                '<path d="M14 10a5 5 0 0 0-7.1 0L4.5 12.4a5 5 0 0 0 7.1 7.1L13 18.1"/>', 22)
_I_INFO = _icon('<circle cx="12" cy="12" r="9.5"/><path d="M12 11v5M12 8v.01"/>', 22)
_I_EMPTY = _icon('<rect x="3" y="3" width="7" height="7" rx="1.5"/>'
                 '<rect x="14" y="3" width="7" height="7" rx="1.5"/>'
                 '<rect x="3" y="14" width="7" height="7" rx="1.5"/>'
                 '<path d="M14 14h3v3h-3zM21 21v.01"/>', 40)

LANDING = """<!doctype html><html lang="vi"><head>""" + _HEAD + """
<title>Orbix QR — API tạo mã QR &amp; VietQR cho cửa hàng</title>
<meta name="description" content="API tạo mã QR và VietQR chuẩn ngân hàng,
Dynamic QR đổi nội dung không cần in lại, thống kê lượt quét cho cửa hàng.">
<style>""" + _CSS + """</style></head>
<body>
<header class="topbar"><div class="topbar-in">
<a class="brand" href="/">""" + _LOGO + """<span>Orbix QR<small>QR &amp; VietQR API</small></span></a>
<nav class="mainnav">
<a href="#tinh-nang">Tính năng</a><a href="#gia">Bảng giá</a>
<a href="/docs">Tài liệu API</a>
<a class="cta" href="/dashboard">Đăng nhập / Dashboard</a>
""" + _THEME_BTN + """
</nav></div></header>

<div class="hero"><div class="wrap hero-in">
<div>
<span class="eyebrow">Dành cho cửa hàng &amp; lập trình viên</span>
<h1>Tạo mã QR &amp; <span class="hl">VietQR</span> cho cửa hàng, qua API hoặc dashboard</h1>
<p class="lead">QR thanh toán VietQR chuẩn ngân hàng, QR WiFi cho quán, QR danh thiếp,
QR kèm logo, tạo hàng loạt để in bàn/menu, và <strong>Dynamic QR</strong> đổi
nội dung đích mà không cần in lại mã — kèm thống kê lượt quét.</p>
<ul class="hero-points">
<li>""" + _I_CHECK + """<span>VietQR chuẩn EMVCo/NAPAS — quét bằng mọi app ngân hàng</span></li>
<li>""" + _I_CHECK + """<span>Dynamic QR: in một lần, đổi link khuyến mãi/menu bất cứ lúc nào</span></li>
<li>""" + _I_CHECK + """<span>API key riêng từng khách, hạn mức theo gói, webhook sự kiện quét</span></li>
</ul>
<div class="hero-actions">
<a class="btn amber" href="/dashboard">Đăng ký miễn phí</a>
<a class="btn ghost" href="#gia">Xem bảng giá</a>
</div></div>

<div class="try-card" id="thu">
<h3>""" + _I_QR + """Thử ngay</h3>
<p class="muted">Nhập link bất kỳ rồi bấm tạo — mã QR hiện ngay bên dưới.</p>
<div class="field-row"><input id="t" value="https://example.com"
aria-label="Nội dung mã QR">
<button class="btn" onclick="gen()">Tạo QR</button></div>
<div class="qr-frame"><img class="qr" id="i" alt="QR"></div>
<p class="muted">Bản thử dùng API key demo của hệ thống này. Đăng ký tài khoản
miễn phí ở <a href="/dashboard">Dashboard</a> để lấy API key riêng.</p>
</div>
</div></div>

<main class="wrap">
<section id="tinh-nang">
<span class="eyebrow">Tính năng</span>
<h2>Mọi loại mã QR cửa hàng cần, trong một hệ thống</h2>
<p class="lead">Từ mã nhận tiền tại quầy đến mã in trên bàn — tạo trong vài giây,
quản lý tập trung trên dashboard.</p>
<div class="grid" style="margin-top:28px">
<div class="card feature"><div class="icon-badge">""" + _I_BANK + """</div>
<h3>VietQR thật</h3><p class="muted">Chuẩn EMVCo/NAPAS, 36 ngân hàng,
có số tiền + nội dung chuyển khoản, quét bằng app ngân hàng.</p></div>
<div class="card feature"><div class="icon-badge warm">""" + _I_REFRESH + """</div>
<h3>Dynamic QR</h3><p class="muted">In một lần, đổi link khuyến mãi/menu
bất cứ lúc nào, giới hạn lượt quét, xem thống kê theo ngày/thiết bị.</p></div>
<div class="card feature"><div class="icon-badge">""" + _I_CODE + """</div>
<h3>API cho lập trình viên</h3><p class="muted">REST API + API key riêng
từng khách, hạn mức theo gói, webhook sự kiện quét.</p></div>
<div class="card feature"><div class="icon-badge warm">""" + _I_WIFI + """</div>
<h3>QR WiFi &amp; danh thiếp</h3><p class="muted">Khách quét là vào WiFi quán,
lưu danh bạ — không cần gõ mật khẩu hay số điện thoại.</p></div>
<div class="card feature"><div class="icon-badge">""" + _I_LAYERS + """</div>
<h3>Tạo hàng loạt, kèm logo</h3><p class="muted">Sinh nhiều mã một lúc để in
bàn/menu, gắn logo thương hiệu lên giữa mã.</p></div>
<div class="card feature"><div class="icon-badge warm">""" + _I_CHART + """</div>
<h3>Thống kê lượt quét</h3><p class="muted">Biết mã nào đang được quét,
theo ngày và thiết bị, để đo hiệu quả từng vị trí đặt mã.</p></div>
</div></section>

<section id="gia">
<span class="eyebrow">Bảng giá</span>
<h2>Bảng giá (đề xuất)</h2>
<p class="lead">Bắt đầu miễn phí, nâng gói khi cửa hàng cần thêm lượt gọi API
và Dynamic QR.</p>
<div class="grid plans" id="plans"></div>
<div class="note-box">""" + _I_INFO + """<p class="muted" style="margin:0">
Giá trên là đề xuất, chưa phải giá bán chính thức. Nâng gói:
chuyển khoản VietQR rồi liên hệ quản trị để kích hoạt (chưa thanh toán tự động).</p></div>
</section>
</main>

<footer><div class="wrap">
<a class="brand" href="/">""" + _LOGO + """<span>Orbix QR</span></a>
<span>© 2026 Đinh Văn Ngọc (Orbix AI). Bảo lưu mọi quyền.</span>
<span style="margin-left:auto"><a href="#gia">Bảng giá</a> ·
<a href="/dashboard">Dashboard</a> · <a href="/docs">Tài liệu API</a></span>
</div></footer>
<script>
async function gen(){
 const r=await fetch('/api/v1/qr/generate',{method:'POST',
  headers:{'Content-Type':'application/json','X-API-Key':'demo-user-key'},
  body:JSON.stringify({type:'url',content:document.getElementById('t').value})});
 const d=await r.json();
 if(d.image_base64)document.getElementById('i').src='data:image/png;base64,'+d.image_base64;
}
gen();
fetch('/api/v1/plans').then(r=>r.json()).then(d=>{
 document.getElementById('plans').innerHTML=d.plans.map((p,idx)=>
  `<div class="card plan${idx===1?' featured':''}">`+
  (idx===1?'<span class="badge">Phổ biến nhất</span>':'')+
  `<h3>${p.name}</h3><div class="price">${p.price_vnd_month?
   p.price_vnd_month.toLocaleString('vi-VN')+'đ<small>/tháng</small>':'0đ<small> /tháng</small>'}</div><ul>`+
   p.features.map(f=>`<li><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg><span>${f}</span></li>`).join('')+
  `</ul><a class="btn${idx===1?' amber':' ghost'}" href="/dashboard">${idx===0?'Bắt đầu miễn phí':'Chọn gói '+p.name}</a></div>`).join('');
});
</script></body></html>"""

DASHBOARD = """<!doctype html><html lang="vi"><head>""" + _HEAD + """
<title>Orbix QR — Dashboard</title><style>""" + _CSS + """</style></head>
<body>
<header class="topbar"><div class="topbar-in">
<a class="brand" href="/">""" + _LOGO + """<span>Orbix QR<small>Dashboard quản trị</small></span></a>
<nav class="mainnav">
<a href="/">Trang chủ</a><a href="/docs">Tài liệu API</a>
<a href="#" onclick="logout();return false">Đăng xuất</a>
""" + _THEME_BTN + """
</nav></div></header>

<div class="auth-wrap"><div id="auth" class="card auth-card">
""" + _LOGO + """
<h2>Đăng nhập / Đăng ký</h2>
<p class="muted sub">Vào dashboard để lấy API key, tạo VietQR và Dynamic QR cho cửa hàng.</p>
<label>Email<input id="email" type="email" autocomplete="email" placeholder="ban@cuahang.vn"></label>
<label>Mật khẩu (tối thiểu 8 ký tự)<input id="pw" type="password" autocomplete="current-password" placeholder="••••••••"></label>
<label>Tên (khi đăng ký)<input id="name" placeholder="Tên cửa hàng / của bạn"></label>
<div class="auth-actions">
<button class="btn" onclick="login()">Đăng nhập</button>
<button class="btn ghost" onclick="register()">Đăng ký miễn phí</button>
</div>
<p id="authmsg" class="msg-box" style="margin:14px 0 0"></p></div></div>

<div id="main" style="display:none"><div class="dash">
<aside class="sidebar" aria-label="Mục dashboard">
<h4>Dashboard</h4>
<a href="#muc-tai-khoan">""" + _I_USER + """Tài khoản &amp; hạn mức</a>
<a href="#muc-key">""" + _I_KEY + """API key</a>
<a href="#muc-vietqr">""" + _I_BANK + """Tạo VietQR</a>
<a href="#muc-dynamic">""" + _I_LINK + """Dynamic QR</a>
<a href="/docs">""" + _I_CODE + """Tài liệu API</a>
</aside>

<div class="dash-main">
<section id="muc-tai-khoan">
<div class="section-head"><div class="icon-badge">""" + _I_USER + """</div>
<div><h2>Tài khoản &amp; hạn mức</h2>
<p class="muted">Gói hiện tại và lượt gọi API đã dùng trong tháng.</p></div></div>
<div class="card" id="account"></div></section>

<section id="muc-key">
<div class="section-head"><div class="icon-badge warm">""" + _I_KEY + """</div>
<div><h2>API key của tôi</h2>
<p class="muted">Key chỉ hiển thị một lần khi tạo. Thu hồi ngay nếu bị lộ.</p></div></div>
<div class="card">
<div class="inline-form">
<input id="keyname" placeholder="Tên key, ví dụ: Website shop" style="max-width:340px">
<button class="btn" onclick="createKey()">Tạo API key</button></div>
<p id="newkey" class="msg-box" style="margin:14px 0 0"></p>
<div class="table-wrap"><table id="keys"><tr><th>Tên</th><th>Key</th><th>Trạng thái</th><th>Dùng lần cuối</th><th></th></tr></table></div>
</div></section>

<section id="muc-vietqr">
<div class="section-head"><div class="icon-badge">""" + _I_BANK + """</div>
<div><h2>Tạo VietQR nhận tiền</h2>
<p class="muted">Mã chuẩn ngân hàng — khách quét bằng app ngân hàng để chuyển khoản.</p></div></div>
<div class="card"><div class="form-grid">
<label>Ngân hàng (mã, vd VCB, MB, TCB)<input id="bank" value="VCB"></label>
<label>Số tài khoản<input id="acc" placeholder="Số tài khoản nhận tiền"></label>
<label>Số tiền (để trống = mã tĩnh)<input id="amt" type="number" min="0" placeholder="Ví dụ: 50000"></label>
<label>Nội dung chuyển khoản<input id="note" placeholder="Thanh toan don hang"></label></div>
<button class="btn amber" onclick="vietqr()">Tạo VietQR</button>
<div class="qr-frame" id="vqr-frame" style="display:none"><img class="qr" id="vqr" alt=""></div>
<p id="vmsg" class="muted msg-box" style="margin:14px 0 0"></p></div></section>

<section id="muc-dynamic">
<div class="section-head"><div class="icon-badge warm">""" + _I_LINK + """</div>
<div><h2>Dynamic QR của tôi</h2>
<p class="muted">In một lần, đổi link đích bất cứ lúc nào mà không cần in lại mã.</p></div></div>
<div class="card">
<div class="inline-form">
<input id="durl" placeholder="https://... (link đích)" style="max-width:420px">
<input id="dname" placeholder="Tên, vd: Menu quán" style="max-width:220px">
<button class="btn" onclick="createDyn()">Tạo Dynamic QR</button></div>
<p id="dmsg" class="msg-box" style="margin:14px 0 0"></p>
<div class="table-wrap"><table id="dyn"><tr><th>Tên</th><th>Link ngắn</th><th>Đích</th><th>Lượt quét</th><th>Ảnh QR</th></tr></table></div>
</div></section>
</div></div></div>

<footer><div class="wrap">
<a class="brand" href="/">""" + _LOGO + """<span>Orbix QR</span></a>
<span>© 2026 Đinh Văn Ngọc (Orbix AI). Bảo lưu mọi quyền.</span>
<span style="margin-left:auto"><a href="/">Trang chủ</a> ·
<a href="/docs">Tài liệu API</a></span>
</div></footer>
<script>
const $=id=>document.getElementById(id);
const tok=()=>localStorage.getItem('qr_token')||'';
const H=()=>({'Content-Type':'application/json','Authorization':'Bearer '+tok()});
async function api(path,opt={}){const r=await fetch(path,{...opt,headers:{...H(),...(opt.headers||{})}});
 const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||('Lỗi '+r.status));return d}
function msg(id,t,ok){$(id).innerHTML=`<span class="${ok?'ok':'err'}">${t}</span>`}
async function register(){try{const d=await api('/api/v1/auth/register',{method:'POST',
 body:JSON.stringify({email:$('email').value,password:$('pw').value,name:$('name').value})});
 localStorage.setItem('qr_token',d.token);msg('authmsg','Đăng ký xong. API key đầu tiên: <code>'+d.api_key+'</code>',1);load()}
 catch(e){msg('authmsg',e.message)}}
async function login(){try{const d=await api('/api/v1/auth/login',{method:'POST',
 body:JSON.stringify({email:$('email').value,password:$('pw').value})});
 localStorage.setItem('qr_token',d.token);load()}catch(e){msg('authmsg',e.message)}}
function logout(){localStorage.removeItem('qr_token');location.reload()}
const EMPTY_ICON='""" + _I_EMPTY.replace("'", "\\'") + """';
async function load(){if(!tok())return;try{
 const me=await api('/api/v1/auth/me'),u=await api('/api/v1/usage');
 $('auth').style.display='none';$('auth').parentElement.style.display='none';
 $('main').style.display='block';
 const pct=Math.min(100,Math.round(u.used*100/Math.max(1,u.quota)));
 $('account').innerHTML=`<p style="font-size:17px"><strong>${me.email}</strong>
 &nbsp;<span class="plan-pill">Gói ${u.plan_name}</span></p>
 <div class="stat-grid">
 <div class="stat"><b>${u.used.toLocaleString()}</b><span>Đã dùng tháng ${u.month}</span></div>
 <div class="stat"><b>${u.remaining.toLocaleString()}</b><span>Lượt còn lại / ${u.quota.toLocaleString()}</span></div>
 <div class="stat"><b>${u.max_dynamic}</b><span>Dynamic QR tối đa</span></div>
 <div class="stat"><b>${u.rate_per_minute}</b><span>Request / phút</span></div></div>
 <p class="muted">Tháng ${u.month}: đã dùng ${u.used.toLocaleString()}/${u.quota.toLocaleString()} lượt gọi API (${pct}%)</p>
 <div class="bar"><i style="width:${pct}%"></i></div>`;
 const keys=await api('/api/v1/keys');
 $('keys').innerHTML='<tr><th>Tên</th><th>Key</th><th>Trạng thái</th><th>Dùng lần cuối</th><th></th></tr>'+
  (keys.length?keys.map(k=>`<tr><td>${k.name||''}</td><td><code>${k.key_prefix}</code></td>
  <td><span class="pill ${k.active?'on':'off'}">${k.active?'Đang dùng':'Đã thu hồi'}</span></td><td>${k.last_used_at||'-'}</td>
  <td>${k.active?`<button class="btn danger" onclick="revoke('${k.id}')">Thu hồi</button>`:''}</td></tr>`).join('')
  :`<tr><td class="empty-state" colspan="5">${EMPTY_ICON}<b>Chưa có API key nào</b>
    Đặt tên ở ô phía trên rồi bấm “Tạo API key” để bắt đầu gọi API.</td></tr>`);
 const dyn=await api('/api/v1/dynamic');
 $('dyn').innerHTML='<tr><th>Tên</th><th>Link ngắn</th><th>Đích</th><th>Lượt quét</th><th>Ảnh QR</th></tr>'+
  (dyn.length?dyn.map(d=>`<tr><td>${d.name||''}</td><td><code>${location.origin}/r/${d.code}</code></td>
  <td>${d.target_url}</td><td><strong>${d.scan_count}</strong></td>
  <td><a href="/api/v1/dynamic/${d.code}/qr.png" target="_blank">Xem/tải PNG</a></td></tr>`).join('')
  :`<tr><td class="empty-state" colspan="5">${EMPTY_ICON}<b>Chưa có Dynamic QR nào</b>
    Nhập link đích phía trên rồi bấm “Tạo Dynamic QR” — in một lần, đổi đích bất cứ lúc nào.</td></tr>`);
}catch(e){localStorage.removeItem('qr_token')}}
async function createKey(){try{const d=await api('/api/v1/keys',{method:'POST',
 body:JSON.stringify({name:$('keyname').value||'Mặc định'})});
 msg('newkey','API key mới (lưu ngay): <code>'+d.api_key+'</code>',1);load()}catch(e){msg('newkey',e.message)}}
async function revoke(id){await api('/api/v1/keys/'+id,{method:'DELETE'});load()}
async function vietqr(){try{const amt=parseInt($('amt').value)||null;
 const d=await api('/api/v1/qr/generate',{method:'POST',body:JSON.stringify({type:'vietqr',
 payment:{bank:$('bank').value,account:$('acc').value,amount:amt,note:$('note').value}})});
 $('vqr').src='data:image/png;base64,'+d.image_base64;
 $('vqr-frame').style.display='grid';
 msg('vmsg','Quét thử bằng app ngân hàng trước khi in. Nội dung mã: <code>'+d.content+'</code>',1)}
 catch(e){msg('vmsg',e.message)}}
async function createDyn(){try{const d=await api('/api/v1/dynamic',{method:'POST',
 body:JSON.stringify({target_url:$('durl').value,name:$('dname').value})});
 msg('dmsg','Đã tạo: <code>'+d.short_url+'</code>',1);load()}catch(e){msg('dmsg',e.message)}}
load();
</script></body></html>"""

# ---------- Trang chủ quán (mobile-first) ----------
# Chủ quán đăng nhập trên điện thoại: đổi link đích QR động (menu/đánh giá),
# xem lượt quét, nhận cảnh báo thay đổi, xem nhật ký. QR thanh toán VietQR
# in trên bảng là mã TĨNH mã hóa thẳng tài khoản, không đổi qua trang này.
SHOP = """<!doctype html><html lang="vi"><head>""" + _HEAD + """
<title>Orbix QR — Trang chủ quán</title><style>""" + _CSS + """
.shop{max-width:560px;margin:0 auto;padding:16px 16px 48px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
padding:18px;margin:0 0 16px;box-shadow:var(--shadow-sm)}
label{display:block;font-size:14px;font-weight:600;margin:10px 0 4px}
input,select{width:100%;padding:12px;border:1px solid var(--border);border-radius:12px;
background:var(--surface-2);color:var(--ink);font-size:16px}
button{width:100%;padding:13px;border:0;border-radius:12px;margin-top:12px;cursor:pointer;
background:linear-gradient(90deg,var(--blue),var(--blue-2));color:#fff;font-size:16px;font-weight:700}
button.ghost{background:var(--surface-2);color:var(--ink)}
.row{display:flex;gap:10px}.row>*{flex:1}
.big{font-size:34px;font-weight:800;line-height:1.1}
.pill{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12.5px;font-weight:700}
.on{background:var(--ok-bg);color:var(--ok)}.off{background:var(--err-bg);color:var(--err)}
.item{border-top:1px solid var(--border);padding:12px 0}.item:first-of-type{border-top:0}
.warn{background:#fff4e0;color:#7a4a00;border-radius:12px;padding:12px;font-size:14px}
@media (prefers-color-scheme:dark){.warn{background:#3a2c10;color:#ffd98a}}
</style></head><body>
<header class="topbar"><div class="wrap" style="display:flex;justify-content:space-between;align-items:center;padding-top:12px;padding-bottom:12px">
<b style="color:#fff">Orbix QR — Chủ quán</b>
<button class="ghost" style="width:auto;margin:0;padding:8px 14px" onclick="toggleTheme()">Sáng/Tối</button></div></header>
<main class="shop">
<div class="card" id="login-card">
<h2>Đăng nhập</h2>
<p class="muted">Đổi link menu/đánh giá và xem lượt quét ngay trên điện thoại.</p>
<label>Email</label><input id="email" type="email" autocomplete="username">
<label>Mật khẩu</label><input id="password" type="password" autocomplete="current-password">
<label>Mã xác thực 2 lớp (nếu đã bật)</label><input id="totp" inputmode="numeric" autocomplete="one-time-code" placeholder="6 số">
<button onclick="login()">Đăng nhập</button>
<p class="muted" id="login-msg"></p>
</div>
<div id="app" style="display:none">
<div class="card"><h2 id="hello">Xin chào</h2>
<div class="row"><div><div class="big" id="total-scans">0</div><div class="muted">tổng lượt quét</div></div>
<div><div class="big" id="total-codes">0</div><div class="muted">mã QR động</div></div></div>
<p class="warn">QR thanh toán in trên bảng là mã tĩnh, tiền vào thẳng tài khoản của quán.
Trang này chỉ đổi link menu/đánh giá. Tạo mã không xác nhận đã nhận tiền.</p>
<button class="ghost" onclick="logout()">Đăng xuất</button></div>
<div class="card"><h3>Cảnh báo thay đổi</h3><div id="notifs" class="muted">Chưa có cảnh báo.</div></div>
<div class="card"><h3>Mã QR động của quán</h3><div id="codes"></div>
<h3 style="margin-top:18px">Tạo mã mới</h3>
<label>Tên mã (ví dụ: Menu)</label><input id="new-name">
<label>Link đích</label><input id="new-url" placeholder="https://...">
<button onclick="createCode()">Tạo mã QR động</button><p class="muted" id="create-msg"></p></div>
<div class="card"><h3>Nhật ký thay đổi</h3><div id="audit" class="muted">—</div></div>
</div></main>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,opt={}){const t=localStorage.getItem('qr_token');
 const r=await fetch(path,{...opt,headers:{'Content-Type':'application/json',
 ...(t?{Authorization:'Bearer '+t}:{})}});
 const d=await r.json().catch(()=>({}));
 if(!r.ok)throw new Error(d.detail||('Lỗi '+r.status));return d}
async function login(){try{const d=await api('/api/v1/auth/login',{method:'POST',
 body:JSON.stringify({email:$('email').value,password:$('password').value,
 totp_code:$('totp').value||null})});
 localStorage.setItem('qr_token',d.token);load()}
 catch(e){$('login-msg').textContent=e.message}}
function logout(){localStorage.removeItem('qr_token');location.reload()}
async function load(){try{const me=await api('/api/v1/auth/me');
 $('login-card').style.display='none';$('app').style.display='block';
 $('hello').textContent='Xin chào '+(me.name||me.email);
 const codes=await api('/api/v1/dynamic');
 $('total-codes').textContent=codes.length;
 $('total-scans').textContent=codes.reduce((a,c)=>a+(c.scan_count||0),0);
 $('codes').innerHTML=codes.length?codes.map(c=>`<div class="item">
  <b>${esc(c.name||c.code)}</b> <span class="pill ${c.active?'on':'off'}">${c.active?'Đang bật':'Đã tắt'}</span>
  <div class="muted">${c.scan_count||0} lượt quét · mã ${esc(c.code)}</div>
  <label>Link đích</label><input id="url-${esc(c.code)}" value="${esc(c.target_url)}">
  <div class="row"><button onclick="saveCode('${esc(c.code)}')">Lưu link mới</button>
  <button class="ghost" onclick="toggleCode('${esc(c.code)}',${c.active?1:0})">${c.active?'Tắt mã':'Bật lại'}</button></div>
  <p class="muted" id="msg-${esc(c.code)}"></p></div>`).join('')
  :'<p class="muted">Chưa có mã nào. Tạo mã menu/đánh giá ở dưới.</p>';
 const ns=await api('/api/v1/notifications');
 $('notifs').innerHTML=ns.length?ns.map(n=>`<div class="item"><b>${esc(n.title)}</b>
  <div>${esc(n.body)}</div><div class="muted">${esc((n.created_at||'').slice(0,19).replace('T',' '))}</div></div>`).join('')
  :'Chưa có cảnh báo.';
 const au=await api('/api/v1/audit');
 $('audit').innerHTML=au.length?au.map(a=>`<div class="item"><b>${esc(a.action)}</b>
  <div>${esc(a.detail)}</div><div class="muted">${esc((a.created_at||'').slice(0,19).replace('T',' '))}</div></div>`).join(''):'—';
 }catch(e){localStorage.removeItem('qr_token')}}
async function saveCode(code){try{await api('/api/v1/dynamic/'+code,{method:'PUT',
 body:JSON.stringify({target_url:$('url-'+code).value})});
 $('msg-'+code).textContent='Đã lưu. Bảng in sẵn không cần in lại.';load()}
 catch(e){$('msg-'+code).textContent=e.message}}
async function toggleCode(code,active){try{
 if(active){await api('/api/v1/dynamic/'+code,{method:'DELETE'})}
 else{await api('/api/v1/dynamic/'+code+'/activate',{method:'POST'})}
 load()}catch(e){alert(e.message)}}
async function createCode(){try{const d=await api('/api/v1/dynamic',{method:'POST',
 body:JSON.stringify({name:$('new-name').value,target_url:$('new-url').value})});
 $('create-msg').textContent='Đã tạo: '+d.short_url;load()}
 catch(e){$('create-msg').textContent=e.message}}
if(localStorage.getItem('qr_token'))load();
</script></body></html>"""
