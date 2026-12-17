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

Pemroses Inbox jalan tiap 10 menit (06.00–24.00 WIB). Pengingat Discord dikirim tiap hari kerja sekitar 09.00 WIB.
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

## Pemakaian harian (sekitar 2 menit)

**Di https://www.idx.co.id** (selesaikan sendiri verifikasi Cloudflare bila muncul), lalu klik bookmark `Collector`:
- **Update harian**: harga dan indeks untuk hari kerja yang belum diambil. Data hari ini baru diambil setelah pukul 17.00 WIB.
- **Isi mundur (60)**: riwayat sejak Des 2023, 60 tanggal per klik. Klik sekitar 13 kali sampai habis (cukup sekali saja).
- **Profil (200)**: semua emiten plus detail berbahasa Inggris (sektor). Klik 5 kali untuk awal, lalu otomatis diulang tiap 90 hari.
- **Aksi korporasi**: seminggu sekali.
- **Tanggal tertentu**: untuk tanggal yang disebut "kurang" di Monitoring.

**Di https://idxdata3.co.id/index.php?directory=./Download_Data/Daily/Stock_Summary/**:
- **Update (10 hari)**: Stock Summary .DBF hari kerja yang belum diambil (hari ini setelah 17.00 WIB).
- **Isi mundur (60)**: riwayat sejak Des 2023, 60 tanggal per klik (sekitar 6 MB). Klik sekitar 13 kali sampai habis.

**Di https://transparency.idx.co.id**:
- **Notasi khusus**: tiap hari setelah 16.00 (mengisi kolom `status`/`notasi` harga hari itu).
- **Bulanan**: free float, notasi, dan kepemilikan periode terbaru. Klik setelah data akhir bulan terbit.
- **Isi mundur kepemilikan (3)**: periode lama yang tersedia di portal (mulai Feb 2026).

Setiap klik menghasilkan satu file `mdc_….json.gz` di folder Download. **Seret file itu ke `_Collector Inbox`**. Dalam 10 menit file akan diproses dan dipindah ke `_Selesai` (atau `_Gagal` bila rusak), lalu ringkasannya masuk Discord.

## Memilih logo (Bot E)
Kandidat diambil hanya dari dokumen kita di Drive (`Emiten/KODE/Dokumen Pendukung` + `Arsip`): annual report terbaru dulu, lalu paparan publik/presentasi. Sekitar 15 emiten dipindai per hari (±10 hari untuk 139 emiten). Buka `Logo Emiten/Pilih Logo Emiten` (Google Sheet). Klik **lihat** untuk membandingkan kandidat, lalu isi kolom `pilih` dengan `k1`, `k2`, atau `k3`. Ukuran bertanda "(kecil)" berarti lebarnya di bawah 600 px (spesifikasi). Setiap pagi sekitar 09.23 WIB, pilihan itu disalin menjadi `Logo Emiten/KODE.png`. Untuk memasang langsung, jalankan workflow **Bot E - Logo emiten**.
Kalau tidak ada kandidat yang bagus, biarkan `pilih` kosong. Sesuai spesifikasi, bagian logo akan dihilangkan.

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
| File masuk `_Gagal` | Lihat alasannya di Riwayat Run atau Discord; ulangi klik bookmarklet |
| Ubah kode jembatan | Deploy → **Manage deployments** → edit → Version: **New version** (URL tetap) |
