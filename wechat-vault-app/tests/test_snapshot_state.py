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
