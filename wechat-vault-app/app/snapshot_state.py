"""快照定位：只读 %LOCALAPPDATA% 的上游私密目录，绝不写入。"""
from __future__ import annotations

import json
import os
from pathlib import Path


def private_root():
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    return Path(local) / "YichenWeChatVault" / "windows-live"


def latest_receipt():
    root = private_root()
    if root is None:
        return None
    pointer = root / "latest.json"
    if not pointer.is_file():
        return None
    try:
        data = json.loads(pointer.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def latest_snapshot():
    receipt = latest_receipt()
    if receipt is None:
        return None
    snap = receipt.get("snapshot")
    if not isinstance(snap, str) or not snap:
        return None
    path = Path(snap)
    return path if path.is_dir() else None
