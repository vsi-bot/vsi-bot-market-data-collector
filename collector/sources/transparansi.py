"""Bot C (transparency.idx.co.id, lewat bookmarklet): free float, kepemilikan >=1%, notasi khusus, suspensi."""
from __future__ import annotations

import calendar
import re
from collections import defaultdict
from datetime import date

from collector import config as cfg
from collector import state as st

FF_COLS = ["tanggal_data", "kode", "free_float_persen", "jumlah_pemegang_saham", "saham_treasuri"]
KP_COLS = ["tanggal_data", "kode", "pemegang", "jumlah_saham", "persen"]
KODE = re.compile(r"^[A-Z]{4}$")


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _period_date(p) -> str | None:
    p = str(p or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", p)
    if m:
        return m.group(0)
    m = re.match(r"^(\d{4})-?(\d{2})$", p)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        return date(y, mo, calendar.monthrange(y, mo)[1]).isoformat()
    return None


def _items(resp):
    if isinstance(resp, dict) and "status" in resp and isinstance(resp.get("data"), (dict, list)):
        resp = resp["data"]                                  # bentuk {status, message, data: {...}}
    if isinstance(resp, list):
        return resp
    for k in ("items", "data", "Results", "results", "Data"):
        if isinstance(resp.get(k), list):
            return resp[k]
    return []


def write_free_float(w, s: dict, resp, raw: bytes) -> str | None:
    rows, issues = [], []
    for r in _items(resp):
        k = str(r.get("ticker") or "").strip().upper()
        d = _period_date(r.get("period"))
        if not KODE.match(k) or not d:
            continue
        ratio = _num(r.get("freeFloatRatio"))
        pct = round(ratio * 100, 4) if ratio is not None and ratio <= 1.0001 else ratio
        if pct is not None and not 0 <= pct <= 100:
            issues.append(f"{k}: free float {pct} di luar 0–100")
        rows.append({"tanggal_data": d, "kode": k, "free_float_persen": pct,
                     "jumlah_pemegang_saham": _num(r.get("shareholderCount")), "saham_treasuri": None})
    if not rows:
        return None
    ym = max(r["tanggal_data"] for r in rows)[:7]
    for m in issues:
        st.masalah(s, "pemegang_saham", ym, m)
    w.dataset(cfg.FOLDERS["pemegang_saham"], f"free_float_{ym}", rows, FF_COLS,
              meta={"sumber": "transparency.idx.co.id /api/public/free-floats",
                    "catatan": "saham_treasuri tidak tersedia dari sumber ini (dikosongkan)", "baris": len(rows)},
              raw=raw, raw_name=f"free_float_{ym}.json")
    s["free_float"][ym] = {"rows": len(rows), "tanggal_data": max(r["tanggal_data"] for r in rows),
                           "at": cfg.now_wib().isoformat(timespec="seconds")}
    return ym


def write_kepemilikan(w, s: dict, tanggal: str, pages: list, raw: bytes) -> int:
    rows, seen = [], set()
    total = None
    for resp in pages:
        if "status" in resp and isinstance(resp.get("data"), dict):
            resp = resp["data"]
        total = resp.get("total", total)
        for r in _items(resp):
            k = str(r.get("shareCode") or "").strip().upper()
            if not KODE.match(k):
                continue
            row = {"tanggal_data": str(r.get("date") or tanggal)[:10], "kode": k,
                   "pemegang": re.sub(r"\s+", " ", str(r.get("investorName") or "")).strip() or None,
                   "jumlah_saham": _num(r.get("totalHoldingShares")), "persen": _num(r.get("percentage"))}
            key = (row["kode"], row["pemegang"], row["jumlah_saham"])
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    if total and len(rows) < int(total) * 0.98:
        raise RuntimeError(f"kepemilikan {tanggal} belum lengkap: {len(rows)} dari {total} baris (klik lagi di bookmarklet)")
    ym = tanggal[:7]
    per = defaultdict(float)
    for r in rows:
        per[r["kode"]] += r["persen"] or 0
    for k, v in per.items():
        if v > 100.01:
            st.masalah(s, "pemegang_saham", ym, f"{k}: total persen kepemilikan {v:.2f}% > 100")
    rows.sort(key=lambda r: (r["kode"], -(r["persen"] or 0)))
    w.dataset(cfg.FOLDERS["pemegang_saham"], f"kepemilikan_{ym}", rows, KP_COLS,
              meta={"sumber": "transparency.idx.co.id /api/public/investors", "tanggal_data": tanggal,
                    "baris": len(rows), "total_sumber": total},
              raw=raw, raw_name=f"kepemilikan_{ym}.json.gz")
    s["kepemilikan"][ym] = {"rows": len(rows), "tanggal_data": tanggal, "at": cfg.now_wib().isoformat(timespec="seconds")}
    return len(rows)


def ingest_notasi(s: dict, tanggal: str, resp):
    items = {}
    for r in _items(resp):
        k = str(r.get("EmitenCode") or r.get("emitenCode") or "").strip().upper()
        n = str(r.get("Notation") or r.get("notation") or "").strip()
        if KODE.match(k) and n:
            items[k] = n
    s["notasi"] = {"date": tanggal, "items": items, "at": cfg.now_wib().isoformat(timespec="seconds")}
    return len(items)

