"""Pemroses '_Collector Inbox': mengurai bundle .json.gz hasil bookmarklet (Bot B & C) lalu menulis dataset.

Format bundle (dibuat bookmarklet/collector.js):
{"format": "mdc-bundle", "versi": 1, "host": "...", "dibuat": "...",
 "items": [{"jenis": "saham"|"indeks"|"profil_list"|"profil_detail"|"aksi"|"free_float"|"investors"|"notasi"|"logo", ...}]}
"""
from __future__ import annotations

import copy
import gzip
import json
import sys
import time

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


KEYS = ["harga", "indeks", "stock_summary", "profil", "aksi", "kepemilikan", "free_float", "notasi", "listed",
        "investor_dates", "masalah"]
TIME_BUDGET = 38 * 60          # detik; sisa bundle diproses run berikutnya (batas workflow 50 menit)


def reconcile(drive, s: dict) -> list[str]:
    """Samakan catatan dengan isi Drive: entri yang filenya tidak ada dihapus dari state -> akan diambil ulang."""
    fix = []
    harga_files = {f["name"] for f in drive.list(cfg.FOLDERS["harga_harian"]) if not f.get("is_folder")}
    pem_files = {f["name"] for f in drive.list(cfg.FOLDERS["pemegang_saham"]) if not f.get("is_folder")}
    ss_dir = drive.folder(cfg.DRIVE["stock_summary"], create=False)
    ss_files = {f["name"] for f in drive.list(ss_dir) if not f.get("is_folder")} if ss_dir else set()
    checks = [("harga", "saham_{}.csv", harga_files, ("ok", "cadangan_A")), ("indeks", "indeks_{}.csv", harga_files, ("ok", "masalah")),
              ("stock_summary", "ss_{}.csv", ss_files, ("ok",)), ("kepemilikan", "kepemilikan_{}.csv", pem_files, None),
              ("free_float", "free_float_{}.csv", pem_files, None)]
    for key, pat, names, statuses in checks:
        for k in list(s[key]):
            v = s[key][k]
            if (statuses is None or v.get("status") in statuses) and pat.format(k) not in names:
                del s[key][k]
                fix.append(f"{key} {k}")
    return fix


def _item(drive, w: Writer, s: dict, b: dict, it: dict, hasil: dict, ctx: dict):
    j = it.get("jenis")
    if j == "stock_summary":
        idxdata3.ingest_zip(w, s, date.fromisoformat(it["tanggal"]), it["nama"], base64.b64decode(it["b64"]))
        hasil["stock_summary"] += 1
    elif j == "stock_summary_libur":
        if (s["stock_summary"].get(it["tanggal"]) or {}).get("status") != "ok":
            s["stock_summary"][it["tanggal"]] = {"status": "libur"}
    elif j == "saham":
        r = harga.write_b(w, s, date.fromisoformat(it["tanggal"]), it["data"], harga.dumps(it["data"]))
        hasil["saham" if r == "ok" else "libur"] += 1
        ctx["saham_dates"].add(it["tanggal"])
    elif j == "indeks":
        r = harga.write_indeks(w, s, date.fromisoformat(it["tanggal"]), it["data"], harga.dumps(it["data"]))
        hasil["indeks"] += r == "ok"
    elif j == "profil_list":
        idx_web.ingest_profil_list(s, it["data"], it.get("tanggal") or b["dibuat"][:10])
        ctx["profil"] = True
    elif j == "profil_detail":
        hasil["profil"] += idx_web.ingest_profil_detail(s, it["kode"], it["data"], it.get("tanggal") or b["dibuat"][:10])
        ctx["profil"] = True
    elif j == "aksi":
        idx_web.ingest_aksi(s, it["data"])
        ctx["aksi"] = True
    elif j == "free_float":
        hasil["free_float"] += bool(transparansi.write_free_float(w, s, it["data"], harga.dumps(it["data"])))
    elif j == "investors":
        if it.get("dates"):
            s["investor_dates"] = sorted(it["dates"])
        raw = gzip.compress(harga.dumps(it["pages"]))
        hasil["kepemilikan"] += transparansi.write_kepemilikan(w, s, it["tanggal"], it["pages"], raw) > 0
    elif j == "notasi":
        hasil["notasi"] = transparansi.ingest_notasi(s, it["tanggal"], it["data"])
        ctx["notasi_date"] = it["tanggal"]
        w.raw(w.sub(cfg.FOLDERS["harga_harian"], cfg.DRIVE["subfolder_asli"]),
              f"notasi_khusus_{it['tanggal']}.json", harga.dumps(it["data"]), "application/json")


def _atomic(s: dict, w: Writer, fn) -> str | None:
    """Jalankan satu langkah; catatan (state) hanya berubah bila file-nya benar-benar tertulis di Drive."""
    snap = copy.deepcopy({k: s[k] for k in KEYS if k in s})
    try:
        fn()
        w.flush()
        return None
    except Exception as e:
        w.files = []
        for k, v in snap.items():
            s[k] = v
        return str(e)[:300]


def process_bundle(drive, w: Writer, s: dict, b: dict) -> dict:
    hasil = {"stock_summary": 0, "saham": 0, "indeks": 0, "profil": 0, "aksi": 0, "free_float": 0, "kepemilikan": 0,
             "notasi": 0, "libur": 0, "gagal": []}
    ctx = {"saham_dates": set(), "notasi_date": None, "profil": False, "aksi": False}
    items = sorted(b.get("items") or [], key=lambda x: ORDER.get(x.get("jenis"), 5))
    i = 0
    while i < len(items):
        it = items[i]
        if it.get("error"):
            st.masalah(s, it.get("jenis") or "?", it.get("tanggal") or it.get("kode") or "", f"bookmarklet: {it['error']}")
            i += 1
            continue
        # profil_detail ringan -> diproses berkelompok; lainnya satu per satu (tiap tanggal/periode berdiri sendiri)
        group = [it]
        if it.get("jenis") == "profil_detail":
            while i + len(group) < len(items) and items[i + len(group)].get("jenis") == "profil_detail" and len(group) < 100:
                group.append(items[i + len(group)])
        err = _atomic(s, w, lambda: [_item(drive, w, s, b, g, hasil, ctx) for g in group if not g.get("error")])
        if err:
            label = f"{it.get('jenis')} {it.get('tanggal') or it.get('kode') or ''}".strip()
            hasil["gagal"].append(f"{label}: {err}")
            st.masalah(s, it.get("jenis") or "?", it.get("tanggal") or it.get("kode") or "", err)
        i += len(group)
    if ctx["profil"]:
        err = _atomic(s, w, lambda: idx_web.write_profil(w, s))
        if err:
            hasil["gagal"].append(f"profil_emiten.csv: {err}")
    if ctx["aksi"]:
        err = _atomic(s, w, lambda: idx_web.write_aksi(w, s))
        if err:
            hasil["gagal"].append(f"aksi_korporasi.csv: {err}")
    nd = ctx["notasi_date"]
    if nd and nd not in ctx["saham_dates"] and (s["harga"].get(nd) or {}).get("sumber") == "B":
        asli = drive.folder(cfg.DRIVE["subfolder_asli"], parent_id=cfg.FOLDERS["harga_harian"])
        f = drive.find(asli, f"saham_{nd}.json")
        if f:
            raw = drive.read(f["id"])
            _atomic(s, w, lambda: harga.write_b(w, s, date.fromisoformat(nd), json.loads(raw), raw))
    return hasil


def run() -> int:
    t0 = time.time()
    drive = get_drive()
    inbox = drive.folder(cfg.DRIVE["inbox"])
    files = [f for f in drive.list(inbox) if not f.get("is_folder") and
             (f["name"].endswith(".json.gz") or f["name"].endswith(".json"))]
    s = st.load(drive)
    fixed = reconcile(drive, s)
    if fixed:
        st.log_run(s, "inbox", "perbaikan", f"{len(fixed)} catatan tanpa file dihapus (akan diambil ulang): " + ", ".join(fixed[:20]))
        st.save(drive, s, keys=KEYS)
    if not files:
        print("Inbox kosong." + (f" Catatan diperbaiki: {fixed}" if fixed else ""))
        if fixed:
            monitor.update(drive, s)
        return 0
    done_dir, fail_dir = drive.folder("_Selesai", parent_id=inbox), drive.folder("_Gagal", parent_id=inbox)
    ringkas, gagal = [], []
    for f in sorted(files, key=lambda x: x["name"]):
        if time.time() - t0 > TIME_BUDGET:
            ringkas.append(f"… {len(files) - len(ringkas) - len(gagal)} file lagi diproses di putaran berikutnya")
            break
        w = Writer(drive)
        try:
            b = load_bundle(drive.read(f["id"]))
        except Exception as e:
            drive.move(f["id"], fail_dir)
            st.log_run(s, "inbox", "gagal", f"{f['name']}: {e}")
            gagal.append(f"• `{f['name']}`: {e}")
            st.save(drive, s, keys=KEYS)
            continue
        h = process_bundle(drive, w, s, b)
        bad = h.pop("gagal")
        isi = ", ".join(f"{k} {v}" for k, v in h.items() if v)
        ok_any = any(v for v in h.values())
        drive.move(f["id"], done_dir if ok_any or not bad else fail_dir)
        status = "ok" if not bad else ("sebagian" if ok_any else "gagal")
        note = f"{f['name']}: {isi or 'tidak ada data baru'}" + (f"; gagal: {'; '.join(bad[:5])}" if bad else "")
        st.log_run(s, "inbox", status, note)
        (ringkas if ok_any or not bad else gagal).append(f"• `{f['name']}` → {isi or 'tidak ada data baru'}" +
                                                         (f"\n   ⚠️ gagal (akan diambil ulang): {'; '.join(bad[:3])}" if bad else ""))
        st.save(drive, s, keys=KEYS)               # simpan per bundle supaya tidak ada kerja yang hilang
    monitor.update(drive, s)
    if ringkas:
        discord.send("📥 **Inbox diproses**\n" + "\n".join(ringkas[:15]), "ok")
    if gagal:
        discord.send("⛔ **Bundle gagal diproses** (dipindah ke `_Gagal`)\n" + "\n".join(gagal[:10]), "error")
    print("\n".join(ringkas + gagal))
    return 1 if gagal and not ringkas else 0


if __name__ == "__main__":
    sys.exit(run())
