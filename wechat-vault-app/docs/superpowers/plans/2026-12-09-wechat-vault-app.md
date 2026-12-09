# 微信本地库浏览器（wechat-vault-app）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为上游 yichen-wechat-local-vault CLI 构建绿色文件夹形态的 Windows 本地 Web UI 程序：一站式「刷新快照（采集+解密）+ 浏览聊天 + 简洁 Word 导出」。

**Architecture:** 标准库 `http.server` 后端（仅绑 127.0.0.1）通过 subprocess 调用 vendored `vault_cli.py` 并解析 JSON；无框架单页前端；Word 导出用自研 OOXML 写入器（zipfile+XML，零第三方依赖）；`build.py` 组装嵌入式 CPython 3.12 绿色文件夹与 `启动.bat`。

**Tech Stack:** Python（源码兼容 3.9+ 以便 Mac 跑测试，目标运行时 3.12 AMD64 嵌入式）、stdlib http.server/threading/json/zipfile、pytest、原生 HTML/JS/CSS。

**设计文档：** `docs/superpowers/specs/2026-12-09-wechat-vault-app-design.md`（本计划所有上游行为断言均已在 2026-12-09 对照上游源码核实）

## Global Constraints

- 项目根：`/Users/zhengjingyu/personalProject/uav-visualization-system/wechat-vault-app/`；**不改动项目根之外的任何文件**（git add 只允许 wechat-vault-app/ 内路径）
- 上游 vendor 脚本只读不改；上游 CLI 约定：`snapshot`/`windows` 必须是第一个参数；`windows discover/capture` 解析器**不接受 `--format`**（输出本身是 JSON）；其余命令追加 `--format json`
- 上游已核实的输出结构：history 消息行 = `{message_id, time, timestamp, type, sender, direction("outgoing"|"incoming"|"unknown"), content}`；images 条目 = `{message_id, time, timestamp, sender, status, assets, preview_path?, asset_level?, decode_error?}`；sessions 信封 = `{count, sessions:[{chat_id, chat, is_group, unread, last_message, msg_type, sender, timestamp, time}]}`
- 导出只保留 type 1（文字）与 type 3（图片）；其余全部剔除
- 隐私：不显示 wxid/微信号；绝不使用 `--include-identifiers`；服务只绑 127.0.0.1；不做任何写上游数据的操作
- 代码兼容 Python 3.9（`from __future__ import annotations`，不用 3.10+ 语法）；单文件 ≤400 行
- 测试全部 Mac 可跑（pytest，mock subprocess/文件系统）；Windows 真机行为由验收清单覆盖（Task 12）
- 每个 commit 只 add `wechat-vault-app/` 下的路径

## File Structure

```
wechat-vault-app/
├─ app/
│  ├─ server.py          # http.server 路由 + 静态白名单 + 任务接口 + 下载   (~350 行)
│  ├─ vault_runner.py    # subprocess 封装：命令拼装 + JSON 解析 + 错误归一   (~160 行)
│  ├─ snapshot_state.py  # latest.json 读取（%LOCALAPPDATA% 路径）           (~50 行)
│  ├─ jobs.py            # 后台任务管理（互斥、状态、轮询快照）              (~100 行)
│  ├─ word_export.py     # 分页拉取 + 过滤合并 + docx 编排                  (~220 行)
│  ├─ docx_writer.py     # 自研 OOXML 写入器 + 图片尺寸解析                  (~200 行)
│  └─ static/
│     ├─ index.html      # 单页骨架（4 视图 + 导出对话框）                   (~120 行)
│     ├─ app.js          # fetch + 轮询 + 视图切换 + 渲染                     (~330 行)
│     └─ style.css       # 气泡流/列表/卡片样式                             (~150 行)
├─ vendor/
│  ├─ scripts/           # 上游脚本原样拷贝（Task 1 vendoring）
│  └─ UPSTREAM.txt       # 上游仓库、commit、日期、来源 URL
├─ tests/
│  ├─ conftest.py        # sys.path 注入 + 公共 fixture
│  ├─ test_vault_runner.py
│  ├─ test_snapshot_state.py
│  ├─ test_jobs.py
│  ├─ test_docx_writer.py
│  ├─ test_word_export.py
│  └─ test_server.py
├─ docs/superpowers/{specs,plans}/  # 设计与计划（已存在）
├─ build.py              # 绿色文件夹组装（下载嵌入式 Python、装 wheel、_pth、bat）
├─ .gitignore            # 子目录级忽略（runtime 构建产物、缓存）
└─ README.md             # 使用说明 + 隐私红线 + 验收清单（Task 12）
```

---

### Task 1: 项目骨架与上游 vendoring

**Files:**
- Create: `wechat-vault-app/.gitignore`
- Create: `vendor/scripts/`（自上游拷贝）、`vendor/UPSTREAM.txt`
- Create: `tests/conftest.py`、`tests/test_smoke.py`
- Create: `app/`、`app/static/` 空目录（后续任务填充）

**Interfaces:**
- Consumes: 上游仓库（本会话已克隆在 `/tmp/yichen-skills`，若不存在则重新浅克隆）
- Produces: `vendor/scripts/vault_cli.py` 等全部上游脚本；`tests/conftest.py` 的 `APP_PATH` fixture 与 sys.path 注入（后续所有测试依赖）

- [ ] **Step 1: 拷贝上游脚本到 vendor**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system/wechat-vault-app
[ -d /tmp/yichen-skills ] || git clone --depth 1 https://github.com/mcncarl/yichen-skills.git /tmp/yichen-skills
mkdir -p vendor app/static tests
cp -R /tmp/yichen-skills/yichen-wechat-local-vault/scripts vendor/scripts
git -C /tmp/yichen-skills rev-parse HEAD   # 记录 commit，写入下一步文件
```

- [ ] **Step 2: 写 vendor/UPSTREAM.txt**（commit 用上一步输出的实际值）

```
上游仓库: https://github.com/mcncarl/yichen-skills
目录: yichen-wechat-local-vault
commit: <Step1 输出的 40 位哈希>
拉取日期: 2026-12-09
拉取方式: git clone --depth 1 后整目录拷贝 scripts/
改动: 无（vendor 脚本只读，永不修改）
```

- [ ] **Step 3: 写 .gitignore 与 conftest**

`.gitignore`（覆盖父级遗漏的 Python 产物；父级已有 `dist`/`node_modules`）：

```gitignore
__pycache__/
*.pyc
.pytest_cache/
build-wheels/
runtime/
```

`tests/conftest.py`：

```python
import sys
from pathlib import Path

APP_PATH = Path(__file__).resolve().parent.parent / "app"
if str(APP_PATH) not in sys.path:
    sys.path.insert(0, str(APP_PATH))
```

`tests/test_smoke.py`：

```python
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_vendor_scripts_exist():
    scripts = ROOT / "vendor" / "scripts"
    for name in ("vault_cli.py", "snapshot_reader.py", "snapshot_workflows.py", "windows_live.py"):
        assert (scripts / name).is_file(), f"缺少上游脚本 {name}"


def test_app_dirs_exist():
    assert (ROOT / "app").is_dir()
    assert (ROOT / "app" / "static").is_dir()
```

- [ ] **Step 4: 运行冒烟测试与全脚本编译检查**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system/wechat-vault-app
python3 -m pip install pytest --quiet 2>/dev/null; python3 -m pytest tests/test_smoke.py -v
python3 - <<'EOF'
import compileall, sys
ok = compileall.compile_dir("vendor/scripts", quiet=2, force=True)
sys.exit(0 if ok else 1)
print("vendor 脚本全部可编译")
EOF
```

Expected: 2 个测试 PASS；vendor 全部 .py 编译无错（证明拷贝完整）。

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/.gitignore wechat-vault-app/vendor wechat-vault-app/tests wechat-vault-app/app/static
git commit -m "feat(wechat-vault-app): vendored upstream scripts and project scaffold"
```

---

### Task 2: vault_runner 核心命令层

**Files:**
- Create: `app/vault_runner.py`
- Test: `tests/test_vault_runner.py`

**Interfaces:**
- Consumes: `vendor/scripts/vault_cli.py`（subprocess，测试中 mock）
- Produces:
  - `build_command(args: list[str], *, python: str | None = None) -> list[str]`
  - `parse_output(text: str) -> object | None`
  - `run_vault(args: list[str], *, timeout: float = 600, python: str | None = None) -> VaultResult`
  - `python_exe() -> str`
  - dataclass `VaultResult(ok, data, error, raw, returncode)`

- [ ] **Step 1: 写失败测试**

`tests/test_vault_runner.py`：

```python
import subprocess
from types import SimpleNamespace

import pytest
import vault_runner as vr


class FakeCompleted:
    def __init__(self, returncode, stdout, stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_build_command_requires_snapshot_or_windows_first():
    with pytest.raises(ValueError):
        vr.build_command(["history", "chat1"])


def test_build_command_appends_format_for_snapshot():
    cmd = vr.build_command(["snapshot", "--snapshot", "/p", "status"])
    assert cmd[1].endswith("vault_cli.py")
    assert cmd[-2:] == ["--format", "json"]


def test_build_command_appends_format_for_windows_images():
    cmd = vr.build_command(["windows", "images", "chat1", "--decode"])
    assert cmd[-2:] == ["--format", "json"]


def test_build_command_no_format_for_discover_and_capture():
    assert "--format" not in vr.build_command(["windows", "discover"])
    assert "--format" not in vr.build_command(
        ["windows", "capture", "--scope", "all", "--mode", "full", "--source-id", "x"]
    )


def test_build_command_explicit_python():
    cmd = vr.build_command(["windows", "discover"], python="/custom/python.exe")
    assert cmd[0] == "/custom/python.exe"


def test_parse_output_whole_json():
    assert vr.parse_output('{"a": 1}\n') == {"a": 1}


def test_parse_output_json_with_prefix_junk():
    assert vr.parse_output('警告行\n{"a": 1}') == {"a": 1}


def test_parse_output_invalid():
    assert vr.parse_output("not json at all") is None
    assert vr.parse_output("") is None


def _patch_run(monkeypatch, fake):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: fake)


def test_run_vault_ok(monkeypatch):
    _patch_run(monkeypatch, FakeCompleted(0, '{"count": 3}'))
    result = vr.run_vault(["snapshot", "--snapshot", "/p", "status"])
    assert result.ok and result.data == {"count": 3}


def test_run_vault_failed_json_reason(monkeypatch):
    _patch_run(monkeypatch, FakeCompleted(2, '{"status": "failed", "reason": "需要微信在线"}'))
    result = vr.run_vault(["windows", "capture", "--source-id", "x"])
    assert not result.ok and result.error == "需要微信在线"


def test_run_vault_failed_stderr_tail(monkeypatch):
    _patch_run(monkeypatch, FakeCompleted(1, "", "boom"))
    result = vr.run_vault(["windows", "discover"])
    assert not result.ok and "boom" in result.error


def test_run_vault_timeout(monkeypatch):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="x", timeout=1)
    monkeypatch.setattr(subprocess, "run", boom)
    result = vr.run_vault(["windows", "discover"], timeout=1)
    assert not result.ok and "超时" in result.error
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_vault_runner.py -v`
Expected: 全部 ERROR/FAIL（`No module named 'vault_runner'`）

- [ ] **Step 3: 实现 app/vault_runner.py**

```python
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
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_vault_runner.py -v`
Expected: 14 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/vault_runner.py wechat-vault-app/tests/test_vault_runner.py
git commit -m "feat(wechat-vault-app): vault_runner core command layer"
```

---

### Task 3: vault_runner 高层封装

**Files:**
- Modify: `app/vault_runner.py`（追加高层函数）
- Test: `tests/test_vault_runner.py`（追加）

**Interfaces:**
- Consumes: Task 2 的 `run_vault`/`VaultResult`
- Produces（server 与 word_export 依赖的完整签名）:
  - `windows_discover() -> VaultResult`（返回 `{accounts:[{source_id, chat_databases}], weixin_processes, memory_read}`）
  - `windows_capture(source_id: str, *, mode: str = "full", max_db_mib: int = 512) -> VaultResult`
  - `windows_images(chat_id: str, *, snapshot: str | None = None, message_ids: list[str] | None = None) -> VaultResult`
  - `snapshot_query(snapshot: str, *args: str, timeout: float = 300.0) -> VaultResult`

- [ ] **Step 1: 追加失败测试**

追加到 `tests/test_vault_runner.py`：

```python
def test_windows_discover_command(monkeypatch):
    captured = {}

    def fake_run(args, *, timeout, python=None):
        captured["args"] = args
        captured["timeout"] = timeout
        return FakeCompleted(0, '{"accounts": []}')

    monkeypatch.setattr(vr, "run_vault", fake_run)
    result = vr.windows_discover()
    assert result.ok
    assert captured["args"] == ["windows", "discover"]
    assert captured["timeout"] == 60


def test_windows_capture_command(monkeypatch):
    captured = {}

    def fake_run(args, *, timeout, python=None):
        captured["args"] = args
        captured["timeout"] = timeout
        return FakeCompleted(0, '{"snapshot": "/s/new"}')

    monkeypatch.setattr(vr, "run_vault", fake_run)
    result = vr.windows_capture("abc123", mode="incremental", max_db_mib=2048)
    assert result.ok
    assert captured["args"] == [
        "windows", "capture", "--scope", "all", "--mode", "incremental",
        "--source-id", "abc123", "--max-db-mib", "2048",
    ]
    assert captured["timeout"] >= 1800


def test_windows_images_command(monkeypatch):
    captured = {}

    def fake_run(args, *, timeout, python=None):
        captured["args"] = args
        return FakeCompleted(0, '{"images": []}')

    monkeypatch.setattr(vr, "run_vault", fake_run)
    result = vr.windows_images("chat1", snapshot="/s/p", message_ids=["m1", "m2"])
    assert result.ok
    assert captured["args"] == [
        "windows", "images", "chat1", "--snapshot", "/s/p",
        "--message-id", "m1", "--message-id", "m2", "--decode", "--format", "json",
    ]


def test_snapshot_query_command(monkeypatch):
    captured = {}

    def fake_run(args, *, timeout, python=None):
        captured["args"] = args
        return FakeCompleted(0, '{"count": 0}')

    monkeypatch.setattr(vr, "run_vault", fake_run)
    vr.snapshot_query("/s/p", "history", "chat1", "--limit", "5000", "--offset", "0", "--type", "text")
    assert captured["args"] == [
        "snapshot", "--snapshot", "/s/p", "history", "chat1",
        "--limit", "5000", "--offset", "0", "--type", "text", "--format", "json",
    ]
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_vault_runner.py -v -k "discover or capture_command or images_command or snapshot_query"`
Expected: 4 FAIL（`AttributeError: ... has no attribute 'windows_discover'`）

- [ ] **Step 3: 追加实现**

追加到 `app/vault_runner.py` 末尾：

```python
def windows_discover():
    """列出本机账号（匿名 source_id）；不读内存。"""
    return run_vault(["windows", "discover"], timeout=60)


def windows_capture(source_id, *, mode="full", max_db_mib=512):
    """全量采集并解密到新的不可变快照；mode=incremental 复用未变化库。"""
    return run_vault(
        ["windows", "capture", "--scope", "all", "--mode", mode,
         "--source-id", source_id, "--max-db-mib", str(max_db_mib)],
        timeout=3600,
    )


def windows_images(chat_id, *, snapshot=None, message_ids=None):
    """定位并解码聊天图片；message_ids 按批精确取图，绕开单次 limit。"""
    args = ["windows", "images", chat_id]
    if snapshot:
        args += ["--snapshot", str(snapshot)]
    for mid in message_ids or []:
        args += ["--message-id", str(mid)]
    args += ["--decode"]
    return run_vault(args, timeout=900)


def snapshot_query(snapshot, *args, timeout=300.0):
    """执行 snapshot 只读查询：snapshot --snapshot P <sub> [args...]。"""
    return run_vault(["snapshot", "--snapshot", str(snapshot), *[str(a) for a in args]], timeout=timeout)
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_vault_runner.py -v`
Expected: 18 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/vault_runner.py wechat-vault-app/tests/test_vault_runner.py
git commit -m "feat(wechat-vault-app): vault high-level command wrappers"
```

---

### Task 4: snapshot_state（latest.json 读取）

**Files:**
- Create: `app/snapshot_state.py`
- Test: `tests/test_snapshot_state.py`

**Interfaces:**
- Consumes: Windows 环境变量 `LOCALAPPDATA`（测试中 monkeypatch）
- Produces:
  - `private_root() -> Path | None`（`%LOCALAPPDATA%\YichenWeChatVault\windows-live`，与上游 windows_live.py 一致）
  - `latest_snapshot() -> Path | None`（无/损坏/目录不存在时返回 None，不抛异常）
  - `latest_receipt() -> dict | None`（latest.json 原始回执，供状态页展示采集元信息）

- [ ] **Step 1: 写失败测试**

`tests/test_snapshot_state.py`：

```python
import json
from pathlib import Path

import snapshot_state as ss


def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path / "YichenWeChatVault" / "windows-live"
    (root / "snapshots").mkdir(parents=True)
    return root


def test_no_localappdata(monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert ss.private_root() is None
    assert ss.latest_snapshot() is None
    assert ss.latest_receipt() is None


def test_missing_latest_json(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    assert ss.latest_snapshot() is None
    assert ss.latest_receipt() is None


def test_valid_latest_json(monkeypatch, tmp_path):
    root = _env(monkeypatch, tmp_path)
    snap = root / "snapshots" / "uuid-1"
    snap.mkdir()
    (root / "latest.json").write_text(
        json.dumps({"snapshot": str(snap), "snapshot_id": "uuid-1"}), encoding="utf-8"
    )
    assert ss.latest_snapshot() == snap
    assert ss.latest_receipt()["snapshot_id"] == "uuid-1"


def test_broken_latest_json(monkeypatch, tmp_path):
    root = _env(monkeypatch, tmp_path)
    (root / "latest.json").write_text("{bad json", encoding="utf-8")
    assert ss.latest_snapshot() is None
    assert ss.latest_receipt() is None


def test_latest_points_to_missing_dir(monkeypatch, tmp_path):
    root = _env(monkeypatch, tmp_path)
    (root / "latest.json").write_text(
        json.dumps({"snapshot": str(root / "snapshots" / "gone")}), encoding="utf-8"
    )
    assert ss.latest_snapshot() is None
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_snapshot_state.py -v`
Expected: 全部 ERROR（`No module named 'snapshot_state'`）

- [ ] **Step 3: 实现 app/snapshot_state.py**

```python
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
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_snapshot_state.py -v`
Expected: 5 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/snapshot_state.py wechat-vault-app/tests/test_snapshot_state.py
git commit -m "feat(wechat-vault-app): snapshot state reader"
```

---

### Task 5: jobs（后台任务管理）

**Files:**
- Create: `app/jobs.py`
- Test: `tests/test_jobs.py`

**Interfaces:**
- Produces:
  - dataclass `Job(id, kind, state, started_at, finished_at, detail, result, error, log)`；`Job.to_json() -> dict`（含 `elapsed_seconds`）
  - `JobManager.start(kind: str, fn) -> Job`——fn(job) 在后台线程执行；已有任务运行时抛 `BusyError`（采集与导出互斥）
  - `JobManager.running() -> Job | None`、`JobManager.get(job_id) -> Job | None`、`JobManager.last(kind) -> Job | None`
  - `BusyError(RuntimeError)`

- [ ] **Step 1: 写失败测试**

`tests/test_jobs.py`：

```python
import time

import pytest

import jobs


def test_job_success():
    mgr = jobs.JobManager()
    job = mgr.start("capture", lambda job: {"snapshot": "/s/x"})
    deadline = time.time() + 2
    while job.state == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert job.state == "done"
    assert job.result == {"snapshot": "/s/x"}
    assert mgr.get(job.id) is job
    assert mgr.last("capture") is job
    payload = job.to_json()
    assert payload["kind"] == "capture" and payload["state"] == "done"
    assert payload["elapsed_seconds"] >= 0


def test_job_failure_records_error():
    mgr = jobs.JobManager()

    def boom(job):
        raise RuntimeError("采集失败")

    job = mgr.start("capture", boom)
    deadline = time.time() + 2
    while job.state == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert job.state == "failed"
    assert "采集失败" in job.error


def test_busy_rejects_second_job():
    mgr = jobs.JobManager()
    started = threading_start_slow(mgr)

    def slow(job):
        time.sleep(0.4)
        return None

    mgr.start("capture", slow)
    with pytest.raises(jobs.BusyError):
        mgr.start("export", lambda job: None)
    del started


def threading_start_slow(mgr):
    return mgr.running()


def test_running_returns_active_then_none():
    mgr = jobs.JobManager()

    def slow(job):
        time.sleep(0.3)
        return 1

    job = mgr.start("export", slow)
    assert mgr.running() is job
    deadline = time.time() + 2
    while mgr.running() is not None and time.time() < deadline:
        time.sleep(0.02)
    assert mgr.running() is None


def test_detail_visible_during_run():
    mgr = jobs.JobManager()
    observed = {}

    def work(job):
        job.detail["stage"] = "pull"
        observed["during"] = job.to_json()["detail"]
        return 1

    job = mgr.start("export", work)
    deadline = time.time() + 2
    while job.state == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert observed["during"]["stage"] == "pull"
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_jobs.py -v`
Expected: 全部 ERROR（`No module named 'jobs'`）

- [ ] **Step 3: 实现 app/jobs.py**

```python
"""后台任务管理：同一时间仅一个任务（采集与导出互斥），前端轮询状态。"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field


class BusyError(RuntimeError):
    pass


@dataclass
class Job:
    id: str
    kind: str
    state: str = "running"  # running | done | failed
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    detail: dict = field(default_factory=dict)
    result: object = None
    error: str | None = None
    log: list = field(default_factory=list)

    def to_json(self):
        elapsed = (self.finished_at or time.time()) - self.started_at
        return {
            "id": self.id,
            "kind": self.kind,
            "state": self.state,
            "elapsed_seconds": round(elapsed, 1),
            "detail": self.detail,
            "result": self.result,
            "error": self.error,
            "log": list(self.log[-50:]),
        }


class JobManager:
    def __init__(self):
        self._jobs = {}
        self._lock = threading.Lock()

    def running(self):
        with self._lock:
            for job in self._jobs.values():
                if job.state == "running":
                    return job
        return None

    def last(self, kind):
        with self._lock:
            found = [j for j in self._jobs.values() if j.kind == kind]
            return found[-1] if found else None

    def get(self, job_id):
        with self._lock:
            return self._jobs.get(job_id)

    def start(self, kind, fn):
        current = self.running()
        if current is not None:
            raise BusyError(f"已有任务在运行（{current.kind}），请等待完成")
        job = Job(id=uuid.uuid4().hex[:12], kind=kind)

        def _run():
            try:
                job.result = fn(job)
                job.state = "done"
            except Exception as exc:  # noqa: BLE001 - 任务边界必须兜底
                job.state = "failed"
                job.error = str(exc) or exc.__class__.__name__
            finally:
                job.finished_at = time.time()

        with self._lock:
            self._jobs[job.id] = job
        threading.Thread(target=_run, daemon=True, name=f"job-{job.id}").start()
        return job
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_jobs.py -v`
Expected: 5 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/jobs.py wechat-vault-app/tests/test_jobs.py
git commit -m "feat(wechat-vault-app): background job manager with mutual exclusion"
```

---

### Task 6: docx_writer（自研 OOXML 写入器）

**Files:**
- Create: `app/docx_writer.py`
- Test: `tests/test_docx_writer.py`

**Interfaces:**
- Produces:
  - `image_size(data: bytes) -> tuple[int, int] | None`（支持 PNG/JPEG/GIF/BMP 头解析）
  - `image_extension(data: bytes) -> str`（"png"/"jpeg"/"gif"/"bmp"/"bin"）
  - `Document` 类：`add_paragraph(text: str, *, bold=False, size=11, color=None) -> None`、`add_image(data: bytes, *, max_width_emu=5400000) -> bool`、`save(path) -> None`
  - 常量 `EMU_MAX_WIDTH = 5400000`（≈15cm，A4 页宽内）

- [ ] **Step 1: 写失败测试**

`tests/test_docx_writer.py`：

```python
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
    wide = bytes.fromhex("89504e470d0a1a0a0000000d49484452000007d0000003e8080600000")  # 仅头不完整
    # 用 Document 内部逻辑验证：手动调 _scaled_extent
    ext = dw._scaled_extent(2000, 1000)
    assert ext == (5400000, 2700000)
    ext2 = dw._scaled_extent(1000, 1000)
    assert ext2 == (2700000, 2700000)
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_docx_writer.py -v`
Expected: 全部 ERROR（`No module named 'docx_writer'`）

- [ ] **Step 3: 实现 app/docx_writer.py**

```python
"""自研最小 OOXML(.docx) 写入器：zipfile + 手写 XML，零第三方依赖。

只覆盖本项目需要的能力：段落（字体/字号/加粗/颜色）与内嵌图片。
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

EMU_MAX_WIDTH = 5400000  # ≈15cm（A4 除去 2.54cm 边距后可用）
FONT_EAST_ASIA = "微软雅黑"

_W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_R_NS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def image_size(data):
    """解析图片尺寸（宽, 高）；不支持的格式返回 None。"""
    if len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h = int.from_bytes(data[i + 5:i + 7], "big")
                w = int.from_bytes(data[i + 7:i + 9], "big")
                return w, h
            i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
        return None
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if data[:2] == b"BM" and len(data) >= 26:
        return int.from_bytes(data[18:22], "little"), int.from_bytes(data[22:26], "little")
    return None


def image_extension(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:2] == b"BM":
        return "bmp"
    return "bin"


def _scaled_extent(width, height, max_width=EMU_MAX_WIDTH):
    if width <= 0 or height <= 0:
        return None
    scale = min(1.0, max_width / width)
    return int(width * scale), int(height * scale)


def _run_xml(text, *, bold=False, size=11, color=None):
    props = [f'<w:rFonts w:ascii="{FONT_EAST_ASIA}" w:eastAsia="{FONT_EAST_ASIA}"/>']
    if bold:
        props.append("<w:b/>")
    if color:
        props.append(f'<w:color w:val="{color}"/>')
    props.append(f'<w:sz w:val="{size * 2}"/>')  # 半磅
    rpr = "<w:rPr>" + "".join(props) + "</w:rPr>"
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


class Document:
    def __init__(self):
        self._body = []
        self._media = []  # list[(bytes, ext)]
        self._rels = []

    def add_paragraph(self, text, *, bold=False, size=11, color=None):
        run = _run_xml(text, bold=bold, size=size, color=color) if text else ""
        self._body.append(f"<w:p>{run}</w:p>")

    def add_image(self, data, *, max_width=EMU_MAX_WIDTH):
        size = image_size(data)
        ext = image_extension(data)
        if size is None or ext == "bin":
            return False
        extent = _scaled_extent(size[0], size[1], max_width)
        if extent is None:
            return False
        index = len(self._media) + 1
        rel_id = f"rIdImg{index}"
        self._media.append((data, ext))
        self._rels.append(
            f'<Relationship Id="{rel_id}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
            f'Target="media/image{index}.{ext}"/>'
        )
        cx, cy = extent
        drawing = (
            '<w:r><w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            f'<wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:docPr id="{index}" name="Image{index}"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:nvPicPr><pic:cNvPr id="0" name="image"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
        )
        self._body.append(f"<w:p>{drawing}</w:p>")
        return True

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Default Extension="jpeg" ContentType="image/jpeg"/>'
            '<Default Extension="gif" ContentType="image/gif"/>'
            '<Default Extension="bmp" ContentType="image/bmp"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdDoc" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>'
        )
        doc_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(self._rels) + "</Relationships>"
        )
        document = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document {_W_NS} {_R_NS}><w:body>'
            + "".join(self._body)
            + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr>'
            "</w:body></w:document>"
        )
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", root_rels)
            zf.writestr("word/document.xml", document)
            zf.writestr("word/_rels/document.xml.rels", doc_rels)
            for i, (data, ext) in enumerate(self._media, start=1):
                zf.writestr(f"word/media/image{i}.{ext}", data)
        return path
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_docx_writer.py -v`
Expected: 10 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/docx_writer.py wechat-vault-app/tests/test_docx_writer.py
git commit -m "feat(wechat-vault-app): minimal OOXML docx writer"
```

---

### Task 7: word_export 纯逻辑（过滤/合并/条目构造）

**Files:**
- Create: `app/word_export.py`
- Test: `tests/test_word_export.py`

**Interfaces:**
- Produces:
  - 常量 `TEXT_TYPE=1`、`IMAGE_TYPE=3`、`PAGE_SIZE=5000`、`IMAGE_CHUNK=100`
  - `filter_merge(text_rows: list[dict], image_rows: list[dict]) -> list[dict]`（仅保留正确类型，按 (timestamp, message_id) 排序）
  - `speaker_text(item: dict, is_group: bool) -> str`（私聊 outgoing 省略发言人；unknown 不猜）
  - `build_export_items(rows, images_by_id) -> list[dict]`（条目含 date/time/speaker/direction/kind/text|image_path|image_error；timestamp=0 的行丢弃）
  - `class ExportError(RuntimeError)`

- [ ] **Step 1: 写失败测试**

`tests/test_word_export.py`：

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_word_export.py -v`
Expected: 全部 ERROR（`No module named 'word_export'`）

- [ ] **Step 3: 实现 app/word_export.py（纯逻辑部分）**

```python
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
                reason = info.get("decode_error") or info.get("status") or "未解码"
                item["image_error"] = str(reason)
        items.append(item)
    return items
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_word_export.py -v`
Expected: 9 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/word_export.py wechat-vault-app/tests/test_word_export.py
git commit -m "feat(wechat-vault-app): word export filtering and merge logic"
```

---

### Task 8: word_export 编排（分页拉取/图片解码/文档生成）

**Files:**
- Modify: `app/word_export.py`（追加编排函数）
- Test: `tests/test_word_export.py`（追加）

**Interfaces:**
- Consumes: Task 3 `vault_runner.snapshot_query` / `windows_images`（测试注入 fake runner）；Task 6 `Document`；Task 7 纯逻辑
- Produces:
  - `collect_history(runner, snapshot, chat_id, type_name, start, end) -> list[dict]`（`--limit 5000 --offset` 循环至短页）
  - `decode_images(runner, snapshot, chat_id, image_rows, progress=None) -> dict[str, dict]`（message_id 分块 `windows images --decode`）
  - `generate_document(items, meta, out_path) -> Path`
  - `run_export(runner, snapshot, chat_id, chat_name, is_group, start, end, out_dir, progress=None) -> dict`（返回 `{output, count, images, decoded}`）
  - fake runner 协议（测试用）：`snapshot_query(snapshot, *args) -> VaultResult`、`windows_images(chat_id, *, snapshot, message_ids) -> VaultResult`

- [ ] **Step 1: 追加失败测试**

追加到 `tests/test_word_export.py`：

```python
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
```

注：测试文件顶部已导入 `we`（Task 7 中 `import word_export as we`）。

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_word_export.py -v -k "collect or decode or generate or run_export"`
Expected: 7 FAIL（`AttributeError: module 'word_export' has no attribute 'collect_history'`）

- [ ] **Step 3: 追加实现**

追加到 `app/word_export.py` 末尾：

```python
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
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_word_export.py -v`
Expected: 16 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/word_export.py wechat-vault-app/tests/test_word_export.py
git commit -m "feat(wechat-vault-app): word export orchestration with paging and chunked image decode"
```

---

### Task 9: server（路由 + 静态白名单 + 任务接口 + 下载）

**Files:**
- Create: `app/server.py`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: Task 3 `vr.*`、Task 4 `snapshot_state`、Task 5 `jobs.JobManager/BusyError`、Task 8 `word_export.run_export`（测试中全部 monkeypatch）
- Produces:
  - `make_server(port: int = 0) -> ThreadingHTTPServer`、`main()`（端口 8765-8775 顺延 + `webbrowser.open`）
  - `ROUTES: dict[(method, path) -> callable] -> (status, payload)`
  - 14 个接口（13 个 JSON + `/api/image` 单图解码）；文件下载统一约定：payload 含 `_file`（+ 可选 `_filename`、`_content_type`）
  - `_reset_for_tests()`（测试隔离：重建 manager 与导出指针）

- [ ] **Step 1: 写失败测试**

`tests/test_server.py`：

```python
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import server
import snapshot_state
import vault_runner as vr
import word_export
from vault_runner import VaultResult


class _Client:
    def __init__(self, base):
        self.base = base

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def post(self, path, body):
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data,
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def get_raw(self, path):
        with urllib.request.urlopen(self.base + path) as resp:
            return resp.status, resp.read(), dict(resp.headers)


@pytest.fixture()
def client(monkeypatch, tmp_path):
    server._reset_for_tests()
    snap = tmp_path / "snapshot-1"
    snap.mkdir()
    monkeypatch.setattr(snapshot_state, "latest_snapshot", lambda: snap)
    monkeypatch.setattr(snapshot_state, "latest_receipt", lambda: None)
    srv = server.make_server(port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield _Client(f"http://127.0.0.1:{srv.server_address[1]}")
    srv.shutdown()
    srv.server_close()


def _wait_job(client, job_id, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status, payload = client.get(f"/api/capture/status?job_id={job_id}")
        if payload.get("state") != "running":
            return payload
        time.sleep(0.05)
    raise AssertionError("任务未在超时内结束")


def test_status_without_snapshot(client, monkeypatch):
    monkeypatch.setattr(snapshot_state, "latest_snapshot", lambda: None)
    status, payload = client.get("/api/status")
    assert status == 200 and payload["available"] is False


def test_status_with_snapshot_and_detail(client, monkeypatch):
    monkeypatch.setattr(vr, "snapshot_query",
                       lambda s, *a, timeout=300.0: VaultResult(ok=True, data={"profile": "full-snapshot-v1"}))
    status, payload = client.get("/api/status")
    assert status == 200 and payload["available"] is True
    assert payload["detail"]["profile"] == "full-snapshot-v1"


def test_sessions_args_and_passthrough(client, monkeypatch):
    calls = {}

    def fake_query(snapshot, *args, timeout=300.0):
        calls["args"] = list(args)
        return VaultResult(ok=True, data={"count": 0, "sessions": []})

    monkeypatch.setattr(vr, "snapshot_query", fake_query)
    status, payload = client.get("/api/sessions?limit=50")
    assert status == 200
    assert calls["args"] == ["sessions", "--limit", "50"]


def test_history_requires_chat_id(client):
    status, payload = client.get("/api/history")
    assert status == 400 and "chat_id" in payload["error"]


def test_history_args(client, monkeypatch):
    calls = {}

    def fake_query(snapshot, *args, timeout=300.0):
        calls["args"] = list(args)
        return VaultResult(ok=True, data={"messages": []})

    monkeypatch.setattr(vr, "snapshot_query", fake_query)
    status, _ = client.get(
        "/api/history?chat_id=c1&start=2026-05-01&end=2026-05-02&type=text&limit=100&offset=300")
    assert status == 200
    assert calls["args"] == [
        "history", "c1", "--start", "2026-05-01", "--end", "2026-05-02",
        "--type", "text", "--limit", "100", "--offset", "300", "--format", "json",
    ]


def test_search_all_and_scoped(client, monkeypatch):
    calls = []

    def fake_query(snapshot, *args, timeout=300.0):
        calls.append(list(args))
        return VaultResult(ok=True, data={"messages": []})

    monkeypatch.setattr(vr, "snapshot_query", fake_query)
    client.get("/api/search?keyword=测试")
    client.get("/api/search?keyword=测试&chat_id=c1")
    assert calls[0][:4] == ["search", "--all", "测试", "--limit"]
    assert calls[1][:4] == ["search", "c1", "测试", "--limit"]


def test_stats_args(client, monkeypatch):
    calls = {}

    def fake_query(snapshot, *args, timeout=300.0):
        calls["args"] = list(args)
        return VaultResult(ok=True, data={"total": 0})

    monkeypatch.setattr(vr, "snapshot_query", fake_query)
    status, _ = client.get("/api/stats?chat_id=c1&start=2026-05-01")
    assert status == 200
    assert calls["args"] == ["stats", "c1", "--start", "2026-05-01", "--format", "json"]


def test_discover_passthrough_and_error(client, monkeypatch):
    monkeypatch.setattr(vr, "windows_discover",
                       lambda: VaultResult(ok=True, data={"accounts": [], "weixin_processes": []}))
    status, payload = client.get("/api/capture/discover")
    assert status == 200 and payload["accounts"] == []
    monkeypatch.setattr(vr, "windows_discover", lambda: VaultResult(ok=False, error="数据目录缺失"))
    status, payload = client.get("/api/capture/discover")
    assert status == 502 and payload["error"] == "数据目录缺失"


def test_capture_start_incremental_when_snapshot_exists(client, monkeypatch):
    monkeypatch.setattr(vr, "windows_capture",
                       lambda sid, *, mode="full", max_db_mib=512:
                       VaultResult(ok=True, data={"snapshot": "C:/new"}))
    status, payload = client.post("/api/capture/start", {"source_id": "sid1"})
    assert status == 202 and payload["mode"] == "incremental"
    job = _wait_job(client, payload["job_id"])
    assert job["state"] == "done" and job["result"]["snapshot"] == "C:/new"


def test_capture_start_full_without_snapshot(client, monkeypatch, tmp_path):
    monkeypatch.setattr(snapshot_state, "latest_snapshot", lambda: None)
    seen = {}

    def fake_capture(sid, *, mode="full", max_db_mib=512):
        seen["mode"] = mode
        return VaultResult(ok=True, data={"snapshot": "C:/first"})

    monkeypatch.setattr(vr, "windows_capture", fake_capture)
    status, payload = client.post("/api/capture/start", {"source_id": "sid1"})
    assert status == 202 and payload["mode"] == "full"
    _wait_job(client, payload["job_id"])
    assert seen["mode"] == "full"


def test_capture_start_validates_body(client):
    assert client.post("/api/capture/start", {})[0] == 400
    assert client.post("/api/capture/start", {"source_id": " "})[0] == 400


def test_capture_failure_surfaces_error(client, monkeypatch):
    monkeypatch.setattr(vr, "windows_capture",
                       lambda sid, *, mode="full", max_db_mib=512:
                       VaultResult(ok=False, error="需要微信在线"))
    status, payload = client.post("/api/capture/start", {"source_id": "sid1"})
    job = _wait_job(client, payload["job_id"])
    assert job["state"] == "failed" and "微信在线" in job["error"]


def test_export_start_and_download(client, monkeypatch, tmp_path):
    def fake_run_export(runner, snapshot, chat_id, chat_name, is_group, start, end, out_dir, progress=None):
        if progress:
            progress("pull")
        target = Path(out_dir) / "微信聊天-x.docx"
        target.write_bytes(b"PK-fake-docx")
        return {"output": str(target), "count": 3, "images": 1, "decoded": 1}

    monkeypatch.setattr(word_export, "run_export", fake_run_export)
    status, payload = client.post("/api/export/start",
                                  {"chat_id": "c1", "chat_name": "老王", "is_group": False})
    assert status == 202 and "job_id" in payload
    deadline = time.time() + 5
    job = None
    while time.time() < deadline:
        _, job = client.get(f"/api/export/status?job_id={payload['job_id']}")
        if job["state"] != "running":
            break
        time.sleep(0.05)
    assert job["state"] == "done" and job["result"]["count"] == 3
    raw_status, raw, headers = client.get_raw("/api/export/download")
    assert raw_status == 200 and raw == b"PK-fake-docx"
    assert "attachment" in headers.get("Content-Disposition", "")
    assert "wordprocessingml" in headers.get("Content-Type", "")


def test_image_route_serves_decoded_png(client, monkeypatch, tmp_path):
    png = tmp_path / "img1.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    def fake_images(chat_id, *, snapshot=None, message_ids=None):
        return VaultResult(ok=True, data={"images": [
            {"message_id": message_ids[0], "preview_path": str(png)}
        ]})

    monkeypatch.setattr(vr, "windows_images", fake_images)
    raw_status, raw, headers = client.get_raw("/api/image?chat_id=c1&message_id=m1")
    assert raw_status == 200 and raw.startswith(b"\x89PNG")
    assert headers.get("Content-Type", "").startswith("image/png")


def test_static_whitelist(client, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "STATIC_DIR", tmp_path)
    (tmp_path / "app.js").write_text("console.log(1);", encoding="utf-8")
    status, payload = client.get("/app.js")
    assert status == 200
    assert client.get("/secrets.txt")[0] == 404


def test_unknown_api_and_bad_post(client):
    assert client.get("/api/nope")[0] == 404
    req = urllib.request.Request(client.base + "/api/capture/start", data=b"{bad",
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req)
        raise AssertionError("应返回 400")
    except urllib.error.HTTPError as exc:
        assert exc.code == 400
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_server.py -v`
Expected: 全部 ERROR（`No module named 'server'`）

- [ ] **Step 3: 实现 app/server.py**

```python
"""本地只读浏览服务：仅绑 127.0.0.1，标准库实现，无第三方依赖。"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import jobs
import snapshot_state
import vault_runner as vr
import word_export

HOST = "127.0.0.1"
PORT_RANGE = range(8765, 8776)
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_TYPES = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
}
IMAGE_TYPES = {".png": "image/png", ".jpeg": "image/jpeg", ".jpg": "image/jpeg",
               ".gif": "image/gif", ".bmp": "image/bmp"}
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

manager = jobs.JobManager()
EXPORT_DIR = Path(tempfile.mkdtemp(prefix="wechat-vault-export-"))
_state_lock = threading.Lock()
_export_file = None


def _reset_for_tests():
    global manager, _export_file
    manager = jobs.JobManager()
    with _state_lock:
        _export_file = None


def _clamp_int(value, default, lo, hi):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, parsed))


def _require_snapshot():
    snap = snapshot_state.latest_snapshot()
    return None if snap is None else str(snap)


def _passthrough(result):
    if not result.ok:
        return 502, {"error": result.error}
    return 200, result.data if isinstance(result.data, dict) else {"data": result.data}


def _need_snapshot_response():
    return 409, {"error": "尚无可用快照，请先在首页刷新快照"}


def route_status(params):
    running = manager.running()
    payload = {"available": False, "running": running.to_json() if running else None}
    receipt = snapshot_state.latest_receipt()
    if receipt:
        payload["capture_receipt"] = receipt
    snap = snapshot_state.latest_snapshot()
    if snap is not None:
        payload["available"] = True
        payload["snapshot"] = str(snap)
        result = vr.snapshot_query(str(snap), "status")
        if result.ok and isinstance(result.data, dict):
            payload["detail"] = result.data
        else:
            payload["warning"] = result.error
    return 200, payload


def route_discover(params):
    return _passthrough(vr.windows_discover())


def route_capture_start(body):
    source_id = str(body.get("source_id") or "").strip()
    if not source_id:
        return 400, {"error": "缺少 source_id（请先 discover 并选择账号）"}
    mode = "incremental" if snapshot_state.latest_snapshot() is not None else "full"

    def work(job):
        job.detail.update(stage="capture", mode=mode, source_id=source_id)
        result = vr.windows_capture(source_id, mode=mode)
        if not result.ok:
            raise RuntimeError(result.error or "采集失败")
        return result.data

    try:
        job = manager.start("capture", work)
    except jobs.BusyError as exc:
        return 409, {"error": str(exc)}
    return 202, {"job_id": job.id, "mode": mode}


def _job_for(kind, job_id):
    if job_id:
        return manager.get(job_id)
    running = manager.running()
    if running is not None and running.kind == kind:
        return running
    return manager.last(kind)


def _route_job_status(kind):
    def route(params):
        job = _job_for(kind, params.get("job_id"))
        if job is None:
            return 404, {"error": f"没有 {kind} 任务"}
        return 200, job.to_json()
    return route


def route_sessions(params):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    return _passthrough(vr.snapshot_query(snap, "sessions", "--limit",
                                          str(_clamp_int(params.get("limit"), 100, 1, 5000))))


def route_unread(params):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    return _passthrough(vr.snapshot_query(snap, "unread", "--limit",
                                          str(_clamp_int(params.get("limit"), 50, 1, 5000))))


def route_chats(params):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    args = ["chats"]
    if params.get("query"):
        args += ["--query", str(params["query"])]
    return _passthrough(vr.snapshot_query(snap, *args))


def route_history(params):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    chat_id = str(params.get("chat_id") or "")
    if not chat_id:
        return 400, {"error": "缺少 chat_id"}
    args = ["history", chat_id]
    for key in ("start", "end", "type"):
        if params.get(key):
            args += ["--" + key, str(params[key])]
    args += ["--limit", str(_clamp_int(params.get("limit"), 100, 1, 5000)),
             "--offset", str(_clamp_int(params.get("offset"), 0, 0, 200000))]
    return _passthrough(vr.snapshot_query(snap, *args))


def route_search(params):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    keyword = str(params.get("keyword") or "").strip()
    if not keyword:
        return 400, {"error": "缺少 keyword"}
    args = ["search"]
    args.append(str(params["chat_id"]) if params.get("chat_id") else "--all")
    args.append(keyword)
    args += ["--limit", str(_clamp_int(params.get("limit"), 50, 1, 5000)),
             "--offset", str(_clamp_int(params.get("offset"), 0, 0, 200000))]
    return _passthrough(vr.snapshot_query(snap, *args))


def route_stats(params):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    chat_id = str(params.get("chat_id") or "")
    if not chat_id:
        return 400, {"error": "缺少 chat_id"}
    args = ["stats", chat_id]
    for key in ("start", "end"):
        if params.get(key):
            args += ["--" + key, str(params[key])]
    return _passthrough(vr.snapshot_query(snap, *args))


def route_image(params):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    chat_id = str(params.get("chat_id") or "")
    message_id = str(params.get("message_id") or "")
    if not chat_id or not message_id:
        return 400, {"error": "缺少 chat_id 或 message_id"}
    result = vr.windows_images(chat_id, snapshot=snap, message_ids=[message_id])
    if not result.ok:
        return 502, {"error": result.error}
    entries = (result.data or {}).get("images") or []
    entry = entries[0] if entries else {}
    if not entry.get("preview_path"):
        return 404, {"error": entry.get("decode_error") or entry.get("status") or "图片未解码"}
    path = Path(entry["preview_path"])
    return 200, {"_file": str(path), "_filename": path.name,
                  "_content_type": IMAGE_TYPES.get(path.suffix.lower(), "application/octet-stream")}


def route_export_start(body):
    snap = _require_snapshot()
    if snap is None:
        return _need_snapshot_response()
    chat_id = str(body.get("chat_id") or "").strip()
    if not chat_id:
        return 400, {"error": "缺少 chat_id"}
    chat_name = str(body.get("chat_name") or "").strip() or chat_id
    is_group = bool(body.get("is_group"))
    start = body.get("start") or None
    end = body.get("end") or None

    def work(job):
        global _export_file
        job.detail["stage"] = "export"

        def progress(*values):
            job.detail["progress"] = [str(v) for v in values]

        info = word_export.run_export(vr, snap, chat_id, chat_name, is_group,
                                      start, end, EXPORT_DIR, progress)
        with _state_lock:
            _export_file = info["output"]
        return info

    try:
        job = manager.start("export", work)
    except jobs.BusyError as exc:
        return 409, {"error": str(exc)}
    return 202, {"job_id": job.id}


def route_export_download(params):
    with _state_lock:
        path = _export_file
    if not path or not Path(path).is_file():
        return 404, {"error": "没有可下载的导出文件，请先完成一次导出"}
    path = Path(path)
    return 200, {"_file": str(path), "_filename": path.name, "_content_type": DOCX_TYPE}


ROUTES = {
    ("GET", "/api/status"): route_status,
    ("GET", "/api/capture/discover"): route_discover,
    ("POST", "/api/capture/start"): route_capture_start,
    ("GET", "/api/capture/status"): _route_job_status("capture"),
    ("GET", "/api/sessions"): route_sessions,
    ("GET", "/api/unread"): route_unread,
    ("GET", "/api/chats"): route_chats,
    ("GET", "/api/history"): route_history,
    ("GET", "/api/search"): route_search,
    ("GET", "/api/stats"): route_stats,
    ("GET", "/api/image"): route_image,
    ("POST", "/api/export/start"): route_export_start,
    ("GET", "/api/export/status"): _route_job_status("export"),
    ("GET", "/api/export/download"): route_export_download,
}


class Handler(BaseHTTPRequestHandler):
    server_version = "WeChatVaultApp/1.0"

    def log_message(self, fmt, *args):
        pass  # pythonw 无控制台；静默访问日志

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _handle(self, method):
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            return self._serve_static(parsed.path)
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()} if method == "GET" else {}
        if method == "POST":
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                parsed_body = json.loads(raw.decode("utf-8")) if raw else {}
            except (UnicodeDecodeError, ValueError):
                return self._send_json(400, {"error": "请求体不是合法 JSON"})
            if not isinstance(parsed_body, dict):
                return self._send_json(400, {"error": "请求体必须是 JSON 对象"})
            params = parsed_body
        route = ROUTES.get((method, parsed.path))
        if route is None:
            return self._send_json(404, {"error": "接口不存在"})
        try:
            status, payload = route(params)
        except Exception as exc:  # noqa: BLE001 - 路由边界兜底
            status, payload = 500, {"error": f"服务器内部错误：{exc}"}
        if isinstance(payload, dict) and "_file" in payload:
            return self._send_file(payload["_file"], payload.get("_filename"),
                                   payload.get("_content_type", "application/octet-stream"))
        self._send_json(status, payload)

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, filename, content_type):
        data = Path(path).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition",
                         "attachment; filename*=UTF-8''" + quote(str(filename or "file")))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_static(self, path):
        name = (path or "/").lstrip("/") or "index.html"
        if name not in STATIC_TYPES:
            return self._send_json(404, {"error": "文件不存在"})
        file_path = STATIC_DIR / name
        if not file_path.is_file():
            return self._send_json(404, {"error": "静态文件缺失（构建不完整）"})
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", STATIC_TYPES[name])
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def make_server(port=0):
    return ThreadingHTTPServer((HOST, port), Handler)


def main():
    server = None
    for port in PORT_RANGE:
        try:
            server = make_server(port)
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit("8765-8775 端口均被占用，无法启动")
    url = f"http://{HOST}:{server.server_address[1]}/"
    if sys.stdout:
        print(f"WeChat Vault 浏览器服务已启动：{url}", flush=True)
    threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 运行确认通过**

Run: `python3 -m pytest tests/test_server.py -v`
Expected: 15 PASS

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/server.py wechat-vault-app/tests/test_server.py
git commit -m "feat(wechat-vault-app): local http server with 14 routes and static whitelist"
```

---

### Task 10: 前端三件套（index.html / app.js / style.css）

**Files:**
- Create: `app/static/index.html`、`app/static/app.js`、`app/static/style.css`

**Interfaces:**
- Consumes: Task 9 的 14 个接口（含 `/api/image?chat_id=&message_id=` 直连 `<img src>`）
- Produces: 完整单页 UI（首页状态/采集、会话列表、聊天详情含图片与筛选、全局或当前会话搜索、Word 导出对话框与进度）

- [ ] **Step 1: 写 app/static/index.html**

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>微信本地库浏览器</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<header>
  <h1>微信本地库浏览器</h1>
  <nav>
    <button data-view="home" class="active">首页</button>
    <button data-view="sessions">会话</button>
    <button data-view="search">搜索</button>
  </nav>
  <span id="snapshot-badge">快照状态加载中…</span>
</header>

<main id="view-home" class="view">
  <section class="card" id="status-card"><p>加载中…</p></section>
  <section class="card">
    <button id="btn-discover" class="primary">刷新快照</button>
    <div id="capture-area"></div>
  </section>
  <section class="card">
    <p class="muted">首次使用：先在此电脑登录微信，再点击「刷新快照」完成首次全量采集；之后每次点击为增量刷新。全部数据仅保存在本机，程序不联网。</p>
  </section>
</main>

<main id="view-sessions" class="view hidden">
  <ul id="session-list" class="list"><li class="muted">加载中…</li></ul>
</main>

<main id="view-chat" class="view hidden">
  <div class="chat-toolbar">
    <button data-back="sessions">← 返回</button>
    <span id="chat-title"></span>
    <label>起 <input type="date" id="filter-start"></label>
    <label>止 <input type="date" id="filter-end"></label>
    <select id="filter-type">
      <option value="">全部类型</option>
      <option value="text">文字</option>
      <option value="image">图片</option>
      <option value="file">文件</option>
      <option value="link">链接</option>
      <option value="video">视频</option>
      <option value="voice">语音</option>
    </select>
    <button id="btn-apply-filter">筛选</button>
    <button id="btn-export" class="primary">导出 Word</button>
  </div>
  <div id="messages" class="messages"><p class="muted">加载中…</p></div>
</main>

<main id="view-search" class="view hidden">
  <div class="search-bar">
    <input id="search-keyword" placeholder="输入关键词">
    <label><input type="checkbox" id="search-global" checked> 全局</label>
    <button id="btn-search" class="primary">搜索</button>
  </div>
  <ul id="search-results" class="list"></ul>
</main>

<div id="export-dialog" class="overlay hidden">
  <div class="dialog card">
    <h3>导出聊天记录到 Word</h3>
    <p id="export-chat-label"></p>
    <label>开始日期 <input type="date" id="export-start"></label>
    <label>结束日期 <input type="date" id="export-end"></label>
    <p class="muted">只导出文字与图片（图片取本地最清晰副本）；系统消息、语音、文件等类型不导出。图片解码需要微信数据仍在原目录。</p>
    <div class="row">
      <button id="btn-export-confirm" class="primary">开始导出</button>
      <button data-close="export-dialog">取消</button>
    </div>
    <div id="export-progress" class="hidden"><p id="export-progress-text"></p></div>
  </div>
</div>

<div id="lightbox" class="overlay hidden"><img id="lightbox-img" alt="预览"></div>

<script src="app.js"></script>
</body>
</html>
```

- [ ] **Step 2: 写 app/static/app.js**

```javascript
"use strict";

const $ = (sel) => document.querySelector(sel);

const state = {
  chat: null,            // {chat_id, chat, is_group}
  offset: 0,
  done: false,
  filter: { start: "", end: "", type: "" },
  pollTimer: null,
};

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

async function api(path, options) {
  const resp = await fetch(path, options);
  let data = {};
  try { data = await resp.json(); } catch (_) { /* 空响应体 */ }
  if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
  return data;
}

/* ---------- 视图 ---------- */
function showView(name) {
  document.querySelectorAll(".view").forEach((el) => el.classList.add("hidden"));
  $("#view-" + name).classList.remove("hidden");
  document.querySelectorAll("nav button[data-view]").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === name));
  if (name === "sessions") loadSessions();
  if (name === "home") refreshStatus();
}

/* ---------- 首页 ---------- */
async function refreshStatus() {
  const badge = $("#snapshot-badge");
  badge.textContent = "快照状态加载中…";
  try {
    const data = await api("/api/status");
    badge.textContent = data.available ? "快照就绪" : "无快照";
    badge.title = data.snapshot || "";
    $("#status-card").innerHTML = data.available
      ? `<p><strong>当前快照</strong></p><pre>${escapeHtml(data.snapshot)}</pre>` +
        (data.detail ? `<pre>${escapeHtml(JSON.stringify(data.detail, null, 2))}</pre>` : "")
      : "<p>尚无快照。点击「刷新快照」，从本机微信数据采集并解密（首次全量，之后增量）。</p>";
    if (data.running) pollJob(data.running.kind, data.running.id);
  } catch (err) {
    badge.textContent = "状态异常";
    $("#status-card").textContent = "加载失败：" + err.message;
  }
}

async function discoverAccounts() {
  const area = $("#capture-area");
  area.innerHTML = "<p>正在查找本机账号（不读取内存）…</p>";
  let data;
  try {
    data = await api("/api/capture/discover");
  } catch (err) {
    area.innerHTML = `<p class="error">${escapeHtml(err.message)}</p>`;
    return;
  }
  const accounts = data.accounts || [];
  if (!accounts.length) {
    area.innerHTML = '<p class="error">未找到本机微信数据目录：请确认已在此电脑登录微信。</p>';
    return;
  }
  const running = (data.weixin_processes || []).length > 0;
  const radios = accounts.map((a, i) => `
    <label><input type="radio" name="account" value="${escapeHtml(a.source_id)}" ${i === 0 ? "checked" : ""}>
    账号 ${i + 1}（聊天数据库 ${a.chat_databases} 个）</label>`).join("");
  area.innerHTML = `
    <p>${running ? "检测到微信进程在运行。" : '<span class="error">未检测到微信进程，请先打开并登录微信。</span>'}</p>
    ${radios}
    <button id="btn-capture" class="primary">开始采集</button>`;
  $("#btn-capture").addEventListener("click", startCapture);
}

async function startCapture() {
  const picked = document.querySelector("input[name=account]:checked");
  if (!picked) return;
  let payload;
  try {
    payload = await api("/api/capture/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_id: picked.value }),
    });
  } catch (err) {
    $("#capture-area").insertAdjacentHTML("beforeend", `<p class="error">${escapeHtml(err.message)}</p>`);
    return;
  }
  $("#capture-area").innerHTML = `
    <p id="capture-progress-text">采集中（${payload.mode === "full" ? "全量" : "增量"}）… 已运行 0 秒</p>
    <p class="muted">采集期间无进度输出属正常；全量采集可能需要数分钟，请保持微信运行。</p>`;
  pollJob("capture", payload.job_id);
}

function pollJob(kind, jobId) {
  if (state.pollTimer) clearInterval(state.pollTimer);
  const line = $(kind === "capture" ? "#capture-progress-text" : "#export-progress-text");
  const tick = async () => {
    let job;
    try {
      job = await api(`/api/${kind}/status?job_id=${encodeURIComponent(jobId)}`);
    } catch (_) { return; }
    if (job.state === "running" && line) {
      line.textContent = `${kind === "capture" ? "采集" : "导出"}中… 已运行 ${job.elapsed_seconds} 秒`;
      return;
    }
    clearInterval(state.pollTimer);
    state.pollTimer = null;
    if (kind === "capture") {
      if (job.state === "done") {
        $("#capture-area").innerHTML =
          '<p class="ok">采集完成，快照已更新。可前往「会话」浏览。</p><pre>' +
          escapeHtml(JSON.stringify(job.result, null, 2)) + "</pre>";
        refreshStatus();
      } else {
        $("#capture-area").innerHTML =
          `<p class="error">采集失败：${escapeHtml(job.error || "")}</p>
           <p class="muted">旧快照不受影响。请确认：微信已登录且为受支持版本（4.1.15.56 / 4.2.0.11）、账号选择正确、数据目录未迁移。</p>`;
      }
    } else if (line) {
      line.innerHTML = job.state === "done"
        ? `导出完成：${job.result.count} 条消息（图片 ${job.result.images} 张，成功解码 ${job.result.decoded} 张）。
           <a href="/api/export/download">点击下载 Word 文档</a>`
        : `<span class="error">导出失败：${escapeHtml(job.error || "")}</span>`;
    }
  };
  state.pollTimer = setInterval(tick, 1500);
  tick();
}

/* ---------- 会话列表 ---------- */
async function loadSessions() {
  const list = $("#session-list");
  list.innerHTML = '<li class="muted">加载中…</li>';
  let data;
  try {
    data = await api("/api/sessions?limit=100");
  } catch (err) {
    list.innerHTML = `<li class="error">${escapeHtml(err.message)}</li>`;
    return;
  }
  const rows = data.sessions || [];
  list.innerHTML = rows.length ? rows.map((r) => `
    <li class="session" data-chat-id="${escapeHtml(r.chat_id)}" data-name="${escapeHtml(r.chat)}"
        data-group="${r.is_group ? 1 : 0}">
      <div class="session-main">
        <span class="name">${escapeHtml(r.chat || "未命名会话")}${r.is_group ? "（群）" : ""}</span>
        <span class="preview">${escapeHtml(r.last_message || "")}</span>
      </div>
      <div class="session-side">
        <span class="time">${escapeHtml(r.time || "")}</span>
        ${r.unread ? `<span class="unread">${r.unread}</span>` : ""}
      </div>
    </li>`).join("") : '<li class="muted">没有会话（先在首页刷新快照）</li>';
  list.querySelectorAll(".session").forEach((li) =>
    li.addEventListener("click", () => openChat({
      chat_id: li.dataset.chatId,
      chat: li.dataset.name,
      is_group: li.dataset.group === "1",
    })));
}

/* ---------- 聊天详情 ---------- */
function openChat(chat) {
  state.chat = chat;
  $("#chat-title").textContent = chat.chat + (chat.is_group ? "（群聊）" : "");
  showView("chat");
  resetHistory();
  loadHistory();
}

function resetHistory() {
  state.offset = 0;
  state.done = false;
  state.filter = {
    start: $("#filter-start").value,
    end: $("#filter-end").value,
    type: $("#filter-type").value,
  };
  $("#messages").innerHTML = "";
}

function imageTag(row) {
  const url = `/api/image?chat_id=${encodeURIComponent(state.chat.chat_id)}&message_id=${encodeURIComponent(row.message_id)}`;
  return `<img class="msg-img" loading="lazy" src="${url}" alt="[图片]"
    onclick="document.getElementById('lightbox-img').src=this.src;
             document.getElementById('lightbox').classList.remove('hidden')"
    onerror="this.replaceWith(document.createTextNode('[图片未解码]'))">`;
}

function messageRow(row) {
  const mine = row.direction === "outgoing";
  const side = mine ? "right" : (row.direction === "incoming" ? "left" : "center");
  const body = Number(row.type) === 3 ? imageTag(row)
    : `<span class="msg-text">${escapeHtml(row.content || "")}</span>`;
  const sender = mine ? "" : `<span class="sender">${escapeHtml(row.sender || "")}</span>`;
  return `<div class="msg ${side}">
    <div class="meta">${escapeHtml(row.time || "")} ${sender}</div>
    <div class="bubble">${body}</div>
  </div>`;
}

async function loadHistory() {
  if (!state.chat || state.done) return;
  const params = new URLSearchParams({
    chat_id: state.chat.chat_id,
    limit: "100",
    offset: String(state.offset),
  });
  if (state.filter.start) params.set("start", state.filter.start);
  if (state.filter.end) params.set("end", state.filter.end);
  if (state.filter.type) params.set("type", state.filter.type);
  let data;
  try {
    data = await api("/api/history?" + params.toString());
  } catch (err) {
    $("#messages").insertAdjacentHTML("beforeend", `<p class="error">${escapeHtml(err.message)}</p>`);
    state.done = true;
    return;
  }
  const rows = data.messages || [];
  if (!rows.length && state.offset === 0) {
    $("#messages").innerHTML = '<p class="muted">没有符合条件的消息</p>';
  }
  $("#messages").insertAdjacentHTML("beforeend", rows.map(messageRow).join(""));
  state.offset += rows.length;
  if (rows.length < 100) state.done = true;
}

/* ---------- 搜索 ---------- */
async function runSearch() {
  const keyword = $("#search-keyword").value.trim();
  if (!keyword) return;
  const params = new URLSearchParams({ keyword });
  if (!$("#search-global").checked && state.chat) params.set("chat_id", state.chat.chat_id);
  let data;
  try {
    data = await api("/api/search?" + params.toString());
  } catch (err) {
    $("#search-results").innerHTML = `<li class="error">${escapeHtml(err.message)}</li>`;
    return;
  }
  const rows = data.messages || [];
  $("#search-results").innerHTML = rows.length ? rows.map((r) => `
    <li class="session">
      <div class="session-main">
        <span class="name">${escapeHtml(r.chat || "")}</span>
        <span class="preview">${escapeHtml(r.content || "")}</span>
      </div>
      <div class="session-side"><span class="time">${escapeHtml(r.time || "")}</span></div>
    </li>`).join("") : '<li class="muted">没有匹配消息</li>';
}

/* ---------- 导出 ---------- */
function openExportDialog() {
  if (!state.chat) return;
  $("#export-chat-label").textContent = `将导出「${state.chat.chat}」的文字与图片`;
  $("#export-start").value = state.filter.start || "";
  $("#export-end").value = state.filter.end || "";
  $("#export-progress").classList.add("hidden");
  $("#export-progress-text").textContent = "";
  $("#export-dialog").classList.remove("hidden");
}

async function confirmExport() {
  let payload;
  try {
    payload = await api("/api/export/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: state.chat.chat_id,
        chat_name: state.chat.chat,
        is_group: state.chat.is_group,
        start: $("#export-start").value || null,
        end: $("#export-end").value || null,
      }),
    });
  } catch (err) {
    $("#export-progress").classList.remove("hidden");
    $("#export-progress-text").innerHTML = `<span class="error">${escapeHtml(err.message)}</span>`;
    return;
  }
  $("#export-progress").classList.remove("hidden");
  $("#export-progress-text").textContent = "导出中… 已运行 0 秒";
  pollJob("export", payload.job_id);
}

/* ---------- 绑定与启动 ---------- */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("nav button[data-view]").forEach((b) =>
    b.addEventListener("click", () => showView(b.dataset.view)));
  document.querySelectorAll("[data-back]").forEach((b) =>
    b.addEventListener("click", () => showView(b.dataset.back)));
  document.querySelectorAll("[data-close]").forEach((b) =>
    b.addEventListener("click", () => $("#" + b.dataset.close).classList.add("hidden")));
  $("#lightbox").addEventListener("click", () => $("#lightbox").classList.add("hidden"));
  $("#btn-discover").addEventListener("click", discoverAccounts);
  $("#btn-apply-filter").addEventListener("click", () => { resetHistory(); loadHistory(); });
  $("#btn-export").addEventListener("click", openExportDialog);
  $("#btn-export-confirm").addEventListener("click", confirmExport);
  $("#btn-search").addEventListener("click", runSearch);
  $("#messages").addEventListener("scroll", () => {
    const el = $("#messages");
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 80) loadHistory();
  });
  refreshStatus();
});
```

- [ ] **Step 3: 写 app/static/style.css**

```css
:root { --bg: #f5f6f7; --card: #ffffff; --accent: #07c160; --text: #1a1a1a; --muted: #9aa0a6; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "PingFang SC", sans-serif; background: var(--bg); color: var(--text); }
header { display: flex; align-items: center; gap: 16px; padding: 10px 20px; background: var(--card); border-bottom: 1px solid #e5e5e5; }
header h1 { font-size: 17px; margin: 0; }
nav button { border: none; background: none; padding: 6px 12px; cursor: pointer; border-radius: 6px; font-size: 14px; }
nav button.active { background: #e8f7ef; color: var(--accent); font-weight: 600; }
#snapshot-badge { margin-left: auto; font-size: 12px; color: var(--muted); }
.view { max-width: 900px; margin: 0 auto; padding: 16px; }
.hidden { display: none !important; }
.card { background: var(--card); border-radius: 10px; padding: 16px; margin-bottom: 12px; }
.primary { background: var(--accent); color: #fff; border: none; border-radius: 6px; padding: 8px 16px; cursor: pointer; font-size: 14px; }
button { font-size: 14px; }
.muted { color: var(--muted); font-size: 13px; }
.error { color: #d93026; }
.ok { color: var(--accent); }
pre { background: #f7f8f9; padding: 8px; border-radius: 6px; overflow: auto; font-size: 12px; }
.list { list-style: none; margin: 0; padding: 0; }
.session { display: flex; justify-content: space-between; gap: 12px; background: var(--card); padding: 12px 16px; margin-bottom: 8px; border-radius: 10px; cursor: pointer; }
.session:hover { outline: 1px solid var(--accent); }
.session-main { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.session-main .name { font-weight: 600; }
.session-main .preview { color: var(--muted); font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 560px; }
.session-side { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; font-size: 12px; color: var(--muted); }
.unread { background: #fa5151; color: #fff; border-radius: 9px; padding: 1px 7px; font-size: 12px; }
.chat-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; font-size: 13px; }
#chat-title { font-weight: 600; margin-right: auto; }
.messages { background: var(--card); border-radius: 10px; padding: 16px; height: calc(100vh - 160px); overflow-y: auto; }
.msg { margin-bottom: 12px; display: flex; flex-direction: column; }
.msg.left { align-items: flex-start; }
.msg.right { align-items: flex-end; }
.msg.center { align-items: center; }
.msg .meta { font-size: 11px; color: var(--muted); margin-bottom: 2px; }
.msg .bubble { max-width: 72%; padding: 8px 12px; border-radius: 8px; background: #f2f3f5; word-break: break-word; white-space: pre-wrap; font-size: 14px; }
.msg.right .bubble { background: #d3f4e0; }
.msg-img { max-width: 260px; max-height: 260px; border-radius: 8px; cursor: zoom-in; display: block; }
.search-bar { display: flex; gap: 8px; margin-bottom: 12px; }
.search-bar input[type=text] { flex: 1; }
input, select { border: 1px solid #d0d3d6; border-radius: 6px; padding: 6px 8px; font-size: 13px; }
.overlay { position: fixed; inset: 0; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; z-index: 10; }
.dialog { width: 420px; display: flex; flex-direction: column; gap: 10px; }
.dialog .row { display: flex; gap: 8px; }
#lightbox img { max-width: 92vw; max-height: 92vh; }
```

- [ ] **Step 4: 语法检查与 Mac 手工冒烟**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system/wechat-vault-app
node --check app/static/app.js && echo "JS 语法 OK"
python3 -m pytest tests/ -q
```

Expected: `JS 语法 OK`；全部测试 PASS。

手工冒烟（Mac，无微信数据场景）：

```bash
python3 app/server.py
# 浏览器自动打开 http://127.0.0.1:8765/ ；核对：
# 1. 首页显示「尚无快照」提示，样式正常
# 2. 点击「刷新快照」→ discover 返回 502 错误信息（Mac 上 LOCALAPPDATA 缺失路径）以错误样式展示
# 3. 「会话」页显示 409 错误文案
# 4. Ctrl+C 退出
```

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/app/static
git commit -m "feat(wechat-vault-app): single-page frontend for browse, search and export"
```

---

### Task 11: build.py（绿色文件夹组装）

**Files:**
- Create: `build.py`
- Test: `tests/test_build.py`

**Interfaces:**
- Produces:
  - `pth_content() -> str`（嵌入式 Python 的 `python312._pth` 内容：`python312.zip`、`.`、`Lib/site-packages`、`../app`、`../vendor/scripts`）
  - `assert_sha256(path, expected) -> str`（不匹配抛 SystemExit）
  - `verify_structure() -> None`（产物清单校验，缺文件抛 SystemExit）
  - `main()`：下载嵌入式 Python → pip download zstandard（校验 sha256 与上游 lock 一致）→ 解压装 wheel → 拷贝源码 → 写 _pth 与 启动.bat → 校验
  - 常量：`EMBED_URL`（python.org 3.12.10 embed amd64）、`ZSTD_SPEC`、`ZSTD_SHA256`、`DIST`（`dist/wechat-vault-app/`）

- [ ] **Step 1: 写失败测试**

`tests/test_build.py`：

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `python3 -m pytest tests/test_build.py -v`
Expected: 全部 ERROR（`No module named 'build'`）

- [ ] **Step 3: 实现 build.py**

```python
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
    if (RUNTIME / "python312._pth").read_text(encoding="utf-8") != pth_content():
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
```

- [ ] **Step 4: 运行测试并在 Mac 上真实执行一次构建**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system/wechat-vault-app
python3 -m pytest tests/test_build.py -v
python3 -m ensurepip --upgrade 2>/dev/null; python3 build.py
ls -la dist/wechat-vault-app/ dist/wechat-vault-app/runtime/ | head -30
cat dist/wechat-vault-app/runtime/python312._pth
```

Expected: 6 个测试 PASS；build.py 输出「构建完成」；dist 结构含 `启动.bat`、`app/`、`vendor/scripts/`、`runtime/python.exe`、`runtime/pythonw.exe`、`runtime/Lib/site-packages/zstandard/`；_pth 内容为 5 行路径。

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/build.py wechat-vault-app/tests/test_build.py
git commit -m "feat(wechat-vault-app): green-folder build script with pinned embedded python"
```

（注：`dist/`、`build-wheels/` 被 .gitignore 忽略，不会入库。）

---

### Task 12: README、Windows 验收清单、CI 工作流与全量回归

**Files:**
- Create: `wechat-vault-app/README.md`
- Create: `wechat-vault-app/.github/workflows/ci.yml`（放在子目录内不生效；README 说明如何启用）
- Create: `wechat-vault-app/docs/验收清单.md`
- 验证：全部测试 + build 产物

- [ ] **Step 1: 写 README.md**

```markdown
# wechat-vault-app 微信本地库浏览器

为上游 [yichen-skills/yichen-wechat-local-vault](https://github.com/mcncarl/yichen-skills) 提供的
Windows 微信本地库 CLI 套上图形界面：双击启动、浏览器使用。

**仅限个人自用：本人账号、本人 Windows 机器。不分发、不采集他人数据。**

## 功能

- 刷新快照：一键发现账号 → 全量/增量采集与解密（不可变快照，失败不影响旧快照）
- 浏览：最近会话、未读、聊天记录（气泡流、图片、时间/类型筛选、全局或单会话搜索）
- 导出：选定会话与时间范围 → Word（.docx），只含文字与图片，按时间排序，图片取本地最清晰副本

## 构建（在 Mac 或 Linux 上）

    cd wechat-vault-app
    python3 build.py

产物 `dist/wechat-vault-app/` 为绿色文件夹，整体拷贝到 Windows。

## 使用（Windows）

1. 将 `dist/wechat-vault-app/` 拷贝到 Windows 机器任意本地目录（如 `D:\wechat-vault-app`）
2. 登录微信（受支持版本：4.1.15.56 / 4.2.0.11）
3. 双击 `启动.bat` → 浏览器自动打开 `http://127.0.0.1:8765/`
4. 首页点「刷新快照」→ 选择账号 → 等待采集完成 → 「会话」页浏览
5. 进入会话后「导出 Word」→ 选择时间范围 → 完成后浏览器下载

## 常见问题

- **杀软/Defender 告警**：程序需读取微信进程内存提取解密密钥，属于敏感行为。python.exe 为微软签名可执行文件；如仍告警，将整个文件夹加入信任。
- **端口占用**：8765 被占时自动顺延至 8766-8775。
- **采集失败**：确认微信已登录、版本受支持、未迁移数据目录；失败信息会原样展示，旧快照不受影响。
- **图片未解码**：多因附件已被清理或 kvcomm 密钥缺失；导出会以占位行标注原因。
- **更新上游**：替换 `vendor/scripts/` 并在 `vendor/UPSTREAM.txt` 记录 commit，重新 build。

## 隐私红线

- 明文快照仅存于 `%LOCALAPPDATA%\YichenWeChatVault\`；密钥不落盘
- 界面不显示 wxid/微信号；程序不联网
- 导出的 docx 含聊天正文，自行妥善保存

## 开发与测试

    cd wechat-vault-app
    python3 -m pytest tests/ -v      # Mac 可跑全部单测
    python3 app/server.py            # Mac 上启动（无微信数据时用于 UI 冒烟）

CI 工作流位于 `.github/workflows/ci.yml`；因本仓库工作流根目录在仓库顶层，
启用时将其复制/移动到仓库根 `.github/workflows/`（paths 已按 wechat-vault-app/** 过滤）。

## 目录结构

见 `docs/superpowers/specs/2026-12-09-wechat-vault-app-design.md` 与
`docs/superpowers/plans/2026-12-09-wechat-vault-app.md`。
```

- [ ] **Step 2: 写 docs/验收清单.md**

```markdown
# Windows 真机验收清单（用户执行）

环境基线：Windows 10/11（含 ARM64 兼容模式）+ 微信 4.1.15.56 或 4.2.0.11 + 构建产物 `wechat-vault-app/`

## 1. 启动
- [ ] 双击 `启动.bat`，约 2 秒后浏览器自动打开 `http://127.0.0.1:8765/`
- [ ] 首页显示「尚无快照」（首次）且样式正常

## 2. 首次采集
- [ ] 微信登录后，点击「刷新快照」→ 出现账号列表（多账号需手动选择）
- [ ] 选择账号，点「开始采集」→ 显示「采集中（全量）… 已运行 N 秒」计时递增
- [ ] 微信未运行时采集失败提示明确（提示先打开微信），旧快照不受影响
- [ ] 采集完成后首页状态更新为「快照就绪」，`%LOCALAPPDATA%\YichenWeChatVault\windows-live\snapshots\` 下出现新 UUID 目录

## 3. 浏览
- [ ] 「会话」列出最近会话（名称、预览、时间、未读角标）
- [ ] 进入会话：气泡流左右分侧正确（自己/对方），群聊显示发言人
- [ ] 图片消息加载出图（点击放大）；未解码图显示占位
- [ ] 时间/类型筛选生效；滚动到底自动加载更多
- [ ] 搜索：全局与当前会话均返回结果

## 4. 导出（核心验收）
- [ ] 选一个含图片、跨多天的会话，设定时间范围导出
- [ ] 生成的 docx 用 Word/WPS 打开：页首摘要（会话名/范围/条数）正确
- [ ] 消息严格按时间排序；跨天有日期分隔行
- [ ] 只含文字与图片：无系统提示/撤回/语音/文件/红包/转账通知
- [ ] 群聊每条有发言人；私聊自己发言无名字
- [ ] 图片为最清晰副本（高清>原图>缩略图），宽度不超过页宽；未解码图有占位说明行
- [ ] 文件名形如 `微信聊天-{会话名}-{起}-{止}.docx`

## 5. 增量刷新
- [ ] 在微信里发一条新消息 → 刷新快照（显示「增量」）→ 完成显著快于全量 → 新消息出现在会话中

## 6. 边界
- [ ] 采集进行中再点刷新/导出被拒绝（提示任务互斥）
- [ ] 多账号切换 source_id 各自可采集
```

- [ ] **Step 3: 写 .github/workflows/ci.yml**

```yaml
name: wechat-vault-app CI
on:
  push:
    paths: ["wechat-vault-app/**"]
  pull_request:
    paths: ["wechat-vault-app/**"]
jobs:
  test:
    strategy:
      matrix:
        os: [windows-latest, macos-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python -m pip install pytest
      - name: Run unit tests
        run: python -m pytest tests -v
        working-directory: wechat-vault-app
```

- [ ] **Step 4: 全量回归**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system/wechat-vault-app
python3 -m pytest tests/ -v
python3 build.py && echo "构建复核 OK"
```

Expected: 全部测试 PASS（约 60+ 项）；构建复核 OK。

- [ ] **Step 5: Commit**

```bash
cd /Users/zhengjingyu/personalProject/uav-visualization-system
git add wechat-vault-app/README.md wechat-vault-app/.github wechat-vault-app/docs/验收清单.md
git commit -m "docs(wechat-vault-app): README, Windows acceptance checklist and CI workflow"
```

---

## 计划自审（已执行）

**Spec 覆盖检查：**
- §2 决策表：一站式采集（Task 3/9）、Web UI 方案（Task 9/10）、绿色文件夹（Task 11）、导出只留文字图片（Task 7/8）→ 全覆盖
- §4 模块设计：vault_runner（T2/3）、snapshot_state（T4）、jobs（T5）、word_export+docx_writer（T6/7/8）、server 13→14 接口（T9，`/api/image` 为兑现前端 lightbox 新增，已回写设计文档）、前端（T10）→ 全覆盖
- §5 采集流程：discover→手选→full/incremental 自动→失败兜底→互斥（T3/5/9）→ 全覆盖
- §6 打包：embed 下载、wheel sha256 校验、_pth 增补、bat 生成（T11）→ 全覆盖
- §7 测试：Mac 单测全覆盖；真机验收清单（T12）→ 全覆盖
- §9 隐私红线：无 identifiers 参数、只读、127.0.0.1（T2/9 全局约束）→ 覆盖

**占位符扫描：** 无 TBD/TODO；每步均含完整代码或精确命令。

**类型一致性：** `VaultResult` 构造在 T2 定义、T8/T9 测试复用一致；`snapshot_query(snapshot, *args)` 签名在 T3/T8/T9 一致；`windows_images(chat_id, *, snapshot, message_ids)` 在 T3/T8/T9 一致；`run_export(runner, snapshot, chat_id, chat_name, is_group, start, end, out_dir, progress)` 在 T8/T9 一致；`JobManager.start/get/last/running` 在 T5/T9 一致。

**已知留白（有意为之，非占位）：**
1. `snapshot status` 信封字段未逐一核实（防御式透传，前端原样展示 detail JSON）
2. `--start/--end` 日期格式按上游 README 示例为 `YYYY-MM-DD`（真机验收确认）
3. 前端图片 `<img src>` 指向 `/api/image`，首次解码慢属正常（lazy loading 已设）





