import pytest

import word_export as we


def _msg(ts, type_, sender="张三", direction="incoming", mid=None, content="你好"):
    return {
        "message_id": mid or f"id-{ts}",
        "timestamp": ts,
        "type": type_,
        "sender": sender,
        "direction": direction,
        "content": content,
    }


def test_filter_merge_keeps_only_text_and_image():
    rows_t = [_msg(100, 1), _msg(300, 1)]
    rows_i = [_msg(200, 3), _msg(400, 3)]
    # 混入的杂类应被过滤
    bad = [_msg(500, 10000), _msg(501, 34), _msg(502, 10002), _msg(503, 49)]
    merged = we.filter_merge(rows_t + bad, rows_i)
    assert [r["timestamp"] for r in merged] == [100, 200, 300, 400]


def test_filter_merge_sorts_by_timestamp_then_id():
    rows = [_msg(100, 1, mid="b"), _msg(100, 1, mid="a")]
    merged = we.filter_merge(rows, [])
    assert [r["message_id"] for r in merged] == ["a", "b"]


def test_speaker_private_chat_outgoing_omitted():
    item = {"direction": "outgoing", "speaker": "我"}
    assert we.speaker_text(item, is_group=False) == ""


def test_speaker_private_chat_incoming_shows_name():
    item = {"direction": "incoming", "speaker": "张三"}
    assert we.speaker_text(item, is_group=False) == "张三"


def test_speaker_unknown_direction_shows_returned_sender():
    item = {"direction": "unknown", "speaker": "李四"}
    assert we.speaker_text(item, is_group=False) == "李四"


def test_speaker_group_always_shows():
    item = {"direction": "outgoing", "speaker": "我"}
    assert we.speaker_text(item, is_group=True) == "我"


def test_build_items_text_and_image():
    rows = we.filter_merge(
        [_msg(1700000000, 1, content="内容A"), _msg(1700000123, 1, content="")],  # 空内容剔除
        [_msg(1700000100, 3, mid="img-1")],
    )
    images = {"img-1": {"preview_path": "/cache/x.png", "asset_level": "original"}}
    items = we.build_export_items(rows, images)
    assert len(items) == 2
    first, second = items
    assert first["kind"] == "text" and first["text"] == "内容A"
    assert second["kind"] == "image" and second["image_path"] == "/cache/x.png"
    assert first["time"] and first["date"]  # 时间格式化成功


def test_build_items_image_decode_failure_placeholder():
    rows = we.filter_merge([], [_msg(1700000000, 3, mid="img-2")])
    images = {"img-2": {"status": "missing", "decode_error": "没有可解码的附件"}}
    items = we.build_export_items(rows, images)
    assert items[0]["kind"] == "image"
    assert items[0]["image_path"] is None
    assert "没有可解码的附件" in items[0]["image_error"]


def test_build_items_image_without_entry_marks_undecoded():
    rows = we.filter_merge([], [_msg(1700000000, 3, mid="img-3")])
    items = we.build_export_items(rows, {})
    assert "未解码" in items[0]["image_error"]


def test_build_items_zero_timestamp_dropped():
    rows = we.filter_merge([_msg(0, 1, content="无时间")], [])
    assert we.build_export_items(rows, {}) == []


import zipfile
from pathlib import Path

import word_export as we
from vault_runner import VaultResult

PNG_1PX = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cb`\x00\x00\x00\x06\x00\x05'\xdc\xd2\x00\x00\x00IEND\xaeB`\x82"
)


class FakeRunner:
    """按协议回放 canned 响应。"""

    def __init__(self, pages_by_type=None, images=None):
        self.pages_by_type = pages_by_type or {}  # type_name -> [page1, page2, ...]
        self.images = images or {}  # message_id -> entry dict
        self.image_calls = []
        self.snapshot_query_calls = []

    def snapshot_query(self, snapshot, *args):
        self.snapshot_query_calls.append(list(args))
        type_name = args[args.index("--type") + 1]
        pages = self.pages_by_type.get(type_name, [[]])
        offset = int(args[args.index("--offset") + 1])
        index = offset // we.PAGE_SIZE
        data = {"messages": pages[min(index, len(pages) - 1)]}
        return VaultResult(ok=True, data=data)

    def windows_images(self, chat_id, *, snapshot=None, message_ids=None):
        self.image_calls.append(list(message_ids or []))
        entries = [self.images[m] for m in message_ids if m in self.images]
        return VaultResult(ok=True, data={"images": entries})


def test_collect_history_paginates_until_short_page():
    big_page = [{"message_id": f"m{i}", "timestamp": i, "type": 1} for i in range(we.PAGE_SIZE)]
    runner = FakeRunner(pages_by_type={"text": [big_page, [{"message_id": "last"}]]})
    rows = we.collect_history(runner, "/s/p", "chat1", "text", None, None)
    assert len(rows) == we.PAGE_SIZE + 1
    assert rows[-1]["message_id"] == "last"
    assert runner.snapshot_query_calls[0][:2] == ["history", "chat1"]


def test_collect_history_single_page():
    runner = FakeRunner(pages_by_type={"text": [[{"message_id": "a"}]]})
    rows = we.collect_history(runner, "/s/p", "chat1", "text", "2026-01-01", "2026-01-31")
    assert rows == [{"message_id": "a"}]
    call = runner.snapshot_query_calls[0]
    assert call[call.index("--start") + 1] == "2026-01-01"
    assert call[call.index("--end") + 1] == "2026-01-31"


def test_collect_history_raises_on_failure():
    class BadRunner(FakeRunner):
        def snapshot_query(self, snapshot, *args):
            return VaultResult(ok=False, error="快照损坏")

    with pytest.raises(we.ExportError, match="快照损坏"):
        we.collect_history(BadRunner(), "/s/p", "chat1", "text", None, None)


def test_decode_images_chunks_by_message_id():
    ids = [f"img{i}" for i in range(250)]
    image_rows = [{"message_id": m, "timestamp": i, "type": 3} for i, m in enumerate(ids)]
    runner = FakeRunner(images={m: {"message_id": m, "preview_path": f"/c/{m}.png"} for m in ids})
    mapping = we.decode_images(runner, "/s/p", "chat1", image_rows)
    assert len(mapping) == 250
    assert mapping["img0"]["preview_path"].endswith("img0.png")
    assert [len(c) for c in runner.image_calls] == [100, 100, 50]


def test_decode_images_block_failure_marked_but_continues():
    class FlakyRunner(FakeRunner):
        def windows_images(self, chat_id, *, snapshot=None, message_ids=None):
            if len(message_ids) > 1:
                return VaultResult(ok=False, error="attach 目录缺失")
            return VaultResult(ok=True, data={"images": [
                {"message_id": message_ids[0], "preview_path": "/c/ok.png"}
            ]})

    rows = [{"message_id": m, "timestamp": i, "type": 3} for i, m in enumerate(["a", "b", "c", "d"])]
    mapping = we.decode_images(FlakyRunner(images={}), "/s/p", "chat1", rows)
    assert mapping["a"]["preview_path"] == "/c/ok.png"


def test_generate_document_layout(tmp_path):
    items = [
        {"date": "2026-05-01", "time": "09:00", "speaker": "张三", "direction": "incoming",
         "kind": "text", "text": "早上好"},
        {"date": "2026-05-02", "time": "10:30", "speaker": "我", "direction": "outgoing",
         "kind": "image", "image_path": None, "image_error": "附件缺失"},
    ]
    out = tmp_path / "out.docx"
    we.generate_document(items, {"chat_name": "测试群", "start": "2026-05-01", "end": "2026-05-02",
                                 "is_group": True}, out)
    assert out.is_file()
    with zipfile.ZipFile(out) as zf:
        body = zf.read("word/document.xml").decode("utf-8")
    assert "测试群" in body and "早上好" in body
    assert "2026-05-01" in body and "2026-05-02" in body  # 日期分隔行
    assert "[图片未解码：附件缺失]" in body
    assert "09:00" in body and "我：" in body  # 群聊保留发言人


def test_run_export_end_to_end(tmp_path):
    # 2 条文字 + 2 条图片（1 条解码成功，1 条失败）
    msgs_text = [
        {"message_id": "t1", "timestamp": 1746057600, "type": 1, "sender": "张三",
         "direction": "incoming", "content": "第一条"},
        {"message_id": "t2", "timestamp": 1746144000, "type": 1, "sender": "我",
         "direction": "outgoing", "content": "第二条"},
    ]
    msgs_image = [
        {"message_id": "i1", "timestamp": 1746057700, "type": 3, "sender": "张三",
         "direction": "incoming", "content": ""},
        {"message_id": "i2", "timestamp": 1746057800, "type": 3, "sender": "我",
         "direction": "outgoing", "content": ""},
    ]
    img_file = tmp_path / "dec.png"
    img_file.write_bytes(PNG_1PX)
    runner = FakeRunner(
        pages_by_type={"text": [msgs_text], "image": [msgs_image]},
        images={"i1": {"message_id": "i1", "preview_path": str(img_file), "asset_level": "original"},
                "i2": {"message_id": "i2", "status": "missing", "decode_error": "没有可解码的附件"}},
    )
    info = we.run_export(runner, "/s/p", "chat1", "老王", False, "2026-05-01", "2026-05-02", tmp_path)
    assert info["count"] == 4
    assert info["images"] == 2 and info["decoded"] == 1
    out = Path(info["output"])
    assert out.name == "微信聊天-老王-20260501-20260502.docx"
    with zipfile.ZipFile(out) as zf:
        body = zf.read("word/document.xml").decode("utf-8")
        media = [n for n in zf.namelist() if n.startswith("word/media/")]
    assert len(media) == 1  # 仅 1 张成功解码嵌入
    assert "第一条" in body
    assert "[图片未解码：没有可解码的附件]" in body
    # 私聊 outgoing（"我"）不显示发言人：第二条前缀只有时间，没有"我："
    second_line = body.split("第二条")[0][-120:]
    assert "我：" not in second_line
