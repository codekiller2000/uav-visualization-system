"""组装 Windows 绿色文件夹；产物 dist/wechat-vault-app/，Mac/Linux/Windows 均可运行本脚本。"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "wechat-vault-app"
RUNTIME = DIST / "runtime"
EMBED_URL = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
ZSTD_SPEC = "zstandard==0.25.0"
# 与上游 vendor/scripts 同源的 requirements.lock 锁定哈希一致
ZSTD_SHA256 = "ffef5a74088f1e09947aecf91011136665152e0b4b359c42be3373897fb39b01"
PTH_LINES = ["python312.zip", ".", "Lib/site-packages", "../app", "../vendor/scripts"]
BAT_CONTENT = b'@echo off\r\nstart "" "%~dp0runtime\\pythonw.exe" "%~dp0app\\server.py"\r\n'


def pth_content():
    return "\n".join(PTH_LINES) + "\n"


def assert_sha256(path, expected):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != expected:
        raise SystemExit(f"sha256 校验失败：{path}（{digest} != {expected}）")
    return digest


def download_embed():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    if (RUNTIME / "python.exe").is_file():
        print("嵌入式 Python 已就绪，跳过下载")
        return
    with tempfile.TemporaryDirectory() as td:
        target = Path(td) / "embed.zip"
        print("下载嵌入式 Python：", EMBED_URL)
        urllib.request.urlretrieve(EMBED_URL, target)
        with zipfile.ZipFile(target) as zf:
            zf.extractall(RUNTIME)


def install_zstandard():
    wheels = ROOT / "build-wheels"
    wheels.mkdir(exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pip", "download", ZSTD_SPEC, "--dest", str(wheels),
         "--platform", "win_amd64", "--python-version", "3.12", "--only-binary=:all:"],
        check=True,
    )
    matches = sorted(wheels.glob("zstandard-*.whl"))
    if not matches:
        raise SystemExit("pip download 未产出 zstandard wheel")
    assert_sha256(matches[-1], ZSTD_SHA256)
    site = RUNTIME / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(matches[-1]) as zf:
        zf.extractall(site)
    print("zstandard wheel 已安装并校验")


def copy_sources():
    for name in ("app", "vendor"):
        src, dst = ROOT / name, DIST / name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def write_pth_and_bat():
    (RUNTIME / "python312._pth").write_bytes(pth_content().encode("ascii"))
    (DIST / "启动.bat").write_bytes(BAT_CONTENT)


def verify_structure():
    required = [
        RUNTIME / "python.exe", RUNTIME / "pythonw.exe",
        RUNTIME / "Lib" / "site-packages" / "zstandard",
        DIST / "app" / "server.py",
        DIST / "app" / "static" / "index.html",
        DIST / "vendor" / "scripts" / "vault_cli.py",
        DIST / "启动.bat",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise SystemExit("构建产物缺文件：\n" + "\n".join(missing))
    pth = RUNTIME / "python312._pth"
    if pth.is_file() and pth.read_text(encoding="utf-8") != pth_content():
        raise SystemExit("python312._pth 内容异常")
    print("构建完成：", DIST)


def main():
    DIST.mkdir(parents=True, exist_ok=True)
    download_embed()
    install_zstandard()
    copy_sources()
    write_pth_and_bat()
    verify_structure()


if __name__ == "__main__":
    main()
