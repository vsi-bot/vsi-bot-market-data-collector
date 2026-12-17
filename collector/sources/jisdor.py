"""Bot D: kurs JISDOR USD/IDR dari Bank Indonesia (otomatis, tiap hari kerja setelah 17.00 WIB).

Halaman BI berupa formulir SharePoint: ambil halaman -> isi tanggal -> kirim tombol "Unduh" -> file .xlsx.
Kolom file BI: NO | Tanggal ("1/4/2021 12:00:00 AM") | Kurs ("13.903,00").
Hasil: Kurs/jisdor.csv (tanggal, mata_uang, kurs), Kurs/_JSON/jisdor.json, Kurs/_Asli/jisdor_<tanggal>.xlsx
"""
from __future__ import annotations

import io
import re
import sys
from datetime import date, datetime
from html.parser import HTMLParser

from collector import config as cfg
from collector import discord, state as st
from collector.drive import get_drive
from collector.store import Writer

C = cfg.CFG["bot_d"]
COLS = ["tanggal", "mata_uang", "kurs"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


class _Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields, self.export, self.prefix = {}, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and a.get("name") and a.get("type") in ("hidden", "text", None):
            self.fields[a["name"]] = a.get("value") or ""
            if a["name"].endswith("$TextBoxFrom"):
                self.prefix = a["name"][: -len("TextBoxFrom")]
        if tag == "a" and "ButtonExport" in (a.get("href") or ""):
            m = re.search(r"__doPostBack\('([^']+)'", a["href"])
            if m:
                self.export = m.group(1)


def fetch_xlsx(d_from: date, d_to: date) -> bytes:
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "id-ID,id;q=0.9"})
    r = s.get(C["page"], timeout=60)
    r.raise_for_status()
    f = _Form()
    f.feed(r.text)
    if not (f.prefix and f.export):
        raise RuntimeError("formulir JISDOR di halaman BI tidak ditemukan (struktur halaman berubah?)")
    data = {k: v for k, v in f.fields.items() if not k.endswith("TextBoxSearchGlobalSM")}
    data[f.prefix + "TextBoxFrom"] = d_from.strftime("%d/%m/%Y")
    data[f.prefix + "TextBoxDateTo"] = d_to.strftime("%d/%m/%Y")
    data["__EVENTTARGET"], data["__EVENTARGUMENT"] = f.export, ""
    r = s.post(C["page"], data=data, timeout=120)
    r.raise_for_status()
    if not r.content.startswith(b"PK"):
        raise RuntimeError(f"BI tidak mengirim file Excel (content-type {r.headers.get('content-type')})")
    return r.content


def parse(xlsx: bytes) -> list[dict]:
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(xlsx), read_only=True, data_only=True).active
    out = {}
    for row in ws.iter_rows(values_only=True):
        cells = [c for c in row if c not in (None, "")]
        if len(cells) < 2:
            continue
        d = k = None
        for c in cells:
            if d is None:
                if isinstance(c, datetime):
                    d = c.date()
                    continue
                m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", str(c))      # format BI: bulan/hari/tahun
                if m:
                    d = date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
                    continue
            elif k is None:
                txt = str(c).strip()
                if isinstance(c, (int, float)):
                    k = float(c)
                elif re.match(r"^[\d.]+(,\d+)?$", txt):
                    k = float(txt.replace(".", "").replace(",", "."))
        if d and k and k > 1000:
            out[d] = {"tanggal": d.isoformat(), "mata_uang": "USD", "kurs": k}
    return [out[d] for d in sorted(out)]


def validate(rows: list[dict], s: dict) -> list[str]:
    lim = cfg.CFG["validasi"]["jisdor_maks_ubah_persen"]
    found = []
    for a, b in zip(rows, rows[1:]):
        ch = abs(b["kurs"] / a["kurs"] - 1) * 100
        if ch > lim:
            msg = f"JISDOR {b['tanggal']} berubah {ch:.1f}% dari {a['tanggal']} ({a['kurs']:,.0f} -> {b['kurs']:,.0f})"
            found.append(msg)
    return found


def existing_rows(drive) -> list[dict]:
    jd = drive.folder(cfg.DRIVE["subfolder_json"], parent_id=cfg.FOLDERS["kurs"], create=False)
    f = jd and drive.find(jd, "jisdor.json")
    if not f:
        return []
    import json
    return [r for r in json.loads(drive.read(f["id"])).get("data", []) if r.get("kurs")]


def run(force: bool = False, dari: str = "", sampai: str = "") -> int:
    """Default: seluruh riwayat sejak jisdor_mulai. Dengan rentang (dari/sampai, YYYY-MM-DD): hanya rentang itu
    diambil ulang lalu digabung dengan jisdor.csv yang sudah ada (tanggal lain tidak berubah)."""
    drive = get_drive()
    s = st.load(drive)
    today = cfg.now_wib().date()
    ranged = bool(dari or sampai)
    if not force and not ranged and s["jisdor"].get("last_date") == today.isoformat():
        print("JISDOR hari ini sudah tersimpan; tidak ada yang dikerjakan.")
        return 0
    start = date.fromisoformat(dari or cfg.CFG["riwayat"]["jisdor_mulai"])
    end = min(date.fromisoformat(sampai), today) if sampai else today
    try:
        raw = fetch_xlsx(start, end)
        rows = parse(raw)
        if ranged:
            merged = {r["tanggal"]: r for r in existing_rows(drive)}
            merged.update({r["tanggal"]: r for r in rows})
            rows = [merged[k] for k in sorted(merged)]
        if len(rows) < (1 if ranged else 100):
            raise RuntimeError(f"isi file JISDOR terlalu sedikit ({len(rows)} baris)")
    except Exception as e:
        st.log_run(s, "D-jisdor", "gagal", str(e))
        st.save(drive, s, keys=["jisdor"])
        if cfg.now_wib().hour >= 19:                       # percobaan terakhir hari ini
            discord.send(f"⛔ **Bot D (JISDOR)** gagal mengambil data dari BI: {e}", "error")
        print(f"GAGAL: {e}")
        return 1
    known = {d for d in s["jisdor"].get("validated", [])}
    new_issues = [m for m in validate(rows, s) if m not in known]
    for m in new_issues:
        st.masalah(s, "kurs", m.split()[1], m)
    s["jisdor"]["validated"] = list(known | set(new_issues))[-200:]
    w = Writer(drive)
    folder = cfg.FOLDERS["kurs"]
    w.dataset(folder, "jisdor", rows, COLS, meta={"sumber": "Bank Indonesia - JISDOR", "url": C["page"],
                                                 "mulai": rows[0]["tanggal"], "sampai": rows[-1]["tanggal"]},
              raw=raw, raw_name=f"jisdor_{start.isoformat()}_{end.isoformat()}.xlsx")
    w.flush()
    last = rows[-1]["tanggal"]
    s["jisdor"].update(last_date=last, rows=len(rows), at=cfg.now_wib().isoformat(timespec="seconds"))
    status = "lengkap" if last == today.isoformat() else "menunggu"
    st.log_run(s, "D-jisdor", status, f"{len(rows)} baris, terakhir {last}")
    st.save(drive, s, keys=["jisdor", "masalah"])
    for m in new_issues:
        discord.send(f"⚠️ **JISDOR**: {m}", "warn")
    print(f"JISDOR: {len(rows)} baris ({rows[0]['tanggal']} s.d. {last}); status {status}")
    if status == "menunggu" and cfg.now_wib().hour >= 19 and today.weekday() < 5:
        discord.send(f"ℹ️ JISDOR {today:%d %b %Y} belum terbit di BI sampai 19.00 WIB (libur atau terlambat). "
                     f"Data terakhir: {last}.", "info")
    return 0


if __name__ == "__main__":
    arg = lambda n: next((a.split("=", 1)[1] for a in sys.argv if a.startswith(f"--{n}=")), "").strip()
    sys.exit(run(force="--force" in sys.argv, dari=arg("dari"), sampai=arg("sampai")))
