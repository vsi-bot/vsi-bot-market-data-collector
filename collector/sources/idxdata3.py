"""Bot A: Stock Summary harian (.DBF dalam .zip) dari idxdata3.co.id/Download_Data/Daily/Stock_Summary/.

idxdata3 menolak server GitHub (HTTP 403, diuji 17 Des 2026), jadi file diambil lewat bookmarklet di browser
pengguna (halaman idxdata3.co.id), dikirim ke _Collector Inbox, lalu diurai modul ini.

- File: SSyymmdd.zip (berisi SSyymmdd.DBF), diunggah IDX sekitar 16.45 WIB tiap hari bursa.
- Hasil: "Stock Summary IDXData"/ss_YYYY-MM-DD.csv, _JSON/ss_YYYY-MM-DD.json, _Asli/SSyymmdd.zip
- Isi mundur 3 tahun bertahap lewat tombol bookmarklet, terbaru dulu.
- Cadangan harga harian: bila harga dari Bot B (Ringkasan Saham) untuk suatu hari belum ada sampai pagi berikutnya,
  saham_YYYY-MM-DD.csv dibuat dari data ini; saham_tercatat memakai nilai terakhir dari Bot B (ditandai di JSON).
  File cadangan akan diganti otomatis begitu data Bot B untuk hari itu masuk.
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
from datetime import date, datetime, timedelta

from collector import config as cfg
from collector.sources import harga
from collector.store import Writer

COLS = ["tanggal", "kode", "nama", "previous", "open", "high", "low", "close", "volume", "value",
        "index_individual", "offer", "offer_volume", "bid", "bid_volume"]
MAP = {"STK_CODE": "kode", "STK_NAME": "nama", "STK_PREV": "previous", "STK_OPEN": "open", "STK_HIGH": "high",
       "STK_LOW": "low", "STK_CLOS": "close", "STK_VOLM": "volume", "STK_AMNT": "value", "STK_INDX": "index_individual",
       "STK_ASKP": "offer", "STK_ASKV": "offer_volume", "STK_BIDP": "bid", "STK_BIDV": "bid_volume"}


def read_dbf(data: bytes) -> list[dict]:
    nrec, hlen, rlen = struct.unpack("<IHH", data[4:12])
    fields, o = [], 32
    while data[o] != 0x0D and o < hlen:
        name = data[o:o + 11].split(b"\0")[0].decode("ascii", "ignore")
        fields.append((name, chr(data[o + 11]), data[o + 16]))
        o += 32
    rows = []
    for i in range(nrec):
        p = hlen + i * rlen
        if data[p:p + 1] == b"*":                          # baris terhapus
            continue
        p += 1
        r = {}
        for name, typ, ln in fields:
            raw = data[p:p + ln].decode("latin-1").strip()
            p += ln
            if typ == "N":
                try:
                    r[name] = float(raw) if raw not in ("", ".") else None
                except ValueError:
                    r[name] = None
            else:
                r[name] = raw
        rows.append(r)
    return rows


def unzip_dbf(zbytes: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
        names = [n for n in z.namelist() if n.upper().endswith(".DBF")]
        if not names:
            raise RuntimeError("zip tidak berisi file .DBF")
        return z.read(names[0])


def to_rows(recs: list[dict], d: date) -> list[dict]:
    out = []
    for r in recs:
        row = {"tanggal": d.isoformat()}
        for k, v in MAP.items():
            row[v] = r.get(k)
        out.append(row)
    return out


def ingest_zip(w: Writer, s: dict, d: date, name: str, zbytes: bytes) -> int:
    """Simpan satu Stock Summary; buat cadangan saham_*.csv bila harga Bot B hari itu belum ada."""
    if zbytes[:2] != b"PK":
        raise RuntimeError(f"{name}: bukan file zip")
    recs = read_dbf(unzip_dbf(zbytes))
    if len(recs) < 300:
        raise RuntimeError(f"{name}: isi terlalu sedikit ({len(recs)} baris)")
    rows = to_rows(recs, d)
    folder = w.drive.folder(cfg.DRIVE["stock_summary"])
    w.dataset(folder, f"ss_{d.isoformat()}", rows, COLS,
              meta={"sumber": "idxdata3.co.id Stock Summary (Bot A, bookmarklet)", "file_asli": name, "baris": len(rows)},
              raw=zbytes, raw_name=name)
    s["stock_summary"][d.isoformat()] = {"status": "ok", "rows": len(rows), "at": cfg.now_wib().isoformat(timespec="seconds")}
    if (s["harga"].get(d.isoformat()) or {}).get("status") not in ("ok", "libur"):
        harga.fallback_from_a(w, s, d, rows)
    return len(rows)
