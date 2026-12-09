import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

import pytest

import server
import snapshot_state
import vault_runner as vr
import word_export
from vault_runner import VaultResult


def _decode(body):
    text = body.decode("utf-8")
    try:
        return json.loads(text)
    except ValueError:
        return text  # 静态文件等非 JSON 响应按原文返回


class _Client:
    def __init__(self, base):
        self.base = base

    def get(self, path):
        # http.client 强制 ASCII 请求行（CVE-2019-9740），非 ASCII 关键字按浏览器行为百分号编码
        url = self.base + quote(path, safe="/?=&%")
        try:
            with urllib.request.urlopen(url) as resp:
                return resp.status, _decode(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, _decode(exc.read())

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
