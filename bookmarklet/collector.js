// Bookmarklet "Market Data Collector" (Bot B & Bot C). Dijalankan di browser pengguna sendiri, hanya MEMBACA API publik
// yang sama dengan yang dipakai halaman itu. Hasil: satu file mdc_*.json.gz -> seret ke Drive "_Collector Inbox".
// Dibangun oleh build.py menjadi bookmarklet.txt. Jangan menempel kode lain di sini.
(async () => {
const VER = 'mdc-1';
const H = location.hostname;
const IDX = H === 'www.idx.co.id', TR = H === 'transparency.idx.co.id', SS = /(^|\.)idxdata3\.co\.id$/.test(H);
if (!IDX && !TR && !SS) { alert('Buka www.idx.co.id, transparency.idx.co.id, atau idxdata3.co.id dulu, lalu klik bookmark ini lagi.'); return; }
const START = '2023-12-01';
const LS = k => { try { return JSON.parse(localStorage.getItem('mdc_' + k) || '{}'); } catch (e) { return {}; } };
const SAVE = (k, v) => { try { localStorage.setItem('mdc_' + k, JSON.stringify(v)); } catch (e) {} };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const iso = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
const ymd = s => s.replace(/-/g, '');
const wib = () => new Date(Date.now() + (new Date().getTimezoneOffset() + 420) * 60000);
let stop = false;
document.getElementById('mdc-panel')?.remove();
const P = document.createElement('div');
P.id = 'mdc-panel';
P.style.cssText = 'position:fixed;top:12px;right:12px;z-index:2147483647;width:380px;background:#fff;border:2px solid #C00000;border-radius:8px;font:13px/1.4 Arial,sans-serif;color:#222;box-shadow:0 4px 18px rgba(0,0,0,.25)';
P.innerHTML = '<div style="background:#C00000;color:#fff;padding:8px 10px;font-weight:bold">Market Data Collector — ' + (IDX ? 'idx.co.id (Bot B)' : TR ? 'Transparansi (Bot C)' : 'idxdata3 Stock Summary (Bot A)') +
  '<span id="mdc-x" style="float:right;cursor:pointer">✕</span></div><div id="mdc-b" style="padding:8px;display:flex;flex-wrap:wrap;gap:6px"></div>' +
  '<div id="mdc-log" style="padding:6px 10px;max-height:260px;overflow:auto;border-top:1px solid #eee;white-space:pre-wrap;font-size:12px"></div>';
document.body.appendChild(P);
P.querySelector('#mdc-x').onclick = () => { stop = true; P.remove(); };
const logEl = P.querySelector('#mdc-log');
const log = t => { logEl.textContent += t + '\n'; logEl.scrollTop = 1e9; };
let busy = false;
const btn = (label, fn, title) => {
  const b = document.createElement('button');
  b.textContent = label; b.title = title || '';
  b.style.cssText = 'padding:5px 8px;border:1px solid #C00000;background:#fff;color:#C00000;border-radius:4px;cursor:pointer;font-size:12px';
  b.onclick = async () => {
    if (busy) { log('Tunggu proses sebelumnya selesai.'); return; }
    busy = true; stop = false; logEl.textContent = '';
    try { await fn(); } catch (e) { log('⛔ ' + (e.message || e)); }
    busy = false;
  };
  P.querySelector('#mdc-b').appendChild(b);
};
async function getJSON(url, tries) {
  tries = tries || 4;
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(url, { credentials: 'include', headers: { Accept: 'application/json' } });
      const t = await r.text();
      if (r.status === 403 || /<html/i.test(t.slice(0, 200))) throw new Error('CF');
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return JSON.parse(t);
    } catch (e) {
      if (e.message === 'CF' && i === tries - 1) throw new Error('Situs meminta verifikasi (Cloudflare). Muat ulang halaman, selesaikan verifikasinya sendiri, lalu klik bookmark lagi.');
      if (i === tries - 1) throw e;
      await sleep(1500 * (i + 1));
    }
  }
}
async function gzip(text) {
  const cs = new CompressionStream('gzip');
  const w = cs.writable.getWriter();
  w.write(new TextEncoder().encode(text)); w.close();
  const rd = cs.readable.getReader(), parts = [];
  for (;;) { const { value, done } = await rd.read(); if (done) break; parts.push(value); }
  return new Blob(parts, { type: 'application/gzip' });
}
async function saveBundle(items, label) {
  if (!items.length) { log('Tidak ada data baru.'); return false; }
  const b = { format: 'mdc-bundle', versi: 1, bookmarklet: VER, host: H, dibuat: new Date().toISOString(), items };
  const blob = await gzip(JSON.stringify(b));
  const t = wib(), stamp = iso(t) + '_' + String(t.getHours()).padStart(2, '0') + String(t.getMinutes()).padStart(2, '0') + String(t.getSeconds()).padStart(2, '0');
  const name = 'mdc_' + label + '_' + stamp + '.json.gz';
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click();
  await sleep(1500); a.remove();
  log('💾 Terunduh: ' + name + ' (' + Math.round(blob.size / 1024) + ' KB)\n➡️ Seret file ini ke folder Drive "_Collector Inbox".');
  return true;
}
const weekdays = (from, to) => { const out = []; const d = new Date(to + 'T00:00:00'); const f = new Date(from + 'T00:00:00');
  while (d >= f) { if (d.getDay() > 0 && d.getDay() < 6) out.push(iso(d)); d.setDate(d.getDate() - 1); } return out; };
const todayLimit = () => { const t = wib(); const d = new Date(t); if (t.getHours() < 17) d.setDate(d.getDate() - 1); return iso(d); };

if (IDX) {
  async function harian(dates, label) {
    const done = LS('harian'), items = [];
    let n = 0;
    for (const d of dates) {
      if (stop) break;
      const s = await getJSON('/primary/TradingSummary/GetStockSummary?length=9999&start=0&date=' + ymd(d));
      const x = await getJSON('/primary/TradingSummary/GetIndexSummary?length=9999&start=0&date=' + ymd(d));
      items.push({ jenis: 'saham', tanggal: d, data: s }, { jenis: 'indeks', tanggal: d, data: x });
      log(d + ': ' + ((s.data || []).length ? (s.data.length + ' saham, ' + (x.data || []).length + ' indeks') : 'libur/tidak ada data'));
      n++; await sleep(350);
    }
    if (await saveBundle(items, label)) { items.forEach(i => { if (i.jenis === 'saham') done[i.tanggal] = 1; }); SAVE('harian', done); }
    log('Selesai: ' + n + ' tanggal.');
  }
  btn('Update harian', async () => {
    const done = LS('harian');
    const ds = weekdays(iso(new Date(Date.now() - 14 * 864e5)), todayLimit()).filter(d => d >= START && !done[d]);
    log('Tanggal yang diambil: ' + (ds.join(', ') || '-'));
    await harian(ds, 'harian');
  }, 'Harga saham & indeks 10 hari kerja terakhir yang belum diambil');
  btn('Isi mundur (60)', async () => {
    const done = LS('harian');
    const ds = weekdays(START, todayLimit()).filter(d => !done[d]).slice(0, 60);
    log('Isi mundur ' + ds.length + ' tanggal (terbaru dulu)…');
    await harian(ds, 'mundur');
  }, 'Riwayat harga & indeks sejak Des 2023, 60 tanggal per klik');
  btn('Tanggal tertentu', async () => {
    const v = prompt('Tanggal (YYYY-MM-DD), pisahkan dengan spasi/koma:'); if (!v) return;
    const ds = v.split(/[\s,]+/).filter(x => /^\d{4}-\d{2}-\d{2}$/.test(x));
    await harian(ds, 'tanggal');
  }, 'Ambil ulang tanggal yang disebut di Monitoring');
  btn('Profil (200)', async () => {
    const done = LS('profil'), items = [], t = iso(wib());
    const list = await getJSON('/primary/ListedCompany/GetCompanyProfiles?emitenType=s&start=0&length=9999');
    items.push({ jenis: 'profil_list', tanggal: t, data: list });
    const codes = (list.data || []).map(r => (r.KodeEmiten || '').trim()).filter(k => /^[A-Z]{4}$/.test(k));
    const old = Date.now() - 90 * 864e5;
    const todo = codes.filter(k => !done[k] || done[k] < old).slice(0, 200);
    log(codes.length + ' emiten; detail Inggris diambil ' + todo.length + ' (sisa ' + (codes.filter(k => !done[k] || done[k] < old).length - todo.length) + ')');
    const got = [];
    for (const k of todo) {
      if (stop) break;
      try { items.push({ jenis: 'profil_detail', kode: k, tanggal: t, data: await getJSON('/primary/ListedCompany/GetCompanyProfilesDetail?KodeEmiten=' + k + '&language=en-us') }); got.push(k); }
      catch (e) { if (/verifikasi/.test(e.message)) throw e; items.push({ jenis: 'profil_detail', kode: k, error: String(e.message || e) }); }
      if (got.length % 25 === 0) log('… ' + got.length + '/' + todo.length);
      await sleep(300);
    }
    if (await saveBundle(items, 'profil')) { got.forEach(k => done[k] = Date.now()); SAVE('profil', done); }
  }, 'Daftar semua emiten + detail berbahasa Inggris (sektor) 200 emiten per klik');
  btn('Aksi korporasi', async () => {
    const items = [], end = new Date(Date.now() + 90 * 864e5);
    let y = new Date(START + 'T00:00:00');
    while (y < end) {
      const z = new Date(y); z.setFullYear(z.getFullYear() + 1); z.setDate(z.getDate() - 1);
      const to = z < end ? z : end;
      const r = await getJSON('/primary/ListingActivity/GetIssuedHistory?start=0&length=9999&dateFrom=' + ymd(iso(y)) + '&dateTo=' + ymd(iso(to)) + '&language=id-id');
      items.push({ jenis: 'aksi', dari: iso(y), sampai: iso(to), data: r });
      log(iso(y) + ' s.d. ' + iso(to) + ': ' + (r.data || []).length + ' baris');
      y = new Date(to); y.setDate(y.getDate() + 1); await sleep(400);
    }
    await saveBundle(items, 'aksi');
  }, 'Riwayat pencatatan saham (split, HMETD, bonus, dividen saham) sejak Des 2023');
  btn('Reset catatan', () => { if (confirm('Hapus catatan tanggal/profil yang sudah diambil di browser ini?')) { SAVE('harian', {}); SAVE('profil', {}); log('Catatan dihapus.'); } });
  const dn = Object.keys(LS('harian')).length, tot = weekdays(START, todayLimit()).length;
  log('Catatan browser ini: ' + dn + '/' + tot + ' tanggal harga sudah diambil sejak ' + START + '.\nPakai "Update harian" tiap hari (setelah 17.00 WIB untuk hari ini).');
}

if (TR) {
  const un = j => (j && j.status !== undefined && j.data && typeof j.data === 'object') ? j.data : j;   // {status,message,data}
  async function investors(date) {
    const pages = []; let off = 0, total = null, dates = null;
    do {
      const r = un(await getJSON('/api/public/investors?date=' + date + '&offset=' + off + '&limit=200'));
      pages.push(r); total = r.total; dates = dates || r.dates; off += 200;
      if (pages.length % 5 === 0) log('  … ' + Math.min(off, total) + '/' + total);
      await sleep(250);
    } while (!stop && total !== null && off < total);
    if (stop) throw new Error('dihentikan');
    return { jenis: 'investors', tanggal: date, dates: dates, pages: pages };
  }
  const listDates = async () => un(await getJSON('/api/public/investors?offset=0&limit=1')).dates || [];
  btn('Bulanan (FF + kepemilikan + notasi)', async () => {
    const done = LS('investors'), items = [], t = iso(wib());
    const ff = un(await getJSON('/api/public/free-floats')); items.push({ jenis: 'free_float', data: ff }); log('Free float: ' + (Array.isArray(ff) ? ff.length : (ff.items || ff.data || []).length) + ' emiten');
    items.push({ jenis: 'notasi', tanggal: t, data: await getJSON('/api/public/special-notation') }); log('Notasi khusus: ok');
    const ds = (await listDates()).sort(); const last = ds[ds.length - 1];
    if (last && !done[last]) { log('Kepemilikan ' + last + '…'); items.push(await investors(last)); }
    else log('Kepemilikan terbaru (' + last + ') sudah pernah diambil.');
    if (await saveBundle(items, 'bulanan')) { if (last) done[last] = 1; SAVE('investors', done); }
  }, 'Free float terbaru, notasi khusus, dan kepemilikan >=1% periode terbaru');
  btn('Isi mundur kepemilikan (3)', async () => {
    const done = LS('investors');
    const ds = (await listDates()).sort().reverse().filter(d => !done[d]).slice(0, 3);
    if (!ds.length) { log('Semua periode kepemilikan yang tersedia sudah diambil.'); return; }
    const items = [];
    for (const d of ds) { log('Kepemilikan ' + d + '…'); items.push(await investors(d)); }
    if (await saveBundle(items, 'kepemilikan')) { ds.forEach(d => done[d] = 1); SAVE('investors', done); }
  }, 'Periode kepemilikan lama yang tersedia di portal, 3 periode per klik');
  btn('Notasi khusus', async () => {
    await saveBundle([{ jenis: 'notasi', tanggal: iso(wib()), data: await getJSON('/api/public/special-notation') }], 'notasi');
  }, 'Daftar notasi khusus hari ini (mengisi kolom status/notasi harga hari ini)');
  btn('Reset catatan', () => { if (confirm('Hapus catatan periode kepemilikan yang sudah diambil?')) { SAVE('investors', {}); log('Catatan dihapus.'); } });
  log('Klik "Bulanan" sekali sebulan (setelah data akhir bulan terbit), "Notasi khusus" tiap hari setelah 16.00.');
}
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
    const done = LS('ss'), items = [], libur = [];
    for (const d of dates) {
      if (stop) break;
      if (!files[d]) { libur.push(d); items.push({ jenis: 'stock_summary_libur', tanggal: d }); continue; }
      try {
        const r = await fetch(DIR + files[d], { credentials: 'include' }); if (!r.ok) throw new Error('HTTP ' + r.status);
        const buf = new Uint8Array(await r.arrayBuffer()); let s = '';
        for (let i = 0; i < buf.length; i += 32768) s += String.fromCharCode.apply(null, buf.subarray(i, i + 32768));
        items.push({ jenis: 'stock_summary', tanggal: d, nama: files[d], b64: btoa(s) });
        log(d + ': ' + files[d] + ' (' + Math.round(buf.length / 1024) + ' KB)');
      } catch (e) { log(d + ': gagal (' + (e.message || e) + ')'); }
      await sleep(300);
    }
    if (libur.length) log('Tanpa file (libur bursa): ' + libur.join(', '));
    if (await saveBundle(items, label)) { items.forEach(i => done[i.tanggal] = 1); SAVE('ss', done); }
  }
  btn('Update (10 hari)', async () => {
    const files = await daftar(), done = LS('ss');
    const ds = weekdays(iso(new Date(Date.now() - 14 * 864e5)), todayLimit()).filter(d => d >= START && !done[d]);
    log('Tanggal: ' + (ds.join(', ') || '-')); await ambil(ds, files, 'ss_harian');
  }, 'Stock Summary hari kerja terakhir yang belum diambil (hari ini setelah 17.00 WIB)');
  btn('Isi mundur (60)', async () => {
    const files = await daftar(), done = LS('ss');
    const ds = weekdays(START, todayLimit()).filter(d => !done[d]).slice(0, 60);
    log('Isi mundur ' + ds.length + ' tanggal (terbaru dulu)…'); await ambil(ds, files, 'ss_mundur');
  }, 'Riwayat Stock Summary sejak Des 2023, 60 tanggal per klik');
  btn('Reset catatan', () => { if (confirm('Hapus catatan Stock Summary yang sudah diambil di browser ini?')) { SAVE('ss', {}); log('Catatan dihapus.'); } });
  const dn = Object.keys(LS('ss')).length, tot = weekdays(START, todayLimit()).length;
  log('Catatan browser ini: ' + dn + '/' + tot + ' tanggal sudah diambil sejak ' + START + '.');
}
})();
