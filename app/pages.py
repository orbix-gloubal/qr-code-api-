"""Trang giới thiệu + bảng giá và dashboard quản trị (HTML một file,
gọi API thật của chính hệ thống này). Giá gói là ĐỀ XUẤT, chưa duyệt."""

_CSS = """
*{box-sizing:border-box}body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
margin:0;color:#16202b;background:#f6f8fa;line-height:1.55}
header{background:#0d2137;color:#fff;padding:18px 20px}
header a{color:#ffd166;text-decoration:none;margin-right:16px}
.wrap{max-width:1020px;margin:0 auto;padding:24px 16px 60px}
h1{font-size:30px;margin:8px 0}h2{margin-top:36px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}
.card{background:#fff;border:1px solid #dde4ea;border-radius:12px;padding:18px}
.price{font-size:26px;font-weight:700}.muted{color:#5b6b7a;font-size:14px}
button{background:#0d6efd;color:#fff;border:0;border-radius:8px;padding:9px 16px;
cursor:pointer;font-size:15px}button.ghost{background:#eef2f6;color:#16202b}
button.danger{background:#c0392b}input,select{padding:9px;border:1px solid #c6d2dd;
border-radius:8px;font-size:15px;width:100%;margin:4px 0 10px}
table{width:100%;border-collapse:collapse;background:#fff}
td,th{border-bottom:1px solid #e3e9ef;padding:8px;text-align:left;font-size:14px}
.bar{height:12px;background:#e3e9ef;border-radius:6px;overflow:hidden}
.bar>i{display:block;height:100%;background:#0d6efd}
code{background:#eef2f6;padding:2px 6px;border-radius:5px;word-break:break-all}
.err{color:#c0392b}.ok{color:#177245}img.qr{width:220px;height:220px}
"""

LANDING = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orbix QR — API tạo mã QR & VietQR cho cửa hàng</title><style>""" + _CSS + """</style></head>
<body><header><strong>Orbix QR</strong> &nbsp;
<a href="#gia">Bảng giá</a><a href="/dashboard">Đăng nhập / Dashboard</a>
<a href="/docs">Tài liệu API</a></header>
<div class="wrap">
<h1>Tạo mã QR &amp; VietQR cho cửa hàng, qua API hoặc dashboard</h1>
<p>QR thanh toán VietQR chuẩn ngân hàng, QR WiFi cho quán, QR danh thiếp,
QR kèm logo, tạo hàng loạt để in bàn/menu, và <strong>Dynamic QR</strong> đổi
nội dung đích mà không cần in lại mã — kèm thống kê lượt quét.</p>
<div class="grid">
<div class="card"><h3>VietQR thật</h3><p class="muted">Chuẩn EMVCo/NAPAS, 36 ngân hàng,
có số tiền + nội dung chuyển khoản, quét bằng app ngân hàng.</p></div>
<div class="card"><h3>Dynamic QR</h3><p class="muted">In một lần, đổi link khuyến mãi/menu
bất cứ lúc nào, giới hạn lượt quét, xem thống kê theo ngày/thiết bị.</p></div>
<div class="card"><h3>API cho lập trình viên</h3><p class="muted">REST API + API key riêng
từng khách, hạn mức theo gói, webhook sự kiện quét.</p></div>
</div>
<h2>Thử ngay</h2>
<div class="card"><input id="t" value="https://example.com">
<button onclick="gen()">Tạo QR</button><br><br><img class="qr" id="i" alt="QR">
<p class="muted">Bản thử dùng API key demo của hệ thống này. Đăng ký tài khoản
miễn phí ở <a href="/dashboard">Dashboard</a> để lấy API key riêng.</p></div>
<h2 id="gia">Bảng giá (đề xuất)</h2>
<div class="grid" id="plans"></div>
<p class="muted">Giá trên là đề xuất, chưa phải giá bán chính thức. Nâng gói:
chuyển khoản VietQR rồi liên hệ quản trị để kích hoạt (chưa thanh toán tự động).</p>
<p class="muted">© 2026 Đinh Văn Ngọc (Orbix AI). Bảo lưu mọi quyền.</p>
</div>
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
 document.getElementById('plans').innerHTML=d.plans.map(p=>
  `<div class="card"><h3>${p.name}</h3><div class="price">${p.price_vnd_month?
   p.price_vnd_month.toLocaleString('vi-VN')+'đ/tháng':'0đ'}</div><ul>`+
   p.features.map(f=>`<li>${f}</li>`).join('')+'</ul></div>').join('');
});
</script></body></html>"""

DASHBOARD = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orbix QR — Dashboard</title><style>""" + _CSS + """</style></head>
<body><header><strong>Orbix QR — Dashboard</strong> &nbsp;
<a href="/">Trang chủ</a><a href="/docs">Tài liệu API</a>
<a href="#" onclick="logout();return false">Đăng xuất</a></header>
<div class="wrap">
<div id="auth" class="card" style="max-width:440px">
<h2 style="margin-top:0">Đăng nhập / Đăng ký</h2>
<label>Email<input id="email" type="email" autocomplete="email"></label>
<label>Mật khẩu (tối thiểu 8 ký tự)<input id="pw" type="password" autocomplete="current-password"></label>
<label>Tên (khi đăng ký)<input id="name"></label>
<button onclick="login()">Đăng nhập</button>
<button class="ghost" onclick="register()">Đăng ký miễn phí</button>
<p id="authmsg"></p></div>

<div id="main" style="display:none">
<h2>Tài khoản &amp; hạn mức</h2><div class="card" id="account"></div>
<h2>API key của tôi</h2>
<div class="card"><p class="muted">Key chỉ hiển thị một lần khi tạo. Thu hồi ngay nếu bị lộ.</p>
<input id="keyname" placeholder="Tên key, ví dụ: Website shop" style="max-width:320px">
<button onclick="createKey()">Tạo API key</button><p id="newkey"></p>
<table id="keys"><tr><th>Tên</th><th>Key</th><th>Trạng thái</th><th>Dùng lần cuối</th><th></th></tr></table></div>
<h2>Tạo VietQR nhận tiền</h2>
<div class="card"><div class="grid">
<label>Ngân hàng (mã, vd VCB, MB, TCB)<input id="bank" value="VCB"></label>
<label>Số tài khoản<input id="acc"></label>
<label>Số tiền (để trống = mã tĩnh)<input id="amt" type="number" min="0"></label>
<label>Nội dung chuyển khoản<input id="note" placeholder="Thanh toan don hang"></label></div>
<button onclick="vietqr()">Tạo VietQR</button><br><br><img class="qr" id="vqr" alt="">
<p id="vmsg" class="muted"></p></div>
<h2>Dynamic QR của tôi</h2>
<div class="card"><input id="durl" placeholder="https://... (link đích)" style="max-width:420px">
<input id="dname" placeholder="Tên, vd: Menu quán" style="max-width:220px">
<button onclick="createDyn()">Tạo Dynamic QR</button><p id="dmsg"></p>
<table id="dyn"><tr><th>Tên</th><th>Link ngắn</th><th>Đích</th><th>Lượt quét</th><th>Ảnh QR</th></tr></table></div>
</div></div>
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
async function load(){if(!tok())return;try{
 const me=await api('/api/v1/auth/me'),u=await api('/api/v1/usage');
 $('auth').style.display='none';$('main').style.display='block';
 const pct=Math.min(100,Math.round(u.used*100/Math.max(1,u.quota)));
 $('account').innerHTML=`<p><strong>${me.email}</strong> · Gói <strong>${u.plan_name}</strong></p>
 <p class="muted">Tháng ${u.month}: đã dùng ${u.used.toLocaleString()}/${u.quota.toLocaleString()} lượt gọi API,
 còn ${u.remaining.toLocaleString()} · tối đa ${u.max_dynamic} Dynamic QR · ${u.rate_per_minute} request/phút</p>
 <div class="bar"><i style="width:${pct}%"></i></div>`;
 const keys=await api('/api/v1/keys');
 $('keys').innerHTML='<tr><th>Tên</th><th>Key</th><th>Trạng thái</th><th>Dùng lần cuối</th><th></th></tr>'+
  keys.map(k=>`<tr><td>${k.name||''}</td><td><code>${k.key_prefix}</code></td>
  <td>${k.active?'Đang dùng':'Đã thu hồi'}</td><td>${k.last_used_at||'-'}</td>
  <td>${k.active?`<button class="danger" onclick="revoke('${k.id}')">Thu hồi</button>`:''}</td></tr>`).join('');
 const dyn=await api('/api/v1/dynamic');
 $('dyn').innerHTML='<tr><th>Tên</th><th>Link ngắn</th><th>Đích</th><th>Lượt quét</th><th>Ảnh QR</th></tr>'+
  dyn.map(d=>`<tr><td>${d.name||''}</td><td><code>${location.origin}/r/${d.code}</code></td>
  <td>${d.target_url}</td><td>${d.scan_count}</td>
  <td><a href="/api/v1/dynamic/${d.code}/qr.png" target="_blank">Xem/tải PNG</a></td></tr>`).join('');
}catch(e){localStorage.removeItem('qr_token')}}
async function createKey(){try{const d=await api('/api/v1/keys',{method:'POST',
 body:JSON.stringify({name:$('keyname').value||'Mặc định'})});
 msg('newkey','API key mới (lưu ngay): <code>'+d.api_key+'</code>',1);load()}catch(e){msg('newkey',e.message)}}
async function revoke(id){await api('/api/v1/keys/'+id,{method:'DELETE'});load()}
async function vietqr(){try{const amt=parseInt($('amt').value)||null;
 const d=await api('/api/v1/qr/generate',{method:'POST',body:JSON.stringify({type:'vietqr',
 payment:{bank:$('bank').value,account:$('acc').value,amount:amt,note:$('note').value}})});
 $('vqr').src='data:image/png;base64,'+d.image_base64;
 msg('vmsg','Quét thử bằng app ngân hàng trước khi in. Nội dung mã: <code>'+d.content+'</code>',1)}
 catch(e){msg('vmsg',e.message)}}
async function createDyn(){try{const d=await api('/api/v1/dynamic',{method:'POST',
 body:JSON.stringify({target_url:$('durl').value,name:$('dname').value})});
 msg('dmsg','Đã tạo: <code>'+d.short_url+'</code>',1);load()}catch(e){msg('dmsg',e.message)}}
load();
</script></body></html>"""
