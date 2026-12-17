"""Tes akses dari runner GitHub: idxdata3 (Bot A), Bank Indonesia (Bot D), jembatan Drive. Tidak menulis data."""
import sys

import requests

sys.path.insert(0, ".")
from collector import config as cfg  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
hasil = []


def cek(nama, fn):
    try:
        hasil.append(f"✅ {nama}: {fn()}")
    except Exception as e:
        hasil.append(f"⛔ {nama}: {e}")


def idxdata3():
    from collector.sources import idxdata3 as a
    s = requests.Session(); s.headers.update(UA)
    lst = s.get(f"{cfg.CFG['bot_a']['base']}/index.php?directory=.{cfg.CFG['bot_a']['folder']}", timeout=60).status_code
    files = a.listing(s)
    for d in sorted(files, reverse=True)[:6]:
        r = s.get(f"{cfg.CFG['bot_a']['base']}{cfg.CFG['bot_a']['folder']}{files[d]}", timeout=60)
        if r.status_code == 200 and r.content[:2] == b"PK":
            recs = a.read_dbf(a.unzip_dbf(r.content))
            return f"daftar folder HTTP {lst}; file langsung OK: {files[d]} ({len(recs)} baris)"
        last = r.status_code
    raise RuntimeError(f"daftar folder HTTP {lst}; file zip langsung HTTP {last}")


def bi():
    from collector.sources import jisdor
    from datetime import date, timedelta
    rows = jisdor.parse(jisdor.fetch_xlsx(date.today() - timedelta(days=20), date.today()))
    return f"{len(rows)} baris, terakhir {rows[-1]['tanggal']} = {rows[-1]['kurs']}"


def bridge():
    from collector.drive import get_drive
    d = get_drive()
    p = d.ping()
    return f"root ok, folder baca {p.get('read_roots')}; isi root: {len(d.list(cfg.DRIVE['root_id']))} item"


cek("idxdata3.co.id", idxdata3)
cek("Bank Indonesia JISDOR", bi)
cek("Jembatan Drive", bridge)
print("\n".join(hasil))
from collector import discord  # noqa: E402
discord.send("🧪 **Tes akses collector**\n" + "\n".join(hasil), "info")
sys.exit(0 if all(h.startswith("✅") for h in hasil) else 1)
