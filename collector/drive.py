"""Akses Drive lewat jembatan Apps Script terbatas (CollectorBridge.gs), atau folder lokal untuk uji offline."""
from __future__ import annotations

import base64
import json
import shutil
import time
from pathlib import Path

from collector import config as cfg


class BridgeDrive:
    def __init__(self, url: str, key: str):
        import requests
        if not url or not key:
            raise RuntimeError("COLLECTOR_BRIDGE_URL / COLLECTOR_BRIDGE_KEY belum diisi di GitHub Secrets")
        self.http = requests.Session()
        self.url, self.key = url, key
        self._folders: dict[tuple, str] = {}

    def _call(self, action: str, **params):
        if "key" in params or "action" in params:      # "key" = kata sandi jembatan; jangan sampai tertimpa parameter
            raise ValueError(f"parameter '{action}' tidak boleh bernama key/action")
        last = None
        for i in range(5):
            try:
                r = self.http.post(self.url, json={"key": self.key, "action": action, **params}, timeout=360)
                if r.status_code >= 500 or r.status_code == 429:
                    raise RuntimeError(f"HTTP {r.status_code}")
                data = r.json()
            except Exception as e:                       # Apps Script sibuk: coba lagi dengan jeda
                last = e
                time.sleep(2 ** i)
                continue
            if not data.get("ok"):
                raise RuntimeError(f"Jembatan menolak '{action}': {data.get('error')}")
            return data.get("result")
        raise RuntimeError(f"Jembatan tidak merespons ({action}): {last}")

    def ping(self):
        return self._call("ping")

    def list(self, folder_id: str) -> list[dict]:
        return self._call("list", folder_id=folder_id) or []

    def find(self, folder_id: str, name: str) -> dict | None:
        return self._call("find", folder_id=folder_id, name=name)

    def folder(self, path: str, parent_id: str | None = None, create: bool = True) -> str | None:
        k = (parent_id, path)
        if k not in self._folders:
            fid = self._call("folder", path=path, parent_id=parent_id, create=create)
            if not fid:
                return None
            self._folders[k] = fid
        return self._folders[k]

    def read(self, file_id: str) -> bytes:
        return base64.b64decode(self._call("read", file_id=file_id)["data"])

    def write_many(self, files: list[dict]) -> list[dict]:
        """files: [{folder_id, name, data(bytes), mime, mode}] -> dikirim per kelompok <= ~8 MB."""
        out, batch, size = [], [], 0
        for f in files:
            enc = base64.b64encode(f["data"]).decode()
            if batch and (size + len(enc) > 8_000_000 or len(batch) >= 40):
                out += self._call("write_many", files=batch)
                batch, size = [], 0
            batch.append({"folder_id": f["folder_id"], "name": f["name"], "data": enc,
                          "mime": f.get("mime", "application/octet-stream"), "mode": f.get("mode", "replace")})
            size += len(enc)
        if batch:
            out += self._call("write_many", files=batch)
        return out

    def move(self, file_id: str, to_folder_id: str):
        return self._call("move", file_id=file_id, to_folder_id=to_folder_id)

    def copy(self, file_id: str, to_folder_id: str, name: str):
        return self._call("copy", file_id=file_id, to_folder_id=to_folder_id, name=name)

    def sheet_write(self, parent_id: str, name: str, tabs: dict, keep_columns: dict | None = None) -> dict:
        return self._call("sheet_write", parent_id=parent_id, name=name, tabs=tabs, keep_columns=keep_columns or {})

    def sheet_read(self, parent_id: str, name: str, tab: str):
        return self._call("sheet_read", parent_id=parent_id, name=name, tab=tab)

    def sheet_upsert(self, parent_id: str, name: str, tab: str, key: str, header: list, rows: list[dict],
                     images: list[dict] | None = None, layout: dict | None = None) -> dict:
        return self._call("sheet_upsert", parent_id=parent_id, name=name, tab=tab, key_col=key, header=header,
                          rows=rows, images=images or [], layout=layout or {})


class LocalDrive:
    """Pengganti Drive untuk uji offline: setiap ID folder = subfolder lokal; nama file = nama file."""

    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _p(self, fid: str) -> Path:
        p = self.root / fid
        p.mkdir(parents=True, exist_ok=True)
        return p

    def ping(self):
        return {"root": cfg.DRIVE["root_id"], "read_roots": 1}

    def list(self, folder_id):
        p = self._p(folder_id)
        return [{"id": str((p / c.name).relative_to(self.root)), "name": c.name, "is_folder": c.is_dir(),
                 "size": c.stat().st_size if c.is_file() else 0, "link": f"file://{p / c.name}", "md5": None}
                for c in sorted(p.iterdir())]

    def find(self, folder_id, name):
        f = self._p(folder_id) / name
        return {"id": str(f.relative_to(self.root)), "name": name, "link": f"file://{f}"} if f.exists() else None

    def folder(self, path, parent_id=None, create=True):
        base = parent_id or cfg.DRIVE["root_id"]
        p = self.root / base / path
        if not p.exists() and not create:
            return None
        p.mkdir(parents=True, exist_ok=True)
        return str(p.relative_to(self.root))

    def read(self, file_id):
        return (self.root / file_id).read_bytes()

    def write_many(self, files):
        out = []
        for f in files:
            t = self._p(f["folder_id"]) / f["name"]
            if t.exists() and f.get("mode") == "create_only":
                out.append({"name": f["name"], "status": "sudah_ada", "link": f"file://{t}"})
                continue
            st = "diperbarui" if t.exists() else "dibuat"
            t.write_bytes(f["data"])
            out.append({"name": f["name"], "id": str(t.relative_to(self.root)), "status": st, "link": f"file://{t}"})
        return out

    def move(self, file_id, to_folder_id):
        src = self.root / file_id
        shutil.move(str(src), str(self._p(to_folder_id) / src.name))
        return True

    def copy(self, file_id, to_folder_id, name):
        shutil.copy(self.root / file_id, self._p(to_folder_id) / name)
        return name

    def sheet_write(self, parent_id, name, tabs, keep_columns=None):
        p = self._p(parent_id) / f"{name}.json"
        old = json.loads(p.read_text()) if p.exists() else {}
        for tab, spec in (keep_columns or {}).items():          # tiru perilaku jembatan: kolom isian dipertahankan
            rows = old.get(tab) or []
            if not rows:
                continue
            h = rows[0]
            if spec["column"] in h and spec["key"] in h:
                ci, ki = h.index(spec["column"]), h.index(spec["key"])
                saved = {r[ki]: r[ci] for r in rows[1:] if len(r) > ci and r[ci] != ""}
                nh = tabs[tab][0]
                nci, nki = nh.index(spec["column"]), nh.index(spec["key"])
                for r in tabs[tab][1:]:
                    if r[nci] == "" and r[nki] in saved:
                        r[nci] = saved[r[nki]]
        old.update(tabs)
        p.write_text(json.dumps(old, ensure_ascii=False, indent=1))
        return {"id": str(p.relative_to(self.root)), "url": f"file://{p}"}

    def sheet_read(self, parent_id, name, tab):
        p = self._p(parent_id) / f"{name}.json"
        return json.loads(p.read_text()).get(tab) if p.exists() else None

    def sheet_upsert(self, parent_id, name, tab, key, header, rows, images=None, layout=None):
        p = self._p(parent_id) / f"{name}.json"
        book = json.loads(p.read_text()) if p.exists() else {}
        grid = book.get(tab) or []
        keep = {}
        if not grid or grid[0][:len(header)] != header:              # tata letak baru: isian dropdown dipertahankan
            dd = (layout or {}).get("dropdown", {}).get("column")
            if grid and dd in grid[0] and key in grid[0]:
                ci, ki = grid[0].index(dd), grid[0].index(key)
                keep = {r[ki]: r[ci] for r in grid[1:] if r[ci] != ""}
            grid = [list(header)]
            rows = [{**({dd: keep[r[key]]} if r[key] in keep else {}), **r} for r in rows]
        ki = header.index(key)
        at = {r[ki]: i for i, r in enumerate(grid) if i}
        for r in rows:
            if r[key] not in at:
                grid.append([""] * len(header))
                at[r[key]] = len(grid) - 1
                grid[at[r[key]]][ki] = r[key]
            for c, v in r.items():
                if c in header and c != key:
                    grid[at[r[key]]][header.index(c)] = v
        for im in images or []:
            if im["key"] in at and im["column"] in header:
                grid[at[im["key"]]][header.index(im["column"])] = "[gambar]" if im.get("b64") else ""
        book[tab] = grid
        p.write_text(json.dumps(book, ensure_ascii=False, indent=1))
        return {"id": str(p.relative_to(self.root)), "rows": len(grid) - 1}


def get_drive():
    if cfg.LOCAL_DRIVE:
        return LocalDrive(cfg.LOCAL_DRIVE)
    return BridgeDrive(cfg.BRIDGE_URL, cfg.BRIDGE_KEY)
