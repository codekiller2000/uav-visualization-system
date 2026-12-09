"""Word 导出：分页拉取、过滤合并、docx 编排。纯逻辑与 IO 编排在同一模块。"""
from __future__ import annotations

from datetime import datetime

TEXT_TYPE = 1
IMAGE_TYPE = 3
PAGE_SIZE = 5000
IMAGE_CHUNK = 100
MAX_SCAN_ROWS = 200_000  # 与上游 MAX_SCANNED_ROWS 一致


class ExportError(RuntimeError):
    pass


def filter_merge(text_rows, image_rows):
    rows = [r for r in (text_rows or []) if int(r.get("type") or 0) == TEXT_TYPE]
    rows += [r for r in (image_rows or []) if int(r.get("type") or 0) == IMAGE_TYPE]
    rows.sort(key=lambda r: (int(r.get("timestamp") or 0), str(r.get("message_id") or "")))
    return rows


def speaker_text(item, is_group):
    speaker = str(item.get("speaker") or "").strip()
    if is_group:
        return speaker or "未知成员"
    if item.get("direction") == "outgoing":
        return ""
    return speaker  # incoming 或 unknown：显示上游返回的名字（unknown 不猜方向）


def build_export_items(rows, images_by_id):
    items = []
    for row in rows:
        ts = int(row.get("timestamp") or 0)
        if ts <= 0:
            continue
        try:
            dt = datetime.fromtimestamp(ts)
        except (OverflowError, OSError, ValueError):
            continue
        item = {
            "date": dt.strftime("%Y-%m-%d"),
            "time": dt.strftime("%H:%M"),
            "speaker": str(row.get("sender") or "").strip(),
            "direction": row.get("direction") or "unknown",
            "kind": "image" if int(row.get("type") or 0) == IMAGE_TYPE else "text",
        }
        if item["kind"] == "text":
            text = str(row.get("content") or "").strip()
            if not text:
                continue
            item["text"] = text
        else:
            info = (images_by_id or {}).get(str(row.get("message_id") or "")) or {}
            if info.get("preview_path"):
                item["image_path"] = str(info["preview_path"])
            else:
                item["image_path"] = None
                reason = info.get("decode_error") or info.get("status") or "未解码"
                item["image_error"] = str(reason)
        items.append(item)
    return items
