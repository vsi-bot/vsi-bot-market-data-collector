"""Spreadsheet 'Monitoring Collector' (di folder induk): Ringkasan, Harian, Riwayat Run, Masalah. Tab 'Logo' diurus Bot E."""
from __future__ import annotations

from datetime import date, timedelta

from collector import config as cfg

ICON = {"ok": "✅ ok", "libur": "— libur", "cadangan_A": "🟡 cadangan A", "gagal": "⛔ gagal", "masalah": "⚠️ masalah"}


def weekdays_back(n: int, end: date) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out


def missing_days(s: dict, key: str, n: int = 10) -> list[str]:
    """Hari kerja (n terakhir, s.d. kemarin; hari ini bila sudah >= 17.00) yang belum punya data (dan bukan libur)."""
    now = cfg.now_wib()
    end = now.date() if now.hour >= 17 else now.date() - timedelta(days=1)
    start = date.fromisoformat(cfg.CFG["riwayat"]["harga_mulai"])
    return [d.isoformat() for d in weekdays_back(n, end) if d >= start and
            (s[key].get(d.isoformat()) or {}).get("status") not in ("ok", "libur")]


def backfill_left(s: dict, key: str) -> int:
    now = cfg.now_wib().date()
    d, n = date.fromisoformat(cfg.CFG["riwayat"]["harga_mulai"]), 0
    while d < now:
        if d.weekday() < 5 and (s[key].get(d.isoformat()) or {}).get("status") not in ("ok", "libur"):
            n += 1
        d += timedelta(days=1)
    return n


def _last(dct: dict, ok=("ok",)):
    ks = sorted(k for k, v in dct.items() if isinstance(v, dict) and v.get("status", "ok") in ok)
    return ks[-1] if ks else ""


def tabs(s: dict) -> dict:
    now = cfg.now_wib().strftime("%Y-%m-%d %H:%M WIB")
    kp = sorted(s["kepemilikan"])
    ff = sorted(s["free_float"])
    prof = (s["profil"].get("ditulis") or {})
    aksi = (s["aksi"].get("ditulis") or {})
    ring = [["dataset", "bot", "file", "data terakhir", "status", "keterangan"],
            ["harga_harian", "B (A cadangan)", "saham_YYYY-MM-DD.csv", _last(s["harga"], ("ok", "cadangan_A")),
             "lengkap" if not missing_days(s, "harga") else "kurang " + ", ".join(missing_days(s, "harga")[:5]),
             f"isi mundur tersisa {backfill_left(s, 'harga')} hari kerja"],
            ["indeks_harian", "B", "indeks_YYYY-MM-DD.csv", _last(s["indeks"]),
             "lengkap" if not missing_days(s, "indeks") else "kurang " + ", ".join(missing_days(s, "indeks")[:5]),
             f"isi mundur tersisa {backfill_left(s, 'indeks')} hari kerja"],
            ["stock_summary (.DBF)", "A (bookmarklet)", "Stock Summary IDXData/ss_YYYY-MM-DD.csv", _last(s["stock_summary"]),
             "lengkap" if not missing_days(s, "stock_summary") else "kurang " + ", ".join(missing_days(s, "stock_summary")[:5]),
             f"isi mundur tersisa {backfill_left(s, 'stock_summary')} hari kerja"],
            ["profil_emiten", "B", "profil_emiten.csv", prof.get("at", "")[:10], f"{prof.get('rows', 0)} emiten",
             f"detail Inggris (sektor) lengkap {prof.get('lengkap_en', 0)} emiten"],
            ["aksi_korporasi", "B", "aksi_korporasi.csv", aksi.get("at", "")[:10], f"{aksi.get('rows', 0)} baris", ""],
            ["free_float", "C", "free_float_YYYY-MM.csv", ff[-1] if ff else "", f"{len(ff)} bulan", ""],
            ["kepemilikan", "C", "kepemilikan_YYYY-MM.csv", kp[-1] if kp else "", f"{len(kp)} bulan",
             "sumber menyediakan sejak " + (s.get("investor_dates") or [""])[0] if s.get("investor_dates") else ""],
            ["kurs (JISDOR)", "D", "jisdor.csv", s["jisdor"].get("last_date", ""), f"{s['jisdor'].get('rows', 0)} baris", ""],
            ["logo_emiten", "E", "KODE.png", (s["logo"].get("at") or "")[:10],
             f"{len(s['logo'].get('disalin', {}))} logo terpasang", "pilih kandidat di tab Logo"],
            [], ["diperbarui", now]]
    end = cfg.now_wib().date()
    har = [["tanggal", "hari", "saham", "indeks", "stock_summary A", "jisdor"]]
    for d in weekdays_back(60, end):
        k = d.isoformat()
        cell = lambda key: ICON.get((s[key].get(k) or {}).get("status"), "")
        har.append([k, ["Sen", "Sel", "Rab", "Kam", "Jum"][d.weekday()], cell("harga"), cell("indeks"),
                    cell("stock_summary"), "✅" if k <= s["jisdor"].get("last_date", "") else ""])
    runs = [["waktu", "bot", "status", "catatan"]] + [[r["waktu"], r["bot"], r["status"], r["catatan"]]
                                                      for r in reversed(s["runs"][-150:])]
    mas = [["waktu", "dataset", "kunci", "pesan"]] + [[m["waktu"], m["dataset"], m["kunci"], m["pesan"]]
                                                       for m in reversed(s["masalah"][-300:])]
    return {"Ringkasan": ring, "Harian": har, "Riwayat Run": runs, "Masalah": mas}


def update(drive, s: dict):
    try:
        drive.sheet_write(cfg.DRIVE["root_id"], cfg.DRIVE["monitoring"], tabs(s))
    except Exception as e:                      # monitoring tidak boleh menggagalkan pengumpulan data
        print(f"(monitoring gagal diperbarui: {e})")
