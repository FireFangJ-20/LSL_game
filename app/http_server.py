"""HTTP 传输层：只负责解析请求、提供静态文件、调用 Router 并输出 JSON。

这里不包含任何业务逻辑。业务接口在 app/auth_routes.py、app/core_routes.py、
app/games/*.py 中实现，通过 Router.dispatch() 调用。
"""

import gzip
import json
import os
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import config
from .errors import ApiError, DataFileError

# 文本类静态资源支持 gzip 传输（纯标准库，内存缓存压缩结果）。
GZIP_CONTENT_TYPES = {".html", ".css", ".js", ".json", ".svg"}
_GZIP_CACHE = {}
_GZIP_CACHE_LOCK = threading.Lock()
_GZIP_CACHE_MAX = 64


def _gzip_static_file(full, mtime_ns, file_size):
    """读取并压缩静态文件；按 (路径, mtime, 大小) 缓存，文件变化后自动失效。"""
    key = (full, mtime_ns, file_size)
    with _GZIP_CACHE_LOCK:
        cached = _GZIP_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        with open(full, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    compressed = gzip.compress(raw, compresslevel=6, mtime=0)
    with _GZIP_CACHE_LOCK:
        if len(_GZIP_CACHE) >= _GZIP_CACHE_MAX:
            _GZIP_CACHE.pop(next(iter(_GZIP_CACHE)))
        _GZIP_CACHE[key] = compressed
    return compressed


CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".mp3": "audio/mpeg",
}


class GameHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def handle_error(self, request, client_address):
        # 浏览器关闭页面 / 刷新时的正常断连不需要打印整段堆栈
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


class GameRequestHandler(BaseHTTPRequestHandler):
    server_version = "LiuShuiLa/0.4.0"
    protocol_version = "HTTP/1.1"

    # ============================================================
    # 响应工具
    # ============================================================
    def _cors_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-LSL-Version, X-LSL-Code")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Max-Age", "86400")

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors_headers()
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ============================================================
    # 请求体读取（一次性读完，避免长连接残留污染下一个请求）
    # ============================================================
    def _read_request_body(self):
        header = self.headers.get("Content-Length")
        try:
            length = int(header or "0")
        except ValueError:
            self.close_connection = True
            return None, (400, {"ok": False, "code": "BAD_REQUEST", "message": "请求格式不正确"})
        if length < 0:
            self.close_connection = True
            return None, (400, {"ok": False, "code": "BAD_REQUEST", "message": "请求格式不正确"})
        if length > config.MAX_BODY_BYTES:
            self.close_connection = True
            return None, (413, {"ok": False, "code": "TOO_LARGE", "message": "请求内容过大"})
        if length == 0:
            return b"", None
        chunks = []
        remaining = length
        try:
            while remaining > 0:
                chunk = self.rfile.read(remaining)
                if not chunk:
                    self.close_connection = True
                    return None, (400, {"ok": False, "code": "BAD_REQUEST", "message": "请求内容不完整"})
                chunks.append(chunk)
                remaining -= len(chunk)
        except OSError:
            self.close_connection = True
            return None, (400, {"ok": False, "code": "BAD_REQUEST", "message": "请求读取失败"})
        return b"".join(chunks), None

    # ============================================================
    # 静态资源
    # ============================================================
    @staticmethod
    def _looks_like_client_path(path):
        return path in config.CLIENT_PATHS

    def _resolve_static(self, path):
        """把 URL 映射到 client/ 下的安全文件路径；不允许越权访问其他目录。"""
        client_dir = os.path.realpath(self.server.application.client_dir)
        if path in config.CLIENT_PATHS:
            full = os.path.realpath(os.path.join(client_dir, config.CLIENT_FILE_NAME))
        else:
            matched_prefix = next(
                (prefix for prefix in config.STATIC_PREFIXES if path.startswith(prefix)),
                None,
            )
            if matched_prefix is None:
                return None
            rel = path.lstrip("/")
            parts = rel.split("/")
            if ".." in parts or "" in parts or "\x00" in rel:
                return None
            full = os.path.realpath(os.path.join(client_dir, *parts))
            allowed_dir = os.path.realpath(
                os.path.join(client_dir, matched_prefix.strip("/"))
            ) + os.sep
            if not full.startswith(allowed_dir):
                return None
            if os.path.splitext(full)[1].lower() not in CONTENT_TYPES:
                return None
        if not os.path.isfile(full):
            return None
        return full

    @staticmethod
    def _parse_range_header(raw, file_size):
        """解析单段 Range 请求；返回 (start, end) 或 None（不合法/不可满足）。"""
        if not raw or not raw.startswith("bytes=") or file_size <= 0:
            return None
        spec = raw[6:].split(",", 1)[0].strip()
        if "-" not in spec:
            return None
        start_text, end_text = spec.split("-", 1)
        try:
            if start_text == "":
                # bytes=-N：最后 N 字节
                length = int(end_text)
                if length <= 0:
                    return None
                start = max(0, file_size - length)
                end = file_size - 1
            else:
                start = int(start_text)
                end = int(end_text) if end_text else file_size - 1
        except ValueError:
            return None
        if start < 0 or start >= file_size:
            return None
        end = min(end, file_size - 1)
        if end < start:
            return None
        return start, end

    def _try_serve_static(self, path, head_only=False):
        full = self._resolve_static(path)
        if full is None:
            return False
        try:
            stat = os.stat(full)
        except OSError as exc:
            self.log_error("无法读取静态文件 %s: %s", full, exc)
            self._send_json(500, {"ok": False, "code": "CLIENT_MISSING", "message": "客户端文件不存在"})
            return True
        file_size = stat.st_size
        ext = os.path.splitext(full)[1].lower()
        ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
        etag = 'W/"%x-%x"' % (stat.st_mtime_ns, file_size)
        range_header = self.headers.get("Range")

        # 条件请求：资源未变化时返回 304，避免大体积 JS / 加载图重复传输。
        if not range_header:
            inm = self.headers.get("If-None-Match", "")
            tokens = [token.strip() for token in inm.split(",")] if inm else []
            if any(token == "*" or token == etag or token.replace("W/", "") == etag.replace("W/", "") for token in tokens):
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Content-Type-Options", "nosniff")
                if ext in GZIP_CONTENT_TYPES:
                    self.send_header("Vary", "Accept-Encoding")
                self.end_headers()
                return True

        range_info = self._parse_range_header(range_header, file_size) if range_header else None
        if range_header and range_info is None:
            self.send_response(416)
            self.send_header("Content-Range", "bytes */{}".format(file_size))
            self.send_header("Content-Length", "0")
            self.send_header("ETag", etag)
            self._cors_headers()
            self.end_headers()
            return True

        compressible = ext in GZIP_CONTENT_TYPES and file_size > 512
        accept_encoding = str(self.headers.get("Accept-Encoding", "")).lower()
        gzip_body = None
        if compressible and not range_header and "gzip" in accept_encoding:
            gzip_body = _gzip_static_file(full, stat.st_mtime_ns, file_size)
            if gzip_body is not None and len(gzip_body) >= file_size:
                gzip_body = None

        if gzip_body is not None:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(gzip_body)))
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if not head_only:
                try:
                    self.wfile.write(gzip_body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            return True

        start, end = range_info if range_info is not None else (0, max(0, file_size - 1))
        length = (end - start + 1) if file_size > 0 else 0
        self.send_response(206 if range_info is not None else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if range_info is not None:
            self.send_header("Content-Range", "bytes {}-{}/{}".format(start, end, file_size))
        if compressible:
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if not head_only and length > 0:
            try:
                with open(full, "rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except OSError as exc:
                self.log_error("读取静态文件失败 %s: %s", full, exc)
        return True

    # ============================================================
    # API 调度
    # ============================================================
    def _handle_api(self, method, path, query, raw_body):
        try:
            status, payload = self.server.application.router.dispatch(
                method, path, query=query, headers=self.headers, raw_body=raw_body,
                client_ip=self.client_address[0] if self.client_address else "",
            )
        except ApiError as exc:
            payload = {"ok": False, "code": exc.code, "message": exc.message}
            payload.update(exc.extra)
            status = exc.status
        except DataFileError as exc:
            self.log_error("admin.json 数据异常: %s", exc)
            status, payload = 500, {"ok": False, "code": "DATA_ERROR", "message": "服务器用户数据异常，请稍后再试"}
        except Exception:
            self.close_connection = True
            self.log_error("未处理异常:\n%s", traceback.format_exc())
            status, payload = 500, {"ok": False, "code": "INTERNAL_ERROR", "message": "服务器开小差了，请稍后再试"}
        self._send_json(status, payload)

    # ============================================================
    # HTTP 方法入口
    # ============================================================
    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        path = urlsplit(self.path).path
        if self._try_serve_static(path, head_only=True):
            return
        self.send_response(404)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        if self._try_serve_static(path):
            return
        if path.startswith("/api/"):
            self._handle_api("GET", path, parse_qs(parsed.query), b"")
            return
        self._send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "页面不存在"})

    def do_POST(self):
        raw_body, error = self._read_request_body()
        if error is not None:
            self._send_json(*error)
            return
        parsed = urlsplit(self.path)
        path = parsed.path
        if not path.startswith("/api/"):
            self._send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "页面不存在"})
            return
        self._handle_api("POST", path, parse_qs(parsed.query), raw_body)

    def log_message(self, fmt, *args):
        sys.stderr.write("[{}] {} - {}\n".format(self.log_date_time_string(), self.address_string(), fmt % args))
        sys.stderr.flush()


def create_http_server(host, port, application):
    """创建绑定到 application 的 HTTP Server（测试可传 port=0 使用随机端口）。"""
    httpd = GameHTTPServer((host, port), GameRequestHandler)
    httpd.application = application
    return httpd
