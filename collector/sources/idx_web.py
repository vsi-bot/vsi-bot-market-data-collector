"""Bot B (idx.co.id, lewat bookmarklet): profil emiten & aksi korporasi. Harga/indeks ada di harga.py.

Respons API mentah datang dari bundle bookmarklet; modul ini hanya mengurai dan menyimpan.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from collector import config as cfg
from collector import state as st

PROFIL_COLS = ["kode", "nama", "sektor", "sub_sektor", "bidang_usaha", "bidang_usaha_en", "tanggal_data"]
AKSI_COLS = ["kode", "jenis", "tanggal_efektif", "rasio_lama", "rasio_baru", "harga_pelaksanaan", "dividen_per_saham"]
JENIS = {"stock split": "stock_split", "hmetd": "right_issue", "saham bonus": "bonus_saham",
         "dividen saham": "dividen_saham"}
KODE = re.compile(r"^[A-Z]{4}$")


def _clean(t):
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t or None


def _find_profile(obj, kode):
    """Cari objek berisi KodeEmiten == kode di dalam respons detail (bentuknya bisa dict/list bertingkat)."""
    if isinstance(obj, dict):
        if str(obj.get("KodeEmiten", "")).strip().upper() == kode and ("Sektor" in obj or "KegiatanUsahaUtama" in obj):
            return obj
        for v in obj.values():
            r = _find_profile(v, kode)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_profile(v, kode)
            if r:
                return r
    return None


def ingest_profil_list(s: dict, resp: dict, tanggal: str):
    p = s["profil"]
    p.setdefault("id", {})
    for r in resp.get("data") or []:
        k = str(r.get("KodeEmiten") or "").strip().upper()
        if not KODE.match(k):
            continue
        p["id"][k] = {"nama": _clean(r.get("NamaEmiten")), "bidang_usaha": _clean(r.get("KegiatanUsahaUtama")),
                      "sektor_id": _clean(r.get("Sektor")), "tanggal": tanggal}
    p["list_at"] = tanggal


def ingest_profil_detail(s: dict, kode: str, resp, tanggal: str) -> bool:
    p = s["profil"]
    p.setdefault("en", {})
    obj = _find_profile(resp, kode)
    if not obj:
        p["en"][kode] = {"gagal": True, "tanggal": tanggal}
        return False
    new = {"sektor": _clean(obj.get("Sektor")), "sub_sektor": _clean(obj.get("Industri")),
           "bidang_usaha_en": _clean(obj.get("KegiatanUsahaUtama")), "tanggal": tanggal}
    old = p["en"].get(kode) or {}
    if old.get("sektor") and (old.get("sektor"), old.get("sub_sektor")) != (new["sektor"], new["sub_sektor"]):
        st.masalah(s, "profil_emiten", kode, f"sektor berubah: {old.get('sektor')} / {old.get('sub_sektor')} -> "
                                             f"{new['sektor']} / {new['sub_sektor']} (mohon dicek)")
    p["en"][kode] = new
    return True


def profil_rows(s: dict) -> list[dict]:
    p = s["profil"]
    rows = []
    for k in sorted(p.get("id") or {}):
        i, e = p["id"][k], (p.get("en") or {}).get(k) or {}
        rows.append({"kode": k, "nama": i.get("nama"), "sektor": e.get("sektor"), "sub_sektor": e.get("sub_sektor"),
                     "bidang_usaha": i.get("bidang_usaha"), "bidang_usaha_en": e.get("bidang_usaha_en"),
                     "tanggal_data": e.get("tanggal") or i.get("tanggal")})
    return rows


def write_profil(w, s: dict):
    rows = profil_rows(s)
    if not rows:
        return 0
    lengkap = sum(1 for r in rows if r["sektor"])
    w.dataset(cfg.FOLDERS["profil_emiten"], "profil_emiten", rows, PROFIL_COLS,
              meta={"sumber": "idx.co.id GetCompanyProfiles (ID) + GetCompanyProfilesDetail (en-us)",
                    "catatan": "sektor & sub_sektor (= Industri IDX-IC) dan bidang_usaha_en dari versi Inggris situs IDX; "
                               "kosong bila detail Inggris emiten itu belum diambil. Tidak ada terjemahan buatan.",
                    "emiten": len(rows), "detail_en_lengkap": lengkap})
    s["profil"]["ditulis"] = {"rows": len(rows), "lengkap_en": lengkap, "at": cfg.now_wib().isoformat(timespec="seconds")}
    return len(rows)


def ingest_aksi(s: dict, resp: dict):
    a = s["aksi"]
    a.setdefault("semua", {})
    for r in resp.get("data") or []:
        k = str(r.get("KodeEmiten") or "").strip().upper()
        t = str(r.get("TanggalPencatatan") or "")[:10]
        j = _clean(r.get("JenisTindakan")) or ""
        if not KODE.match(k) or not re.match(r"\d{4}-\d{2}-\d{2}", t):
            continue
        key = f"{k}|{t}|{j}|{r.get('JumlahSaham')}"
        a["semua"][key] = {"kode": k, "tanggal": t, "jenis_idx": j, "tambahan": r.get("JumlahSaham"),
                           "total": r.get("JumlahSahamSetelahTindakan")}


def aksi_rows(s: dict) -> list[dict]:
    rows = []
    for v in (s["aksi"].get("semua") or {}).values():
        jenis = JENIS.get(v["jenis_idx"].lower())
        if not jenis:
            continue
        r = {"kode": v["kode"], "jenis": jenis, "tanggal_efektif": v["tanggal"]}
        if jenis == "stock_split":
            try:
                tot, add = float(v["total"]), float(v["tambahan"])
                ratio = tot / (tot - add)
                if abs(ratio - round(ratio)) < 0.02:
                    r["rasio_lama"], r["rasio_baru"] = 1, int(round(ratio))
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        rows.append(r)
    rows.sort(key=lambda x: (x["tanggal_efektif"], x["kode"]))
    return rows


def write_aksi(w, s: dict):
    rows = aksi_rows(s)
    today = cfg.now_wib().date()
    for r in rows:
        if r["jenis"] in ("stock_split", "reverse_split") and not r.get("rasio_baru"):
            st.masalah(s, "aksi_korporasi", f"{r['kode']} {r['tanggal_efektif']}", "split tanpa rasio (tidak bisa dihitung)")
        if date.fromisoformat(r["tanggal_efektif"]) > today + timedelta(days=60):
            st.masalah(s, "aksi_korporasi", f"{r['kode']} {r['tanggal_efektif']}", "tanggal efektif > 60 hari ke depan")
    w.dataset(cfg.FOLDERS["aksi_korporasi"], "aksi_korporasi", rows, AKSI_COLS,
              meta={"sumber": "idx.co.id Riwayat Pencatatan Saham (GetIssuedHistory)",
                    "catatan": "tanggal_efektif = tanggal pencatatan saham baru di BEI (sumber tidak memuat tanggal ex/cum). "
                               "Rasio hanya diisi untuk stock split (dihitung dari jumlah saham sebelum/sesudah). "
                               "Dividen tunai & reverse split belum tersedia dari sumber ini.",
                    "baris": len(rows)})
    s["aksi"]["rows"] = [{"kode": r["kode"], "tanggal_efektif": r["tanggal_efektif"]} for r in
                         ({"kode": v["kode"], "tanggal_efektif": v["tanggal"]} for v in s["aksi"]["semua"].values())]
    s["aksi"]["ditulis"] = {"rows": len(rows), "at": cfg.now_wib().isoformat(timespec="seconds")}
    return len(rows)
