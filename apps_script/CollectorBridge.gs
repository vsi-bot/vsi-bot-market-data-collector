/**
 * Jembatan Drive TERBATAS untuk repo market-data-collector.
 *
 * Berbeda dengan jembatan bot laporan keuangan, jembatan ini:
 *  - hanya boleh MENULIS di dalam satu folder: ROOT_ID (= "_Sistem/Data Stock Information")
 *  - hanya boleh MEMBACA di ROOT_ID dan folder tambahan READ_IDS (mis. folder "Emiten" untuk annual report, Bot E)
 *  - tidak punya aksi hapus permanen
 *
 * Script properties (Project Settings > Script Properties):
 *   BRIDGE_KEY : kata sandi panjang (sama dengan GitHub Secret COLLECTOR_BRIDGE_KEY) -> semua aksi di bawah
 *   UPLOAD_KEY : kunci kedua untuk BOOKMARKLET -> HANYA boleh: inbox_put (menaruh file mdc_*.json.gz BARU
 *                di "_Collector Inbox", tidak bisa menimpa/membaca/menghapus) dan status (daftar data yang sudah ada)
 *   ROOT_ID    : 1i8x3hwc8KGKNu_j0DqXmCH3i8GL5zuR6   (folder Data Stock Information)
 *   READ_IDS   : 1xc2xOFUVlUf-a8ABchriCwsI1lnhy-lF   (folder "Emiten" bot laporan keuangan; hanya dibaca)
 * Cara cepat: jalankan fungsi siapkan() sekali (mengisi ketiganya; kunci dibuat acak).
 *
 * Wajib: Services (+) > Drive API (versi v3, identifier "Drive").
 * Deploy: Deploy > New deployment > Web app; Execute as: Me; Who has access: Anyone.
 */
const P_ = PropertiesService.getScriptProperties();
const FOLDER_MIME_ = 'application/vnd.google-apps.folder';

function doPost(e) {
  let req;
  try { req = JSON.parse(e.postData.contents); } catch (err) { return out_({ ok: false, error: 'permintaan tidak valid' }); }
  const key = P_.getProperty('BRIDGE_KEY'), up = P_.getProperty('UPLOAD_KEY');
  let fn;
  if (key && req.key === key) fn = ACTIONS_[req.action];
  else if (up && req.key === up) fn = UPLOAD_ACTIONS_[req.action];
  else return out_({ ok: false, error: 'unauthorized' });
  if (!fn) return out_({ ok: false, error: 'aksi tidak dikenal: ' + req.action });
  try { return out_({ ok: true, result: fn(req) }); }
  catch (err) { return out_({ ok: false, error: String(err && err.message || err) }); }
}

function doGet() { return out_({ ok: true, result: 'Jembatan Collector aktif.' }); }

function out_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

// ------------------------------------------------------------------ batas akses
function root_() {
  const id = P_.getProperty('ROOT_ID');
  if (!id) throw new Error('ROOT_ID belum diisi di Script Properties');
  return id;
}

function readRoots_() {
  return [root_()].concat((P_.getProperty('READ_IDS') || '').split(',').map(s => s.trim()).filter(String));
}

/** true bila id adalah salah satu roots atau berada di bawahnya (dicek sampai 15 tingkat, hasil di-cache 6 jam). */
function under_(id, roots) {
  if (roots.indexOf(id) >= 0) return true;
  const cache = CacheService.getScriptCache();
  const ck = 'u:' + id + ':' + roots.join(',');
  const hit = cache.get(ck);
  if (hit) return hit === '1';
  let ok = false;
  let frontier = [id];
  for (let depth = 0; depth < 15 && frontier.length && !ok; depth++) {
    const next = [];
    for (const cur of frontier) {
      let parents;
      try {
        const f = Drive.Files.get(cur, { fields: 'parents', supportsAllDrives: true });
        parents = f.parents || [];
      } catch (err) { parents = []; }
      for (const p of parents) {
        if (roots.indexOf(p) >= 0) { ok = true; break; }
        next.push(p);
      }
      if (ok) break;
    }
    frontier = next;
  }
  cache.put(ck, ok ? '1' : '0', 21600);
  return ok;
}

function mustWrite_(id) { if (!under_(id, [root_()])) throw new Error('di luar folder yang diizinkan untuk ditulis'); }
function mustRead_(id) { if (!under_(id, readRoots_())) throw new Error('di luar folder yang diizinkan untuk dibaca'); }

// ------------------------------------------------------------------ bantuan
function children_(folderId) {
  const res = [];
  let token = null;
  do {
    const r = Drive.Files.list({
      q: "'" + folderId + "' in parents and trashed = false",
      fields: 'nextPageToken, files(id,name,mimeType,size,modifiedTime,md5Checksum,webViewLink)',
      pageSize: 1000, pageToken: token, supportsAllDrives: true, includeItemsFromAllDrives: true,
    });
    (r.files || []).forEach(f => res.push({
      id: f.id, name: f.name, mime: f.mimeType, is_folder: f.mimeType === FOLDER_MIME_,
      size: Number(f.size || 0), modified: f.modifiedTime, md5: f.md5Checksum || null, link: f.webViewLink,
    }));
    token = r.nextPageToken;
  } while (token);
  return res;
}

function findChild_(folderId, name) {
  const safe = String(name).replace(/\\/g, '\\\\').replace(/'/g, "\\'");
  const r = Drive.Files.list({
    q: "'" + folderId + "' in parents and name = '" + safe + "' and trashed = false",
    fields: 'files(id,name,mimeType,md5Checksum,webViewLink,size)', pageSize: 10, supportsAllDrives: true,
  });
  return (r.files || [])[0] || null;
}

// ------------------------------------------------------------------ aksi
const ACTIONS_ = {
  ping: function () { return { root: root_(), read_roots: readRoots_().length }; },

  list: function (r) { mustRead_(r.folder_id); return children_(r.folder_id); },

  find: function (r) {
    mustRead_(r.folder_id);
    const f = findChild_(r.folder_id, r.name);
    return f ? { id: f.id, name: f.name, md5: f.md5Checksum || null, link: f.webViewLink, size: Number(f.size || 0) } : null;
  },

  /** Ambil atau buat subfolder (hanya di dalam ROOT). path relatif, mis. "Harga Harian/_JSON". */
  folder: function (r) {
    let cur = r.parent_id || root_();
    mustWrite_(cur);
    for (const part of String(r.path || '').split('/').filter(String)) {
      const f = findChild_(cur, part);
      if (f && f.mimeType === FOLDER_MIME_) { cur = f.id; continue; }
      if (r.create === false) return null;
      cur = Drive.Files.create({ name: part, mimeType: FOLDER_MIME_, parents: [cur] }, null, { supportsAllDrives: true }).id;
    }
    return cur;
  },

  read: function (r) {
    mustRead_(r.file_id);
    const blob = DriveApp.getFileById(r.file_id).getBlob();
    return { name: blob.getName(), data: Utilities.base64Encode(blob.getBytes()) };
  },

  /** Tulis banyak file sekaligus. mode: "replace" (timpa isi bila sudah ada), "create_only" (lewati bila sudah ada). */
  write_many: function (r) {
    const res = [];
    for (const f of r.files || []) {
      mustWrite_(f.folder_id);
      const blob = Utilities.newBlob(Utilities.base64Decode(f.data), f.mime || 'application/octet-stream', f.name);
      const old = findChild_(f.folder_id, f.name);
      if (old && f.mode === 'create_only') { res.push({ name: f.name, id: old.id, status: 'sudah_ada' }); continue; }
      if (old) {
        const u = Drive.Files.update({}, old.id, blob, { supportsAllDrives: true, fields: 'id,webViewLink' });
        res.push({ name: f.name, id: u.id, link: u.webViewLink, status: 'diperbarui' });
      } else {
        const c = Drive.Files.create({ name: f.name, parents: [f.folder_id] }, blob, { supportsAllDrives: true, fields: 'id,webViewLink' });
        res.push({ name: f.name, id: c.id, link: c.webViewLink, status: 'dibuat' });
      }
    }
    return res;
  },

  move: function (r) {
    mustWrite_(r.file_id); mustWrite_(r.to_folder_id);
    const f = Drive.Files.get(r.file_id, { fields: 'parents', supportsAllDrives: true });
    Drive.Files.update({}, r.file_id, null, { addParents: r.to_folder_id, removeParents: (f.parents || []).join(','), supportsAllDrives: true });
    return true;
  },

  /** Salin file (sumber boleh dari folder baca) ke folder tulis; menimpa file bernama sama. */
  copy: function (r) {
    mustRead_(r.file_id); mustWrite_(r.to_folder_id);
    const blob = DriveApp.getFileById(r.file_id).getBlob().setName(r.name);
    const old = findChild_(r.to_folder_id, r.name);
    if (old) return Drive.Files.update({}, old.id, blob, { supportsAllDrives: true }).id;
    return Drive.Files.create({ name: r.name, parents: [r.to_folder_id] }, blob, { supportsAllDrives: true }).id;
  },

  /** Tulis Google Sheet (dibuat bila belum ada, tetap privat). tabs: {nama_tab: [[sel, ...], ...]} */
  sheet_write: function (r) {
    mustWrite_(r.parent_id);
    let f = findChild_(r.parent_id, r.name);
    let ss;
    if (f) { ss = SpreadsheetApp.openById(f.id); }
    else {
      ss = SpreadsheetApp.create(r.name);
      const cur = Drive.Files.get(ss.getId(), { fields: 'parents', supportsAllDrives: true });
      Drive.Files.update({}, ss.getId(), null, { addParents: r.parent_id, removeParents: (cur.parents || []).join(','), supportsAllDrives: true });
    }
    const keep = r.keep_columns || {};                     // kolom isian pengguna yang dipertahankan (mis. "pilih")
    Object.keys(r.tabs).forEach(function (name) {
      const rows = r.tabs[name];
      let sh = ss.getSheetByName(name) || ss.insertSheet(name);
      const saved = {};
      if (keep[name]) {
        const old = sh.getDataRange().getValues();
        const head = old[0] || [];
        const ci = head.indexOf(keep[name].column), ki = head.indexOf(keep[name].key);
        if (ci >= 0 && ki >= 0) for (let i = 1; i < old.length; i++) if (old[i][ci] !== '') saved[old[i][ki]] = old[i][ci];
      }
      sh.clear();
      if (!rows.length) return;
      const width = Math.max.apply(null, rows.map(x => x.length));
      const grid = rows.map(x => x.concat(Array(width - x.length).fill('')));
      if (keep[name]) {
        const ci = grid[0].indexOf(keep[name].column), ki = grid[0].indexOf(keep[name].key);
        for (let i = 1; i < grid.length; i++) if (ci >= 0 && saved[grid[i][ki]] !== undefined && grid[i][ci] === '') grid[i][ci] = saved[grid[i][ki]];
      }
      sh.getRange(1, 1, grid.length, width).setValues(grid);
      sh.setFrozenRows(1);
      sh.getRange(1, 1, 1, width).setFontWeight('bold').setBackground('#C00000').setFontColor('#FFFFFF');
    });
    const def = ss.getSheetByName('Sheet1') || ss.getSheetByName('Lembar1');
    if (def && ss.getSheets().length > 1) ss.deleteSheet(def);
    return { id: ss.getId(), url: ss.getUrl() };
  },

  sheet_read: function (r) {
    mustRead_(r.parent_id);
    const f = findChild_(r.parent_id, r.name);
    if (!f) return null;
    const sh = SpreadsheetApp.openById(f.id).getSheetByName(r.tab);
    return sh ? sh.getDataRange().getValues() : null;
  },
};

/**
 * JALANKAN SEKALI (pilih fungsi "siapkan" lalu klik Run). Mengisi Script Properties:
 * ROOT_ID, READ_IDS, dan BRIDGE_KEY acak (bila belum ada). Kunci ditampilkan di Execution log
 * untuk disalin ke GitHub Secret COLLECTOR_BRIDGE_KEY. Jangan tempel kunci di chat/file mana pun.
 */
function siapkan() {
  P_.setProperty('ROOT_ID', '1i8x3hwc8KGKNu_j0DqXmCH3i8GL5zuR6');
  P_.setProperty('READ_IDS', '1xc2xOFUVlUf-a8ABchriCwsI1lnhy-lF');
  if (!P_.getProperty('BRIDGE_KEY')) P_.setProperty('BRIDGE_KEY', Utilities.getUuid() + Utilities.getUuid().replace(/-/g, ''));
  if (!P_.getProperty('UPLOAD_KEY')) P_.setProperty('UPLOAD_KEY', 'up-' + Utilities.getUuid().replace(/-/g, ''));
  DriveApp.getFolderById(root_());                       // memicu izin Drive
  Drive.Files.get(root_(), { fields: 'id', supportsAllDrives: true });   // memastikan Drive API v3 aktif
  Logger.log('Siap.\n1) GitHub Secret COLLECTOR_BRIDGE_KEY (bila belum):\n' + P_.getProperty('BRIDGE_KEY') +
             '\n2) Kunci UPLOAD untuk bookmarklet (tombol "Pengaturan Drive"):\n' + P_.getProperty('UPLOAD_KEY'));
}


// ------------------------------------------------------------------ aksi khusus bookmarklet (UPLOAD_KEY)
const INBOX_NAME_ = '_Collector Inbox';
const UPLOAD_NAME_RE_ = /^mdc_[a-z0-9_]+_\d{4}-\d{2}-\d{2}_\d{6}(_\d+)?\.json\.gz$/;

function sysChild_(name) {
  const f = findChild_(root_(), name);
  if (f) return f.id;
  return Drive.Files.create({ name: name, mimeType: FOLDER_MIME_, parents: [root_()] }, null, { supportsAllDrives: true }).id;
}

const UPLOAD_ACTIONS_ = {
  /** Taruh SATU file bundle baru di _Collector Inbox. Tidak pernah menimpa file lain. */
  inbox_put: function (r) {
    const name = String(r.name || '');
    if (!UPLOAD_NAME_RE_.test(name)) throw new Error('nama file tidak diizinkan');
    const bytes = Utilities.base64Decode(String(r.data || ''));
    if (bytes.length < 20 || bytes.length > 30 * 1024 * 1024) throw new Error('ukuran file tidak wajar');
    if (bytes[0] !== 31 || (bytes[1] & 0xff) !== 139) throw new Error('bukan file gzip');
    const inbox = sysChild_(INBOX_NAME_);
    let n = name;
    for (let i = 2; findChild_(inbox, n); i++) n = name.replace('.json.gz', '_' + i + '.json.gz');
    const blob = Utilities.newBlob(bytes, 'application/gzip', n);
    Drive.Files.create({ name: n, parents: [inbox] }, blob, { supportsAllDrives: true, fields: 'id' });
    return { name: n };
  },

  /** Daftar data yang SUDAH ada di Drive (dibaca dari _Collector/state.json) + file yang masih antre di Inbox. */
  status: function () {
    const sys = findChild_(root_(), '_Collector');
    const st = sys && findChild_(sys.id, 'state.json');
    const s = st ? JSON.parse(DriveApp.getFileById(st.id).getBlob().getDataAsString()) : {};
    const pick = function (obj, ok) {
      const out = {};
      Object.keys(obj || {}).forEach(function (k) { if (ok.indexOf((obj[k] || {}).status || 'ok') >= 0) out[k] = 1; });
      return out;
    };
    const prof = {};
    Object.keys((s.profil || {}).en || {}).forEach(function (k) { const v = s.profil.en[k]; if (v && !v.gagal) prof[k] = v.tanggal; });
    const kp = {};
    Object.keys(s.kepemilikan || {}).forEach(function (m) { kp[s.kepemilikan[m].tanggal_data] = 1; });
    const inbox = findChild_(root_(), INBOX_NAME_);
    const antre = inbox ? children_(inbox.id).filter(function (f) { return !f.is_folder; }).map(function (f) { return f.name; }) : [];
    return { harga: pick(s.harga, ['ok', 'libur']), indeks: pick(s.indeks, ['ok', 'libur', 'masalah']),
             stock_summary: pick(s.stock_summary, ['ok', 'libur']), kepemilikan: kp, profil_en: prof,
             free_float: Object.keys(s.free_float || {}), antre: antre };
  },
};

// ------------------------------------------------------------------ spreadsheet per baris (dipakai Bot E)
/**
 * sheet_upsert: perbarui baris berdasarkan kunci TANPA mengosongkan sheet (kolom isian pengguna aman).
 * r = {parent_id, name, tab, key_col, header:[...], rows:[{kolom: nilai}], images:[{key, column, b64}],
 *      layout:{row_height, col_widths:{kolom: px}, dropdown:{column, values:[...]}, done_column, wrap:[kolom]}}
 */
ACTIONS_.sheet_upsert = function (r) {
  mustWrite_(r.parent_id);
  r.key = r.key_col || r.key_column;      // kolom kunci dikirim sebagai key_col ("key" dipakai untuk kata sandi jembatan)
  if (!r.key) throw new Error('key_col (kolom kunci) wajib diisi');
  let f = findChild_(r.parent_id, r.name), ss;
  if (f) ss = SpreadsheetApp.openById(f.id);
  else {
    ss = SpreadsheetApp.create(r.name);
    const cur = Drive.Files.get(ss.getId(), { fields: 'parents', supportsAllDrives: true });
    Drive.Files.update({}, ss.getId(), null, { addParents: r.parent_id, removeParents: (cur.parents || []).join(','), supportsAllDrives: true });
  }
  const H = r.header, W = H.length;
  let sh = ss.getSheetByName(r.tab) || ss.insertSheet(r.tab, 0);
  let head = sh.getLastRow() ? sh.getRange(1, 1, 1, Math.max(sh.getLastColumn(), 1)).getValues()[0] : [];
  if (head.slice(0, W).join('|') !== H.join('|')) {                 // tata letak baru: bangun ulang, simpan isian pengguna
    const keep = {}, old = sh.getDataRange().getValues(), ki = old[0] ? old[0].indexOf(r.key) : -1;
    const userCols = (r.layout && r.layout.dropdown) ? [r.layout.dropdown.column] : [];
    if (ki >= 0) for (let i = 1; i < old.length; i++) userCols.forEach(function (c) {
      const ci = old[0].indexOf(c); if (ci >= 0 && old[i][ci] !== '') (keep[old[i][ki]] = keep[old[i][ki]] || {})[c] = old[i][ci];
    });
    if (sh.getFilter()) sh.getFilter().remove();
    sh.clear(); sh.clearConditionalFormatRules(); sh.getDataRange().clearDataValidations();
    sh.getRange(1, 1, 1, W).setValues([H]);
    r.rows = r.rows.map(function (x) { return Object.assign({}, keep[x[r.key]] || {}, x); });
  }
  const kcol = H.indexOf(r.key) + 1;
  const n = Math.max(sh.getLastRow() - 1, 0);
  const keys = n ? sh.getRange(2, kcol, n, 1).getValues().map(function (x) { return String(x[0]); }) : [];
  const rowOf = {};
  keys.forEach(function (k, i) { rowOf[k] = i + 2; });
  let next = keys.length + 2;
  (r.rows || []).forEach(function (x) {
    const k = String(x[r.key]);
    if (!rowOf[k]) { rowOf[k] = next++; sh.getRange(rowOf[k], kcol).setValue(k); }
    H.forEach(function (c, i) { if (x[c] !== undefined && c !== r.key) sh.getRange(rowOf[k], i + 1).setValue(x[c]); });
  });
  (r.images || []).forEach(function (im) {
    const row = rowOf[String(im.key)], col = H.indexOf(im.column) + 1;
    if (!row || !col) return;
    const cell = sh.getRange(row, col);
    if (!im.b64) { cell.setValue(''); return; }
    try { cell.setValue(SpreadsheetApp.newCellImage().setSourceUrl('data:image/png;base64,' + im.b64).setAltTextTitle(im.key + ' ' + im.column).build()); }
    catch (e) { cell.setValue('(gambar gagal dimuat)'); }
  });
  const L = r.layout || {}, last = Math.max(sh.getLastRow(), 2);
  sh.setFrozenRows(1); sh.setFrozenColumns(Math.max(kcol, 1));
  sh.getRange(1, 1, 1, W).setFontWeight('bold').setBackground('#C00000').setFontColor('#FFFFFF').setVerticalAlignment('middle').setHorizontalAlignment('center');
  sh.getRange(2, 1, last - 1, W).setVerticalAlignment('middle');
  if (L.row_height) sh.setRowHeightsForced(2, last - 1, L.row_height);
  Object.keys(L.col_widths || {}).forEach(function (c) { const i = H.indexOf(c); if (i >= 0) sh.setColumnWidth(i + 1, L.col_widths[c]); });
  (L.wrap || []).forEach(function (c) { const i = H.indexOf(c); if (i >= 0) sh.getRange(2, i + 1, last - 1, 1).setWrap(true); });
  if (L.dropdown) {
    const i = H.indexOf(L.dropdown.column) + 1;
    const rule = SpreadsheetApp.newDataValidation().requireValueInList(L.dropdown.values, true).setAllowInvalid(false).build();
    sh.getRange(2, i, last - 1, 1).setDataValidation(rule).setBackground('#FFF2CC').setFontWeight('bold').setHorizontalAlignment('center');
  }
  if (L.done_column) {
    const i = H.indexOf(L.done_column) + 1, rng = sh.getRange(2, 1, last - 1, W);
    const colL = String.fromCharCode(64 + i);
    sh.setConditionalFormatRules([SpreadsheetApp.newConditionalFormatRule()
      .whenFormulaSatisfied('=$' + colL + '2<>""').setBackground('#E2EFDA').setRanges([rng]).build()]);
  }
  if (!sh.getFilter()) sh.getRange(1, 1, last, W).createFilter();
  const def = ss.getSheetByName('Sheet1') || ss.getSheetByName('Lembar1');
  if (def && ss.getSheets().length > 1) ss.deleteSheet(def);
  return { id: ss.getId(), url: ss.getUrl(), rows: Object.keys(rowOf).length };
};

