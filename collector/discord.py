"""Kirim pesan ke Discord (webhook di GitHub Secret DISCORD_WEBHOOK_COLLECTOR). Tanpa webhook: dicetak ke log."""
from __future__ import annotations

import time

from collector import config as cfg

COLORS = {"info": 0x2F80ED, "ok": 0x27AE60, "warn": 0xF2994A, "error": 0xEB5757}


def send(text: str, level: str = "info"):
    if not cfg.DISCORD_WEBHOOK:
        print(f"[discord:{level}] {text}")
        return
    import requests
    for chunk_start in range(0, len(text), 3900):
        payload = {"embeds": [{"description": text[chunk_start:chunk_start + 3900], "color": COLORS.get(level)}]}
        for i in range(3):
            r = requests.post(cfg.DISCORD_WEBHOOK, json=payload, timeout=30)
            if r.status_code == 429:
                time.sleep(float(r.headers.get("Retry-After", 2)))
                continue
            break
