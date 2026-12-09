import struct
import zipfile
from pathlib import Path

import pytest

import docx_writer as dw

# 1x1 透明 PNG（标准最小图）
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d494844520000000100000001080600000"
    "01f15c4890000000d49444154789c626000000006000527dcd20000000049454e44ae426082"
)


def _jpeg(w, h):
    # SOF0 段：FF C0 len=11 precision=8 h w components=3
    return b"\xff\xd8\xff\xc0" + struct.pack(">H", 11) + b"\x08" + struct.pack(">HH", h, w) + b"\x03\x01\x11\x00"


def test_image_size_png():
    assert dw.image_size(PNG_1PX) == (1, 1)


def test_image_size_jpeg():
    assert dw.image_size(_jpeg(100, 90)) == (100, 90)


def test_image_size_gif():
    gif = b"GIF89a" + struct.pack("<HH", 320, 240)
    assert dw.image_size(gif) == (320, 240)


def test_image_size_bmp():
    bmp = b"BM" + b"\x00" * 16 + struct.pack("<ll", 640, 480)
    assert dw.image_size(bmp) == (640, 480)


def test_image_size_unknown():
    assert dw.image_size(b"nonsense") is None


def test_image_extension():
    assert dw.image_extension(PNG_1PX) == "png"
    assert dw.image_extension(_jpeg(1, 1)) == "jpeg"
    assert dw.image_extension(b"??") == "bin"


def _xml_entries(path):
    with zipfile.ZipFile(path) as zf:
        return {name: zf.read(name) for name in zf.namelist()}


def test_document_structure_and_text(tmp_path):
    doc = dw.Document()
    doc.add_paragraph("标题", bold=True, size=16)
    doc.add_paragraph("正文一行", size=11)
    doc.add_paragraph("灰色小字", size=9, color="808080")
    out = tmp_path / "a.docx"
    doc.save(out)
    entries = _xml_entries(out)
    assert "[Content_Types].xml" in entries
    assert "word/document.xml" in entries
    body = entries["word/document.xml"].decode("utf-8")
    assert "标题" in body and "正文一行" in body and "灰色小字" in body
    assert 'w:val="16"' in body or 'w:sz w:val="32"' in body  # size=16pt → 半点 32
    assert 'w:color w:val="808080"' in body
    assert "微软雅黑" in body  # 默认中文字体
    assert "sectPr" in body  # A4 页面设置


def test_document_embeds_image(tmp_path):
    doc = dw.Document()
    assert doc.add_image(PNG_1PX) is True
    doc.add_paragraph("[图片]", size=9)
    out = tmp_path / "img.docx"
    doc.save(out)
    entries = _xml_entries(out)
    assert any(name.startswith("word/media/image1") for name in entries)
    rels = entries["word/_rels/document.xml.rels"].decode("utf-8")
    assert "image1.png" in rels
    body = entries["word/document.xml"].decode("utf-8")
    assert "w:drawing" in body and "wp:extent" in body


def test_add_image_unknown_format_returns_false(tmp_path):
    doc = dw.Document()
    assert doc.add_image(b"not-an-image") is False
    out = tmp_path / "b.docx"
    doc.save(out)
    assert not any("media" in name for name in _xml_entries(out))


def test_image_scales_to_max_width():
    # 2000x1000 图 → 宽压到 5400000 EMU，高等比 2700000
    png = PNG_1PX  # 尺寸解析后由调用方给定；直接构造 2000x1000 PNG 头
    import struct as _s
    wide = bytes.fromhex("89504e470d0a1a0a0000000d49484452000007d0000003e80806000000")  # 仅头不完整
    # 用 Document 内部逻辑验证：手动调 _scaled_extent
    ext = dw._scaled_extent(2000, 1000)
    assert ext == (5400000, 2700000)
    ext2 = dw._scaled_extent(1000, 1000)
    assert ext2 == (2700000, 2700000)
