"""Catatan kerja collector (state.json di _Collector) + log run, dipakai monitoring & pengingat Discord."""
from __future__ import annotations

import json

from collector import config as cfg
from collector.store import to_json

NAME = "state.json"


def _sys(drive):
    return drive.folder(cfg.DRIVE["sistem"])


def load(drive) -> dict:
    f = drive.find(_sys(drive), NAME)
    s = json.loads(drive.read(f["id"])) if f else {}
    s.setdefault("harga", {})          # tanggal -> {status, rows, sumber, at, catatan}
    s.setdefault("indeks", {})
    s.setdefault("stock_summary", {})
    s.setdefault("jisdor", {})         # {last_date, rows, at}
    s.setdefault("profil", {})
    s.setdefault("aksi", {})
    s.setdefault("kepemilikan", {})    # YYYY-MM -> {...}
    s.setdefault("free_float", {})
    s.setdefault("notasi", {})         # {date, items: {kode: notasi}}
    s.setdefault("listed", {})         # kode -> [tanggal, saham_tercatat] terakhir dari Bot B
    s.setdefault("logo", {})
    s.setdefault("masalah", [])        # temuan validasi (dibatasi 500 terakhir)
    s.setdefault("runs", [])           # log run (dibatasi 300 terakhir)
    s["_base"] = {"runs": len(s["runs"]), "masalah": len(s["masalah"])}
    return s


def save(drive, s: dict, keys: list[str] | None = None):
    """Simpan state. Dengan `keys`, state terbaru di Drive dibaca ulang dan hanya kunci itu (plus log baru) yang
    ditimpa -> aman bila dua bot berjalan bersamaan (mis. JISDOR saat Inbox sedang diproses)."""
    base = s.get("_base") or {"runs": 0, "masalah": 0}
    if keys is not None:
        fresh = load(drive)
        for k in keys:
            if k in s and k not in ("runs", "masalah"):
                fresh[k] = s[k]
        fresh["runs"] += s["runs"][base["runs"]:]
        fresh["masalah"] += s["masalah"][base["masalah"]:]
        out = fresh
    else:
        out = s
    out = {k: v for k, v in out.items() if k != "_base"}
    out["masalah"] = out["masalah"][-500:]
    out["runs"] = out["runs"][-300:]
    drive.write_many([{"folder_id": _sys(drive), "name": NAME, "data": to_json(out), "mime": "application/json"}])
    s["_base"] = {"runs": len(s["runs"]), "masalah": len(s["masalah"])}


def log_run(s: dict, bot: str, status: str, catatan: str = ""):
    s["runs"].append({"waktu": cfg.now_wib().isoformat(timespec="seconds"), "bot": bot, "status": status,
                      "catatan": catatan[:500]})


def masalah(s: dict, dataset: str, kunci: str, pesan: str):
    s["masalah"].append({"waktu": cfg.now_wib().isoformat(timespec="seconds"), "dataset": dataset, "kunci": kunci,
                         "pesan": pesan[:300]})
