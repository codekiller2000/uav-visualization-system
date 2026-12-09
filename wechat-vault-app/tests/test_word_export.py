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
