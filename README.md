# market-data-collector

Pengumpul data pasar IDX untuk folder Drive `_Sistem/Data Stock Information` (spesifikasi `kebutuhan_data_stock_information.json` v1.0).
Repo ini hanya mengumpulkan data. Pengolahannya dilakukan oleh project lain.

- **Bot A**: Stock Summary .DBF dari idxdata3 (bookmarklet; juga cadangan harga)
- **Bot B**: Ringkasan Saham/Indeks, profil emiten, dan aksi korporasi dari idx.co.id (bookmarklet)
- **Bot C**: free float, kepemilikan ≥1%, dan notasi khusus dari transparency.idx.co.id (bookmarklet)
- **Bot D**: JISDOR dari Bank Indonesia (otomatis)
- **Bot E**: logo emiten universe (kandidat dari annual report/pubex di folder Drive `Emiten`, dipilih di spreadsheet)

Pemasangan dan pemakaian: [docs/panduan.md](docs/panduan.md).

```
collector/            inti (drive, store, state, monitor, discord, inbox, pengingat)
collector/sources/    satu modul per sumber
apps_script/          jembatan Drive terbatas (Apps Script)
bookmarklet/          collector.js + build.py -> bookmarklet.txt
.github/workflows/    jadwal (semua berbagi concurrency group: tidak bentrok)
tests/                tes offline (python -m pytest)
```

Rahasia hanya disimpan di GitHub Secrets (`COLLECTOR_BRIDGE_URL`, `COLLECTOR_BRIDGE_KEY`, `DISCORD_WEBHOOK_COLLECTOR`) dan di Script Properties Apps Script.
