"""Pengingat Discord setiap hari kerja 09.00 WIB: apa yang perlu diklik di bookmarklet + status semua bot."""
from __future__ import annotations

import sys
from datetime import date, timedelta

from collector import config as cfg
from collector import discord, monitor, state as st
from collector.drive import get_drive


def build(s: dict, inbox_pending: int) -> tuple[str, str]:
    today = cfg.now_wib().date()
    hari = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"][today.weekday()]
    lines, level = [f"⏰ **Pengingat Collector — {hari}, {today:%d-%m-%Y}**"], "info"
    todo = []
    mh, mi = monitor.missing_days(s, "harga"), monitor.missing_days(s, "indeks")
    if mh or mi:
        todo.append(f"🟥 **idx.co.id → Update harian**: harga belum ada {', '.join(mh[:6]) or '-'}; indeks belum ada {', '.join(mi[:6]) or '-'}")
    left = monitor.backfill_left(s, "harga")
    if left:
        todo.append(f"↩️ idx.co.id → **Isi mundur** (sisa {left} hari kerja, ±60 per klik)")
    ms = monitor.missing_days(s, "stock_summary")
    if ms:
        todo.append(f"📦 **idxdata3.co.id → Update (10 hari)**: Stock Summary belum ada {', '.join(ms[:6])}")
    ls = monitor.backfill_left(s, "stock_summary")
    if ls:
        todo.append(f"↩️ idxdata3.co.id → **Isi mundur** (sisa {ls} hari kerja, 60 per klik)")
    prof = s["profil"].get("ditulis") or {}
    if not prof or prof.get("lengkap_en", 0) < prof.get("rows", 1):
        todo.append(f"🏷️ idx.co.id → **Profil** (detail Inggris lengkap {prof.get('lengkap_en', 0)}/{prof.get('rows', '?')})")
    aksi_at = (s["aksi"].get("ditulis") or {}).get("at", "")[:10]
    if not aksi_at or date.fromisoformat(aksi_at) < today - timedelta(days=7):
        todo.append("🔀 idx.co.id → **Aksi korporasi** (terakhir " + (aksi_at or "belum pernah") + ")")
    kp = sorted(s["kepemilikan"])
    avail = s.get("investor_dates") or []
    latest_avail = avail[-1][:7] if avail else None
    if not kp or (latest_avail and kp[-1] < latest_avail) or (avail and len(kp) < len({d[:7] for d in avail})):
        todo.append(f"👥 transparency.idx.co.id → **Kepemilikan** (tersimpan {len(kp)} bulan, terbaru {kp[-1] if kp else '-'})")
    ff = sorted(s["free_float"])
    if not ff or ff[-1] < (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"):
        todo.append(f"📊 transparency.idx.co.id → **Free float + notasi** (terbaru {ff[-1] if ff else '-'})")
    if (s.get("notasi") or {}).get("date") != (today - timedelta(days=1)).isoformat():
        todo.append("🔖 transparency.idx.co.id → **Notasi khusus** (klik setelah 16.00 agar status harga hari itu terisi)")
    if todo:
        lines.append("**Yang perlu diklik hari ini:**\n" + "\n".join(todo))
        level = "warn" if mh else "info"
    else:
        lines.append("✅ Semua data bookmarklet sudah lengkap.")
    if inbox_pending:
        lines.append(f"📥 {inbox_pending} file masih menunggu di `_Collector Inbox` (diproses otomatis tiap ±10 menit).")
    # bot otomatis
    j = s["jisdor"].get("last_date", "-")
    lines.append(f"💱 JISDOR terakhir (otomatis): {j}")
    recent_fail = [r for r in s["runs"][-40:] if r["status"] == "gagal" and r["waktu"][:10] >= (today - timedelta(days=1)).isoformat()]
    if recent_fail:
        level = "warn"
        lines.append("⚠️ Gagal sejak kemarin: " + "; ".join(f"{r['bot']} ({r['catatan'][:80]})" for r in recent_fail[:4]))
    new_issues = [m for m in s["masalah"] if m["waktu"][:10] >= (today - timedelta(days=1)).isoformat()]
    if new_issues:
        lines.append(f"🔎 {len(new_issues)} temuan validasi baru → tab **Masalah** di spreadsheet Monitoring Collector.")
    return "\n".join(lines), level


def run() -> int:
    drive = get_drive()
    s = st.load(drive)
    inbox = drive.folder(cfg.DRIVE["inbox"])
    pending = sum(1 for f in drive.list(inbox) if not f.get("is_folder"))
    text, level = build(s, pending)
    discord.send(text, level)
    monitor.update(drive, s)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(run())
