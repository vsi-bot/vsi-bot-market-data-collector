"""Bot A: Stock Summary harian (.DBF dalam .zip) dari idxdata3.co.id/Download_Data/Daily/Stock_Summary/.

- File: SSyymmdd.zip (berisi SSyymmdd.DBF), diunggah IDX sekitar 16.45 WIB tiap hari bursa.
- Hasil: "Stock Summary IDXData"/ss_YYYY-MM-DD.csv, _JSON/ss_YYYY-MM-DD.json, _Asli/SSyymmdd.zip
- Isi mundur 3 tahun bertahap (maks. N file per run), terbaru dulu.
- Cadangan harga harian: bila harga dari Bot B (Ringkasan Saham) untuk suatu hari belum ada sampai pagi berikutnya,
  saham_YYYY-MM-DD.csv dibuat dari data ini; saham_tercatat memakai nilai terakhir dari Bot B (ditandai di JSON).
  File cadangan akan diganti otomatis begitu data Bot B untuk hari itu masuk.
"""
from __future__ import annotations

import io
import re
import struct
import sys
import time
import zipfile
from datetime import date, datetime, timedelta

from collector import config as cfg
from collector import discord, state as st
from collector.drive import get_drive
from collector.sources import harga
from collector.store import Writer

C = cfg.CFG["bot_a"]
COLS = ["tanggal", "kode", "nama", "previous", "open", "high", "low", "close", "volume", "value",
        "index_individual", "offer", "offer_volume", "bid", "bid_volume"]
MAP = {"STK_CODE": "kode", "STK_NAME": "nama", "STK_PREV": "previous", "STK_OPEN": "open", "STK_HIGH": "high",
       "STK_LOW": "low", "STK_CLOS": "close", "STK_VOLM": "volume", "STK_AMNT": "value", "STK_INDX": "index_individual",
       "STK_ASKP": "offer", "STK_ASKV": "offer_volume", "STK_BIDP": "bid", "STK_BIDV": "bid_volume"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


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


def guess_listing(start: date, end: date) -> dict[date, str]:
    """Bila halaman daftar folder ditolak: tebak nama file dari hari kerja (yang tidak ada = libur, dilewati)."""
    files, d = {}, end
    while d >= start:
        if d.weekday() < 5:
            files[d] = f"SS{d:%y%m%d}.zip"
        d -= timedelta(days=1)
    return files


def listing(http) -> dict[date, str]:
    url = f"{C['base']}/index.php?directory=.{C['folder']}"
    r = http.get(url, timeout=60)
    if r.status_code == 403:
        return guess_listing(date.fromisoformat(cfg.CFG["riwayat"]["harga_mulai"]), cfg.now_wib().date())
    r.raise_for_status()
    files = {}
    for m in re.finditer(r"SS(\d{2})(\d{2})(\d{2})\.zip", r.text, re.I):
        try:
            files[date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))] = m.group(0)
        except ValueError:
            pass
    return files


def run(max_files: int | None = None, fallback: bool = True) -> int:
    import requests
    http = requests.Session()
    http.headers.update({"User-Agent": UA})
    drive = get_drive()
    s = st.load(drive)
    today = cfg.now_wib().date()
    start = date.fromisoformat(cfg.CFG["riwayat"]["harga_mulai"])
    try:
        files = listing(http)
    except Exception as e:
        st.log_run(s, "A-idxdata3", "gagal", f"daftar file: {e}")
        st.save(drive, s)
        discord.send(f"⛔ **Bot A (idxdata3)** tidak bisa membaca daftar file: {e}", "error")
        return 1
    todo = sorted([d for d in files if d >= start and (s["stock_summary"].get(d.isoformat()) or {}).get("status") != "ok"],
                  reverse=True)[: max_files or C["maks_per_run"]]
    folder = drive.folder(cfg.DRIVE["stock_summary"])
    done, fails = 0, []
    w = Writer(drive)
    for d in todo:
        name = files[d]
        try:
            for i in range(4):                               # 404/gateway: coba lagi dengan jeda
                r = http.get(f"{C['base']}{C['folder']}{name}", timeout=90)
                if r.status_code == 200 and r.content[:2] == b"PK":
                    break
                time.sleep(3 * (i + 1))
            else:
                raise RuntimeError(f"HTTP {r.status_code}")
            recs = read_dbf(unzip_dbf(r.content))
            if len(recs) < 300:
                raise RuntimeError(f"isi terlalu sedikit ({len(recs)} baris)")
            rows = to_rows(recs, d)
            w.dataset(folder, f"ss_{d.isoformat()}", rows, COLS,
                      meta={"sumber": "idxdata3.co.id Stock Summary", "file_asli": name, "baris": len(rows)},
                      raw=r.content, raw_name=name)
            s["stock_summary"][d.isoformat()] = {"status": "ok", "rows": len(rows), "at": cfg.now_wib().isoformat(timespec="seconds")}
            if fallback and d < today and not (s["harga"].get(d.isoformat()) or {}).get("status") in ("ok", "libur"):
                harga.fallback_from_a(w, s, d, rows)
            done += 1
            if len(w.files) >= 60:
                w.flush()
            time.sleep(0.5)
        except Exception as e:
            fails.append(f"{d}: {e}")
            s["stock_summary"][d.isoformat()] = {"status": "gagal", "catatan": str(e)[:200],
                                                 "at": cfg.now_wib().isoformat(timespec="seconds")}
    # hari bursa kemarin yang harganya belum ada (Bot B), tapi Stock Summary-nya sudah tersimpan sebelumnya
    if fallback:
        for k, v in sorted(s["stock_summary"].items(), reverse=True)[:10]:
            d = date.fromisoformat(k)
            if v.get("status") == "ok" and d < today and d not in todo and \
                    not (s["harga"].get(k) or {}).get("status") in ("ok", "libur", "cadangan_A"):
                f = drive.find(drive.folder(cfg.DRIVE["subfolder_json"], parent_id=folder), f"ss_{k}.json")
                if f:
                    import json
                    harga.fallback_from_a(w, s, d, json.loads(drive.read(f["id"]))["data"])
    w.flush()
    left = len([d for d in files if d >= start and (s["stock_summary"].get(d.isoformat()) or {}).get("status") != "ok"])
    st.log_run(s, "A-idxdata3", "ok" if not fails else "sebagian",
               f"{done} file baru, sisa isi mundur {left}" + (f"; gagal: {'; '.join(fails[:3])}" if fails else ""))
    st.save(drive, s)
    if fails:
        discord.send(f"⚠️ **Bot A (idxdata3)**: {len(fails)} file gagal diambil: " + "; ".join(fails[:5]), "warn")
    print(f"Bot A: {done} file baru, {len(fails)} gagal, sisa isi mundur {left}.")
    return 0


if __name__ == "__main__":
    n = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--max=")), None)
    sys.exit(run(max_files=n, fallback="--no-fallback" not in sys.argv))
