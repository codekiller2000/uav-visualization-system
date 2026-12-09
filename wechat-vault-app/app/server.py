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
            try:
                return self._send_file(payload["_file"], payload.get("_filename"),
                                       payload.get("_content_type", "application/octet-stream"))
            except OSError as exc:
                return self._send_json(404, {"error": f"文件读取失败：{exc}"})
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
        try:
            data = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", STATIC_TYPES[name])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError as exc:
            return self._send_json(404, {"error": f"静态文件读取失败：{exc}"})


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
