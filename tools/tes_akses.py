"""Tes akses dari runner GitHub: Bank Indonesia (Bot D) dan jembatan Drive. Tidak menulis data.
(idxdata3 menolak server GitHub, HTTP 403 pada 17 Des 2026 -> Bot A lewat bookmarklet.)"""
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


cek("Bank Indonesia JISDOR", bi)
cek("Jembatan Drive", bridge)
print("\n".join(hasil))
from collector import discord  # noqa: E402
discord.send("🧪 **Tes akses collector**\n" + "\n".join(hasil), "info")
sys.exit(0 if all(h.startswith("✅") for h in hasil) else 1)
