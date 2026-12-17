// Bookmarklet "Market Data Collector" (Bot A, B, C). Dijalankan di browser pengguna sendiri; hanya MEMBACA API publik
// yang sama dengan yang dipakai halaman itu. Hasil dikirim langsung ke Drive "_Collector Inbox" (lewat jembatan
// Apps Script dengan kunci UPLOAD yang hanya bisa menaruh file baru), atau diunduh bila pengiriman gagal.
// Ingatan: daftar data yang sudah ada dibaca dari Drive (state collector) + catatan lokal browser sebagai cadangan.
// Dibangun oleh build.py menjadi bookmarklet.txt. Jangan menempel kode lain di sini.
(async () => {
const VER = 'mdc-2';
const H = location.hostname;
const IDX = H === 'www.idx.co.id', TR = H === 'transparency.idx.co.id', SS = /(^|\.)idxdata3\.co\.id$/.test(H);
if (!IDX && !TR && !SS) { alert('Buka www.idx.co.id, transparency.idx.co.id, atau idxdata3.co.id dulu, lalu klik bookmark ini lagi.'); return; }
const START = '2023-12-01';
const LS = k => { try { return JSON.parse(localStorage.getItem('mdc_' + k) || '{}'); } catch (e) { return {}; } };
const SAVE = (k, v) => { try { localStorage.setItem('mdc_' + k, JSON.stringify(v)); } catch (e) {} };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const jitter = (a, b) => sleep(a + Math.random() * (b - a));
const iso = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
const ymd = s => s.replace(/-/g, '');
const wib = () => new Date(Date.now() + (new Date().getTimezoneOffset() + 420) * 60000);
const weekdays = (from, to) => { const out = []; const d = new Date(to + 'T00:00:00'); const f = new Date(from + 'T00:00:00');
  while (d >= f) { if (d.getDay() > 0 && d.getDay() < 6) out.push(iso(d)); d.setDate(d.getDate() - 1); } return out; };
const todayLimit = () => { const t = wib(); const d = new Date(t); if (t.getHours() < 17) d.setDate(d.getDate() - 1); return iso(d); };
class CF extends Error {}
let stop = false, busy = false;

// ---------------------------------------------------------------- panel
document.getElementById('mdc-panel')?.remove();
const P = document.createElement('div');
P.id = 'mdc-panel';
P.style.cssText = 'position:fixed;top:12px;right:12px;z-index:2147483647;width:400px;background:#fff;border:2px solid #C00000;border-radius:8px;font:13px/1.4 Arial,sans-serif;color:#222;box-shadow:0 4px 18px rgba(0,0,0,.25)';
const title = IDX ? 'idx.co.id (Bot B)' : TR ? 'Transparansi (Bot C)' : 'idxdata3 Stock Summary (Bot A)';
P.innerHTML = '<div style="background:#C00000;color:#fff;padding:8px 10px;font-weight:bold">Market Data Collector — ' + title +
  '<span id="mdc-x" style="float:right;cursor:pointer" title="Tutup / hentikan">✕</span></div>' +
  '<div style="padding:8px 8px 0;display:flex;gap:6px;align-items:center;font-size:12px">Rentang <input id="mdc-dari" type="date" style="font-size:12px"> s.d. <input id="mdc-sampai" type="date" style="font-size:12px"></div>' +
  '<div id="mdc-b" style="padding:8px;display:flex;flex-wrap:wrap;gap:6px"></div>' +
  '<div id="mdc-log" style="padding:6px 10px;max-height:280px;overflow:auto;border-top:1px solid #eee;white-space:pre-wrap;font-size:12px"></div>';
document.body.appendChild(P);
P.querySelector('#mdc-x').onclick = () => { stop = true; P.remove(); };
const $dari = P.querySelector('#mdc-dari'), $sampai = P.querySelector('#mdc-sampai');
$dari.value = START; $sampai.value = todayLimit();
const range = () => { const a = $dari.value || START, b = $sampai.value || todayLimit(); return a <= b ? [a, b] : [b, a]; };
const logEl = P.querySelector('#mdc-log');
const log = t => { logEl.textContent += t + '\n'; logEl.scrollTop = 1e9; };
const btn = (label, fn, tip) => {
  const b = document.createElement('button');
  b.textContent = label; b.title = tip || '';
  b.style.cssText = 'padding:5px 8px;border:1px solid #C00000;background:#fff;color:#C00000;border-radius:4px;cursor:pointer;font-size:12px';
  b.onclick = async () => {
    if (busy) { log('Tunggu proses sebelumnya selesai.'); return; }
    busy = true; stop = false; logEl.textContent = '';
    try { await fn(); } catch (e) { log('⛔ ' + (e.message || e)); }
    busy = false;
  };
  P.querySelector('#mdc-b').appendChild(b);
};

// ---------------------------------------------------------------- Drive: pengaturan, status (ingatan), kirim
const cfg = () => LS('cfg');
async function bridge(action, extra) {
  const c = cfg();
  if (!c.url || !c.key) throw new Error('Drive belum diatur (tombol ⚙️ Drive).');
  const r = await fetch(c.url, { method: 'POST', headers: { 'Content-Type': 'text/plain;charset=utf-8' },
    body: JSON.stringify(Object.assign({ key: c.key, action: action }, extra || {})) });
  const j = await r.json();
  if (!j.ok) throw new Error('Drive menolak: ' + j.error);
  return j.result;
}
let remote = null;
async function status() {
  if (remote) return remote;
  if (!cfg().url) { log('ℹ️ Drive belum diatur: memakai catatan browser ini saja. Atur lewat tombol ⚙️ Drive.'); return null; }
  try { remote = await bridge('status'); log('🔗 Ingatan dari Drive dimuat.'); }
  catch (e) { log('⚠️ Tidak bisa membaca ingatan dari Drive (' + (e.message || e) + '); memakai catatan browser.'); }
  return remote;
}
// "sudah ada" = tercatat di Drive, atau baru dikirim < 6 jam (masih antre diproses). Tanpa Drive: catatan lama browser.
const LEGACY = { harga: 'harian', stock_summary: 'ss', kepemilikan: 'investors', profil_en: 'profil' };
async function doneFn(kind) {
  const st = await status(), sent = LS('kirim'), old = LS(LEGACY[kind] || kind), now = Date.now();
  return k => {
    if (sent[kind + ':' + k] && now - sent[kind + ':' + k] < 6 * 3600e3) return true;
    if (st) return !!(st[kind] || {})[k];
    return !!old[k];
  };
}
function markSent(kind, keys) {
  const sent = LS('kirim'), now = Date.now(), old = LS(LEGACY[kind] || kind);
  keys.forEach(k => { sent[kind + ':' + k] = now; old[k] = kind === 'profil_en' ? now : 1; });
  Object.keys(sent).forEach(k => { if (now - sent[k] > 7 * 864e5) delete sent[k]; });
  SAVE('kirim', sent); SAVE(LEGACY[kind] || kind, old);
}
async function gzip(text) {
  const cs = new CompressionStream('gzip');
  const w = cs.writable.getWriter();
  w.write(new TextEncoder().encode(text)); w.close();
  const rd = cs.readable.getReader(), parts = [];
  for (;;) { const { value, done } = await rd.read(); if (done) break; parts.push(value); }
  return new Blob(parts, { type: 'application/gzip' });
}
const b64 = blob => new Promise((ok, no) => { const f = new FileReader(); f.onload = () => ok(String(f.result).split(',')[1]); f.onerror = no; f.readAsDataURL(blob); });
// kirim bundle ke Drive; gagal -> unduh. marks: {jenis_ingatan: [kunci, ...]}
async function send(items, label, marks) {
  if (!items.length) { log('Tidak ada data baru untuk dikirim.'); return; }
  const b = { format: 'mdc-bundle', versi: 1, bookmarklet: VER, host: H, dibuat: new Date().toISOString(), items };
  const blob = await gzip(JSON.stringify(b));
  const t = wib(), stamp = iso(t) + '_' + String(t.getHours()).padStart(2, '0') + String(t.getMinutes()).padStart(2, '0') + String(t.getSeconds()).padStart(2, '0');
  const name = 'mdc_' + label + '_' + stamp + '.json.gz', kb = Math.round(blob.size / 1024);
  let sent = false;
  if (cfg().url) {
    for (let i = 0; i < 3 && !sent; i++) {
      try { const r = await bridge('inbox_put', { name: name, data: await b64(blob) }); log('☁️ Terkirim ke Drive: ' + r.name + ' (' + kb + ' KB). Diproses otomatis ±10 menit.'); sent = true; }
      catch (e) { log('⚠️ Kirim ke Drive gagal (' + (e.message || e) + ')' + (i < 2 ? ', mencoba lagi…' : '')); await sleep(3000 * (i + 1)); }
    }
  }
  if (!sent) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click();
    await sleep(1500); a.remove();
    log('💾 Diunduh: ' + name + ' (' + kb + ' KB) → seret ke Drive "_Collector Inbox".');
  }
  Object.keys(marks || {}).forEach(k => markSent(k, marks[k]));
}

// ---------------------------------------------------------------- ambil JSON (aman Cloudflare)
async function getJSON(url) {
  for (let i = 0; i < 3; i++) {
    let r, t;
    try { r = await fetch(url, { credentials: 'include', headers: { Accept: 'application/json, text/plain, */*' } }); t = await r.text(); }
    catch (e) { if (i === 2) throw e; await sleep(3000 * (i + 1)); continue; }
    // Cloudflare: halaman HTML / 403 / 429 -> BERHENTI (mengulang cepat justru memperpanjang blokir)
    if (r.status === 403 || r.status === 429 || r.status === 503 || /^\s*</.test(t)) throw new CF('Situs meminta verifikasi / membatasi akses (HTTP ' + r.status + ').');
    let j; try { j = JSON.parse(t); } catch (e) { if (i === 2) throw new Error('Jawaban bukan JSON'); await sleep(3000 * (i + 1)); continue; }
    // portal transparansi kadang menjawab {status:false, data:null} saat sibuk -> tunggu lalu ulang
    if (j && j.status === false) { if (i === 2) throw new Error('Portal sibuk: ' + (j.message || 'status false')); await sleep(4000 * (i + 1)); continue; }
    return j;
  }
}
const un = j => (j && j.status !== undefined && j.data && typeof j.data === 'object') ? j.data : j;
const cfNote = e => { log('🛑 ' + e.message + '\nHasil yang sudah terkumpul tetap dikirim. Selesaikan verifikasi di halaman ini sendiri (muat ulang), tunggu ±1 menit, lalu klik lagi — akan lanjut dari yang belum.'); };

// ---------------------------------------------------------------- tombol bersama
btn('⚙️ Drive', async () => {
  const c = cfg();
  const url = prompt('Link Web app jembatan (diakhiri /exec):', c.url || ''); if (url === null) return;
  const key = prompt('Kunci UPLOAD (dari Execution log fungsi siapkan, diawali "up-"):', c.key || ''); if (key === null) return;
  SAVE('cfg', { url: url.trim(), key: key.trim() }); remote = null;
  const st = await status();
  log(st ? '✅ Tersambung. Tersimpan di Drive: ' + Object.keys(st.harga || {}).length + ' tanggal harga, ' + Object.keys(st.stock_summary || {}).length +
    ' tanggal Stock Summary, ' + Object.keys(st.kepemilikan || {}).length + ' periode kepemilikan; antre di Inbox: ' + (st.antre || []).length + ' file.' : '⛔ Belum tersambung, cek link & kunci.');
}, 'Atur link jembatan & kunci upload (sekali per browser)');

// ================================================================ Bot B: idx.co.id
if (IDX) {
  async function harian(dates, label) {
    const items = [], got = [];
    try {
      for (const d of dates) {
        if (stop) break;
        const s = await getJSON('/primary/TradingSummary/GetStockSummary?length=9999&start=0&date=' + ymd(d)); await jitter(1200, 2000);
        const x = await getJSON('/primary/TradingSummary/GetIndexSummary?length=9999&start=0&date=' + ymd(d));
        items.push({ jenis: 'saham', tanggal: d, data: s }, { jenis: 'indeks', tanggal: d, data: x }); got.push(d);
        log(d + ': ' + ((s.data || []).length ? (s.data.length + ' saham, ' + (x.data || []).length + ' indeks') : 'libur/tidak ada data'));
        await jitter(1200, 2000);
      }
    } catch (e) { if (e instanceof CF) cfNote(e); else log('⛔ ' + (e.message || e)); }
    await send(items, label, { harga: got });
    log('Selesai: ' + got.length + ' dari ' + dates.length + ' tanggal.');
  }
  btn('Update terbaru', async () => {
    const done = await doneFn('harga');
    const ds = weekdays(iso(new Date(Date.now() - 14 * 864e5)), todayLimit()).filter(d => d >= START && !done(d));
    log('Tanggal: ' + (ds.join(', ') || '— semua sudah ada'));
    if (ds.length) await harian(ds, 'harian');
  }, 'Harga & indeks 2 minggu terakhir yang belum ada (hari ini setelah 17.00 WIB)');
  btn('Ambil rentang (20)', async () => {
    const [a, b] = range(), done = await doneFn('harga');
    const all = weekdays(a, b > todayLimit() ? todayLimit() : b), ds = all.filter(d => !done(d)).slice(0, 20);
    log('Rentang ' + a + ' s.d. ' + b + ': ' + all.filter(d => !done(d)).length + ' tanggal belum ada; diambil ' + ds.length + ' (terbaru dulu).');
    if (ds.length) await harian(ds, 'rentang');
  }, 'Harga & indeks dalam rentang di atas yang belum ada, 20 tanggal per klik');
  btn('Profil (50)', async () => {
    const done = await doneFn('profil_en'), items = [], got = [], t = iso(wib());
    try {
      const list = await getJSON('/primary/ListedCompany/GetCompanyProfiles?emitenType=s&start=0&length=9999');
      items.push({ jenis: 'profil_list', tanggal: t, data: list });
      const codes = (list.data || []).map(r => (r.KodeEmiten || '').trim()).filter(k => /^[A-Z]{4}$/.test(k));
      const st = remote && remote.profil_en, old = Date.now() - 90 * 864e5;
      const fresh = k => st ? (st[k] && new Date(st[k]).getTime() > old) : done(k);
      const todo = codes.filter(k => !fresh(k));
      log(codes.length + ' emiten; detail Inggris belum ada/lebih dari 90 hari: ' + todo.length + ' → diambil ' + Math.min(50, todo.length));
      for (const k of todo.slice(0, 50)) {
        if (stop) break;
        await jitter(1200, 2000);
        items.push({ jenis: 'profil_detail', kode: k, tanggal: t, data: await getJSON('/primary/ListedCompany/GetCompanyProfilesDetail?KodeEmiten=' + k + '&language=en-us') });
        got.push(k); if (got.length % 10 === 0) log('… ' + got.length);
      }
    } catch (e) { if (e instanceof CF) cfNote(e); else log('⛔ ' + (e.message || e)); }
    await send(items, 'profil', { profil_en: got });
  }, 'Daftar semua emiten + detail berbahasa Inggris (sektor), 50 emiten per klik');
  btn('Aksi korporasi', async () => {
    const [a, b0] = range(), end = new Date(Math.max(new Date(b0 + 'T00:00:00'), Date.now() + 60 * 864e5)), items = [];
    let y = new Date(a + 'T00:00:00');
    try {
      while (y < end && !stop) {
        const z = new Date(y); z.setFullYear(z.getFullYear() + 1); z.setDate(z.getDate() - 1);
        const to = z < end ? z : end;
        const r = await getJSON('/primary/ListingActivity/GetIssuedHistory?start=0&length=9999&dateFrom=' + ymd(iso(y)) + '&dateTo=' + ymd(iso(to)) + '&language=id-id');
        items.push({ jenis: 'aksi', dari: iso(y), sampai: iso(to), data: r });
        log(iso(y) + ' s.d. ' + iso(to) + ': ' + (r.data || []).length + ' baris');
        y = new Date(to); y.setDate(y.getDate() + 1); await jitter(1200, 2000);
      }
    } catch (e) { if (e instanceof CF) cfNote(e); else log('⛔ ' + (e.message || e)); }
    await send(items, 'aksi');
  }, 'Riwayat pencatatan saham (split, HMETD, bonus, dividen saham) sejak tanggal "dari"; data lama tetap tersimpan');
}

// ================================================================ Bot C: transparency.idx.co.id
if (TR) {
  async function investors(date) {
    const pages = []; let off = 0, total = null, dates = null;
    do {
      const r = un(await getJSON('/api/public/investors?date=' + date + '&offset=' + off + '&limit=200'));
      if (typeof r.total !== 'number' || !Array.isArray(r.items)) throw new Error('jawaban portal tidak lengkap (offset ' + off + ')');
      if (r.date && r.date !== date) throw new Error('portal mengirim periode lain (' + r.date + ')');
      pages.push(r); total = r.total; dates = dates || r.dates; off += 200;
      if (pages.length % 6 === 0) log('  … ' + Math.min(off, total) + '/' + total);
      await jitter(500, 900);
    } while (!stop && off < total);
    if (stop) throw new Error('dihentikan');
    const n = pages.reduce((a, p) => a + p.items.length, 0);
    if (n < total) throw new Error('baru ' + n + ' dari ' + total + ' baris');
    return { jenis: 'investors', tanggal: date, dates: dates, pages: pages };
  }
  const listDates = async () => (un(await getJSON('/api/public/investors?offset=0&limit=1')).dates || []).slice().sort();
  async function periods(list, label) {
    const items = [], got = [];
    for (const d of list) {
      if (stop) break;
      log('Kepemilikan ' + d + '…');
      try { items.push(await investors(d)); got.push(d); log('  ✅ ' + d); }
      catch (e) { log('  ⛔ ' + d + ': ' + (e.message || e) + ' (tidak dikirim, ulangi nanti)'); if (e instanceof CF) break; await sleep(5000); }
    }
    await send(items, label, { kepemilikan: got });
  }
  btn('Bulanan', async () => {
    const done = await doneFn('kepemilikan'), items = [], t = iso(wib());
    const ff = un(await getJSON('/api/public/free-floats')); items.push({ jenis: 'free_float', data: ff });
    log('Free float: ' + ((ff.items || ff.data || ff || []).length || 0) + ' emiten');
    items.push({ jenis: 'notasi', tanggal: t, data: await getJSON('/api/public/special-notation') }); log('Notasi khusus: ok');
    const ds = await listDates(), last = ds[ds.length - 1], got = [];
    if (last && !done(last)) { log('Kepemilikan ' + last + '…'); try { items.push(await investors(last)); got.push(last); } catch (e) { log('⛔ ' + (e.message || e)); } }
    else log('Kepemilikan terbaru (' + last + ') sudah ada di Drive.');
    await send(items, 'bulanan', { kepemilikan: got });
  }, 'Free float terbaru, notasi khusus, dan kepemilikan >=1% periode terbaru (bila belum ada)');
  btn('Kepemilikan rentang (3)', async () => {
    const [a, b] = range(), done = await doneFn('kepemilikan');
    const all = (await listDates()).filter(d => d >= a && d <= b).reverse(), ds = all.filter(d => !done(d)).slice(0, 3);
    log('Periode tersedia di rentang: ' + all.length + '; belum ada: ' + all.filter(d => !done(d)).length + '; diambil ' + ds.length + '.');
    if (ds.length) await periods(ds, 'kepemilikan');
  }, 'Periode kepemilikan dalam rentang yang belum ada di Drive, 3 periode per klik');
  btn('Notasi khusus', async () => {
    await send([{ jenis: 'notasi', tanggal: iso(wib()), data: await getJSON('/api/public/special-notation') }], 'notasi');
  }, 'Daftar notasi khusus hari ini (mengisi kolom status/notasi harga hari ini)');
}

// ================================================================ Bot A: idxdata3.co.id
if (SS) {
  const DIR = '/Download_Data/Daily/Stock_Summary/';
  async function daftar() {
    const r = await fetch('/index.php?directory=.' + DIR, { credentials: 'include' });
    if (!r.ok) throw new Error('Daftar folder HTTP ' + r.status);
    const map = {}, re = /SS(\d{2})(\d{2})(\d{2})\.zip/gi; let m; const t = await r.text();
    while ((m = re.exec(t))) map['20' + m[1] + '-' + m[2] + '-' + m[3]] = m[0];
    return map;
  }
  async function ambil(dates, files, label) {
    const items = [], libur = [], got = [];
    for (const d of dates) {
      if (stop) break;
      if (!files[d]) { if (d < iso(wib())) { libur.push(d); items.push({ jenis: 'stock_summary_libur', tanggal: d }); got.push(d); } continue; }
      try {
        const r = await fetch(DIR + files[d], { credentials: 'include' }); if (!r.ok) throw new Error('HTTP ' + r.status);
        const blob = await r.blob();
        items.push({ jenis: 'stock_summary', tanggal: d, nama: files[d], b64: await b64(blob) }); got.push(d);
        log(d + ': ' + files[d] + ' (' + Math.round(blob.size / 1024) + ' KB)');
      } catch (e) { log(d + ': gagal (' + (e.message || e) + ')'); }
      await jitter(250, 500);
    }
    if (libur.length) log('Tanpa file (libur bursa): ' + libur.join(', '));
    await send(items, label, { stock_summary: got });
  }
  btn('Update terbaru', async () => {
    const files = await daftar(), done = await doneFn('stock_summary');
    const ds = weekdays(iso(new Date(Date.now() - 14 * 864e5)), todayLimit()).filter(d => d >= START && !done(d));
    log('Tanggal: ' + (ds.join(', ') || '— semua sudah ada')); if (ds.length) await ambil(ds, files, 'ss_terbaru');
  }, 'Stock Summary 2 minggu terakhir yang belum ada (hari ini setelah 17.00 WIB)');
  btn('Ambil rentang (60)', async () => {
    const [a, b] = range(), files = await daftar(), done = await doneFn('stock_summary');
    const all = weekdays(a, b > todayLimit() ? todayLimit() : b).filter(d => !done(d)), ds = all.slice(0, 60);
    log('Rentang ' + a + ' s.d. ' + b + ': ' + all.length + ' tanggal belum ada; diambil ' + ds.length + ' (terbaru dulu).');
    if (ds.length) await ambil(ds, files, 'ss_rentang');
  }, 'Stock Summary dalam rentang yang belum ada, 60 tanggal per klik (±6 MB)');
}

btn('Status', async () => {
  remote = null;
  const st = await status(), [a, b] = range();
  if (!st) return;
  const cnt = (o, from, to) => Object.keys(o || {}).filter(k => k >= from && k <= to).length;
  const tot = weekdays(a, b > todayLimit() ? todayLimit() : b).length;
  log('Rentang ' + a + ' s.d. ' + b + ' (' + tot + ' hari kerja):\n• harga (Bot B): ' + cnt(st.harga, a, b) + '\n• indeks: ' + cnt(st.indeks, a, b) +
    '\n• Stock Summary (Bot A): ' + cnt(st.stock_summary, a, b) + '\n• kepemilikan: ' + Object.keys(st.kepemilikan || {}).sort().join(', ') +
    '\n• free float: ' + (st.free_float || []).sort().join(', ') + '\n• profil Inggris: ' + Object.keys(st.profil_en || {}).length + ' emiten' +
    '\n• antre di Inbox: ' + (st.antre || []).length + ' file');
}, 'Apa saja yang sudah ada di Drive');
log(cfg().url ? 'Drive tersambung: hasil dikirim langsung ke "_Collector Inbox".' : '⚙️ Klik "Drive" sekali untuk mengisi link & kunci upload; sebelum itu hasil diunduh ke folder Download.');
})();
