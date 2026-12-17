"""Bot E: kandidat logo emiten universe (watchlist) -> disetujui pengguna di spreadsheet -> KODE.png.

Sumber kandidat HANYA dokumen kita sendiri di Drive: folder Emiten/KODE/Dokumen Pendukung (+ Arsip) milik bot laporan
keuangan. Urutan: annual report terbaru, lalu paparan publik/presentasi. Gambar di halaman-halaman awal diambil,
diubah ke PNG dengan latar putih dibuat transparan, disimpan sebagai k1/k2/k3.
Semua kandidat disimpan di "Logo Emiten/_Kandidat". Spreadsheet "Pilih Logo Emiten" (di folder Logo Emiten):
pilih k1 / k2 / k3 / tidak ada di kolom `pilih` (dropdown); gambar kandidat tampil langsung di sel -> collector menyalinnya menjadi "Logo Emiten/KODE.png".
"""
from __future__ import annotations

import base64
import csv
import io
import json
import re
import sys

from collector import config as cfg
from collector import discord, monitor, state as st
from collector.drive import get_drive
from collector.store import Writer

SHEET = "Pilih Logo Emiten"
KAND = "_Kandidat"
AR_RE = re.compile(r"annual\s*report|laporan\s*tahunan|\bAR\s?20\d\d", re.I)
MAX_PDF = 25 * 1024 * 1024          # batas aman respons jembatan Apps Script


def universe() -> list[tuple[str, str]]:
    import requests
    r = requests.get(cfg.CFG["watchlist_url"], timeout=60)
    r.raise_for_status()
    out = []
    for row in csv.DictReader(io.StringIO(r.text)):
        k = (row.get("ticker") or "").strip().upper()
        if re.match(r"^[A-Z]{4}$", k):
            out.append((k, (row.get("nama") or "").strip()))
    return out


def to_png(data: bytes, transparent_white=True) -> tuple[bytes, int, int]:
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    if transparent_white:
        px = im.getdata()
        im.putdata([(r, g, b, 0) if r > 245 and g > 245 and b > 245 else (r, g, b, a) for r, g, b, a in px])
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue(), im.width, im.height


def ar_candidates(pdf: bytes, max_pages=4, keep=3) -> list[tuple[bytes, int, int]]:
    import fitz
    doc = fitz.open(stream=pdf, filetype="pdf")
    found = []
    for pno in range(min(max_pages, doc.page_count)):
        page = doc[pno]
        parea = page.rect.width * page.rect.height
        for info in page.get_image_info(xrefs=True):
            x = info.get("xref")
            if not x:
                continue
            bb = fitz.Rect(info["bbox"])
            if bb.width * bb.height > 0.35 * parea or bb.width < 40:      # foto sampul / ikon kecil dilewati
                continue
            ratio = info["width"] / max(info["height"], 1)
            if not 0.4 <= ratio <= 6 or info["width"] < 200:
                continue
            try:
                pix = fitz.Pixmap(doc, x)
                if pix.n - pix.alpha >= 4:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                img = pix.tobytes("png")
            except Exception:
                continue
            # posisi atas halaman & ukuran sedang = kemungkinan logo
            score = (1 - bb.y0 / page.rect.height) + min(info["width"], 1500) / 1500 - pno * 0.3
            found.append((score, img))
    found.sort(key=lambda t: -t[0])
    out, seen = [], set()
    for _, img in found:
        h = hash(img)
        if h in seen:
            continue
        seen.add(h)
        out.append(to_png(img))
        if len(out) >= keep:
            break
    return out


DOC_RE = re.compile(r"paparan|public\s*expose|pubex|presentasi|presentation|company\s*profile", re.I)


def source_docs(drive, emiten_root: str, kode: str) -> list[dict]:
    """PDF di Emiten/KODE/Dokumen Pendukung (+ Arsip): annual report terbaru dulu, lalu pubex/presentasi."""
    k = drive.find(emiten_root, kode)
    if not k:
        return []
    dp = drive.find(k["id"], "Dokumen Pendukung")
    if not dp:
        return []
    files = []
    for f in drive.list(dp["id"]):
        if f.get("is_folder") and f["name"] == "Arsip":
            files += drive.list(f["id"])
        elif not f.get("is_folder"):
            files.append(f)
    pdfs = [f for f in files if f["name"].lower().endswith(".pdf") and 0 < f.get("size", 1) <= MAX_PDF]
    yr = lambda f: max([int(y) for y in re.findall(r"20\d\d", f["name"])] or [0])
    key = lambda f: (yr(f), f.get("modified") or "")
    ar = sorted([f for f in pdfs if AR_RE.search(f["name"])], key=key, reverse=True)
    lain = sorted([f for f in pdfs if not AR_RE.search(f["name"]) and DOC_RE.search(f["name"])], key=key, reverse=True)
    return ar[:1] + lain[:2]


LAYOUT_VER = 2
HEADER = ["kode", "nama", "k1", "k2", "k3", "pilih", "terpasang", "ukuran (lebar x tinggi px)", "sumber dokumen"]
PILIHAN = ["k1", "k2", "k3", "tidak ada"]
LAYOUT = {"row_height": 92, "col_widths": {"kode": 70, "nama": 230, "k1": 210, "k2": 210, "k3": 210, "pilih": 90,
                                           "terpasang": 130, "ukuran (lebar x tinggi px)": 170, "sumber dokumen": 320},
          "dropdown": {"column": "pilih", "values": PILIHAN}, "done_column": "terpasang",
          "wrap": ["nama", "ukuran (lebar x tinggi px)", "sumber dokumen"]}


def thumb(png: bytes, max_w=240, max_h=110) -> str:
    """Gambar kecil untuk ditampilkan di sel spreadsheet (PNG, base64)."""
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    im.thumbnail((max_w, max_h))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def row_for(s: dict, k: str, nama: str) -> dict:
    kd = (s["logo"].get("kandidat") or {}).get(k) or {}
    dis = (s["logo"].get("disalin") or {}).get(k)
    ukuran = "; ".join(f"{c}: {kd[c]}" for c in ("k1", "k2", "k3") if kd.get(c))
    if not kd.get("ar_cek"):
        ukuran = "menunggu pemindaian"
    return {"kode": k, "nama": nama, "terpasang": (f"✅ {dis}" if dis and dis != "tidak ada" else ("— tanpa logo" if dis else "")),
            "ukuran (lebar x tinggi px)": ukuran, "sumber dokumen": kd.get("catatan", "")}


def update_sheet(drive, s: dict, uni, new_pngs: dict) -> None:
    """Tulis/ perbarui spreadsheet pemilihan. new_pngs: {(kode, 'k1'): bytes} kandidat yang baru dibuat run ini."""
    lg = s["logo"]
    if lg.get("layout") != LAYOUT_VER:
        lg["layout"], lg["thumb"], lg["sig"] = LAYOUT_VER, {}, {}
    lg.setdefault("thumb", {})
    lg.setdefault("sig", {})
    rows = []
    for k, nama in uni:
        r = row_for(s, k, nama)
        sig = json.dumps(r, sort_keys=True, ensure_ascii=False)
        if lg["sig"].get(k) != sig:
            rows.append(r)
            lg["sig"][k] = sig
    images, kand = [], None
    for k, _ in uni:
        kd = (lg.get("kandidat") or {}).get(k) or {}
        for c in ("k1", "k2", "k3"):
            if not kd.get(c) or (lg["thumb"].get(k) or {}).get(c):
                continue
            png = new_pngs.get((k, c))
            if png is None:
                kand = kand or drive.folder(KAND, parent_id=cfg.FOLDERS["logo_emiten"])
                f = drive.find(kand, f"{k}_{c}.png")
                png = drive.read(f["id"]) if f else None
            if png:
                images.append({"key": k, "column": c, "b64": thumb(png), "_c": c})
    first = True
    for i in range(0, max(len(images), 1), 40):                       # dikirim bertahap agar ringan
        batch = images[i:i + 40]
        if not batch and not first:
            break
        drive.sheet_upsert(cfg.FOLDERS["logo_emiten"], SHEET, "Logo", "kode", HEADER, rows if first else [],
                           [{k: v for k, v in im.items() if k != "_c"} for im in batch], LAYOUT)
        for im in batch:
            lg["thumb"].setdefault(im["key"], {})[im["_c"]] = True
        first = False


def apply_choices(drive, s: dict) -> list[str]:
    data = drive.sheet_read(cfg.FOLDERS["logo_emiten"], SHEET, "Logo") or []
    if len(data) < 2 or "pilih" not in data[0]:
        return []
    h = data[0]
    ki, pi = h.index("kode"), h.index("pilih")
    kand = drive.folder(KAND, parent_id=cfg.FOLDERS["logo_emiten"])
    done = []
    for r in data[1:]:
        k, p = str(r[ki]).strip().upper(), str(r[pi]).strip().lower()
        if p not in PILIHAN or (s["logo"].get("disalin") or {}).get(k) == p:
            continue
        if p == "tidak ada":
            s["logo"].setdefault("disalin", {})[k] = p
            done.append(f"{k} (tanpa logo)")
            continue
        f = drive.find(kand, f"{k}_{p}.png")
        if not f:
            continue
        drive.copy(f["id"], cfg.FOLDERS["logo_emiten"], f"{k}.png")
        s["logo"].setdefault("disalin", {})[k] = p
        done.append(f"{k} ({p})")
    return done


def run(scan_ar: int = 15) -> int:
    drive = get_drive()
    s = st.load(drive)
    uni = universe()
    w = Writer(drive)
    kand = w.sub(cfg.FOLDERS["logo_emiten"], KAND)
    new_pngs = {}
    # 1) salin pilihan pengguna dulu
    done = apply_choices(drive, s)
    # 2) kandidat dari annual report (bertahap, maks scan_ar emiten per run)
    emiten_root = (cfg.CFG.get("bot_e") or {}).get("emiten_folder_id")
    scanned = 0
    if emiten_root:
        for k, _ in uni:
            kd = s["logo"].setdefault("kandidat", {}).setdefault(k, {})
            if kd.get("ar_cek") or scanned >= scan_ar:
                continue
            scanned += 1
            try:
                docs = source_docs(drive, emiten_root, k)
                got, dari = [], []
                for f in docs:
                    if len(got) >= 3:
                        break
                    c = ar_candidates(drive.read(f["id"]), keep=3 - len(got))
                    if c:
                        got += c
                        dari.append(f["name"])
                for i, (png, wd, ht) in enumerate(got, 1):
                    w.raw(kand, f"{k}_k{i}.png", png, "image/png")
                    new_pngs[(k, f"k{i}")] = png
                    kd[f"k{i}"] = f"{wd}x{ht}" + (" (kecil)" if wd < 600 else "")
                kd["catatan"] = ("dari " + "; ".join(dari)) if got else \
                    ("tidak ada gambar logo di dokumen" if docs else "annual report/pubex belum ada di folder Emiten")
                kd["ar_cek"] = cfg.now_wib().date().isoformat()
                (s["logo"].get("thumb") or {}).pop(k, None)               # kandidat baru -> gambar di sheet diperbarui
            except Exception as e:
                kd["catatan"] = f"gagal baca annual report: {str(e)[:80]}"
                kd["ar_cek"] = cfg.now_wib().date().isoformat()
            if len(w.files) >= 20:
                w.flush()
    w.flush()
    s["logo"]["at"] = cfg.now_wib().isoformat(timespec="seconds")
    update_sheet(drive, s, uni, new_pngs)
    left = sum(1 for k, _ in uni if not ((s["logo"].get("kandidat") or {}).get(k) or {}).get("ar_cek"))
    st.log_run(s, "E-logo", "ok", f"{len(done)} logo dipasang, {scanned} annual report dipindai, sisa {left}")
    st.save(drive, s, keys=["logo"])
    monitor.update(drive, s)
    if done:
        discord.send("🖼️ **Logo dipasang**: " + ", ".join(done), "ok")
    print(f"Bot E: dipasang {done}, dipindai {scanned}, sisa {left}")
    return 0


if __name__ == "__main__":
    n = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--scan=")), 15)
    sys.exit(run(scan_ar=n))
