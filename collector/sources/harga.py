"""Harga saham & indeks harian (spesifikasi: harga_harian, indeks_harian) + validasi.

Sumber utama Bot B (Ringkasan Saham & Ringkasan Indeks idx.co.id, lewat bookmarklet); cadangan Bot A (.DBF idxdata3).
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from collector import config as cfg
from collector import state as st

COLS = ["tanggal", "kode", "open", "high", "low", "close", "volume", "value", "saham_tercatat", "status", "notasi"]
IDX_COLS = ["tanggal", "kode_indeks", "close", "open", "high", "low"]
KODE = re.compile(r"^[A-Z]{4}$")


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _status(s: dict, d: date, kode: str):
    """status/notasi hanya diisi untuk emiten yang tercantum di daftar notasi khusus (portal transparansi) pada
    tanggal yang sama. Selain itu dikosongkan: sumber tidak memastikan 'normal' vs 'suspensi'."""
    snap = s.get("notasi") or {}
    if snap.get("date") != d.isoformat():
        return None, None
    n = (snap.get("items") or {}).get(kode)
    return ("notasi_khusus", n.replace(",", "")) if n else (None, None)


def rows_from_b(resp: dict, d: date, s: dict) -> list[dict]:
    out, seen = [], set()
    for r in resp.get("data") or []:
        kode = str(r.get("StockCode") or "").strip().upper()
        if not KODE.match(kode) or kode in seen:
            continue
        seen.add(kode)
        vol, op, close, prev = _num(r.get("Volume")), _num(r.get("OpenPrice")), _num(r.get("Close")), _num(r.get("Previous"))
        traded = bool(vol) and bool(op)
        status, notasi = _status(s, d, kode)
        out.append({"tanggal": d.isoformat(), "kode": kode,
                    "open": op if traded else None, "high": _num(r.get("High")) if traded else None,
                    "low": _num(r.get("Low")) if traded else None, "close": close or prev,
                    "volume": vol or 0, "value": _num(r.get("Value")) or 0,
                    "saham_tercatat": _num(r.get("ListedShares")), "status": status, "notasi": notasi})
    return out


def rows_from_a(ss_rows: list[dict], d: date, s: dict) -> list[dict]:
    out, seen = [], set()
    for r in ss_rows:
        kode = str(r.get("kode") or "").strip().upper()
        if not KODE.match(kode) or kode in seen:
            continue
        seen.add(kode)
        vol, op = _num(r.get("volume")), _num(r.get("open"))
        traded = bool(vol) and bool(op)
        last = (s.get("listed") or {}).get(kode)
        listed = last[1] if last and (d - date.fromisoformat(last[0])).days <= 15 else None
        status, notasi = _status(s, d, kode)
        out.append({"tanggal": d.isoformat(), "kode": kode, "open": op if traded else None,
                    "high": _num(r.get("high")) if traded else None, "low": _num(r.get("low")) if traded else None,
                    "close": _num(r.get("close")) or _num(r.get("previous")), "volume": vol or 0,
                    "value": _num(r.get("value")) or 0, "saham_tercatat": listed, "status": status, "notasi": notasi})
    return out


def validate(rows: list[dict], s: dict, d: date) -> list[str]:
    msgs, lim = [], cfg.CFG["validasi"]["saham_tercatat_maks_ubah_persen"]
    aksi = {(a["kode"], a["tanggal_efektif"]) for a in (s.get("aksi") or {}).get("rows", [])}
    for r in rows:
        k = r["kode"]
        if not r["close"] or r["close"] <= 0:
            msgs.append(f"{k}: close tidak valid")
        if r["open"] is not None and r["high"] is not None and r["low"] is not None:
            if not (r["low"] <= r["open"] <= r["high"] and r["low"] <= r["close"] <= r["high"]):
                msgs.append(f"{k}: urutan low/open/close/high tidak wajar")
        last = (s.get("listed") or {}).get(k)
        if last and r["saham_tercatat"] and last[0] < d.isoformat():
            ch = abs(r["saham_tercatat"] / last[1] - 1) * 100 if last[1] else 0
            had_ca = any(kk == k and last[0] < t <= d.isoformat() for kk, t in aksi)
            if ch > lim and not had_ca:
                msgs.append(f"{k}: saham tercatat berubah {ch:.2f}% tanpa aksi korporasi tercatat")
    return msgs


def write_b(w, s: dict, d: date, resp: dict, raw: bytes) -> str:
    key = d.isoformat()
    if not (resp.get("data") or []):
        s["harga"][key] = {"status": "libur", "at": cfg.now_wib().isoformat(timespec="seconds")}
        return "libur"
    rows = rows_from_b(resp, d, s)
    issues = validate(rows, s, d)
    for m in issues[:50]:
        st.masalah(s, "harga_harian", key, m)
    w.dataset(cfg.FOLDERS["harga_harian"], f"saham_{key}", rows, COLS,
              meta={"sumber": "Ringkasan Saham idx.co.id (Bot B)", "baris": len(rows), "masalah_validasi": len(issues)},
              raw=raw, raw_name=f"saham_{key}.json")
    for r in rows:
        if r["saham_tercatat"]:
            prev = s["listed"].get(r["kode"])
            if not prev or prev[0] <= key:
                s["listed"][r["kode"]] = [key, r["saham_tercatat"]]
    s["harga"][key] = {"status": "ok", "rows": len(rows), "sumber": "B", "masalah": len(issues),
                       "at": cfg.now_wib().isoformat(timespec="seconds")}
    return "ok"


def fallback_from_a(w, s: dict, d: date, ss_rows: list[dict]):
    key = d.isoformat()
    rows = rows_from_a(ss_rows, d, s)
    missing = sum(1 for r in rows if r["saham_tercatat"] is None)
    w.dataset(cfg.FOLDERS["harga_harian"], f"saham_{key}", rows, COLS,
              meta={"sumber": "CADANGAN: Stock Summary idxdata3 (Bot A); saham_tercatat = nilai terakhir Bot B",
                    "baris": len(rows), "saham_tercatat_kosong": missing})
    s["harga"][key] = {"status": "cadangan_A", "rows": len(rows), "sumber": "A",
                       "catatan": f"{missing} emiten tanpa saham_tercatat",
                       "at": cfg.now_wib().isoformat(timespec="seconds")}
    st.masalah(s, "harga_harian", key, f"dibuat dari cadangan Bot A ({missing} emiten tanpa saham_tercatat); "
                                       f"akan diganti otomatis bila data Ringkasan Saham hari itu masuk")


def write_indeks(w, s: dict, d: date, resp: dict, raw: bytes) -> str:
    key = d.isoformat()
    data = resp.get("data") or []
    if not data:
        s["indeks"][key] = {"status": "libur", "at": cfg.now_wib().isoformat(timespec="seconds")}
        return "libur"
    rows, seen = [], set()
    for r in data:
        code = str(r.get("IndexCode") or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        rows.append({"tanggal": key, "kode_indeks": code, "close": _num(r.get("Close")), "open": None,
                     "high": _num(r.get("Highest")), "low": _num(r.get("Lowest"))})
    ok = any(r["kode_indeks"] == "COMPOSITE" and r["close"] for r in rows)
    if not ok:
        st.masalah(s, "indeks_harian", key, "COMPOSITE (IHSG) tidak ada")
    w.dataset(cfg.FOLDERS["harga_harian"], f"indeks_{key}", rows, IDX_COLS,
              meta={"sumber": "Ringkasan Indeks idx.co.id (Bot B)", "baris": len(rows)},
              raw=raw, raw_name=f"indeks_{key}.json")
    s["indeks"][key] = {"status": "ok" if ok else "masalah", "rows": len(rows),
                        "at": cfg.now_wib().isoformat(timespec="seconds")}
    return "ok"


def last_trading_day(today: date) -> date:
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def dumps(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")
