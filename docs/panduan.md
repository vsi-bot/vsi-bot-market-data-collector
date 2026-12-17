# Panduan market-data-collector

Repo ini hanya **mengumpulkan** data ke Drive `_Sistem/Data Stock Information`, sesuai `kebutuhan_data_stock_information.json` v1.0.
Setiap dataset disimpan dalam tiga bentuk: CSV sesuai spesifikasi di folder utama, salinan JSON di `_JSON/`, dan file asli dari sumber di `_Asli/`.

| Bot | Sumber | Hasil | Cara jalan |
|---|---|---|---|
| A | idxdata3.co.id (Stock Summary .DBF) | `Stock Summary IDXData/ss_YYYY-MM-DD.csv`, juga cadangan `saham_…csv` | Bookmarklet → `_Collector Inbox` (idxdata3 menolak server GitHub, HTTP 403) |
| B | idx.co.id | `saham_`, `indeks_`, `profil_emiten.csv`, `aksi_korporasi.csv` | Bookmarklet → `_Collector Inbox` |
| C | transparency.idx.co.id | `free_float_YYYY-MM.csv`, `kepemilikan_YYYY-MM.csv`, notasi khusus | Bookmarklet → `_Collector Inbox` |
| D | Bank Indonesia | `Kurs/jisdor.csv` (sejak 2021-01-01) | Otomatis 17.03 WIB (dicoba lagi 19.03) |
| E | Annual report/pubex di folder Drive `Emiten` | `Logo Emiten/KODE.png` (139 emiten universe) | Kandidat otomatis; kamu memilih di spreadsheet |

Bookmarklet mengirim hasil langsung ke Drive. Pemroses Inbox jalan tiap 10 menit (06.00–24.00 WIB). Pengingat Discord dikirim tiap hari kerja sekitar 09.00 WIB.
Status semua bot bisa dilihat di Google Sheet **Monitoring Collector** (folder induk), dengan tab Ringkasan, Harian, Riwayat Run, dan Masalah.

---

## Langkah manual (sekali saja, sekitar 15 menit)

### 1. Buat repo GitHub
Sudah dibuat: `vsi-bot/vsi-bot-market-data-collector` (publik).

### 2. Pasang jembatan Drive terbatas (Apps Script)
Jembatan ini hanya bisa **menulis** di `Data Stock Information` dan hanya bisa **membaca** folder `Emiten`. Jembatan ini tidak punya aksi hapus.

1. Login Chrome dengan akun Google pemilik Drive (`research.victoriasekuritas@gmail.com`), lalu buka https://script.google.com → **New project**.
2. Ganti nama project (kiri atas) menjadi `Collector Bridge`.
3. Hapus isi `Code.gs`, lalu tempel **seluruh** isi file `apps_script/CollectorBridge.gs`. Simpan dengan Ctrl+S.
4. Di panel kiri, klik **Services (+)** → pilih **Drive API** → versi **v3**, identifier `Drive` → **Add**.
5. Di toolbar atas, pilih fungsi **`siapkan`**, lalu klik **Run**.
   - Saat muncul *Authorization required*, klik **Review permissions** → pilih akun → *Advanced* → *Go to Collector Bridge (unsafe)* → **Allow**. Peringatan ini wajar untuk script buatan sendiri.
   - Di **Execution log** akan muncul kunci panjang. Salin kunci itu untuk langkah 3. Jangan kirim kunci ke chat.
6. Klik **Deploy → New deployment** → ikon gerigi → **Web app**:
   - Execute as: **Me**
   - Who has access: **Anyone**
   - Klik **Deploy**, lalu salin **Web app URL** (diakhiri `/exec`).

> Tanpa kunci yang benar, jembatan menjawab `unauthorized`. Walaupun aksesnya "Anyone", jembatan tidak bisa dipakai orang lain tanpa kunci.

### 3. Isi GitHub Secrets
Buka repo → **Settings → Secrets and variables → Actions → New repository secret**, lalu buat tiga secret berikut:

| Name | Value |
|---|---|
| `COLLECTOR_BRIDGE_URL` | Web app URL dari langkah 2.6 |
| `COLLECTOR_BRIDGE_KEY` | kunci dari Execution log langkah 2.5 |
| `DISCORD_WEBHOOK_COLLECTOR` | Webhook Discord: Server Settings → Integrations → Webhooks → New Webhook → pilih channel (mis. `#market-data`) → **Copy Webhook URL** |

### 4. Uji
Buka tab **Actions** → **Tes akses sumber & jembatan** → **Run workflow**. Hasilnya muncul di Discord:
- ✅ Bank Indonesia dan ✅ Jembatan: jalur otomatis berfungsi. (BI sudah terbukti bisa diakses dari GitHub pada 17 Des 2026; idxdata3 tidak, jadi Bot A lewat bookmarklet.)

Lalu jalankan **Bot D - JISDOR** (Run workflow). Hasilnya `Kurs/jisdor.csv` berisi sekitar 1.440 baris sejak 4 Jan 2021.

### 5. Pasang bookmarklet (Bot B & C)
1. Tampilkan bookmarks bar di Chrome dengan Ctrl+Shift+B.
2. Klik kanan bookmarks bar → **Add page…**.
3. Name: `Collector`. URL: tempel **seluruh** isi `bookmarklet.txt` (diawali `javascript:`). Simpan.
4. Buat pintasan Drive: buka folder `_Sistem/Data Stock Information/_Collector Inbox` (otomatis dibuat setelah pemroses Inbox pertama jalan; boleh juga dibuat manual dengan nama persis itu).

---

## Pembaruan 17 Des 2026: upload langsung, ingatan dari Drive, rentang, spreadsheet logo (sekitar 10 menit)

### A. Perbarui jembatan Apps Script (link Web app TETAP sama)
1. Buka https://script.google.com → project **Collector Bridge** → file `Code.gs`.
2. Tekan Ctrl+A lalu Delete, tempel **seluruh** isi `apps_script/CollectorBridge.gs` versi baru, lalu Ctrl+S.
3. Pilih fungsi **`siapkan`** → **Run**. Kunci lama (`BRIDGE_KEY`) TIDAK berubah. Fungsi ini menambah kunci kedua, `UPLOAD_KEY` (diawali `up-`), yang muncul di **Execution log** di bawah tulisan "Kunci UPLOAD untuk bookmarklet". Salin kunci itu. Jangan kirim ke chat atau ke orang lain.
   - Bila diminta izin lagi: Review permissions → pilih akun → Advanced → Go to Collector Bridge → Allow.
4. **Deploy → Manage deployments** → klik ikon pensil di deployment yang ada → **Version: New version** → **Deploy**. Link `/exec` tetap sama, jadi GitHub Secrets tidak perlu diubah.

> Apa yang bisa dilakukan kunci UPLOAD: hanya (1) menaruh file **baru** bernama `mdc_….json.gz` di `_Collector Inbox` (tidak bisa menimpa, membaca isi file, atau menghapus), dan (2) membaca daftar data yang sudah ada. Kunci ini disimpan di browser lu saja, tidak ada di repo GitHub (repo-nya publik).

### B. Ganti bookmarklet
1. Klik kanan bookmark `Collector` → **Edit…** → ganti URL dengan **seluruh** isi `bookmarklet.txt` baru → Save.
2. Buka www.idx.co.id → klik `Collector` → tombol **⚙️ Drive** → tempel link Web app (`…/exec`) → tempel kunci UPLOAD. Kalau berhasil, muncul "✅ Tersambung" beserta jumlah data yang sudah ada di Drive.
3. Ulangi langkah 2 **sekali** di transparency.idx.co.id dan di halaman idxdata3. Browser menyimpan pengaturan per situs.

Catatan lama di browser tetap ada dan tetap dipakai kalau Drive sedang tidak bisa dihubungi.

---

## Pemakaian harian (sekitar 2 menit)

Di bagian atas panel ada **Rentang (dari – s.d.)**. Bawaannya 1 Des 2023 sampai hari bursa terakhir. Semua tombol "rentang" hanya mengambil tanggal/periode di dalam rentang itu yang **belum ada di Drive**, dari yang terbaru. Untuk mengambil satu tanggal tertentu, isi tanggal yang sama di kedua kotak.

**Di https://www.idx.co.id** (Bot B):
- **Update terbaru**: harga dan indeks 2 minggu terakhir yang belum ada. Data hari ini baru diambil setelah pukul 17.00 WIB.
- **Ambil rentang (20)**: riwayat harga dan indeks, 20 tanggal per klik. Dibatasi 20 dan diberi jeda ±1,5 detik antar-permintaan supaya tidak memancing Cloudflare.
- **Profil (50)**: semua emiten plus detail berbahasa Inggris (sektor), 50 emiten per klik. Diulang otomatis tiap 90 hari.
- **Aksi korporasi**: riwayat sejak tanggal "dari". Klik seminggu sekali.
- Kalau Cloudflare tetap muncul: data yang sudah terkumpul **tetap dikirim**. Selesaikan verifikasi sendiri di halaman itu (muat ulang), tunggu ±1 menit, lalu klik lagi. Bookmarklet melanjutkan dari yang belum ada.

**Di https://idxdata3.co.id/index.php?directory=./Download_Data/Daily/Stock_Summary/** (Bot A):
- **Update terbaru**: Stock Summary 2 minggu terakhir yang belum ada.
- **Ambil rentang (60)**: 60 tanggal per klik (±6 MB).

**Di https://transparency.idx.co.id** (Bot C):
- **Notasi khusus**: tiap hari setelah 16.00 (mengisi kolom `status`/`notasi` harga hari itu).
- **Bulanan**: free float, notasi, dan kepemilikan periode terbaru (bila belum ada).
- **Kepemilikan rentang (3)**: periode di rentang yang belum ada, 3 per klik. Portal menyediakan data sejak Feb 2026.

Tombol **Status** menampilkan apa saja yang sudah ada di Drive untuk rentang yang dipilih.

Setiap klik langsung **dikirim ke `_Collector Inbox`**, tanpa lewat folder Download. Dalam ±10 menit file diproses, lalu ringkasannya masuk Discord. Kalau pengiriman gagal (mis. internet putus), file diunduh seperti dulu; seret saja ke `_Collector Inbox`.

**Ingatan:** yang dianggap "sudah diambil" adalah yang **benar-benar ada di Drive**. Pemroses juga mencocokkan catatan dengan file di Drive setiap kali jalan, jadi data yang hilang atau gagal otomatis dianggap belum ada dan akan diambil lagi. Ingatan ini tidak hilang saat bookmarklet direvisi, ganti browser, atau cache browser dihapus.

## Memilih logo (Bot E)
Kandidat diambil hanya dari dokumen kita di Drive (`Emiten/KODE/Dokumen Pendukung` + `Arsip`): annual report terbaru dulu, lalu paparan publik/presentasi. Sekitar 15 emiten dipindai per hari (±10 hari untuk 139 emiten); bisa dipercepat lewat workflow **Bot E - Logo emiten** → Run workflow → isi "Annual report yang dipindai per run", mis. 40.

Buka `Logo Emiten/Pilih Logo Emiten` (Google Sheet), tab **Logo**:
1. Kolom **k1, k2, k3** menampilkan gambar kandidat langsung di sel. Baris yang belum dipindai bertulisan "menunggu pemindaian".
2. Di kolom **pilih** (kuning), klik sel → pilih dari dropdown: `k1`, `k2`, `k3`, atau `tidak ada`.
3. Setiap pagi sekitar 09.23 WIB (atau langsung bila workflow Bot E dijalankan), kandidat yang dipilih disalin menjadi `Logo Emiten/KODE.png`. Baris yang sudah terpasang berwarna hijau, kolom **terpasang** berisi ✅.
4. `tidak ada` = emiten itu tanpa logo (sesuai spesifikasi, bagian logo di PDF dihilangkan). Kalau sebelumnya sudah terpasang `KODE.png`, file itu perlu dihapus manual dari folder Logo Emiten, karena jembatan sengaja tidak punya aksi hapus.
5. Gunakan filter di baris judul untuk menyaring, mis. hanya yang `pilih` masih kosong. Kolom **ukuran** memberi tanda "(kecil)" bila lebar kandidat di bawah 600 px (batas spesifikasi).

## Aturan data (sesuai spesifikasi)
- Angka tanpa pemisah ribuan. Data yang tidak tersedia dikosongkan, tidak diisi 0 atau "-", dan tidak ada nilai yang dikarang atau diterjemahkan AI.
- Saham tanpa transaksi: `open/high/low` kosong, `close` = harga sebelumnya, `volume`/`value` = 0.
- `status`/`notasi` hanya diisi `notasi_khusus` untuk emiten di daftar notasi khusus pada tanggal itu. Selain itu kosong, karena sumber tidak membedakan normal dan suspensi.
- Cadangan Bot A: bila harga Bot B untuk suatu hari belum masuk, `saham_…csv` dibuat dari Stock Summary .DBF, dengan `saham_tercatat` dari data Bot B terakhir (≤15 hari). File ini otomatis diganti begitu data Bot B hari itu masuk.
- `aksi_korporasi.tanggal_efektif` = tanggal pencatatan saham baru di BEI, karena sumber tidak memuat tanggal ex. Rasio hanya diisi untuk stock split. Dividen tunai dan reverse split belum tersedia dari sumber ini.
- `saham_treasuri` kosong (tidak tersedia dari portal transparansi).
- Temuan validasi (saham tercatat berubah >1% tanpa aksi korporasi, total kepemilikan >100%, JISDOR berubah >5%, sektor berubah) dicatat di tab **Masalah**.

## Pemecahan masalah
| Gejala | Tindakan |
|---|---|
| Discord: "Jembatan menolak … unauthorized" | Secret `COLLECTOR_BRIDGE_KEY` tidak sama dengan kunci di Script Properties |
| "di luar folder yang diizinkan" | Folder tujuan bukan di `Data Stock Information`; cek ID di `config/sumber.yaml` |
| Bookmarklet: "Situs meminta verifikasi" | Muat ulang halaman, selesaikan verifikasi sendiri, lalu klik lagi |
| File masuk `_Gagal` | Lihat alasannya di Riwayat Run atau Discord. Bagian yang gagal otomatis dianggap belum ada, jadi cukup klik tombol rentang lagi |
| Bookmarklet: "Drive menolak: unauthorized" | Kunci UPLOAD salah, atau jembatan belum di-deploy *New version*; isi ulang lewat ⚙️ Drive |
| Ubah kode jembatan | Deploy → **Manage deployments** → edit → Version: **New version** (URL tetap) |
