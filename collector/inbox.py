"""Pemroses '_Collector Inbox': mengurai bundle .json.gz hasil bookmarklet (Bot B & C) lalu menulis dataset.

Format bundle (dibuat bookmarklet/collector.js):
{"format": "mdc-bundle", "versi": 1, "host": "...", "dibuat": "...",
 "items": [{"jenis": "saham"|"indeks"|"profil_list"|"profil_detail"|"aksi"|"free_float"|"investors"|"notasi"|"logo", ...}]}
"""
from __future__ import annotations

import gzip
import json
import sys

from collector import config as cfg
from collector import discord, monitor, state as st
from collector.drive import get_drive
import base64

from collector.sources import harga, idx_web, idxdata3, transparansi
from collector.store import Writer
from datetime import date

ORDER = {"notasi": 0, "profil_list": 1, "saham": 2, "stock_summary": 3}   # harga B dulu, baru cadangan A


def load_bundle(data: bytes) -> dict:
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    b = json.loads(data.decode("utf-8"))
    if b.get("format") != "mdc-bundle":
        raise ValueError("bukan file bundle collector (format tidak dikenal)")
    return b


def process_bundle(drive, w: Writer, s: dict, b: dict) -> dict:
    hasil = {"stock_summary": 0, "saham": 0, "indeks": 0, "profil": 0, "aksi": 0, "free_float": 0, "kepemilikan": 0, "notasi": 0,
             "libur": 0}
    touched_profil = touched_aksi = False
    saham_dates = set()
    notasi_date = None
    for it in sorted(b.get("items") or [], key=lambda x: ORDER.get(x.get("jenis"), 5)):
        j = it.get("jenis")
        if it.get("error"):
            st.masalah(s, j or "?", it.get("tanggal") or it.get("kode") or "", f"bookmarklet: {it['error']}")
            continue
        if j == "stock_summary":
            d = date.fromisoformat(it["tanggal"])
            try:
                idxdata3.ingest_zip(w, s, d, it["nama"], base64.b64decode(it["b64"]))
                hasil["stock_summary"] += 1
            except Exception as e:
                s["stock_summary"][it["tanggal"]] = {"status": "gagal", "catatan": str(e)[:200]}
                st.masalah(s, "stock_summary", it["tanggal"], str(e))
        elif j == "stock_summary_libur":
            s["stock_summary"][it["tanggal"]] = {"status": "libur"}
        elif j == "saham":
            d = date.fromisoformat(it["tanggal"])
            r = harga.write_b(w, s, d, it["data"], harga.dumps(it["data"]))
            hasil["saham" if r == "ok" else "libur"] += 1
            saham_dates.add(it["tanggal"])
        elif j == "indeks":
            r = harga.write_indeks(w, s, date.fromisoformat(it["tanggal"]), it["data"], harga.dumps(it["data"]))
            hasil["indeks"] += r == "ok"
        elif j == "profil_list":
            idx_web.ingest_profil_list(s, it["data"], it.get("tanggal") or b["dibuat"][:10])
            touched_profil = True
        elif j == "profil_detail":
            hasil["profil"] += idx_web.ingest_profil_detail(s, it["kode"], it["data"], it.get("tanggal") or b["dibuat"][:10])
            touched_profil = True
        elif j == "aksi":
            idx_web.ingest_aksi(s, it["data"])
            touched_aksi = True
        elif j == "free_float":
            hasil["free_float"] += bool(transparansi.write_free_float(w, s, it["data"], harga.dumps(it["data"])))
        elif j == "investors":
            if it.get("dates"):
                s["investor_dates"] = sorted(it["dates"])
            raw = gzip.compress(harga.dumps(it["pages"]))
            hasil["kepemilikan"] += transparansi.write_kepemilikan(w, s, it["tanggal"], it["pages"], raw) > 0
        elif j == "notasi":
            hasil["notasi"] = transparansi.ingest_notasi(s, it["tanggal"], it["data"])
            notasi_date = it["tanggal"]
            w.raw(w.sub(cfg.FOLDERS["harga_harian"], cfg.DRIVE["subfolder_asli"]),
                  f"notasi_khusus_{it['tanggal']}.json", harga.dumps(it["data"]), "application/json")
        if len(w.files) >= 60:
            w.flush()
    if touched_profil:
        idx_web.write_profil(w, s)
    if touched_aksi:
        idx_web.write_aksi(w, s)
    # notasi datang setelah harga hari itu tersimpan -> tulis ulang status/notasi dari file asli
    if notasi_date and notasi_date not in saham_dates and (s["harga"].get(notasi_date) or {}).get("sumber") == "B":
        asli = drive.folder(cfg.DRIVE["subfolder_asli"], parent_id=cfg.FOLDERS["harga_harian"])
        f = drive.find(asli, f"saham_{notasi_date}.json")
        if f:
            harga.write_b(w, s, date.fromisoformat(notasi_date), json.loads(drive.read(f["id"])), drive.read(f["id"]))
    return hasil


def run() -> int:
    drive = get_drive()
    inbox = drive.folder(cfg.DRIVE["inbox"])
    files = [f for f in drive.list(inbox) if not f.get("is_folder") and
             (f["name"].endswith(".json.gz") or f["name"].endswith(".json"))]
    if not files:
        print("Inbox kosong.")
        return 0
    done_dir, fail_dir = drive.folder("_Selesai", parent_id=inbox), drive.folder("_Gagal", parent_id=inbox)
    s = st.load(drive)
    ringkas, gagal = [], []
    for f in sorted(files, key=lambda x: x["name"]):
        w = Writer(drive)
        try:
            b = load_bundle(drive.read(f["id"]))
            h = process_bundle(drive, w, s, b)
            w.flush()
            drive.move(f["id"], done_dir)
            isi = ", ".join(f"{k} {v}" for k, v in h.items() if v)
            st.log_run(s, "inbox", "ok", f"{f['name']}: {isi or 'tidak ada data baru'}")
            ringkas.append(f"• `{f['name']}` → {isi or 'tidak ada data baru'}")
        except Exception as e:
            w.files = []
            try:
                drive.move(f["id"], fail_dir)
            except Exception:
                pass
            st.log_run(s, "inbox", "gagal", f"{f['name']}: {e}")
            gagal.append(f"• `{f['name']}`: {e}")
        st.save(drive, s)                          # simpan per bundle supaya tidak ada kerja yang hilang
    monitor.update(drive, s)
    if ringkas:
        discord.send("📥 **Inbox diproses**\n" + "\n".join(ringkas[:15]), "ok")
    if gagal:
        discord.send("⛔ **Bundle gagal diproses** (dipindah ke `_Gagal`)\n" + "\n".join(gagal[:10]), "error")
    print("\n".join(ringkas + gagal))
    return 1 if gagal and not ringkas else 0


if __name__ == "__main__":
    sys.exit(run())
