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


import re
from pathlib import Path

import docx_writer


def collect_history(runner, snapshot, chat_id, type_name, start, end):
    """分页拉全量某类型消息（--limit 5000 循环至短页）。"""
    rows = []
    offset = 0
    while True:
        args = []
        if start:
            args += ["--start", str(start)]
        if end:
            args += ["--end", str(end)]
        args += ["--limit", str(PAGE_SIZE), "--offset", str(offset), "--type", type_name]
        result = runner.snapshot_query(snapshot, "history", chat_id, *args)
        if not result.ok:
            raise ExportError(f"拉取 {type_name} 消息失败：{result.error}")
        page = list((result.data or {}).get("messages") or [])
        rows.extend(page)
        if len(page) < PAGE_SIZE or offset >= MAX_SCAN_ROWS:
            return rows
        offset += PAGE_SIZE


def decode_images(runner, snapshot, chat_id, image_rows, progress=None):
    """按 message_id 分块调 windows images --decode，返回 message_id → 条目映射。"""
    mapping = {}
    ids = [str(r.get("message_id")) for r in (image_rows or []) if r.get("message_id")]
    for i in range(0, len(ids), IMAGE_CHUNK):
        chunk = ids[i:i + IMAGE_CHUNK]
        result = runner.windows_images(chat_id, snapshot=snapshot, message_ids=chunk)
        if not result.ok:
            reason = result.error or "windows images 调用失败"
            for mid in chunk:
                mapping[mid] = {"decode_error": reason}
            # 块级失败时逐条重试：标记已就位，单条成功则覆盖为解码条目
            for mid in chunk:
                retry = runner.windows_images(chat_id, snapshot=snapshot, message_ids=[mid])
                if retry.ok:
                    for entry in (retry.data or {}).get("images") or []:
                        emid = str(entry.get("message_id") or "")
                        if emid:
                            mapping[emid] = entry
        else:
            for entry in (result.data or {}).get("images") or []:
                mid = str(entry.get("message_id") or "")
                if mid:
                    mapping[mid] = entry
        if progress:
            progress("images", min(i + IMAGE_CHUNK, len(ids)), len(ids))
    return mapping


def generate_document(items, meta, out_path):
    doc = docx_writer.Document()
    doc.add_paragraph(f"微信聊天记录：{meta.get('chat_name', '')}", bold=True, size=16)
    doc.add_paragraph(
        f"时间范围：{meta.get('start') or '最早'} 至 {meta.get('end') or '最晚'}"
        f"；消息 {len(items)} 条；导出于 {datetime.now():%Y-%m-%d %H:%M}",
        size=9, color="808080",
    )
    is_group = bool(meta.get("is_group"))
    current_date = None
    for item in items:
        if item["date"] != current_date:
            current_date = item["date"]
            doc.add_paragraph(current_date, bold=True, size=12)
        speaker = speaker_text(item, is_group)
        prefix = f"{item['time']} " + (f"{speaker}：" if speaker else "")
        if item["kind"] == "text":
            doc.add_paragraph(f"{prefix}{item['text']}", size=11)
        else:
            doc.add_paragraph(f"{prefix}[图片]", size=9, color="808080")
            if item.get("image_path"):
                try:
                    data = Path(item["image_path"]).read_bytes()
                except OSError:
                    doc.add_paragraph(f"[图片读取失败：{item['image_path']}]", size=9, color="808080")
                    continue
                if not doc.add_image(data):
                    doc.add_paragraph("[图片格式不支持，未嵌入]", size=9, color="808080")
            else:
                doc.add_paragraph(f"[图片未解码：{item.get('image_error')}]", size=9, color="808080")
    doc.save(out_path)
    return out_path


def run_export(runner, snapshot, chat_id, chat_name, is_group, start, end, out_dir, progress=None):
    """编排完整导出；progress(stage, *values) 可选回调。"""
    if progress:
        progress("pull")
    text_rows = collect_history(runner, snapshot, chat_id, "text", start, end)
    image_rows = collect_history(runner, snapshot, chat_id, "image", start, end)
    if progress:
        progress("pulled", len(text_rows), len(image_rows))
    images_by_id = decode_images(runner, snapshot, chat_id, image_rows, progress)
    rows = filter_merge(text_rows, image_rows)
    items = build_export_items(rows, images_by_id)
    safe_name = re.sub(r'[\\/:*?"<>|]', "_", str(chat_name or chat_id)).strip() or chat_id
    s = (start or "").replace("-", "") or "最早"
    e = (end or "").replace("-", "") or "最晚"
    out_path = Path(out_dir) / f"微信聊天-{safe_name}-{s}-{e}.docx"
    generate_document(items, {
        "chat_name": chat_name, "start": start, "end": end, "is_group": is_group,
    }, out_path)
    return {
        "output": str(out_path),
        "count": len(items),
        "images": sum(1 for i in items if i["kind"] == "image"),
        "decoded": sum(1 for i in items if i.get("image_path")),
    }
