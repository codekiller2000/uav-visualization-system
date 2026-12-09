import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build


def test_pth_content_lines():
    lines = build.pth_content().strip().splitlines()
    assert lines == ["python312.zip", ".", "Lib/site-packages", "../app", "../vendor/scripts"]


def test_pth_content_is_ascii():
    build.pth_content().encode("ascii")


def test_assert_sha256_ok(tmp_path):
    target = tmp_path / "x.bin"
    target.write_bytes(b"hello")
    import hashlib
    digest = build.assert_sha256(target, hashlib.sha256(b"hello").hexdigest())
    assert digest == hashlib.sha256(b"hello").hexdigest()


def test_assert_sha256_mismatch(tmp_path):
    target = tmp_path / "x.bin"
    target.write_bytes(b"hello")
    with pytest.raises(SystemExit, match="sha256"):
        build.assert_sha256(target, "0" * 64)


def test_verify_structure_detects_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "DIST", tmp_path)
    monkeypatch.setattr(build, "RUNTIME", tmp_path / "runtime")
    with pytest.raises(SystemExit, match="缺文件"):
        build.verify_structure()


def test_verify_structure_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "DIST", tmp_path)
    monkeypatch.setattr(build, "RUNTIME", tmp_path / "runtime")
    for rel in [
        "runtime/python.exe", "runtime/pythonw.exe",
        "runtime/Lib/site-packages/zstandard/__init__.py",
        "app/server.py", "app/static/index.html", "vendor/scripts/vault_cli.py",
        "启动.bat",
    ]:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    build.verify_structure()  # 不抛即通过
