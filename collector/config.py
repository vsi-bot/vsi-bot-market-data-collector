"""Konfigurasi & lingkungan. Rahasia hanya dari environment (GitHub Secrets), tidak pernah dari file."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config" / "sumber.yaml").read_text(encoding="utf-8"))
DRIVE = CFG["drive"]
FOLDERS = DRIVE["folders"]
WIB = timezone(timedelta(hours=7))

BRIDGE_URL = os.getenv("COLLECTOR_BRIDGE_URL", "").strip()
BRIDGE_KEY = os.getenv("COLLECTOR_BRIDGE_KEY", "").strip()
DISCORD_WEBHOOK = os.getenv("DISCORD_WEBHOOK_COLLECTOR", "").strip()
LOCAL_DRIVE = os.getenv("COLLECTOR_LOCAL_DRIVE", "").strip()      # untuk uji offline: folder lokal pengganti Drive
WORK = Path(os.getenv("COLLECTOR_WORK", "/tmp/collector"))
WORK.mkdir(parents=True, exist_ok=True)


def now_wib() -> datetime:
    return datetime.now(WIB)
