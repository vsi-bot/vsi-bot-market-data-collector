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
    return s


def save(drive, s: dict):
    s["masalah"] = s["masalah"][-500:]
    s["runs"] = s["runs"][-300:]
    drive.write_many([{"folder_id": _sys(drive), "name": NAME, "data": to_json(s), "mime": "application/json"}])


def log_run(s: dict, bot: str, status: str, catatan: str = ""):
    s["runs"].append({"waktu": cfg.now_wib().isoformat(timespec="seconds"), "bot": bot, "status": status,
                      "catatan": catatan[:500]})


def masalah(s: dict, dataset: str, kunci: str, pesan: str):
    s["masalah"].append({"waktu": cfg.now_wib().isoformat(timespec="seconds"), "dataset": dataset, "kunci": kunci,
                         "pesan": pesan[:300]})
