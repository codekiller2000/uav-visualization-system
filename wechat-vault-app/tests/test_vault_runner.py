import subprocess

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


def test_windows_discover_command(monkeypatch):
    captured = {}

    def fake_run(args, *, timeout, python=None):
        captured["args"] = args
        captured["timeout"] = timeout
        return vr.VaultResult(ok=True, data={"accounts": []})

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
        return vr.VaultResult(ok=True, data={"snapshot": "/s/new"})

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
        return vr.VaultResult(ok=True, data={"images": []})

    monkeypatch.setattr(vr, "run_vault", fake_run)
    result = vr.windows_images("chat1", snapshot="/s/p", message_ids=["m1", "m2"])
    assert result.ok
    assert captured["args"] == [
        "windows", "images", "chat1", "--snapshot", "/s/p",
        "--message-id", "m1", "--message-id", "m2", "--limit", "2", "--decode",
    ]


def test_windows_images_limit_matches_request_size(monkeypatch):
    captured = {}

    def fake_run(args, *, timeout, python=None):
        captured["args"] = args
        return vr.VaultResult(ok=True, data={"images": []})

    monkeypatch.setattr(vr, "run_vault", fake_run)
    vr.windows_images("chat1", message_ids=["a"])
    assert captured["args"] == ["windows", "images", "chat1", "--message-id", "a", "--limit", "1", "--decode"]


def test_snapshot_query_command(monkeypatch):
    captured = {}

    def fake_run(args, *, timeout, python=None):
        captured["args"] = args
        return vr.VaultResult(ok=True, data={"count": 0})

    monkeypatch.setattr(vr, "run_vault", fake_run)
    result = vr.snapshot_query("/s/p", "history", "chat1", "--limit", "5000", "--offset", "0", "--type", "text")
    assert result.ok
    assert captured["args"] == [
        "snapshot", "--snapshot", "/s/p", "history", "chat1",
        "--limit", "5000", "--offset", "0", "--type", "text",
    ]
