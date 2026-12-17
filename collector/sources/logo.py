"""Bot E: kandidat logo emiten universe (watchlist) -> disetujui pengguna di spreadsheet -> KODE.png.

Sumber kandidat HANYA dokumen kita sendiri di Drive: folder Emiten/KODE/Dokumen Pendukung (+ Arsip) milik bot laporan
keuangan. Urutan: annual report terbaru, lalu paparan publik/presentasi. Gambar di halaman-halaman awal diambil,
diubah ke PNG dengan latar putih dibuat transparan, disimpan sebagai k1/k2/k3.
Semua kandidat disimpan di "Logo Emiten/_Kandidat". Spreadsheet "Pilih Logo Emiten" (di folder Logo Emiten):
isi kolom `pilih` dengan k1 / k2 / k3 -> collector menyalinnya menjadi "Logo Emiten/KODE.png".
"""
from __future__ import annotations

import base64
import csv
import io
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


def sheet_rows(drive, s: dict, uni) -> list[list]:
    kand = drive.folder(KAND, parent_id=cfg.FOLDERS["logo_emiten"])
    links = {f["name"]: f.get("link") for f in drive.list(kand) if not f.get("is_folder")}
    rows = [["kode", "nama", "kandidat_k1", "ukuran_k1", "kandidat_k2", "ukuran_k2", "kandidat_k3", "ukuran_k3",
             "pilih", "terpasang", "catatan"]]
    hl = lambda n, label: f'=HYPERLINK("{links[n]}","{label}")' if links.get(n) else ""
    for k, nama in uni:
        kd = (s["logo"].get("kandidat") or {}).get(k) or {}
        row = [k, nama]
        for c in ("k1", "k2", "k3"):
            row += [hl(f"{k}_{c}.png", "lihat"), kd.get(c, "")]
        rows.append(row + ["", (s["logo"].get("disalin") or {}).get(k, ""), kd.get("catatan", "")])
    return rows


def apply_choices(drive, s: dict) -> list[str]:
    data = drive.sheet_read(cfg.FOLDERS["logo_emiten"], SHEET, "Logo") or []
    if len(data) < 2:
        return []
    h = data[0]
    ki, pi = h.index("kode"), h.index("pilih")
    kand = drive.folder(KAND, parent_id=cfg.FOLDERS["logo_emiten"])
    done = []
    for r in data[1:]:
        k, p = str(r[ki]).strip().upper(), str(r[pi]).strip().lower()
        if p not in ("k1", "k2", "k3") or (s["logo"].get("disalin") or {}).get(k) == p:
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
                    kd[f"k{i}"] = f"{wd}x{ht}" + (" (kecil)" if wd < 600 else "")
                kd["catatan"] = ("dari " + "; ".join(dari)) if got else \
                    ("tidak ada gambar logo di dokumen" if docs else "annual report/pubex belum ada di folder Emiten")
                kd["ar_cek"] = cfg.now_wib().date().isoformat()
            except Exception as e:
                kd["catatan"] = f"gagal baca annual report: {str(e)[:80]}"
                kd["ar_cek"] = cfg.now_wib().date().isoformat()
            if len(w.files) >= 20:
                w.flush()
    w.flush()
    s["logo"]["at"] = cfg.now_wib().isoformat(timespec="seconds")
    drive.sheet_write(cfg.FOLDERS["logo_emiten"], SHEET, {"Logo": sheet_rows(drive, s, uni)},
                      keep_columns={"Logo": {"column": "pilih", "key": "kode"}})
    left = sum(1 for k, _ in uni if not ((s["logo"].get("kandidat") or {}).get(k) or {}).get("ar_cek"))
    st.log_run(s, "E-logo", "ok", f"{len(done)} logo dipasang, {scanned} annual report dipindai, sisa {left}")
    st.save(drive, s)
    monitor.update(drive, s)
    if done:
        discord.send("🖼️ **Logo dipasang**: " + ", ".join(done), "ok")
    print(f"Bot E: dipasang {done}, dipindai {scanned}, sisa {left}")
    return 0


if __name__ == "__main__":
    n = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--scan=")), 15)
    sys.exit(run(scan_ar=n))
