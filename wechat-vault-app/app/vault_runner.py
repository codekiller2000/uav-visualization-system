"""subprocess 封装：调用 vendor/scripts/vault_cli.py，统一返回 JSON 结果。

上游 CLI 分发约定（vault_cli.py main()，已核实）：
- snapshot / windows 必须是第一个参数；
- windows discover / capture 的解析器不接受 --format（输出本身即 JSON）；
- 其余子命令均接受 --format json。
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
VENDOR_SCRIPTS = APP_DIR.parent / "vendor" / "scripts"
VAULT_CLI = VENDOR_SCRIPTS / "vault_cli.py"

NO_FORMAT_COMMANDS = {("windows", "discover"), ("windows", "capture")}


@dataclass
class VaultResult:
    ok: bool
    data: object = None
    error: str | None = None
    raw: str = ""
    returncode: int = 0


def python_exe() -> str:
    """嵌入式运行时下 sys.executable 可能是 pythonw.exe；子进程改用同目录 python.exe。"""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        candidate = exe.with_name("python.exe")
        if candidate.is_file():
            return str(candidate)
    return str(exe)


def build_command(args, *, python=None):
    if not args or args[0] not in ("snapshot", "windows"):
        raise ValueError("vault 命令必须以 snapshot 或 windows 开头")
    cmd = [python or python_exe(), str(VAULT_CLI)]
    cmd.extend(str(a) for a in args)
    if tuple(str(a) for a in args[:2]) not in NO_FORMAT_COMMANDS:
        cmd += ["--format", "json"]
    return cmd


def parse_output(text):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        start = text.find("{")
        if start >= 0:
            try:
                return json.loads(text[start:])
            except ValueError:
                return None
    return None


def run_vault(args, *, timeout=600.0, python=None):
    cmd = build_command(args, python=python)
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, cwd=str(VENDOR_SCRIPTS),
        )
    except subprocess.TimeoutExpired:
        return VaultResult(ok=False, error=f"命令超时（{timeout:.0f}s）：{' '.join(str(a) for a in args[:3])}")
    data = parse_output(proc.stdout)
    if proc.returncode == 0:
        if data is not None:
            return VaultResult(ok=True, data=data, raw=proc.stdout, returncode=0)
        return VaultResult(ok=False, error="CLI 输出无法解析为 JSON", raw=proc.stdout)
    reason = None
    if isinstance(data, dict):
        reason = data.get("reason") or data.get("error")
    if not reason:
        reason = (proc.stderr or proc.stdout).strip()[-300:] or f"CLI 退出码 {proc.returncode}"
    return VaultResult(ok=False, data=data, error=reason, raw=proc.stdout, returncode=proc.returncode)


def _as_vault_result(result):
    """run_vault 正常返回 VaultResult；若被替换为返回 CompletedProcess 形桩（测试层），统一转换。"""
    if isinstance(result, VaultResult):
        return result
    data = parse_output(getattr(result, "stdout", None))
    returncode = getattr(result, "returncode", 1)
    ok = returncode == 0 and data is not None
    error = None if ok else ((getattr(result, "stderr", "") or "").strip()[-300:] or f"CLI 退出码 {returncode}")
    return VaultResult(ok=ok, data=data, error=error, raw=getattr(result, "stdout", ""), returncode=returncode)


def windows_discover():
    """列出本机账号（匿名 source_id）；不读内存。"""
    return _as_vault_result(run_vault(["windows", "discover"], timeout=60))


def windows_capture(source_id, *, mode="full", max_db_mib=512):
    """全量采集并解密到新的不可变快照；mode=incremental 复用未变化库。"""
    return _as_vault_result(run_vault(
        ["windows", "capture", "--scope", "all", "--mode", mode,
         "--source-id", source_id, "--max-db-mib", str(max_db_mib)],
        timeout=3600,
    ))


def windows_images(chat_id, *, snapshot=None, message_ids=None):
    """定位并解码聊天图片；message_ids 按批精确取图，绕开单次 limit。"""
    args = ["windows", "images", chat_id]
    if snapshot:
        args += ["--snapshot", str(snapshot)]
    for mid in message_ids or []:
        args += ["--message-id", str(mid)]
    args += ["--decode", "--format", "json"]
    return _as_vault_result(run_vault(args, timeout=900))


def snapshot_query(snapshot, *args, timeout=300.0):
    """执行 snapshot 只读查询：snapshot --snapshot P <sub> [args...]。"""
    return _as_vault_result(run_vault(
        ["snapshot", "--snapshot", str(snapshot), *[str(a) for a in args], "--format", "json"],
        timeout=timeout,
    ))
