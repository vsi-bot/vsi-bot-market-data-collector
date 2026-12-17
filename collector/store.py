"""Penulisan dataset: CSV (sesuai spesifikasi) di folder utama, JSON di _JSON/, file asli di _Asli/."""
from __future__ import annotations

import csv
import io
import json
import math
from datetime import date, datetime

from collector import config as cfg


def fmt(v):
    """Angka tanpa pemisah ribuan, titik desimal; None/NaN -> kosong (bukan 0 atau '-')."""
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return ""
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.6f}".rstrip("0").rstrip(".")
    if isinstance(v, (date, datetime)):
        return v.strftime("%Y-%m-%d")
    return str(v).strip()


def to_csv(rows: list[dict], columns: list[str]) -> bytes:
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([fmt(r.get(c)) for c in columns])
    return b.getvalue().encode("utf-8")


def to_json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=1, default=fmt).encode("utf-8")


class Writer:
    """Kumpulkan file lalu kirim sekaligus (lebih cepat lewat jembatan)."""

    def __init__(self, drive):
        self.drive = drive
        self.files: list[dict] = []
        self._sub: dict[tuple, str] = {}

    def sub(self, folder_id: str, name: str) -> str:
        k = (folder_id, name)
        if k not in self._sub:
            self._sub[k] = self.drive.folder(name, parent_id=folder_id)
        return self._sub[k]

    def dataset(self, folder_id: str, base: str, rows: list[dict], columns: list[str], meta: dict | None = None,
                raw: bytes | None = None, raw_name: str | None = None, mode: str = "replace"):
        """base = nama tanpa ekstensi, mis. 'saham_2026-12-16' -> .csv, _JSON/.json, _Asli/<raw_name>."""
        self.files.append({"folder_id": folder_id, "name": f"{base}.csv", "data": to_csv(rows, columns),
                           "mime": "text/csv", "mode": mode})
        js = {"dataset": base, "dibuat": cfg.now_wib().isoformat(timespec="seconds"), **(meta or {}),
              "kolom": columns, "data": [{c: r.get(c) for c in columns} for r in rows]}
        self.files.append({"folder_id": self.sub(folder_id, cfg.DRIVE["subfolder_json"]), "name": f"{base}.json",
                           "data": to_json(js), "mime": "application/json", "mode": mode})
        if raw is not None:
            self.files.append({"folder_id": self.sub(folder_id, cfg.DRIVE["subfolder_asli"]),
                               "name": raw_name or f"{base}.raw", "data": raw,
                               "mime": "application/octet-stream", "mode": mode})

    def raw(self, folder_id: str, name: str, data: bytes, mime="application/octet-stream", mode="replace"):
        self.files.append({"folder_id": folder_id, "name": name, "data": data, "mime": mime, "mode": mode})

    def flush(self) -> list[dict]:
        if not self.files:
            return []
        res = self.drive.write_many(self.files)
        self.files = []
        return res
